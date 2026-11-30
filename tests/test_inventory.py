import os
import unittest

os.environ["KHATA_DB"] = ":memory:"

from khata import accounting as acc, db, inventory as inv, orders, production  # noqa: E402
from khata.inventory import Move  # noqa: E402
from tests.test_accounting import KhataTestCase  # noqa: E402


class StockCase(KhataTestCase):
    def item(self, name, **kw):
        return inv.add_item(name, "pcs", **kw)

    def buy(self, item, qty, rate, date="2026-01-01", **kw):
        value = round(qty * rate * (1 - kw.get("discount", 0) / 100), 2)
        return acc.post_voucher(date, "Purchase", "", [(self.lm["Purchases"], value), (self.lm["Cash"], -value)],
                                [Move(item, qty, rate, **kw)])

    def sell(self, item, qty, rate, date="2026-01-05", **kw):
        value = qty * rate
        return acc.post_voucher(date, "Sales", "", [(self.lm["Cash"], value), (self.lm["Sales"], -value)],
                                [Move(item, -qty, rate, **kw)])


class GodownTests(StockCase):
    def test_transfer_between_godowns(self):
        widget = self.item("Widget", opening_qty=10, opening_rate=5)
        main, shop = inv.main_godown(), inv.add_godown("Shop")
        production.transfer("2026-01-02", widget, 4, main, shop)
        self.assertEqual(inv.levels(), {(widget, main, None): 6, (widget, shop, None): 4})
        self.assertEqual(inv.valuation()[1], 50)
        with self.assertRaises(ValueError):
            production.transfer("2026-01-03", widget, 7, main, shop)
        with self.assertRaises(ValueError):
            self.sell(widget, 5, 10, godown=shop)


class BatchTests(StockCase):
    def test_earliest_expiry_goes_first_and_expired_batches_cannot_be_sold(self):
        pills = self.item("Pills", batches=True)
        self.buy(pills, 5, 10, batch="B1", expiry="2026-06-30")
        self.buy(pills, 5, 10, batch="B2", expiry="2026-03-31")
        vid, _ = self.sell(pills, 6, 20)
        taken = db.q("SELECT b.name,m.qty FROM stock_moves m JOIN batches b ON b.id=m.batch_id WHERE m.voucher_id=? ORDER BY m.id", vid)
        self.assertEqual(taken, [("B2", -5), ("B1", -1)])
        self.buy(pills, 2, 10, batch="OLD", expiry="2026-01-02")
        with self.assertRaises(ValueError):
            self.sell(pills, 1, 20, date="2026-02-01", batch="OLD")
        self.assertEqual([r[1] for r in inv.expiring(30, "2026-01-01")], ["OLD"])

    def test_batch_rules(self):
        pills, plain = self.item("Pills", batches=True), self.item("Plain")
        with self.assertRaises(ValueError):
            self.buy(pills, 1, 1)
        with self.assertRaises(ValueError):
            self.buy(plain, 1, 1, batch="X")
        with self.assertRaises(ValueError):
            self.item("Opening pills", batches=True, opening_qty=5)


class ValuationTests(StockCase):
    def value_after_sale(self, method):
        item = self.item(f"Item {method}", costing=method)
        self.buy(item, 10, 10, date="2026-01-01")
        self.buy(item, 10, 20, date="2026-01-02")
        self.sell(item, 15, 30, date="2026-01-03")
        row = next(r for r in inv.summary() if r[0] == item)
        return row[5], row[8]

    def test_fifo_lifo_and_average(self):
        self.assertEqual(self.value_after_sale("fifo"), (100, 200))
        self.assertEqual(self.value_after_sale("lifo"), (50, 250))
        self.assertEqual(self.value_after_sale("avg"), (75, 225))

    def test_purchase_discount_reduces_cost(self):
        item = self.item("Discounted")
        self.buy(item, 10, 100, discount=10)
        self.assertEqual(inv.position(item), (10, 90))


class ManufacturingTests(StockCase):
    def test_bom_and_manufacture(self):
        a, b, product = self.item("A", opening_qty=10, opening_rate=10), self.item("B", opening_qty=5, opening_rate=5), self.item("P")
        production.save_bom(product, 1, [(a, 2), (b, 1)])
        production.manufacture("2026-01-10", product, 3)
        self.assertEqual(inv.position(product), (3, 25))
        self.assertEqual((inv.on_hand(a), inv.on_hand(b)), (4, 2))
        with self.assertRaises(ValueError):
            production.manufacture("2026-01-11", product, 3)
        with self.assertRaises(ValueError):
            production.save_bom(a, 1, [(a, 1)])


class OrderTests(StockCase):
    def setUp(self):
        super().setUp()
        self.ledger("Acme", "Sundry Debtors")
        self.ledger("Mill", "Sundry Creditors")
        self.widget = self.item("Widget", opening_qty=20, opening_rate=5)

    def test_sales_order_delivery_and_invoice(self):
        oid, _ = orders.post_order("2026-01-01", "Sales Order", self.lm["Acme"], [(None, self.widget, 10, 12, 0, None)])
        line = orders.order_lines(oid)[0][0]
        dn, _ = orders.post_delivery("2026-01-02", self.lm["Acme"], [Move(self.widget, -4, 12, order_line=line)])
        self.assertEqual(orders.order_lines(oid)[0][8:], (4, 6))
        self.assertEqual(orders.orders("Sales Order")[0][6], "Part done")
        with self.assertRaises(ValueError):
            orders.post_delivery("2026-01-03", self.lm["Acme"], [Move(self.widget, -7, 12, order_line=line)])
        acc.post_voucher("2026-01-04", "Sales", "", [(self.lm["Acme"], 48), (self.lm["Sales"], -48)], source=dn)
        self.assertEqual(orders.deliveries()[0][5], "Sales #1")
        with self.assertRaises(ValueError):
            acc.post_voucher("2026-01-05", "Sales", "", [(self.lm["Acme"], 48), (self.lm["Sales"], -48)], source=dn)
        with self.assertRaises(ValueError):
            acc.delete_voucher(dn)
        with self.assertRaises(ValueError):
            orders.post_order("2026-01-01", "Sales Order", self.lm["Acme"], [(line, self.widget, 3, 12, 0, None)], voucher_id=oid)
        with self.assertRaises(ValueError):
            acc.delete_voucher(oid)
        self.assertEqual(inv.on_hand(self.widget), 16)

    def test_purchase_order_received_by_purchase(self):
        oid, _ = orders.post_order("2026-01-01", "Purchase Order", self.lm["Mill"], [(None, self.widget, 10, 4, 0, None)])
        line = orders.order_lines(oid)[0][0]
        acc.post_voucher("2026-01-03", "Purchase", "", [(self.lm["Purchases"], 40), (self.lm["Mill"], -40)],
                         [Move(self.widget, 10, 4, order_line=line)])
        self.assertEqual(orders.orders("Purchase Order")[0][6], "Complete")

    def test_orders_need_a_party_and_lines(self):
        with self.assertRaises(ValueError):
            orders.post_order("2026-01-01", "Sales Order", None, [(None, self.widget, 1, 1, 0, None)])
        with self.assertRaises(ValueError):
            orders.post_order("2026-01-01", "Sales Order", self.lm["Acme"], [])


class ReorderTests(StockCase):
    def test_low_stock_suggestions(self):
        self.ledger("Mill", "Sundry Creditors")
        bolts = self.item("Bolts", opening_qty=3, opening_rate=1, reorder_level=5, reorder_qty=10)
        self.item("Nuts", opening_qty=2, opening_rate=1, reorder_level=5, reorder_qty=0)
        self.item("Plenty", opening_qty=50, opening_rate=1, reorder_level=5)
        orders.post_order("2026-01-01", "Purchase Order", self.lm["Mill"], [(None, bolts, 4, 1, 0, None)])
        rows = {r[1]: r[3:] for r in inv.reorder()}
        self.assertEqual(rows, {"Bolts": (3, 4, 5, 10, 0), "Nuts": (2, 0, 5, 0, 3)})


class PriceListTests(StockCase):
    def test_party_price_on_a_date(self):
        widget = self.item("Widget")
        retail = inv.add_price_list("Retail")
        inv.set_price(retail, widget, 100, 5, "2026-01-01")
        inv.set_price(retail, widget, 110, 0, "2026-04-01")
        self.ledger("Shopper", "Sundry Debtors", price_list_id=retail)
        self.assertEqual(inv.price_for(self.lm["Shopper"], widget, "2026-02-01"), (100, 5))
        self.assertEqual(inv.price_for(self.lm["Shopper"], widget, "2026-05-01"), (110, 0))
        self.assertIsNone(inv.price_for(self.lm["Cash"], widget, "2026-05-01"))


if __name__ == "__main__":
    unittest.main()
