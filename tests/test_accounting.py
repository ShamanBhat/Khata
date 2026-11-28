import os
import unittest

os.environ["KHATA_DB"] = ":memory:"

from khata import accounting as acc, db, inventory, salary  # noqa: E402


class KhataTestCase(unittest.TestCase):
    def setUp(self):
        db.init()
        self.lm = acc.ledger_map()

    def tearDown(self):
        for t in ("entries", "stock_moves", "vouchers", "stock_items", "employees", "payroll_runs", "ledgers"):
            db.run(f"DELETE FROM {t}")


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


class SalaryTests(KhataTestCase):
    def test_compute(self):
        c = salary.compute((1, "A", 1000, 200, 100, 1, 10))
        self.assertEqual(c, {"gross": 1300, "pf": 120, "tds": 130, "net": 1050})

    def test_post_and_pay(self):
        db.run("INSERT INTO employees(name,basic,hra,allowance,pf,tds_pct) VALUES('A',1000,200,100,1,10)")
        salary.post_run("2026-01")
        with self.assertRaises(ValueError):
            salary.post_run("2026-01")
        run_id = db.q("SELECT id FROM payroll_runs")[0][0]
        salary.pay_run(run_id, self.lm["Cash"])
        with self.assertRaises(ValueError):
            salary.pay_run(run_id, self.lm["Cash"])
        payable = [x for x in acc.balances() if x[1] == "Salary Payable"][0]
        self.assertEqual(payable[3], 0)


if __name__ == "__main__":
    unittest.main()
