import json
import os
import unittest

os.environ["KHATA_DB"] = ":memory:"

from khata import accounting as acc, db, gst, salary, tds  # noqa: E402
from khata.gst import GstInfo  # noqa: E402
from tests.test_accounting import KhataTestCase  # noqa: E402

HOME, KARNATAKA, GUJARAT = "27AAPFU0939F1ZV", "29AAGCB7383J1Z4", "24AAACC1206D1ZM"


def gstin(first14):
    """A GSTIN with a valid check character, for test parties."""
    total = 0
    for i, c in enumerate(first14):
        p = gst.CHARS.index(c) * (2 if i % 2 else 1)
        total += p // 36 + p % 36
    return first14 + gst.CHARS[(36 - total % 36) % 36]


class GstCase(KhataTestCase):
    def setUp(self):
        super().setUp()
        gst.save_company("Khata Traders", "", HOME, None, "1 MG Road", "Pune", "411001", "PNEK12345A", True)
        address = {"address": "2 Main Street", "city": "Town", "pin": "560001"}
        self.ledger("Local Co", "Sundry Debtors", gstin=gstin("27AABCL1234M1Z"), **address)
        self.ledger("Karnataka Co", "Sundry Debtors", gstin=KARNATAKA, **address)
        self.ledger("Delhi Buyer", "Sundry Debtors", state="07", **address)
        self.ledger("Supplier", "Sundry Creditors", gstin=GUJARAT, **address)

    def sale(self, party, rows, date="2026-01-10", pos=None, **kw):
        info = GstInfo(self.lm[party], pos or gst.default_pos("Sales", self.lm[party]), rows)
        _, _, tax = gst.expected_lines("Sales", info)
        taxable = sum(r[4] for r in rows)
        lines = [(self.lm[party], taxable + sum(-v for v in tax.values())), (self.lm["Sales"], -taxable), *tax.items()]
        return acc.post_voucher(date, "Sales", "", lines, gst_info=info, **kw)

    def purchase(self, ref, rows, date="2026-01-12", rcm=False):
        info = GstInfo(self.lm["Supplier"], gst.default_pos("Purchase", self.lm["Supplier"]), rows, rcm, ref, date)
        _, _, tax = gst.expected_lines("Purchase", info)
        taxable = sum(r[4] for r in rows)
        lines = [(self.lm["Purchases"], taxable), *tax.items(), (self.lm["Supplier"], -round(taxable + sum(tax.values()), 2))]
        return acc.post_voucher(date, "Purchase", "", lines, gst_info=info)


class GstinTests(unittest.TestCase):
    def test_check_digit(self):
        for good in (HOME, KARNATAKA, GUJARAT):
            self.assertTrue(gst.gstin_ok(good))
        self.assertFalse(gst.gstin_ok("27AAPFU0939F1ZW"))
        self.assertFalse(gst.gstin_ok("99AAPFU0939F1ZV"))


class LedgerDetailTests(GstCase):
    def test_details_are_validated(self):
        self.assertEqual(acc.ledger_details(self.lm["Supplier"])["pan"], "AAACC1206D")
        self.assertEqual(acc.ledger_details(self.lm["Supplier"])["state"], "24")
        with self.assertRaises(ValueError):
            self.ledger("Bad", "Sundry Debtors", gstin="27AAPFU0939F1ZW")
        with self.assertRaises(ValueError):
            self.ledger("Party HSN", "Sundry Debtors", hsn="8471")
        with self.assertRaises(ValueError):
            self.ledger("Odd rate", "Sales Accounts", gst_rate=13)


class GstVoucherTests(GstCase):
    def test_intra_state_sale_splits_cgst_and_sgst(self):
        vid, _ = self.sale("Local Co", [("8471", "Laptop", "NOS", 2, 1000, 18)])
        self.assertEqual(db.q("SELECT igst,cgst,sgst FROM gst_lines WHERE voucher_id=?", vid), [(0, 90, 90)])
        self.assertEqual(db.q("SELECT inter,party_gstin FROM gst_docs")[0][0], 0)
        self.assertEqual(acc.load_voucher(vid)["gst"].rows, [("8471", "Laptop", "NOS", 2, 1000, 18)])

    def test_inter_state_sale_needs_igst(self):
        info = GstInfo(self.lm["Karnataka Co"], "29", [("8471", "", "NOS", 1, 1000, 18)])
        wrong = [(self.lm["Karnataka Co"], 1180), (self.lm["Sales"], -1000),
                 (gst.tax_ledger_ids()[("out", "cgst")], -90), (gst.tax_ledger_ids()[("out", "sgst")], -90)]
        with self.assertRaises(ValueError):
            acc.post_voucher("2026-01-10", "Sales", "", wrong, gst_info=info)
        vid, _ = self.sale("Karnataka Co", [("8471", "", "NOS", 1, 1000, 18)])
        self.assertEqual(db.q("SELECT igst FROM gst_lines WHERE voucher_id=?", vid), [(180,)])

    def test_reverse_charge_purchase(self):
        vid, _ = self.purchase("S-1", [("9954", "Works", "NA", 0, 1000, 18)], rcm=True)
        names = dict(db.q("SELECT l.name,e.amount FROM entries e JOIN ledgers l ON l.id=e.ledger_id WHERE e.voucher_id=?", vid))
        self.assertEqual((names["Input IGST"], names["Output IGST"], names["Supplier"]), (180, -180, -1000))

    def test_purchase_needs_supplier_invoice_number(self):
        with self.assertRaises(ValueError):
            self.purchase("", [("8471", "", "NOS", 1, 100, 18)])

    def test_invoice_numbers_must_be_unique_for_gst(self):
        self.sale("Local Co", [("8471", "", "NOS", 1, 100, 18)])
        sid = acc.add_series("Sales", "Plain")
        with self.assertRaises(ValueError):
            self.sale("Local Co", [("8471", "", "NOS", 1, 100, 18)], series_id=sid)

    def test_irn_blocks_changes_until_cleared(self):
        vid, _ = self.sale("Karnataka Co", [("8471", "", "NOS", 1, 1000, 18)])
        gst.record_irn(vid, "a" * 64, "112010000000123", "2026-01-10")
        with self.assertRaises(ValueError):
            acc.delete_voucher(vid)
        gst.clear_irn(vid)
        acc.delete_voucher(vid)


class ReturnTests(GstCase):
    def setUp(self):
        super().setUp()
        self.sale("Local Co", [("8471", "Laptop", "NOS", 1, 1000, 18)])
        self.sale("Karnataka Co", [("9983", "Support", "NA", 0, 500, 5)])
        self.sale("Cash", [("8471", "Laptop", "NOS", 1, 200, 18)], pos="27")
        self.sale("Delhi Buyer", [("8471", "Laptops", "NOS", 100, 150000, 18)])
        self.sale("Local Co", [("0701", "Potatoes", "KGS", 50, 300, 0)])
        self.purchase("P-1", [("8471", "", "NOS", 1, 2000, 18)])
        self.purchase("P-2", [("9954", "", "NA", 0, 1000, 18)], rcm=True)

    def test_gstr1_sections(self):
        r = gst.gstr1("2026-01")
        self.assertEqual(r["fp"], "012026")
        b2b = {x["ctin"]: x["inv"] for x in r["b2b"]}
        self.assertEqual(len(b2b), 2)
        self.assertEqual(b2b[KARNATAKA][0]["itms"][0]["itm_det"], {"txval": 500, "rt": 5, "iamt": 25, "camt": 0, "samt": 0, "csamt": 0})
        self.assertEqual(r["b2cl"], [{"pos": "07", "inv": [{"inum": "4", "idt": "10-01-2026", "val": 177000,
                                                            "itms": [{"num": 1, "itm_det": {"txval": 150000, "rt": 18, "iamt": 27000, "csamt": 0}}]}]}])
        self.assertEqual(r["b2cs"], [{"sply_ty": "INTRA", "pos": "27", "typ": "OE", "rt": 18, "csamt": 0,
                                      "txval": 200, "iamt": 0, "camt": 18, "samt": 18}])
        self.assertEqual(r["nil"]["inv"], [{"sply_ty": "INTRAB2B", "expt_amt": 0, "nil_amt": 300, "ngsup_amt": 0}])
        self.assertEqual({h["hsn_sc"] for h in r["hsn"]["hsn_b2b"]}, {"8471", "9983", "0701"})
        self.assertEqual(r["doc_issue"]["doc_det"][0]["docs"][0], {"num": 1, "from": "1", "to": "5", "totnum": 5, "cancel": 0, "net_issue": 5})
        json.dumps(r)

    def test_gstr3b_tables(self):
        r = gst.gstr3b("2026-01")
        self.assertEqual(r["sup_details"]["osup_det"], {"txval": 151700, "iamt": 27025, "camt": 108, "samt": 108, "csamt": 0})
        self.assertEqual(r["sup_details"]["osup_nil_exmp"], {"txval": 300})
        self.assertEqual(r["sup_details"]["isup_rev"]["iamt"], 180)
        self.assertEqual(r["inter_sup"]["unreg_details"], [{"pos": "07", "txval": 150000, "iamt": 27000}])
        itc = {x["ty"]: x["iamt"] for x in r["itc_elg"]["itc_avl"]}
        self.assertEqual((itc["OTH"], itc["ISRC"], r["itc_elg"]["itc_net"]["iamt"]), (360, 180, 540))


class EinvoiceTests(GstCase):
    def test_einvoice_json(self):
        vid, _ = self.sale("Karnataka Co", [("8471", "Laptop", "NOS", 2, 1000, 18)])
        inv = gst.einvoice_json(vid)
        self.assertEqual((inv["DocDtls"]["No"], inv["DocDtls"]["Dt"]), ("1", "10/01/2026"))
        self.assertEqual((inv["SellerDtls"]["Gstin"], inv["BuyerDtls"]["Pos"], inv["BuyerDtls"]["Pin"]), (HOME, "29", 560001))
        self.assertEqual(inv["ItemList"][0]["IgstAmt"], 180)
        self.assertEqual(inv["ValDtls"]["TotInvVal"], 1180)

    def test_einvoice_needs_registered_buyer(self):
        vid, _ = self.sale("Delhi Buyer", [("8471", "", "NOS", 1, 1000, 18)])
        with self.assertRaises(ValueError):
            gst.einvoice_json(vid)

    def test_eway_bill_needs_transport(self):
        vid, _ = self.sale("Karnataka Co", [("8471", "Laptop", "NOS", 2, 60000, 18)])
        with self.assertRaises(ValueError):
            gst.ewaybill_json(vid)
        gst.save_transport(vid, "1", 350, "MH 12 AB 1234", None, None, None, None)
        bill = gst.ewaybill_json(vid)["billLists"][0]
        self.assertEqual((bill["vehicleNo"], bill["transDistance"], bill["igstValue"], bill["toStateCode"]),
                         ("MH12AB1234", "350", 10800, 29))
        self.assertEqual(gst.ewb_valid_until("2026-01-10", 350), "2026-01-12")


class ItcTests(GstCase):
    def test_reconciliation_statuses(self):
        for ref, taxable in (("0012", 1000), ("S-2", 500), ("S-3", 300), ("S-4", 100)):
            self.purchase(ref, [("8471", "", "NOS", 1, taxable, 18)])
        portal = {"data": {"rtnprd": "012026", "docdata": {"b2b": [{"ctin": GUJARAT, "trdnm": "Supplier", "inv": [
            {"inum": "12", "dt": "12-01-2026", "txval": 1000, "igst": 180, "cgst": 0, "sgst": 0},
            {"inum": "S-2", "dt": "12-01-2026", "txval": 500, "igst": 80, "cgst": 0, "sgst": 0},
            {"inum": "S-30", "dt": "12-01-2026", "txval": 300, "igst": 54, "cgst": 0, "sgst": 0},
            {"inum": "S-5", "dt": "12-01-2026", "txval": 200, "igst": 36, "cgst": 0, "sgst": 0}]}]}}}
        self.assertEqual(gst.import_2b(json.dumps(portal).encode(), "2b.json"), ("2026-01", 4))
        status = {r["number"]: r["status"] for r in gst.reconcile("2026-01")}
        self.assertEqual(status, {"0012": "Matched", "S-2": "Mismatch", "S-3": "Probable", "S-4": "Only in books",
                                  "S-5": "Only in GSTR-2B"})

    def test_csv_import(self):
        content = b"gstin,name,invoice_no,invoice_date,taxable,igst,cgst,sgst\n" + f"{GUJARAT},Supplier,A1,2026-01-05,100,18,0,0\n".encode()
        self.assertEqual(gst.import_2b(content, "2b.csv", "2026-01"), ("2026-01", 1))


class TdsTests(KhataTestCase):
    def setUp(self):
        super().setUp()
        self.ledger("Contractor", "Sundry Creditors", pan="ABCPE1234F", deductee="Individual/HUF")
        self.ledger("Contract Charges", "Direct Expenses", tax_section="194C")
        self.payable = acc.ensure_ledger("TDS Payable", "Duties & Taxes")

    def book(self, amount, date="2026-01-15", party="Contractor", section="194C", expense="Contract Charges"):
        d = tds.suggest(section, self.lm[party], amount, date)
        lines = [(self.lm[expense], amount), (self.lm[party], -(amount - d.amount))]
        if d.amount:
            lines.append((self.payable, -d.amount))
        vid, _ = acc.post_voucher(date, "Journal", "", lines, taxes=[d])
        return vid, d

    def test_194c_single_and_annual_limits(self):
        self.assertEqual(self.book(25000)[1].amount, 0)
        self.assertEqual(self.book(40000)[1].amount, 400)
        self.assertEqual(self.book(20000)[1].amount, 0)
        d = self.book(20000)[1]
        self.assertEqual((d.taxable, d.amount), (65000, 650))

    def test_no_pan_and_excess_only(self):
        self.ledger("No PAN", "Sundry Creditors")
        self.assertEqual(tds.suggest("194C", self.lm["No PAN"], 50000, "2026-01-15").amount, 10000)
        self.ledger("Mill", "Sundry Creditors", pan="AAACM1234A", deductee="Company")
        self.ledger("Goods", "Purchase Accounts", tax_section="194Q")
        self.book(4500000, party="Mill", section="194Q", expense="Goods")
        d = self.book(1000000, party="Mill", section="194Q", expense="Goods")[1]
        self.assertEqual((d.taxable, d.amount), (500000, 500))

    def test_tcs_on_sale(self):
        self.ledger("Scrap Buyer", "Sundry Debtors", pan="AAACS1234B", deductee="Company")
        self.ledger("Scrap Sales", "Sales Accounts", tax_section="206C(1)")
        d = tds.suggest("206C(1)", self.lm["Scrap Buyer"], 11800, "2026-01-15")
        tcs = acc.ensure_ledger("TCS Payable", "Duties & Taxes")
        acc.post_voucher("2026-01-15", "Journal", "", [(self.lm["Scrap Buyer"], 11918), (self.lm["Scrap Sales"], -11800),
                                                       (tcs, -118)], taxes=[d])
        self.assertEqual(tds.register("TCS", "2026-01-01", "2026-01-31")[0][7], 118)

    def test_deduction_must_match_payable_line(self):
        d = tds.suggest("194C", self.lm["Contractor"], 40000, "2026-01-15")
        with self.assertRaises(ValueError):
            acc.post_voucher("2026-01-15", "Journal", "", [(self.lm["Contract Charges"], 40000), (self.lm["Contractor"], -39700),
                                                           (self.payable, -300)], taxes=[d])

    def test_challan_interest_and_links(self):
        vid, _ = self.book(40000, date="2026-01-15")
        self.assertEqual(tds.pending("TDS"), [("194C", "2026-01", 1, 400)])
        self.assertEqual(tds.interest("TDS", "194C", "2026-01", "2026-02-05"), 0)
        self.assertEqual(tds.interest("TDS", "194C", "2026-01", "2026-02-10"), 12)
        cid = tds.pay_challan("TDS", "194C", "2026-01", "2026-02-10", self.lm["Bank"], "0510002", "123", 12)
        self.assertEqual(tds.pending("TDS"), [])
        self.assertEqual([x[1] for x in acc.balances() if x[1] in ("TDS Payable", "Interest on TDS")], ["Interest on TDS", "TDS Payable"])
        with self.assertRaises(ValueError):
            acc.post_voucher("2026-01-15", "Journal", "", [(self.lm["Contract Charges"], 1), (self.lm["Contractor"], -1)], voucher_id=vid)
        tds.delete_challan(cid)
        self.assertEqual(tds.pending("TDS"), [("194C", "2026-01", 1, 400)])

    def test_payroll_records_section_192(self):
        db.run("INSERT INTO employees(name,basic,hra,allowance,pf,tds_pct,pan) VALUES('A',50000,0,0,0,10,'ABCPA1234Q')")
        salary.post_run("2026-01")
        self.assertEqual([r[2:8] for r in tds.register("TDS", "2026-01-01", "2026-01-31")],
                         [("A", "ABCPA1234Q", "192", 50000, 10, 5000)])
