import datetime as dt
import os
import sqlite3
import unittest

os.environ["KHATA_DB"] = ":memory:"

from khata import accounting as acc, banking, bills, costcentres, db, inventory, payroll  # noqa: E402
from khata.accounting import Line  # noqa: E402

TOMORROW = (dt.date.today() + dt.timedelta(days=1)).isoformat()


class KhataTestCase(unittest.TestCase):
    def setUp(self):
        db.init()
        self.lm = acc.ledger_map()

    def tearDown(self):
        for (t,) in db.q("SELECT name FROM sqlite_master WHERE type='table'"):
            db.run(f"DELETE FROM {t}")

    def ledger(self, name, grp, **kw):
        lid = acc.create_ledger(name, grp, **kw)
        self.lm[name] = lid
        return lid


class VoucherTests(KhataTestCase):
    def post(self, vtype="Receipt", date="2026-01-01", amount=100):
        return acc.post_voucher(date, vtype, "", [(self.lm["Cash"], amount), (self.lm["Sales"], -amount)])

    def test_unbalanced_voucher_rejected(self):
        with self.assertRaises(ValueError):
            acc.post_voucher("2026-01-01", "Journal", "", [(self.lm["Cash"], 100), (self.lm["Sales"], -90)])

    def test_numbers_do_not_repeat_after_delete(self):
        first, _ = self.post()
        self.post()
        db.run("DELETE FROM entries WHERE voucher_id=?", first)
        db.run("DELETE FROM vouchers WHERE id=?", first)
        self.assertEqual(self.post()[1], 3)

    def test_invalid_date_rejected(self):
        with self.assertRaises(ValueError):
            self.post(date="")

    def test_contra_needs_cash_or_bank_only(self):
        with self.assertRaises(ValueError):
            self.post("Contra")

    def test_payment_needs_cash_or_bank(self):
        with self.assertRaises(ValueError):
            acc.post_voucher("2026-01-01", "Payment", "", [(self.lm["Rent"], 50), (self.lm["Sales"], -50)])


class QueryTests(KhataTestCase):
    def test_daybook_filters_and_voucher_info(self):
        acme = self.ledger("Acme", "Sundry Debtors")
        sale, _ = acc.post_voucher("2026-01-02", "Sales", "Widgets", [(acme, 300), (self.lm["Sales"], -300)])
        acc.post_voucher("2026-01-05", "Payment", "Office rent", [(self.lm["Rent"], 50), (self.lm["Cash"], -50)])
        self.assertEqual([r[0] for r in acc.daybook()][-1], sale)
        self.assertEqual([r[2] for r in acc.daybook(vtype="Payment")], ["Payment"])
        self.assertEqual([r[0] for r in acc.daybook(text="acme")], [sale])
        self.assertEqual([r[4] for r in acc.daybook(text="rent")], ["Office rent"])
        self.assertEqual(acc.daybook(since="2026-01-03", upto="2026-01-31")[0][6], 50)
        self.assertEqual(acc.voucher_info(sale)["label"], "Sales #1")
        self.assertEqual(acc.ledgers("Sundry Debtors"), [(acme, "Acme")])
        overview = {r[1]: r for r in acc.ledger_overview()}
        self.assertEqual(overview["Acme"][3], 300)

    def test_backup_is_a_sqlite_file(self):
        data = db.backup()
        self.assertTrue(data.startswith(b"SQLite format 3\x00"))
        copy = sqlite3.connect(":memory:")
        copy.deserialize(data)
        self.assertEqual(copy.execute("SELECT COUNT(*) FROM ledgers").fetchone()[0], len(acc.ledger_map()))


class ReportTests(KhataTestCase):
    def test_balance_sheet_balances_with_stock_and_uneven_openings(self):
        db.run("UPDATE ledgers SET opening=-1000 WHERE name='Capital'")
        db.run("UPDATE ledgers SET opening=400 WHERE name='Cash'")
        db.run("INSERT INTO stock_items(name,unit,opening_qty,opening_rate) VALUES('W','pcs',10,5)")
        acc.post_voucher("2026-01-01", "Purchase", "", [(self.lm["Purchases"], 100), (self.lm["Cash"], -100)], [(1, 20, 5)])
        acc.post_voucher("2026-01-02", "Sales", "", [(self.lm["Cash"], 300), (self.lm["Sales"], -300)], [(1, -8, 15)])
        b = acc.balances()
        profit = acc.profit_loss(b)[2]
        opening, closing = inventory.valuation()
        assets = sum(x[3] for x in b if db.GROUPS[x[2]] == "A") + closing
        liabilities = sum(-x[3] for x in b if db.GROUPS[x[2]] == "L") + profit + opening + round(sum(x[3] for x in b), 2)
        self.assertEqual(profit, 260)
        self.assertEqual(assets, liabilities)


class PayrollTests(KhataTestCase):
    def test_compute(self):
        c = payroll.compute((1, "A", 1000, 200, 100, 1, 10))
        self.assertEqual(c, {"gross": 1300, "pf": 120, "tds": 130, "net": 1050})

    def test_post_and_pay(self):
        payroll.add_employee("A", 1000, 200, 100, True, 10)
        payroll.post_run("2026-01")
        with self.assertRaises(ValueError):
            payroll.post_run("2026-01")
        run_id = payroll.runs()[0][0]
        payroll.pay_run(run_id, self.lm["Cash"])
        with self.assertRaises(ValueError):
            payroll.pay_run(run_id, self.lm["Cash"])
        payable = [x for x in acc.balances() if x[1] == "Salary Payable"][0]
        self.assertEqual(payable[3], 0)

    def test_employee_rules(self):
        for bad in ({"name": ""}, {"name": "A", "pan": "BAD"}, {"name": "A", "basic": -1}, {"name": "A", "tds_pct": 101}):
            with self.assertRaises(ValueError):
                payroll.add_employee(**bad)
        eid = payroll.add_employee("B", 1000, tds_pct=10, pan="abcpb1234q")
        self.assertEqual(payroll.employees()[0][7], "ABCPB1234Q")
        payroll.post_run("2026-01")
        with self.assertRaises(ValueError):
            payroll.delete_employee(eid)


class EditTests(KhataTestCase):
    def test_edit_keeps_number_and_replaces_lines(self):
        vid, num = acc.post_voucher("2026-01-01", "Receipt", "", [(self.lm["Cash"], 100), (self.lm["Sales"], -100)])
        acc.post_voucher("2026-01-02", "Receipt", "", [(self.lm["Bank"], 250), (self.lm["Sales"], -250)], voucher_id=vid)
        v = acc.load_voucher(vid)
        self.assertEqual((v["date"], v["ref"]), ("2026-01-02", f"#{num}"))
        self.assertEqual([(l.ledger, l.amount) for l in v["lines"]], [(self.lm["Bank"], 250), (self.lm["Sales"], -250)])
        self.assertEqual(db.q("SELECT COUNT(*) FROM entries")[0][0], 2)

    def test_changing_type_takes_a_number_in_the_new_series(self):
        acc.post_voucher("2026-01-01", "Journal", "", [(self.lm["Rent"], 5), (self.lm["Cash"], -5)])
        vid, _ = acc.post_voucher("2026-01-01", "Payment", "", [(self.lm["Rent"], 5), (self.lm["Cash"], -5)])
        _, num = acc.post_voucher("2026-01-01", "Journal", "", [(self.lm["Rent"], 5), (self.lm["Cash"], -5)], voucher_id=vid)
        self.assertEqual(num, 2)

    def test_edit_keeps_bank_reconciliation_when_amount_unchanged(self):
        vid, _ = acc.post_voucher("2026-01-01", "Receipt", "", [(self.lm["Bank"], 100), (self.lm["Sales"], -100)])
        banking.reconcile(db.q("SELECT id FROM entries WHERE ledger_id=?", self.lm["Bank"])[0][0], "2026-01-03")
        acc.post_voucher("2026-01-01", "Receipt", "edited", [(self.lm["Bank"], 100), (self.lm["Sales"], -100)], voucher_id=vid)
        self.assertEqual(db.q("SELECT bank_date FROM entries WHERE ledger_id=?", self.lm["Bank"])[0][0], "2026-01-03")

    def test_payroll_vouchers_cannot_be_edited(self):
        payroll.add_employee("A", 1000, pf=False)
        payroll.post_run("2026-01")
        vid = db.q("SELECT voucher_id FROM payroll_runs")[0][0]
        with self.assertRaises(ValueError):
            acc.post_voucher("2026-01-31", "Journal", "", [(self.lm["Rent"], 1), (self.lm["Cash"], -1)], voucher_id=vid)

    def test_sale_edit_checks_stock_without_its_own_old_moves(self):
        db.run("INSERT INTO stock_items(name,unit,opening_qty,opening_rate) VALUES('W','pcs',10,5)")
        vid, _ = acc.post_voucher("2026-01-01", "Sales", "", [(self.lm["Cash"], 80), (self.lm["Sales"], -80)], [(1, -8, 10)])
        acc.post_voucher("2026-01-01", "Sales", "", [(self.lm["Cash"], 100), (self.lm["Sales"], -100)], [(1, -10, 10)], voucher_id=vid)
        with self.assertRaises(ValueError):
            acc.post_voucher("2026-01-01", "Sales", "", [(self.lm["Cash"], 110), (self.lm["Sales"], -110)], [(1, -11, 10)], voucher_id=vid)

    def test_deleting_purchase_cannot_leave_negative_stock(self):
        db.run("INSERT INTO stock_items(name,unit,opening_qty,opening_rate) VALUES('W','pcs',0,0)")
        pid, _ = acc.post_voucher("2026-01-01", "Purchase", "", [(self.lm["Purchases"], 50), (self.lm["Cash"], -50)], [(1, 5, 10)])
        acc.post_voucher("2026-01-02", "Sales", "", [(self.lm["Cash"], 60), (self.lm["Sales"], -60)], [(1, -4, 15)])
        with self.assertRaises(ValueError):
            acc.delete_voucher(pid)


class SeriesAndLockTests(KhataTestCase):
    def test_custom_series_formats_reference(self):
        sid = acc.add_series("Sales", "Invoices", prefix="INV-", width=4, first_no=7)
        vid, num = acc.post_voucher("2026-01-01", "Sales", "", [(self.lm["Cash"], 1), (self.lm["Sales"], -1)], series_id=sid)
        self.assertEqual((num, acc.load_voucher(vid)["ref"]), (7, "INV-0007"))
        _, default_num = acc.post_voucher("2026-01-01", "Sales", "", [(self.lm["Cash"], 1), (self.lm["Sales"], -1)])
        self.assertEqual(default_num, 1)

    def test_series_must_match_type(self):
        sid = acc.add_series("Sales", "Invoices")
        with self.assertRaises(ValueError):
            acc.post_voucher("2026-01-01", "Receipt", "", [(self.lm["Cash"], 1), (self.lm["Sales"], -1)], series_id=sid)

    def test_lock_blocks_posting_editing_and_deleting(self):
        vid, _ = acc.post_voucher("2026-01-10", "Receipt", "", [(self.lm["Cash"], 1), (self.lm["Sales"], -1)])
        acc.set_lock_date("2026-01-31")
        for call in (lambda: acc.post_voucher("2026-01-15", "Receipt", "", [(self.lm["Cash"], 1), (self.lm["Sales"], -1)]),
                     lambda: acc.post_voucher("2026-02-15", "Receipt", "", [(self.lm["Cash"], 1), (self.lm["Sales"], -1)], voucher_id=vid),
                     lambda: acc.delete_voucher(vid)):
            with self.assertRaises(ValueError):
                call()
        acc.post_voucher("2026-02-01", "Receipt", "", [(self.lm["Cash"], 1), (self.lm["Sales"], -1)])


class PostDatedTests(KhataTestCase):
    def cash(self):
        return [x[3] for x in acc.balances() if x[1] == "Bank"][0]

    def test_pdc_stays_out_of_books_until_cleared(self):
        vid, _ = acc.post_voucher(TOMORROW, "Receipt", "", [(self.lm["Bank"], 100), (self.lm["Sales"], -100)], pdc=True)
        self.assertEqual(self.cash(), 0)
        self.assertEqual([r[0] for r in banking.pending_pdcs()], [vid])
        banking.clear_pdc(vid)
        self.assertEqual(self.cash(), 100)
        self.assertEqual(banking.pending_pdcs(), [])

    def test_pdc_counts_once_its_date_arrives(self):
        vid, _ = acc.post_voucher(TOMORROW, "Receipt", "", [(self.lm["Bank"], 100), (self.lm["Sales"], -100)], pdc=True)
        db.run("UPDATE vouchers SET date=? WHERE id=?", acc.today(), vid)
        self.assertEqual(self.cash(), 100)

    def test_pdc_needs_future_date_and_bank_type(self):
        with self.assertRaises(ValueError):
            acc.post_voucher(acc.today(), "Receipt", "", [(self.lm["Bank"], 1), (self.lm["Sales"], -1)], pdc=True)
        with self.assertRaises(ValueError):
            acc.post_voucher(TOMORROW, "Journal", "", [(self.lm["Rent"], 1), (self.lm["Cash"], -1)], pdc=True)


class BankTests(KhataTestCase):
    def test_reconciliation_summary(self):
        db.run("UPDATE ledgers SET opening=1000 WHERE name='Bank'")
        acc.post_voucher("2026-01-05", "Receipt", "", [Line(self.lm["Bank"], 300, instrument="CHQ 1"), (self.lm["Sales"], -300)])
        acc.post_voucher("2026-01-06", "Payment", "", [(self.lm["Rent"], 200), Line(self.lm["Bank"], -200, instrument="CHQ 2")])
        receipt, payment = [r[0] for r in banking.statement(self.lm["Bank"], "2026-01-31")]
        banking.reconcile(receipt, "2026-01-07")
        self.assertEqual(banking.summary(self.lm["Bank"], "2026-01-31"), (1100, -200, 1300))
        self.assertEqual([r[0] for r in banking.statement(self.lm["Bank"], "2026-01-31")], [payment])
        self.assertEqual(banking.summary(self.lm["Bank"], "2026-01-06"), (1100, 100, 1000))

    def test_bank_date_cannot_precede_voucher(self):
        acc.post_voucher("2026-01-05", "Receipt", "", [(self.lm["Bank"], 300), (self.lm["Sales"], -300)])
        eid = banking.statement(self.lm["Bank"], "2026-01-31")[0][0]
        with self.assertRaises(ValueError):
            banking.reconcile(eid, "2026-01-04")


class BillTests(KhataTestCase):
    def setUp(self):
        super().setUp()
        self.ledger("Acme", "Sundry Debtors", billwise=True, credit_days=30)

    def invoice(self, date, amount, ref=""):
        return acc.post_voucher(date, "Sales", "", [Line(self.lm["Acme"], amount, bills=[("new", ref, None, amount)]),
                                                     (self.lm["Sales"], -amount)])

    def test_new_ref_defaults_to_voucher_and_credit_days(self):
        self.invoice("2026-01-01", 500)
        self.assertEqual(bills.open_bills(self.lm["Acme"]), [(self.lm["Acme"], "Sales #1", "2026-01-01", "2026-01-31", 500, 500)])

    def test_settlement_and_ageing(self):
        self.invoice("2026-01-01", 500, "A1")
        self.invoice("2026-03-01", 200, "A2")
        acc.post_voucher("2026-03-05", "Receipt", "", [(self.lm["Cash"], 350),
                         Line(self.lm["Acme"], -350, bills=[("agst", "A1", None, -300)])])
        self.assertEqual([(r[1], r[5]) for r in bills.open_bills(self.lm["Acme"])], [("A1", 200), ("A2", 200)])
        (lid, name, buckets, on_account, total), = bills.ageing("Sundry Debtors", "2026-04-15")
        self.assertEqual(buckets, [0, 200, 0, 200, 0])
        self.assertEqual((on_account, total), (-50, 350))

    def test_bill_rules(self):
        self.invoice("2026-01-01", 500, "A1")
        for bad in ([("new", "A1", None, 10)], [("agst", "ZZ", None, 10)], [("new", "B", None, 20)], [("new", "B", None, -5)]):
            with self.assertRaises(ValueError):
                acc.post_voucher("2026-01-02", "Sales", "", [Line(self.lm["Acme"], 10, bills=bad), (self.lm["Sales"], -10)])
        with self.assertRaises(ValueError):
            acc.post_voucher("2026-01-02", "Journal", "", [Line(self.lm["Cash"], 10, bills=[("new", "X", None, 10)]), (self.lm["Sales"], -10)])

    def test_editing_invoice_keeps_its_own_ref(self):
        vid, _ = self.invoice("2026-01-01", 500, "A1")
        acc.post_voucher("2026-01-01", "Sales", "", [Line(self.lm["Acme"], 600, bills=[("new", "A1", None, 600)]),
                                                  (self.lm["Sales"], -600)], voucher_id=vid)
        self.assertEqual(bills.open_bills(self.lm["Acme"])[0][5], 600)


class CostCentreTests(KhataTestCase):
    def test_allocation_summary_and_budget(self):
        north, south = costcentres.add_centre("North"), costcentres.add_centre("South")
        acc.post_voucher("2026-01-05", "Payment", "", [Line(self.lm["Rent"], 100, costs=[(north, 60), (south, 40)]),
                                                     (self.lm["Cash"], -100)])
        acc.post_voucher("2026-01-06", "Receipt", "", [(self.lm["Cash"], 500),
                                                     Line(self.lm["Sales"], -500, costs=[(north, -500)])])
        self.assertEqual(costcentres.summary(), [(north, "North", 500, 60, 440), (south, "South", 0, 40, -40)])
        self.assertEqual(costcentres.breakdown(north), [("Rent", "Indirect Expenses", -60), ("Sales", "Sales Accounts", 500)])
        bid = costcentres.add_budget("Q1", "2026-01-01", "2026-03-31")
        costcentres.add_budget_line(bid, self.lm["Rent"], north, 50)
        costcentres.add_budget_line(bid, self.lm["Sales"], None, 400)
        rows = [r[1:] for r in costcentres.budget_report(bid)]
        self.assertEqual(rows, [("Rent", "North", 50, 60, 10, False), ("Sales", None, 400, 500, 100, True)])

    def test_allocation_rules(self):
        cc = costcentres.add_centre("North")
        for line in (Line(self.lm["Rent"], 100, costs=[(cc, 90)]), Line(self.lm["Rent"], 100, costs=[(999, 100)])):
            with self.assertRaises(ValueError):
                acc.post_voucher("2026-01-05", "Payment", "", [line, (self.lm["Cash"], -100)])
        with self.assertRaises(ValueError):
            acc.post_voucher("2026-01-05", "Contra", "", [Line(self.lm["Bank"], 100, costs=[(cc, 100)]), (self.lm["Cash"], -100)])


class CurrencyTests(KhataTestCase):
    def test_foreign_line_converts_and_revalues(self):
        acc.save_currency("USD", "US dollar", 80)
        client = self.ledger("Globex", "Sundry Debtors", currency="USD", opening=10)
        self.assertEqual(db.q("SELECT opening FROM ledgers WHERE id=?", client)[0][0], 800)
        acc.post_voucher("2026-01-01", "Sales", "", [Line(client, 0, "USD", 100, 82), (self.lm["Sales"], -8200)])
        self.assertEqual(acc.fc_balance(client), ("USD", 110))
        acc.revalue(client, 85, "2026-01-31")
        bal = [x[3] for x in acc.balances() if x[0] == client][0]
        self.assertEqual((round(bal, 2), acc.fc_balance(client)), (9350, ("USD", 110)))
        gain = [x[3] for x in acc.balances() if x[1] == "Exchange Gain/Loss"][0]
        self.assertEqual(gain, -350)

    def test_currency_rules(self):
        with self.assertRaises(ValueError):
            acc.save_currency("INR", "", 1)
        with self.assertRaises(ValueError):
            acc.post_voucher("2026-01-01", "Journal", "", [Line(self.lm["Cash"], 0, "USD", 100, None), (self.lm["Sales"], -1)])


class CogsTests(KhataTestCase):
    def test_trading_account_shows_cost_of_goods_sold(self):
        db.run("INSERT INTO stock_items(name,unit,opening_qty,opening_rate) VALUES('W','pcs',10,5)")
        acc.post_voucher("2026-01-01", "Purchase", "", [(self.lm["Purchases"], 100), (self.lm["Cash"], -100)], [(1, 20, 5)])
        acc.post_voucher("2026-02-01", "Sales", "", [(self.lm["Cash"], 300), (self.lm["Sales"], -300)], [(1, -8, 15)])
        acc.post_voucher("2026-02-02", "Payment", "", [(self.lm["Rent"], 30), (self.lm["Cash"], -30)])
        t = acc.trading()
        self.assertEqual((t["opening_stock"], t["closing_stock"], t["cogs"], t["gross"], t["net"]), (50, 110, 40, 260, 230))
        self.assertEqual(t["net"], round(acc.profit_loss(acc.balances())[2], 2))
        feb = acc.trading("2026-02-01", "2026-02-28")
        self.assertEqual((feb["opening_stock"], feb["cogs"], feb["net"]), (150, 40, 230))
        item = inventory.summary()[0]
        self.assertEqual(item[6:], (8, 120, 40))


if __name__ == "__main__":
    unittest.main()
