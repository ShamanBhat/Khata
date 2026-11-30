from nicegui import ui

from .. import inventory as inv, production
from ..accounting import delete_voucher, money, today
from ..db import q
from .components import table
from .router import navigate
from .theme import chip


def _act(action, message, tab):
    """Run a change, report it and redraw the Stock page on `tab`."""
    try:
        result = action()
    except ValueError as e:
        return ui.notify(str(e), type="negative")
    ui.notify(message(result) if callable(message) else message, type="positive")
    navigate("Stock", tab=tab)


def _vouchers(vtype, tab, limit=8):
    rows = q("SELECT id,date,ref,narration FROM vouchers WHERE type=? ORDER BY date DESC,id DESC LIMIT ?", vtype, limit)
    for vid, date, ref, narration in rows:
        with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
            ui.label(date).classes("w-24 k-muted num")
            ui.label(f"{vtype} {ref}").classes(chip(vtype))
            ui.label(narration or "").classes("grow")
            ui.button(icon="delete_outline", on_click=lambda v=vid: _act(lambda: delete_voucher(v), "Deleted", tab)) \
                .props("flat round dense color=negative")


def godowns_tab():
    godowns = {n: g for g, n in inv.godowns()}
    items = {n: i for i, n in q("SELECT id,name FROM stock_items ORDER BY name")}
    with ui.row().classes("items-end gap-3"):
        name = ui.input("New godown").props("outlined dense").classes("w-48")
        ui.button("Add", icon="add", on_click=lambda: _act(lambda: inv.add_godown(name.value), "Godown added", "Godowns")) \
            .props("unelevated no-caps rounded")
    if len(godowns) > 1 and items:
        ui.separator()
        ui.label("Move stock").classes("font-bold")
        with ui.row().classes("items-end gap-3"):
            it = ui.select(list(items), label="Item", with_input=True).props("outlined dense").classes("w-48")
            src = ui.select(list(godowns), value=next(iter(godowns)), label="From").props("outlined dense").classes("w-40")
            dst = ui.select(list(godowns), value=list(godowns)[1], label="To").props("outlined dense").classes("w-40")
            qty = ui.number("Quantity", min=0).props("outlined dense").classes("w-28")
            batch = ui.input("Batch", placeholder="Earliest expiry").props("outlined dense").classes("w-36")
            date = ui.input("Date", value=today()).props("type=date outlined dense").classes("w-40")
            ui.button("Move", icon="local_shipping", on_click=lambda: _act(
                lambda: production.transfer(date.value, items.get(it.value), qty.value, godowns[src.value], godowns[dst.value],
                                            batch.value or None),
                lambda r: f"Stock Journal {q('SELECT ref FROM vouchers WHERE id=?', r[0])[0][0]} saved", "Godowns")) \
                .props("unelevated no-caps rounded")
        _vouchers("Stock Journal", "Godowns")
    ui.separator()
    ui.label("Stock by godown").classes("font-bold")
    rows = [{"Godown": g, "Item": i, "Quantity": f"{qty:g} {unit}"} for g, i, unit, qty in inv.godown_stock()]
    if rows:
        table(["Godown", "Item", "Quantity"], rows)
    else:
        ui.label("No stock yet.").classes("k-muted")


def batches_tab():
    rows = inv.batch_stock()
    if not rows:
        ui.label("No batch stock. Turn on batch tracking for an item, then give a batch and expiry when it comes in.").classes("k-muted")
        return
    for item, batch, expiry, godown, qty, days in rows:
        with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
            ui.label(item).classes("w-48 font-semibold")
            ui.label(batch).classes("w-32")
            ui.label(godown).classes("grow k-muted")
            ui.label(f"{qty:g}").classes("w-24 text-right num")
            ui.label(expiry or "No expiry").classes("w-28 k-muted num")
            if days is not None and days < 0:
                ui.label("Expired").classes("k-chip k-tone-neg")
            elif days is not None and days <= 30:
                ui.label(f"Expires in {days} day{'s' if days != 1 else ''}").classes("k-chip k-tone-acc")
            else:
                ui.label("OK").classes("k-chip k-tone-pos")


def manufacturing_tab():
    items = {n: i for i, n in q("SELECT id,name FROM stock_items ORDER BY name")}
    names = {i: n for n, i in items.items()}
    if not items:
        ui.label("Add stock items first.").classes("k-muted")
        return
    ui.label("Bill of materials").classes("font-bold")
    form = {"item": None, "output": 1, "rows": [{"item": None, "qty": None}]}

    def load(name):
        form["item"] = name
        found = production.bom(items[name]) if name else None
        form["output"], form["rows"] = (found[0], [{"item": names[c], "qty": qty} for c, qty in found[1]]) if found \
            else (1, [{"item": None, "qty": None}])
        bom_ui.refresh()

    @ui.refreshable
    def bom_ui():
        with ui.row().classes("items-end gap-3"):
            ui.select(list(items), label="Item to make", with_input=True, value=form["item"], on_change=lambda e: load(e.value)) \
                .props("outlined dense").classes("w-56")
            ui.number("Makes", min=0, value=form["output"]).bind_value(form, "output").props("outlined dense").classes("w-28")
        for row in form["rows"]:
            with ui.row().classes("k-sub items-center gap-3"):
                ui.select(list(items), label="Component", with_input=True).bind_value(row, "item").props("outlined dense").classes("w-56")
                ui.number("Quantity", min=0).bind_value(row, "qty").props("outlined dense").classes("w-28")
                ui.button(icon="close", on_click=lambda r=row: (form["rows"].remove(r), bom_ui.refresh())).props("flat round dense")
        with ui.row().classes("gap-2"):
            ui.button("Add component", icon="add", on_click=lambda: (form["rows"].append({"item": None, "qty": None}), bom_ui.refresh())) \
                .props("flat no-caps")
            ui.button("Save bill of materials", icon="check", on_click=lambda: _act(
                lambda: production.save_bom(items.get(form["item"]), form["output"],
                                            [(items.get(r["item"]), r["qty"]) for r in form["rows"]]),
                "Bill of materials saved", "Manufacturing")).props("unelevated no-caps rounded")

    bom_ui()
    boms = production.boms()
    for item_id, name, output, count in boms:
        with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
            ui.label(name).classes("grow font-semibold")
            ui.label(f"Makes {output:g} from {count} component{'s' if count != 1 else ''}").classes("k-muted")
            ui.button(icon="edit", on_click=lambda n=name: load(n)).props("flat round dense")
            ui.button(icon="delete_outline", on_click=lambda i=item_id: _act(lambda: production.delete_bom(i), "Deleted", "Manufacturing")) \
                .props("flat round dense color=negative")
    if not boms:
        return

    ui.separator()
    ui.label("Make").classes("font-bold")
    godowns = {n: g for g, n in inv.godowns()}
    made = {name: item_id for item_id, name, *_ in boms}
    job = {"item": next(iter(made)), "qty": None, "godown": next(iter(godowns))}

    @ui.refreshable
    def needs():
        if not job["qty"]:
            return
        for comp, need in production.requirements(made[job["item"]], job["qty"]):
            have = inv.on_hand(comp, godowns[job["godown"]])
            with ui.row().classes("k-sub items-center gap-4"):
                ui.label(names[comp]).classes("w-48")
                ui.label(f"needs {need:g}, {have:g} in {job['godown']}").classes("k-muted num")
                if have < need:
                    ui.label("Short").classes("k-chip k-still k-tone-neg")

    with ui.row().classes("items-end gap-3"):
        ui.select(list(made), label="Item", value=job["item"], on_change=lambda e: (job.update(item=e.value), needs.refresh())) \
            .props("outlined dense").classes("w-56")
        ui.number("Quantity", min=0, value=None, on_change=lambda e: (job.update(qty=e.value), needs.refresh())) \
            .props("outlined dense").classes("w-28")
        ui.select(list(godowns), label="Godown", value=job["godown"], on_change=lambda e: (job.update(godown=e.value), needs.refresh())) \
            .props("outlined dense").classes("w-40")
        batch = ui.input("Batch").props("outlined dense").classes("w-28")
        expiry = ui.input("Expiry").props("type=date outlined dense").classes("w-40")
        date = ui.input("Date", value=today()).props("type=date outlined dense").classes("w-40")
        ui.button("Make", icon="precision_manufacturing", on_click=lambda: _act(
            lambda: production.manufacture(date.value, made[job["item"]], job["qty"], godowns[job["godown"]], batch.value or None,
                                           expiry.value or None),
            lambda r: f"Manufacturing {q('SELECT ref FROM vouchers WHERE id=?', r[0])[0][0]} saved", "Manufacturing")) \
            .props("unelevated no-caps rounded")
    needs()
    ui.label("Components are used earliest expiry first. The made item is valued at what its components cost.").classes("k-muted text-sm")
    _vouchers("Manufacturing", "Manufacturing")


def reorder_tab():
    rows = inv.reorder()
    if not rows:
        ui.label("Everything is above its reorder level. Set reorder levels by clicking an item on the Items tab.").classes("k-muted")
        return
    for item_id, name, unit, have, coming, level, minimum, suggest in rows:
        with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
            ui.label(name).classes("grow font-semibold")
            ui.label(f"{have:g} {unit} in stock, level {level:g}").classes("k-muted num")
            if coming:
                ui.label(f"{coming:g} on order").classes("k-chip k-tone-acc")
            if suggest:
                ui.label(f"Order {suggest:g}").classes("k-chip k-tone-neg")
                ui.button("Purchase order", icon="add_shopping_cart",
                          on_click=lambda i=item_id, s=suggest: navigate("Orders", tab="Purchase orders", item=i, qty=s)).props("flat no-caps")


def price_lists_tab():
    lists = dict(inv.price_lists())
    with ui.row().classes("items-end gap-3"):
        name = ui.input("New price list").props("outlined dense").classes("w-48")
        ui.button("Add", icon="add", on_click=lambda: _act(lambda: inv.add_price_list(name.value), "Price list added", "Price lists")) \
            .props("unelevated no-caps rounded")
    if not lists:
        ui.label("Create a price list, add item prices, then give customers that list under Ledgers, Edit details.").classes("k-muted")
        return
    items = {n: i for i, n in q("SELECT id,name FROM stock_items ORDER BY name")}
    chosen = {"list": next(iter(lists))}

    @ui.refreshable
    def body():
        rows = inv.prices(chosen["list"])
        if not rows:
            ui.label("No prices on this list yet.").classes("k-muted")
        for pid, item, since, rate, disc in rows:
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(item).classes("grow font-semibold")
                ui.label(f"from {since}").classes("k-muted num")
                ui.label(money(rate)).classes("w-28 text-right num")
                ui.label(f"{disc:g}% off" if disc else "").classes("w-24 text-right k-muted")
                ui.button(icon="delete_outline", on_click=lambda p=pid: (inv.delete_price(p), body.refresh())) \
                    .props("flat round dense color=negative")
        with ui.row().classes("items-end gap-3"):
            it = ui.select(list(items), label="Item", with_input=True).props("outlined dense").classes("w-48")
            rate = ui.number("Rate", min=0).props("outlined dense").classes("w-28")
            disc = ui.number("Disc %", min=0, max=100).props("outlined dense").classes("w-24")
            since = ui.input("From", value=today()).props("type=date outlined dense").classes("w-40")

            def add():
                try:
                    inv.set_price(chosen["list"], items.get(it.value), rate.value, disc.value or 0, since.value)
                except ValueError as e:
                    return ui.notify(str(e), type="negative")
                body.refresh()

            ui.button("Set price", icon="sell", on_click=add).props("unelevated no-caps rounded")

    ui.select(lists, value=chosen["list"], label="Price list", on_change=lambda e: (chosen.update(list=e.value), body.refresh())) \
        .props("outlined dense").classes("w-56")
    body()
