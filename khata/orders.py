from .accounting import post_voucher
from .db import GROUPS, ORDER_TYPES, q
from .inventory import fulfilled


def parties(vtype):
    """{name: id} of the ledgers an order or delivery note can be for: suppliers for purchase orders, customers
    otherwise, or any asset or liability ledger when there are none yet."""
    group = "Sundry Creditors" if vtype == "Purchase Order" else "Sundry Debtors"
    rows = q("SELECT id,name,grp FROM ledgers ORDER BY name")
    return {n: i for i, n, g in rows if g == group} or {n: i for i, n, g in rows if GROUPS[g] in ("A", "L")}


def post_order(date, vtype, party, lines, narration="", voucher_id=None, series_id=None):
    """Save a Sales Order or Purchase Order. Lines are [(line id or None, item id, qty, rate, discount %, due date)];
    pass the ids of existing lines when editing so deliveries stay linked."""
    if vtype not in ORDER_TYPES:
        raise ValueError("Choose a sales or purchase order")
    return post_voucher(date, vtype, narration, [], voucher_id=voucher_id, series_id=series_id, party=party, order_lines=lines)


def post_delivery(date, party, moves, narration="", voucher_id=None, series_id=None):
    """Save a Delivery Note: stock goes out to a customer now and is billed later."""
    return post_voucher(date, "Delivery Note", narration, [], moves, voucher_id=voucher_id, series_id=series_id, party=party)


def order_lines(order_id):
    """[(line id, item id, item, unit, qty, rate, discount, due date, done, pending)] for an order."""
    out = []
    for lid, iid, name, unit, qty, rate, disc, due in q(
            """SELECT ol.id,ol.item_id,s.name,s.unit,ol.qty,ol.rate,ol.discount,ol.due_date FROM order_lines ol
               JOIN stock_items s ON s.id=ol.item_id WHERE ol.voucher_id=? ORDER BY ol.id""", order_id):
        done = fulfilled(lid)
        out.append((lid, iid, name, unit, qty, rate, disc, due, done, max(qty - done, 0)))
    return out


def orders(vtype):
    """[(id, date, ref, party, value, pending value, status)], newest first. Status is Open, Part done or Complete."""
    out = []
    for vid, date, ref, party in q("""SELECT v.id,v.date,v.ref,l.name FROM vouchers v LEFT JOIN ledgers l ON l.id=v.party_id
                                      WHERE v.type=? ORDER BY v.date DESC,v.id DESC""", vtype):
        lines = order_lines(vid)
        value = sum(qty * rate * (1 - disc / 100) for _, _, _, _, qty, rate, disc, *_ in lines)
        pending = sum(p * rate * (1 - disc / 100) for _, _, _, _, _, rate, disc, _, _, p in lines)
        done = any(l[8] for l in lines)
        status = "Complete" if not any(l[9] for l in lines) else "Part done" if done else "Open"
        out.append((vid, date, ref, party, round(value, 2), round(pending, 2), status))
    return out


def deliveries():
    """[(id, date, ref, party, value, billing invoice or None)] for delivery notes, newest first."""
    return q("""SELECT v.id,v.date,v.ref,l.name,
                       ROUND((SELECT SUM(-m.qty*m.rate*(1-COALESCE(m.discount,0)/100.0)) FROM stock_moves m WHERE m.voucher_id=v.id),2),
                       (SELECT i.type||' '||i.ref FROM vouchers i WHERE i.source_id=v.id)
                FROM vouchers v LEFT JOIN ledgers l ON l.id=v.party_id WHERE v.type='Delivery Note'
                ORDER BY v.date DESC,v.id DESC""")


def delivery_value(vid):
    return round(q("SELECT COALESCE(SUM(-qty*rate*(1-COALESCE(discount,0)/100.0)),0) FROM stock_moves WHERE voucher_id=?", vid)[0][0], 2)
