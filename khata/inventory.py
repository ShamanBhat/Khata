from .db import q


def position(item_id):
    """(quantity on hand, weighted average rate) from opening stock plus all movements."""
    oq, orate = q("SELECT opening_qty,opening_rate FROM stock_items WHERE id=?", item_id)[0]
    in_qty, in_val = q("SELECT COALESCE(SUM(qty),0),COALESCE(SUM(qty*rate),0) FROM stock_moves WHERE item_id=? AND qty>0", item_id)[0]
    out = q("SELECT COALESCE(SUM(-qty),0) FROM stock_moves WHERE item_id=? AND qty<0", item_id)[0][0]
    total = oq + in_qty
    return total - out, ((oq * orate + in_val) / total if total else 0)
