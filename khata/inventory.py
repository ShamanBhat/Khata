import sqlite3

from . import gst
from .db import q, run

# Moves of one item up to a date, optionally leaving out one voucher's own moves.
MOVES = "FROM stock_moves WHERE item_id=?1 AND (?2 IS NULL OR date<=?2) AND (?3 IS NULL OR voucher_id IS NOT ?3)"


def _tax_details(hsn, gst_rate, uqc):
    hsn = (hsn or "").strip() or None
    if hsn and not gst.hsn_ok(hsn):
        raise ValueError("HSN codes have 4 to 8 digits")
    if gst_rate is not None and gst_rate not in gst.RATES:
        raise ValueError(f"{gst_rate}% is not a GST rate")
    if uqc and uqc not in gst.UQCS:
        raise ValueError(f"{uqc} is not a GST unit")
    return hsn, gst_rate, uqc or None


def add_item(name, unit, opening_qty=0, opening_rate=0, hsn=None, gst_rate=None, uqc=None):
    name = (name or "").strip()
    if not name:
        raise ValueError("Enter an item name")
    try:
        return run("INSERT INTO stock_items(name,unit,opening_qty,opening_rate,hsn,gst_rate,uqc) VALUES(?,?,?,?,?,?,?)",
                   name, unit, opening_qty or 0, opening_rate or 0, *_tax_details(hsn, gst_rate, uqc)).lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("That item already exists") from None


def update_item_tax(item_id, hsn, gst_rate, uqc):
    run("UPDATE stock_items SET hsn=?,gst_rate=?,uqc=? WHERE id=?", *_tax_details(hsn, gst_rate, uqc), item_id)


def position(item_id, upto=None, exclude_voucher=None):
    """(quantity on hand, weighted average rate) from opening stock plus movements up to `upto`."""
    oq, orate = q("SELECT opening_qty,opening_rate FROM stock_items WHERE id=?", item_id)[0]
    in_qty, in_val = q(f"SELECT COALESCE(SUM(qty),0),COALESCE(SUM(qty*rate),0) {MOVES} AND qty>0", item_id, upto, exclude_voucher)[0]
    out = q(f"SELECT COALESCE(SUM(-qty),0) {MOVES} AND qty<0", item_id, upto, exclude_voucher)[0][0]
    total = oq + in_qty
    return total - out, ((oq * orate + in_val) / total if total else 0)


def valuation(upto=None):
    """(opening stock value, closing stock value as at `upto`) across all items."""
    opening = closing = 0.0
    for iid, oq, orate in q("SELECT id,opening_qty,opening_rate FROM stock_items"):
        left, avg = position(iid, upto)
        opening += oq * orate
        closing += left * avg
    return round(opening, 2), round(closing, 2)


def summary():
    """Per item: (id, name, unit, on hand, avg cost, value, sold qty, sales value, cost of sales)."""
    rows = []
    for iid, name, unit in q("SELECT id,name,unit FROM stock_items ORDER BY name"):
        left, avg = position(iid)
        sold, sales = q("""SELECT COALESCE(SUM(-m.qty),0),COALESCE(SUM(-m.qty*m.rate),0) FROM stock_moves m
                           JOIN vouchers v ON v.id=m.voucher_id WHERE m.item_id=? AND m.qty<0 AND v.type='Sales'""", iid)[0]
        rows.append((iid, name, unit, left, avg, round(left * avg, 2), sold, round(sales, 2), round(sold * avg, 2)))
    return rows
