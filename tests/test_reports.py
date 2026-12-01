import datetime as dt
import io
import os
import re
import unittest
import zipfile
from xml.etree import ElementTree

os.environ["KHATA_DB"] = ":memory:"

from khata import accounting as acc, db, export, inventory as inv, reports as rpt  # noqa: E402
from khata.inventory import Move  # noqa: E402
from tests.test_accounting import KhataTestCase  # noqa: E402

SINCE, UPTO = "2026-01-01", "2026-03-31"


class ReportCase(KhataTestCase):
    """Capital 10,000 in cash and 10 widgets at 5 to start; a quarter of trading, a machine bought and a loan taken."""

    def setUp(self):
        super().setUp()
        db.run("UPDATE ledgers SET opening=-10000 WHERE name='Capital'")
        db.run("UPDATE ledgers SET opening=10000 WHERE name='Cash'")
        for name, grp in (("Customer", "Sundry Debtors"), ("Supplier", "Sundry Creditors"), ("Machine", "Fixed Assets"),
                          ("Loan", "Loans (Liability)")):
            self.ledger(name, grp)
        self.widget = inv.add_item("Widget", "pcs", opening_qty=10, opening_rate=5)
        lm = self.lm
        self.purchase, _ = acc.post_voucher("2026-01-10", "Purchase", "", [(lm["Purchases"], 1000), (lm["Supplier"], -1000)],
                                            [Move(self.widget, 100, 10)])
        self.sale, _ = acc.post_voucher("2026-02-05", "Sales", "", [(lm["Customer"], 1500), (lm["Sales"], -1500)],
                                        [Move(self.widget, -50, 30)])
        for date, vtype, dr, cr, amount in (("2026-02-20", "Receipt", "Cash", "Customer", 1000),
                                            ("2026-03-01", "Payment", "Supplier", "Cash", 600),
                                            ("2026-03-05", "Payment", "Rent", "Cash", 200),
                                            ("2026-03-10", "Payment", "Machine", "Cash", 3000),
                                            ("2026-03-15", "Receipt", "Cash", "Loan", 5000)):
            acc.post_voucher(date, vtype, "", [(lm[dr], amount), (lm[cr], -amount)])

    @staticmethod
    def find(rep, label):
        return next(r for r in rep.rows if r.cells[0] == label or (len(r.cells) > 2 and r.cells[2] == label))


class StatementTests(ReportCase):
    def test_trial_balance_and_balance_sheet_agree(self):
        tb = rpt.trial_balance(UPTO)
        total = tb.rows[-1]
        self.assertEqual(total.cells[1], total.cells[2])
        self.assertEqual(self.find(tb, "Sundry Debtors").drill, ("group", ("Sundry Debtors",)))
        bs = rpt.balance_sheet(UPTO)
        self.assertEqual(self.find(bs, "Total liabilities").cells[1], self.find(bs, "Total assets").cells[1])

    def test_cash_flow_explains_the_change_in_cash(self):
        cf = rpt.cash_flow(SINCE, UPTO)
        self.assertEqual(self.find(cf, "Net profit for the period").cells[1], 822.73)
        self.assertEqual(self.find(cf, "Net cash from investing activities").cells[1], -3000)
        self.assertEqual(self.find(cf, "Net cash from financing activities").cells[1], 5000)
        self.assertEqual(self.find(cf, "Net increase/(decrease) in cash and bank").cells[1], 2200)
        self.assertEqual(self.find(cf, "Cash and bank at the start").cells[1], 10000)
        self.assertEqual(cf.rows[-1].cells[1], 12200)

    def test_fund_flow_balances_and_matches_working_capital(self):
        flow, schedule = rpt.fund_flow(SINCE, UPTO)
        self.assertEqual(self.find(flow, "Total sources").cells[1], self.find(flow, "Total applications").cells[1])
        self.assertEqual(self.find(flow, "Net increase in working capital").cells[1], 2822.73)
        self.assertEqual(schedule.rows[-1].cells[3], 2822.73)
        self.assertEqual(self.find(schedule, "Sundry Creditors").cells[1:], [0, 400, None, 400])

    def test_group_summary_totals(self):
        summary = rpt.group_summary(SINCE, UPTO)
        total = summary.rows[-1].cells
        self.assertEqual((total[1], total[4]), (0, 0))
        self.assertEqual(total[2], total[3])
        debtors = rpt.group_summary(SINCE, UPTO, ("Sundry Debtors",))
        self.assertEqual(debtors.rows[0].cells, ["Customer", 0, 1500, 1000, 500])
        self.assertEqual(debtors.rows[0].drill, ("ledger", self.lm["Customer"]))

    def test_profit_and_loss_shows_cost_of_goods_sold(self):
        pnl = rpt.profit_and_loss(SINCE, UPTO)
        self.assertEqual(self.find(pnl, "Cost of goods sold").cells[1], None)  # the heading
        self.assertEqual([r.cells[1] for r in pnl.rows if r.style == "sub"][0], 477.27)
        self.assertEqual(pnl.rows[-1].cells, ["Net profit", 822.73])

    def test_ratios(self):
        values = {r.cells[0]: r.cells[1] for r in rpt.ratios(SINCE, UPTO).rows}
        self.assertEqual(values["Current ratio"], "33.18 : 1")
        self.assertEqual(values["Gross profit margin"], "68.2%")
        self.assertEqual(values["Debtor days"], "30 days")
        self.assertEqual(values["Working capital"], 12872.73)


class DrillTests(ReportCase):
    def test_ledger_vouchers_run_to_the_closing_balance(self):
        rep = rpt.ledger_vouchers(self.lm["Cash"], SINCE, UPTO)
        self.assertEqual(rep.rows[0].cells[5], 10000)
        self.assertEqual(rep.rows[-1].cells[5], next(b[3] for b in acc.balances(UPTO) if b[1] == "Cash"))
        self.assertEqual(rep.rows[1].drill[0], "voucher")
        self.assertEqual(rep.rows[1].cells[2], "Customer")

    def test_drill_targets(self):
        detail = rpt.drill(("voucher", self.sale))
        self.assertEqual([r.title for r in detail], ["Sales #1", "Stock in Sales #1"])
        self.assertEqual(detail[1].rows[0].cells[:4], ["Widget", "Main Location", "", -50])
        self.assertEqual(rpt.drill(("group", ("Sundry Debtors",)), SINCE, UPTO)[0].rows[0].cells[0], "Customer")
        self.assertEqual(rpt.drill(("stock", UPTO))[0].rows[-1].cells[2], 572.73)
        self.assertEqual(rpt.drill(("stock", "opening"))[0].rows[-1].cells[2], 50)
        self.assertEqual(rpt.drill(("report", "pnl"), SINCE, UPTO)[0].title, "Profit and loss")
        self.assertEqual(rpt.drill(("report", "working capital"), SINCE, UPTO)[0].rows[-1].cells[3], 2822.73)

    def test_every_report_builds(self):
        self.assertEqual(len(rpt.all_reports(SINCE, UPTO)), 8)
        self.assertEqual(len(rpt.all_reports()), 8)

    def test_foreign_currency_ledger_statement(self):
        acc.save_currency("USD", "US dollar", 80)
        client = acc.create_ledger("US Client", "Sundry Debtors", 100, "USD")
        acc.post_voucher("2026-02-01", "Sales", "", [acc.Line(client, 0, "USD", 50, 82), (self.lm["Sales"], -4100)])
        rep = rpt.ledger_vouchers(client)
        self.assertEqual(rep.columns[-1], "USD")
        self.assertEqual([r.cells[-1] for r in rep.rows], [100, 50, 150])
        self.assertEqual(rep.rows[-1].cells[5], 12100)


class DashboardTests(ReportCase):
    def test_monthly_figures(self):
        self.assertEqual(rpt.monthly(SINCE, UPTO), [("2026-01", 0, 1000, 0, 10000), ("2026-02", 1500, 0, 0, 11000),
                                                    ("2026-03", 0, 0, 200, 12200)])

    def test_dashboard_lists(self):
        self.assertEqual(rpt.key_figures(SINCE, UPTO), {"sales": 1500, "gross": 1022.73, "net": 822.73, "cash": 12200})
        self.assertEqual(rpt.expense_breakdown(SINCE, UPTO), [(self.lm["Rent"], "Rent", 200)])
        self.assertEqual(rpt.top_customers(SINCE, UPTO), [(self.lm["Customer"], "Customer", 1500)])
        self.assertEqual(rpt.receivable_ageing(UPTO)[-1], ("On account", 500))


class PeriodTests(unittest.TestCase):
    def test_presets(self):
        p = rpt.periods(dt.date(2026, 2, 15))
        self.assertEqual(p["This month"], ("2026-02-01", "2026-02-28"))
        self.assertEqual(p["Last month"], ("2026-01-01", "2026-01-31"))
        self.assertEqual(p["This quarter"], ("2026-01-01", "2026-03-31"))
        self.assertEqual(p["Last quarter"], ("2025-10-01", "2025-12-31"))
        self.assertEqual(p["This financial year"], ("2025-04-01", "2026-03-31"))
        self.assertEqual(p["Last financial year"], ("2024-04-01", "2025-03-31"))
        self.assertEqual(p["Year to date"], ("2025-04-01", "2026-02-15"))
        self.assertEqual(p["All dates"], (None, None))
        self.assertEqual(rpt.periods(dt.date(2026, 4, 1))["Last month"], ("2026-03-01", "2026-03-31"))
        self.assertEqual(rpt.periods(dt.date(2026, 4, 1))["This financial year"], ("2026-04-01", "2027-03-31"))

    def test_labels(self):
        self.assertEqual(rpt.period_label("2026-01-01", "2026-03-31"), "01 Jan 2026 to 31 Mar 2026")
        self.assertEqual(rpt.fmt(-1234.5, "drcr"), "1,234.50 Cr")
        self.assertEqual(rpt.fmt(None), "")


class ExportTests(ReportCase):
    def test_excel_workbook(self):
        reports = [rpt.trial_balance(UPTO), rpt.trial_balance(UPTO), rpt.ratios(SINCE, UPTO)]
        book = zipfile.ZipFile(io.BytesIO(export.xlsx(reports)))
        for name in book.namelist():
            if name.endswith((".xml", ".rels")):
                ElementTree.fromstring(book.read(name))
        workbook = book.read("xl/workbook.xml").decode()
        self.assertEqual(re.findall(r'<sheet name="([^"]+)"', workbook), ["Trial balance", "Trial balance 2", "Ratio analysis"])
        sheet = book.read("xl/worksheets/sheet1.xml").decode()
        self.assertIn(">    Customer<", sheet)
        self.assertIn('s="2"><v>500.0</v>', sheet)
        self.assertIn("33.18 : 1", book.read("xl/worksheets/sheet3.xml").decode())

    def test_pdf_document(self):
        long = rpt.Report("Long & (odd) report", "Many rows", ["Name", "Amount"])
        for i in range(150):
            long.add(f"Row {i} with a name long enough to be cut short in the narrow first column " * 3, i * 1000.5)
        data = export.pdf([rpt.balance_sheet(UPTO), long, rpt.ledger_vouchers(self.lm["Cash"], SINCE, UPTO)], "Test Co")
        self.assertTrue(data.startswith(b"%PDF-1.4"))
        self.assertTrue(data.rstrip().endswith(b"%%EOF"))
        start = int(re.search(rb"startxref\n(\d+)", data).group(1))
        self.assertEqual(data[start:start + 4], b"xref")
        offsets = re.findall(rb"(\d{10}) 00000 n", data)
        for n, offset in enumerate(offsets, 1):
            self.assertTrue(data[int(offset):].startswith(b"%d 0 obj" % n))
        pages = int(re.search(rb"/Count (\d+)", data).group(1))
        self.assertGreaterEqual(pages, 5)
        self.assertIn(b"(Page 1 of %d)" % pages, data)
        self.assertIn(b"Long & \\(odd\\) report", data)


if __name__ == "__main__":
    unittest.main()
