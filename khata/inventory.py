from .db import q


def position(item_id):
    """(quantity on hand, weighted average rate) from opening stock plus all movements."""
    oq, orate = q("SELECT opening_qty,opening_rate FROM stock_items WHERE id=?", item_id)[0]
    in_qty, in_val = q("SELECT COALESCE(SUM(qty),0),COALESCE(SUM(qty*rate),0) FROM stock_moves WHERE item_id=? AND qty>0", item_id)[0]
    out = q("SELECT COALESCE(SUM(-qty),0) FROM stock_moves WHERE item_id=? AND qty<0", item_id)[0][0]
    total = oq + in_qty
    return total - out, ((oq * orate + in_val) / total if total else 0)


def valuation():
    """(opening stock value, closing stock value) across all items."""
    opening = closing = 0.0
    for iid, oq, orate in q("SELECT id,opening_qty,opening_rate FROM stock_items"):
        left, avg = position(iid)
        opening += oq * orate
        closing += left * avg
    return round(opening, 2), round(closing, 2)
