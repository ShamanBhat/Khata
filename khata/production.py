from .accounting import post_voucher
from .common import iso
from .db import conn, q
from .inventory import Move, allocate


def boms():
    """[(item id, item, output qty, components)] for every bill of materials."""
    return q("""SELECT b.item_id,s.name,b.output_qty,(SELECT COUNT(*) FROM bom_lines WHERE item_id=b.item_id)
                FROM boms b JOIN stock_items s ON s.id=b.item_id ORDER BY s.name""")


def bom(item_id):
    """(output qty, [(component id, qty)]) for an item, or None."""
    row = q("SELECT output_qty FROM boms WHERE item_id=?", item_id)
    if not row:
        return None
    return row[0][0], [tuple(r) for r in q("SELECT component_id,qty FROM bom_lines WHERE item_id=? ORDER BY id", item_id)]


def save_bom(item_id, output_qty, components):
    """Set what goes into making `output_qty` of an item: components are [(component id, qty)]."""
    if not q("SELECT 1 FROM stock_items WHERE id=?", item_id):
        raise ValueError("Choose the item to make")
    if not output_qty or output_qty <= 0:
        raise ValueError("The output quantity must be above zero")
    components = [(c, qty) for c, qty in components if c]
    if not components:
        raise ValueError("Add at least one component")
    ids = [c for c, _ in components]
    if item_id in ids:
        raise ValueError("An item can't be a component of itself")
    if len(set(ids)) < len(ids):
        raise ValueError("Each component can appear once")
    if any(not qty or qty <= 0 for _, qty in components):
        raise ValueError("Component quantities must be above zero")
    if len(q(f"SELECT id FROM stock_items WHERE id IN ({','.join('?' * len(ids))})", *ids)) < len(ids):
        raise ValueError("Choose a stock item for every component")
    try:
        conn.execute("INSERT OR REPLACE INTO boms(item_id,output_qty) VALUES(?,?)", (item_id, output_qty))
        conn.execute("DELETE FROM bom_lines WHERE item_id=?", (item_id,))
        conn.executemany("INSERT INTO bom_lines(item_id,component_id,qty) VALUES(?,?,?)", [(item_id, c, qty) for c, qty in components])
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def delete_bom(item_id):
    conn.execute("DELETE FROM bom_lines WHERE item_id=?", (item_id,))
    conn.execute("DELETE FROM boms WHERE item_id=?", (item_id,))
    conn.commit()


def requirements(item_id, qty):
    """[(component id, quantity)] needed to make `qty` of an item from its bill of materials."""
    found = bom(item_id)
    if not found:
        raise ValueError("This item has no bill of materials")
    output_qty, components = found
    return [(c, round(need * qty / output_qty, 6)) for c, need in components]


def manufacture(date, item_id, qty, godown=None, batch=None, expiry=None, components=None, narration="", series_id=None):
    """Post a Manufacturing voucher that uses components from a godown and puts the made item there.
    Components default to the bill of materials; the made item is valued at what the components cost."""
    if not qty or qty <= 0:
        raise ValueError("Enter the quantity to make")
    components = components if components is not None else requirements(item_id, qty)
    name = q("SELECT name FROM stock_items WHERE id=?", item_id)[0][0]
    moves = [Move(c, -need, 0, godown) for c, need in components if need] + [Move(item_id, qty, 0, godown, batch, expiry)]
    return post_voucher(date, "Manufacturing", narration or f"Made {qty:g} {name}", [], moves, series_id=series_id)


def transfer(date, item_id, qty, from_godown, to_godown, batch=None, narration="", series_id=None):
    """Post a Stock Journal moving stock between godowns. A batch-tracked item without a batch moves its
    earliest-expiring batches."""
    if from_godown == to_godown:
        raise ValueError("Choose two different godowns")
    if not qty or qty <= 0:
        raise ValueError("Enter the quantity to move")
    row = q("SELECT name,batches FROM stock_items WHERE id=?", item_id)
    if not row:
        raise ValueError("Choose an item")
    name, tracked = row[0]
    parts = [(batch, qty)]
    if tracked and not batch:
        parts = [(bname, take) for _, bname, take in allocate(item_id, from_godown, qty, None, iso(date), False)]
    moves = [m for bname, take in parts for m in (Move(item_id, -take, 0, from_godown, bname), Move(item_id, take, 0, to_godown, bname))]
    return post_voucher(date, "Stock Journal", narration or f"Moved {qty:g} {name}", [], moves, series_id=series_id)
