from .db import q

# Moves of one item up to a date, optionally leaving out one voucher's own moves.
MOVES = "FROM stock_moves WHERE item_id=?1 AND (?2 IS NULL OR date<=?2) AND (?3 IS NULL OR voucher_id IS NOT ?3)"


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
