import datetime as dt
import sqlite3
from dataclasses import dataclass, replace
from itertools import groupby

from . import gst
from .db import STOCK_TYPES, check_open, conn, q, run

METHODS = {"avg": "Weighted average", "fifo": "FIFO", "lifo": "LIFO"}
OUTWARD = ("Sales", "Delivery Note")  # stock going to customers, which can't come from an expired batch


@dataclass
class Move:
    """A stock movement: `qty` is positive in and negative out, `rate` is before the `discount` percent.

    Stock coming in of a batch-tracked item names its batch (a new batch may give an expiry). Stock going out may
    leave the batch blank to take the earliest-expiring batches first.
    """
    item: int
    qty: float
    rate: float = 0
    godown: int | None = None
    batch: str | None = None
    expiry: str | None = None
    discount: float = 0
    order_line: int | None = None
    batch_id: int | None = None

    @property
    def net_rate(self):
        return self.rate * (1 - (self.discount or 0) / 100)


def _iso(date, message):
    try:
        return dt.date.fromisoformat(date).isoformat()
    except (TypeError, ValueError):
        raise ValueError(message) from None


def _name(item_id):
    return q("SELECT name FROM stock_items WHERE id=?", item_id)[0][0]


# ---------------------------------------------------------------- items and godowns

def main_godown():
    return q("SELECT MIN(id) FROM godowns")[0][0]


def godowns():
    return q("SELECT id,name FROM godowns ORDER BY id")


def add_godown(name):
    name = (name or "").strip()
    if not name:
        raise ValueError("Enter a godown name")
    try:
        return run("INSERT INTO godowns(name) VALUES(?)", name).lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("That godown already exists") from None


def _item_fields(hsn, gst_rate, uqc, costing, reorder_level, reorder_qty):
    hsn = (hsn or "").strip() or None
    if hsn and not gst.hsn_ok(hsn):
        raise ValueError("HSN codes have 4 to 8 digits")
    if gst_rate is not None and gst_rate not in gst.RATES:
        raise ValueError(f"{gst_rate}% is not a GST rate")
    if uqc and uqc not in gst.UQCS:
        raise ValueError(f"{uqc} is not a GST unit")
    if costing not in METHODS:
        raise ValueError("Choose a valuation method")
    if (reorder_level or 0) < 0 or (reorder_qty or 0) < 0:
        raise ValueError("Reorder level and quantity can't be negative")
    return hsn, gst_rate, uqc or None, costing, reorder_level or 0, reorder_qty or 0


def add_item(name, unit, opening_qty=0, opening_rate=0, hsn=None, gst_rate=None, uqc=None, costing="avg", batches=False,
             reorder_level=0, reorder_qty=0):
    name = (name or "").strip()
    if not name:
        raise ValueError("Enter an item name")
    if batches and opening_qty:
        raise ValueError("Bring in opening stock of a batch-tracked item as a stock movement with its batch")
    try:
        return run("""INSERT INTO stock_items(name,unit,opening_qty,opening_rate,hsn,gst_rate,uqc,costing,reorder_level,reorder_qty,batches)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?)""", name, unit, opening_qty or 0, opening_rate or 0,
                   *_item_fields(hsn, gst_rate, uqc, costing, reorder_level, reorder_qty), int(bool(batches))).lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("That item already exists") from None


def update_item(item_id, hsn, gst_rate, uqc, costing="avg", batches=False, reorder_level=0, reorder_qty=0):
    """Change an item's GST, valuation, batch and reorder settings. Valuation always follows the current method."""
    was = q("SELECT batches,opening_qty FROM stock_items WHERE id=?", item_id)[0]
    if batches and not was[0] and (was[1] or q("SELECT 1 FROM stock_moves WHERE item_id=?", item_id)):
        raise ValueError("Batch tracking can only be turned on before an item has any stock")
    if not batches and was[0] and q("SELECT 1 FROM stock_moves WHERE item_id=? AND batch_id IS NOT NULL", item_id):
        raise ValueError("This item has batches, so batch tracking must stay on")
    run("UPDATE stock_items SET hsn=?,gst_rate=?,uqc=?,costing=?,reorder_level=?,reorder_qty=?,batches=? WHERE id=?",
        *_item_fields(hsn, gst_rate, uqc, costing, reorder_level, reorder_qty), int(bool(batches)), item_id)


def item(item_id):
    keys = ("name", "unit", "hsn", "gst_rate", "uqc", "costing", "batches", "reorder_level", "reorder_qty")
    return dict(zip(keys, q(f"SELECT {','.join(keys)} FROM stock_items WHERE id=?", item_id)[0]))


# ---------------------------------------------------------------- quantities and validation

def levels(exclude_voucher=None, item_id=None):
    """{(item, godown, batch): quantity}, with opening stock in the main godown and no batch."""
    main = main_godown()
    out = {}
    for iid, oq in q("SELECT id,opening_qty FROM stock_items WHERE ?1 IS NULL OR id=?1", item_id):
        if oq:
            out[(iid, main, None)] = oq
    for iid, godown, batch, qty in q("""SELECT item_id,COALESCE(godown_id,?3),batch_id,SUM(qty) FROM stock_moves
                                        WHERE (?1 IS NULL OR item_id=?1) AND (?2 IS NULL OR voucher_id IS NOT ?2)
                                        GROUP BY 1,2,3""", item_id, exclude_voucher, main):
        out[(iid, godown, batch)] = out.get((iid, godown, batch), 0) + qty
    return out


def on_hand(item_id, godown=None):
    return sum(v for (_, g, _), v in levels(item_id=item_id).items() if godown in (None, g))


def batch_options(item_id, godown, exclude_voucher=None):
    """[(batch name, expiry, quantity)] with stock in a godown, earliest expiry first."""
    batches = {b: (n, e) for b, n, e in q("SELECT id,name,expiry FROM batches WHERE item_id=?", item_id)}
    have = [(b, qty) for (_, g, b), qty in levels(exclude_voucher, item_id).items() if g == godown and b and qty > 1e-9]
    have.sort(key=lambda x: (batches[x[0]][1] is None, batches[x[0]][1] or "", x[0]))
    return [(*batches[b], qty) for b, qty in have]


def fulfilled(line_id, exclude_voucher=None):
    """Quantity delivered, invoiced or received against an order line."""
    return q("SELECT COALESCE(SUM(ABS(qty)),0) FROM stock_moves WHERE order_line_id=? AND voucher_id IS NOT ?",
             line_id, exclude_voucher)[0][0]


def check_moves(stock, vid, vtype, date):
    """Validate a voucher's moves and return them resolved: godown filled in, batches looked up, and stock going out
    of batch-tracked items without a batch split across batches, earliest expiry first."""
    moves = _resolve([m if isinstance(m, Move) else Move(*m) for m in stock], vid, vtype, date)
    if moves and vtype not in ("Sales", "Purchase", *STOCK_TYPES):
        raise ValueError(f"{vtype} vouchers don't move stock")
    _check_rules(vtype, moves)
    check_levels(moves, vid)
    _check_orders(moves, vid, vtype)
    return moves


def _resolve(moves, vid, vtype, date):
    main, taken, out = main_godown(), {}, []
    for m in moves:
        row = q("SELECT name,batches FROM stock_items WHERE id=?", m.item)
        if not row:
            raise ValueError("Choose a stock item")
        name, tracked = row[0]
        if not m.qty:
            raise ValueError(f"Enter a quantity for {name}")
        if (m.rate or 0) < 0:
            raise ValueError("Rates can't be negative")
        if not 0 <= (m.discount or 0) < 100:
            raise ValueError("Discounts are from 0 to 100%")
        m = replace(m, godown=m.godown or main, rate=m.rate or 0, discount=m.discount or 0, batch=(m.batch or "").strip() or None)
        if not q("SELECT 1 FROM godowns WHERE id=?", m.godown):
            raise ValueError("Choose a godown")
        if m.batch and not tracked:
            raise ValueError(f"{name} doesn't track batches")
        if not tracked:
            out.append(replace(m, batch=None, expiry=None, batch_id=None))
            continue
        found = q("SELECT id,expiry FROM batches WHERE item_id=? AND name=?", m.item, m.batch) if m.batch else []
        if m.qty > 0:
            if not m.batch:
                raise ValueError(f"Enter a batch for {name}")
            expiry = _iso(m.expiry, "Enter a valid expiry date") if m.expiry else None
            if found and expiry and found[0][1] != expiry:
                raise ValueError(f"Batch {m.batch} of {name} already has expiry {found[0][1] or 'none'}")
            out.append(replace(m, expiry=None if found else expiry, batch_id=found[0][0] if found else None))
        elif m.batch:
            if not found:
                raise ValueError(f"{name} has no batch {m.batch}")
            if vtype in OUTWARD and found[0][1] and found[0][1] < date:
                raise ValueError(f"Batch {m.batch} of {name} expired on {found[0][1]}")
            out.append(replace(m, batch_id=found[0][0], expiry=None))
        else:
            out += [replace(m, qty=-take, batch=bname, batch_id=bid, expiry=None)
                    for bid, bname, take in allocate(m.item, m.godown, -m.qty, vid, date, vtype in OUTWARD, taken)]
    return out


def allocate(item_id, godown, qty, vid, date, skip_expired, taken=None):
    """[(batch id, batch name, quantity)] taking `qty` from batches in a godown, earliest expiry first."""
    taken = {} if taken is None else taken
    batches = {b: (n, e) for b, n, e in q("SELECT id,name,expiry FROM batches WHERE item_id=?", item_id)}
    out = []
    for name, expiry, avail in batch_options(item_id, godown, vid):
        bid = next(b for b, v in batches.items() if v[0] == name)
        if skip_expired and expiry and expiry < date:
            continue
        take = min(avail - taken.get(bid, 0), qty)
        if take > 1e-9:
            out.append((bid, name, take))
            taken[bid] = taken.get(bid, 0) + take
            qty -= take
        if qty <= 1e-9:
            return out
    gname = q("SELECT name FROM godowns WHERE id=?", godown)[0][0]
    raise ValueError(f"Not enough {'unexpired ' if skip_expired else ''}{_name(item_id)} in {gname}")


def _check_rules(vtype, moves):
    if not moves or vtype is None:
        return
    if vtype in OUTWARD and any(m.qty > 0 for m in moves):
        raise ValueError(f"A {vtype.lower()} only takes stock out")
    if vtype == "Purchase" and any(m.qty < 0 for m in moves):
        raise ValueError("A purchase only brings stock in")
    if vtype == "Stock Journal":
        net = {}
        for m in moves:
            key = (m.item, m.batch_id or m.batch)
            net[key] = net.get(key, 0) + m.qty
        if any(abs(v) > 1e-9 for v in net.values()):
            raise ValueError("A transfer must move the same quantity out of one godown and into another")
    if vtype == "Manufacturing":
        made, used = {m.item for m in moves if m.qty > 0}, {m.item for m in moves if m.qty < 0}
        if len(made) != 1 or not used:
            raise ValueError("Manufacturing makes one item from its components")
        if made & used:
            raise ValueError("An item can't be a component of itself")


def check_levels(moves, vid):
    """No item may go below zero in any godown or batch once these moves replace voucher `vid`'s old ones."""
    lv = levels(exclude_voucher=vid)
    keys = set()
    for m in moves:
        key = (m.item, m.godown, m.batch_id if m.batch_id or not m.batch else ("new", m.batch))
        lv[key] = lv.get(key, 0) + m.qty
        keys.add(key)
    if vid:
        keys |= {tuple(r) for r in q("SELECT DISTINCT item_id,godown_id,batch_id FROM stock_moves WHERE voucher_id=?", vid)}
    for key in keys:
        if lv.get(key, 0) < -1e-9:
            item_id, godown, batch = key
            name, unit = q("SELECT name,unit FROM stock_items WHERE id=?", item_id)[0]
            where = q("SELECT name FROM godowns WHERE id=?", godown)[0][0]
            if batch:
                where += f", batch {q('SELECT name FROM batches WHERE id=?', batch)[0][0]}"
            raise ValueError(f"Not enough {name} in {where}: this would leave {lv[key]:g} {unit}")


def _check_orders(moves, vid, vtype):
    want = "Sales Order" if vtype in OUTWARD else "Purchase Order" if vtype == "Purchase" else None
    need = {}
    for m in moves:
        if m.order_line:
            need[m.order_line] = need.get(m.order_line, 0) + abs(m.qty)
    for line_id, qty in need.items():
        row = q("SELECT v.type,ol.item_id,ol.qty FROM order_lines ol JOIN vouchers v ON v.id=ol.voucher_id WHERE ol.id=?", line_id)
        if not row:
            raise ValueError("That order line no longer exists")
        otype, item_id, ordered = row[0]
        if otype != want or not any(m.item == item_id for m in moves if m.order_line == line_id):
            raise ValueError("This voucher doesn't match the order it is linked to")
        left = ordered - fulfilled(line_id, vid)
        if qty > left + 1e-9:
            raise ValueError(f"Only {left:g} of {_name(item_id)} is still pending on the order")


def write_moves(moves, vid, date):
    """Insert resolved moves inside the caller's transaction, creating new batches."""
    for m in moves:
        batch = m.batch_id
        if batch is None and m.batch:
            conn.execute("INSERT OR IGNORE INTO batches(item_id,name,expiry) VALUES(?,?,?)", (m.item, m.batch, m.expiry))
            batch = conn.execute("SELECT id FROM batches WHERE item_id=? AND name=?", (m.item, m.batch)).fetchone()[0]
        conn.execute("""INSERT INTO stock_moves(item_id,date,qty,rate,voucher_id,godown_id,batch_id,discount,order_line_id)
                        VALUES(?,?,?,?,?,?,?,?,?)""", (m.item, date, m.qty, m.rate, vid, m.godown, batch, m.discount, m.order_line))


def manual_move(item_id, qty, rate=0, godown=None, batch=None, expiry=None):
    """Record stock in or out today without a voucher, for example a count difference or write-off."""
    date = dt.date.today().isoformat()
    check_open(date)
    moves = _resolve([Move(item_id, qty, rate, godown, batch, expiry)], None, None, date)
    check_levels(moves, None)
    try:
        write_moves(moves, None, date)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# ---------------------------------------------------------------- valuation

def _receive(s, qty, rate):
    fill = min(s["short"], qty)
    s["short"] -= fill
    qty -= fill
    s["last"] = rate
    if qty <= 1e-9:
        return
    if s["method"] == "avg" and s["layers"]:
        q0, v0 = s["layers"][0]
        s["layers"] = [[q0 + qty, (q0 * v0 + qty * rate) / (q0 + qty)]]
    else:
        s["layers"].append([qty, rate])


def _issue(s, qty):
    """Cost of taking `qty` out: oldest layers first for FIFO, newest for LIFO, the running average otherwise."""
    cost, layers = 0.0, s["layers"]
    while qty > 1e-9 and layers:
        layer = layers[-1] if s["method"] == "lifo" else layers[0]
        take = min(qty, layer[0])
        cost += take * layer[1]
        layer[0] -= take
        qty -= take
        if layer[0] <= 1e-9:
            layers.remove(layer)
    if qty > 1e-9:
        s["short"] += qty
        cost += qty * s["last"]
    return round(cost, 2)


def costing(upto=None):
    """Value each item by its method, taking moves in date order. Transfers between godowns don't change value, and
    a manufactured item costs what its components cost. Returns ({item: (qty, value)}, {move id: cost})."""
    state = {iid: {"method": method or "avg", "layers": [[oq, orate or 0]] if oq else [], "last": orate or 0, "short": 0.0}
             for iid, oq, orate, method in q("SELECT id,opening_qty,opening_rate,costing FROM stock_items")}
    costs = {}
    moves = q("""SELECT m.id,m.item_id,m.qty,m.rate*(1-COALESCE(m.discount,0)/100.0),COALESCE(m.voucher_id,-m.id),v.type
                 FROM stock_moves m LEFT JOIN vouchers v ON v.id=m.voucher_id
                 WHERE (?1 IS NULL OR m.date<=?1) AND COALESCE(v.type,'')<>'Stock Journal'
                 ORDER BY m.date,COALESCE(m.voucher_id,-m.id),m.id""", upto)
    for _, group in groupby(moves, key=lambda m: m[4]):
        group = list(group)
        consumed = 0.0
        for mid, iid, qty, *_ in group:
            if qty < 0:
                costs[mid] = _issue(state[iid], -qty)
                consumed += costs[mid]
        made = sum(m[2] for m in group if m[2] > 0)
        for mid, iid, qty, rate, _, vtype in group:
            if qty > 0:
                if vtype == "Manufacturing":
                    rate = consumed / made if made else 0
                _receive(state[iid], qty, rate)
                costs[mid] = round(qty * rate, 2)
    totals = {}
    for iid, s in state.items():
        qty = sum(l[0] for l in s["layers"]) - s["short"]
        totals[iid] = (round(qty, 6), round(sum(l[0] * l[1] for l in s["layers"]) - s["short"] * s["last"], 2))
    return totals, costs


def position(item_id, upto=None):
    """(quantity on hand, average cost of what is on hand)."""
    qty, value = costing(upto)[0][item_id]
    return qty, (value / qty if qty else 0)


def valuation(upto=None):
    """(opening stock value, closing stock value as at `upto`) across all items."""
    totals = costing(upto)[0]
    opening = q("SELECT COALESCE(SUM(opening_qty*opening_rate),0) FROM stock_items")[0][0]
    return round(opening, 2), round(sum(v for _, v in totals.values()), 2)


def summary():
    """Per item: (id, name, unit, on hand, average cost, value, sold qty, sales value, cost of sales).
    Sold covers sales invoices and delivery notes; cost of sales follows the item's valuation method."""
    totals, costs = costing()
    rows = []
    for iid, name, unit in q("SELECT id,name,unit FROM stock_items ORDER BY name"):
        qty, value = totals[iid]
        sold = q("""SELECT m.id,-m.qty,-m.qty*m.rate*(1-COALESCE(m.discount,0)/100.0) FROM stock_moves m
                    JOIN vouchers v ON v.id=m.voucher_id WHERE m.item_id=? AND m.qty<0 AND v.type IN ('Sales','Delivery Note')""", iid)
        rows.append((iid, name, unit, qty, value / qty if qty else 0, value, sum(r[1] for r in sold),
                     round(sum(r[2] for r in sold), 2), round(sum(costs.get(r[0], 0) for r in sold), 2)))
    return rows


# ---------------------------------------------------------------- stock reports

def godown_stock():
    """[(godown, item, unit, quantity)] for every non-zero holding."""
    totals = {}
    for (iid, g, _), qty in levels().items():
        totals[(g, iid)] = totals.get((g, iid), 0) + qty
    names = dict(godowns())
    items = {i: (n, u) for i, n, u in q("SELECT id,name,unit FROM stock_items")}
    return sorted((names[g], *items[i], qty) for (g, i), qty in totals.items() if abs(qty) > 1e-9)


def batch_stock(asof=None):
    """[(item, batch, expiry, godown, quantity, days to expiry or None)] for batches with stock, earliest expiry first."""
    today = dt.date.fromisoformat(asof) if asof else dt.date.today()
    names = dict(godowns())
    batches = {b: (i, n, e) for b, i, n, e in q("SELECT b.id,s.name,b.name,b.expiry FROM batches b JOIN stock_items s ON s.id=b.item_id")}
    rows = [(*batches[b][:2], batches[b][2], names[g], qty,
             (dt.date.fromisoformat(batches[b][2]) - today).days if batches[b][2] else None)
            for (_, g, b), qty in levels().items() if b and qty > 1e-9]
    return sorted(rows, key=lambda r: (r[2] is None, r[2] or "", r[0], r[1]))


def expiring(days=30, asof=None):
    return [r for r in batch_stock(asof) if r[5] is not None and r[5] <= days]


def reorder():
    """[(item id, name, unit, on hand, on order, reorder level, reorder qty, suggested order)] for items at or below
    their reorder level. The suggestion tops up to the level, at least the reorder quantity, after what is on order."""
    on_order = dict(q("""SELECT ol.item_id,SUM(MAX(ol.qty-COALESCE((SELECT SUM(ABS(m.qty)) FROM stock_moves m
                                                                  WHERE m.order_line_id=ol.id),0),0))
                         FROM order_lines ol JOIN vouchers v ON v.id=ol.voucher_id WHERE v.type='Purchase Order' GROUP BY 1"""))
    totals = {}
    for (iid, _, _), qty in levels().items():
        totals[iid] = totals.get(iid, 0) + qty
    out = []
    for iid, name, unit, level, minimum in q("SELECT id,name,unit,reorder_level,reorder_qty FROM stock_items WHERE reorder_level>0 ORDER BY name"):
        have, coming = totals.get(iid, 0), on_order.get(iid, 0)
        if have <= level:
            short = level - have - coming
            out.append((iid, name, unit, have, coming, level, minimum, max(short, minimum or 0) if short > 0 else 0))
    return out


# ---------------------------------------------------------------- price lists

def price_lists():
    return q("SELECT id,name FROM price_lists ORDER BY name")


def add_price_list(name):
    name = (name or "").strip()
    if not name:
        raise ValueError("Enter a price list name")
    try:
        return run("INSERT INTO price_lists(name) VALUES(?)", name).lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("That price list already exists") from None


def set_price(list_id, item_id, rate, discount=0, valid_from=None):
    """Set an item's rate and discount on a price list from a date; later dates take over from earlier ones."""
    if rate is None or rate < 0:
        raise ValueError("Enter a rate")
    if not 0 <= (discount or 0) < 100:
        raise ValueError("Discounts are from 0 to 100%")
    if not q("SELECT 1 FROM stock_items WHERE id=?", item_id):
        raise ValueError("Choose a stock item")
    valid_from = _iso(valid_from, "Enter a valid date") if valid_from else dt.date.today().isoformat()
    run("INSERT OR REPLACE INTO prices(list_id,item_id,valid_from,rate,discount) VALUES(?,?,?,?,?)",
        list_id, item_id, valid_from, rate, discount or 0)


def delete_price(price_id):
    run("DELETE FROM prices WHERE id=?", price_id)


def prices(list_id):
    """[(price id, item, valid from, rate, discount)]."""
    return q("""SELECT p.id,s.name,p.valid_from,p.rate,p.discount FROM prices p JOIN stock_items s ON s.id=p.item_id
                WHERE p.list_id=? ORDER BY s.name,p.valid_from""", list_id)


def price_for(party_id, item_id, date):
    """(rate, discount) from the party's price list on a date, or None."""
    row = q("""SELECT p.rate,p.discount FROM prices p JOIN ledgers l ON l.price_list_id=p.list_id
               WHERE l.id=? AND p.item_id=? AND p.valid_from<=? ORDER BY p.valid_from DESC LIMIT 1""", party_id, item_id, date)
    return tuple(row[0]) if row else None
