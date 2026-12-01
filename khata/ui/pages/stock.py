from nicegui import ui

from ... import accounting as acc, gst, inventory as inv, production, reports as rpt
from ...common import money, today
from ..components import (attempt, card, colhead, dialog, empty, footer, header, hint, icon_button, primary, secondary, subhead,
                          tabbed, voucher_rows)
from ..reportview import export_menu, open_voucher, render
from ..router import navigate, page

TABS = ("Items", "Godowns", "Batches", "Manufacturing", "Reorder", "Price lists")


def done(message, tab):
    """`attempt` arguments that report success and redraw the Stock page on `tab`."""
    return message, lambda: navigate("Stock", tab=tab)


def item_names():
    return {n: i for i, n, *_ in inv.items()}


# ---------------------------------------------------------------- dialogs

def item_fields(d):
    """Inputs for an item's GST, valuation, batch and reorder settings; returns a reader."""
    with ui.row().classes("items-end gap-3"):
        hsn = ui.input("HSN", value=d.get("hsn") or "").classes("w-32")
        rate = ui.select(list(gst.RATES), value=d.get("gst_rate"), label="GST rate %").props("clearable").classes("w-32")
        uqc = ui.select(list(gst.UQCS), value=d.get("uqc") or "NOS", label="GST unit").classes("w-28")
        method = ui.select(inv.METHODS, value=d.get("costing") or "avg", label="Valuation").classes("w-44")
    with ui.row().classes("items-end gap-3"):
        batches = ui.switch("Track batches and expiry", value=bool(d.get("batches")))
        level = ui.number("Reorder level", value=d.get("reorder_level") or 0, min=0).classes("w-36")
        minimum = ui.number("Minimum order", value=d.get("reorder_qty") or 0, min=0).classes("w-36")
    return lambda: (hsn.value, rate.value, uqc.value, method.value, batches.value, level.value, minimum.value)


def new_item_dialog():
    with dialog("New stock item", "Opening stock goes into the main godown", "48rem") as dlg:
        with ui.row().classes("items-end gap-3"):
            name = ui.input("Item").props("autofocus").classes("w-56")
            unit = ui.input("Unit", value="pcs").classes("w-24")
            qty = ui.number("Opening qty", value=0).classes("w-32")
            rate = ui.number("Opening rate", value=0).classes("w-32")
        read = item_fields({})
        footer(dlg, lambda: attempt(lambda: inv.add_item(name.value, unit.value, qty.value, rate.value, *read()),
                                    *done(f"{(name.value or '').strip()} added", "Items")), "Add item", "add")


def item_dialog(item_id):
    d = inv.item(item_id)
    with dialog(d["name"], f"Valued by {inv.METHODS[d['costing'] or 'avg']}", "48rem") as dlg:
        read = item_fields(d)
        footer(dlg, lambda: attempt(lambda: inv.update_item(item_id, *read()), *done("Item updated", "Items")))


def adjust_dialog():
    items = item_names()
    if not items:
        return ui.notify("Add a stock item first", type="warning")
    godowns = {n: g for g, n in inv.godowns()}
    with dialog("Stock count adjustment", "For found, damaged or counted stock. Use vouchers when stock is bought, sold, moved or made.",
                "52rem") as dlg:
        with ui.row().classes("items-end gap-3"):
            item = ui.select(list(items), label="Item", with_input=True).classes("w-56")
            where = ui.select(list(godowns), value=next(iter(godowns)), label="Godown").classes("w-40")
            direction = ui.toggle(["In", "Out"], value="In").props("no-caps unelevated toggle-color=primary")
        with ui.row().classes("items-end gap-3"):
            qty = ui.number("Quantity", min=0).classes("w-28")
            rate = ui.number("Rate", min=0).classes("w-28")
            batch = ui.input("Batch").classes("w-28")
            expiry = ui.input("Expiry").props("type=date").classes("w-40")
        hint("Leave the batch blank on the way out to take the earliest expiry first.")

        def save():
            if not item.value or not qty.value:
                return ui.notify("Choose an item and quantity", type="negative")
            attempt(lambda: inv.manual_move(items[item.value], qty.value if direction.value == "In" else -qty.value, rate.value or 0,
                                            godowns[where.value], batch.value, expiry.value), *done("Stock adjusted", "Items"))

        footer(dlg, save, "Record", "swap_vert")


# ---------------------------------------------------------------- tabs

def items_report():
    rows = inv.summary()
    rep = rpt.Report("Stock summary", "Quantities and values now; sales and cost of sales to date",
                     ["Item", "On hand", "Avg cost", "Value", "Sales", "Cost of sales", "Margin"],
                     ["text", "qty", "money", "money", "money", "money", "money"], widths=[None, 62, 62, 76, 76, 76, 68])
    for iid, name, unit, qty, avg, value, _, sales, cost in rows:
        rep.add(f"{name} ({unit})", qty, avg, value, sales, cost, round(sales - cost, 2), drill=("item", iid))
    rep.add("Total", None, None, round(sum(r[5] for r in rows), 2), round(sum(r[7] for r in rows), 2),
            round(sum(r[8] for r in rows), 2), round(sum(r[7] - r[8] for r in rows), 2), style="total")
    return rep


def items_tab():
    if not inv.items():
        return empty("No stock items yet. Add one to track quantities, values and margins.", "inventory_2",
                     ("New item", "add", new_item_dialog))
    with ui.row().classes("w-full items-center justify-between"):
        hint("Click an item to change its HSN, GST, valuation method, batch tracking or reorder level.")
        with ui.row().classes("gap-2"):
            secondary("Count adjustment", "swap_vert", adjust_dialog)
            export_menu(lambda: [items_report()], "Stock summary")
    render(items_report(), lambda t: item_dialog(t[1]), titled=False)


def godowns_tab():
    godowns = {n: g for g, n in inv.godowns()}
    items = item_names()
    with ui.row().classes("items-end gap-3"):
        name = ui.input("New godown").classes("w-48")
        primary("Add", "add", lambda: attempt(lambda: inv.add_godown(name.value), *done("Godown added", "Godowns")))
    if len(godowns) > 1 and items:
        subhead("Move stock", "Posts a Stock Journal. Batch-tracked items without a batch move their earliest expiry first.")
        with ui.row().classes("items-end gap-3"):
            it = ui.select(list(items), label="Item", with_input=True).classes("w-48")
            src = ui.select(list(godowns), value=next(iter(godowns)), label="From").classes("w-40")
            dst = ui.select(list(godowns), value=list(godowns)[1], label="To").classes("w-40")
            qty = ui.number("Quantity", min=0).classes("w-28")
            batch = ui.input("Batch", placeholder="Earliest expiry").classes("w-36")
            date = ui.input("Date", value=today()).props("type=date").classes("w-40")
            primary("Move", "local_shipping", lambda: attempt(
                lambda: production.transfer(date.value, items.get(it.value), qty.value, godowns[src.value], godowns[dst.value],
                                            batch.value or None),
                *done(lambda r: f"{acc.voucher_info(r[0])['label']} saved", "Godowns")))
        voucher_rows(acc.daybook(vtype="Stock Journal", limit=8), open_voucher, "No transfers yet.", show_amount=False)
    subhead("Stock by godown")
    rows = inv.godown_stock()
    if not rows:
        return empty("No stock yet.", "warehouse")
    rep = rpt.Report("Stock by godown", "Quantities now", ["Godown", "Item", "Quantity"], ["text", "text", "text"], grow=1)
    for godown, item, unit, held in rows:
        rep.add(godown, item, f"{held:g} {unit}")
    render(rep, titled=False)


def batches_tab():
    rows = inv.batch_stock()
    if not rows:
        return empty("No batch stock. Turn on batch tracking for an item, then give a batch and expiry when it comes in.", "qr_code_2")
    colhead(("Item", "w-48"), ("Batch", "w-32"), ("Godown", "grow"), ("Quantity", "w-24 text-right"), ("Expiry", "w-28"), ("", "w-36"))
    for item, batch, expiry, godown, qty, days in rows:
        with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
            ui.label(item).classes("w-48 font-semibold")
            ui.label(batch).classes("w-32")
            ui.label(godown).classes("grow k-muted")
            ui.label(f"{qty:g}").classes("w-24 text-right num")
            ui.label(expiry or "No expiry").classes("w-28 k-muted num")
            with ui.element("div").classes("w-36"):
                if days is not None and days < 0:
                    ui.label("Expired").classes("k-chip k-tone-neg")
                elif days is not None and days <= 30:
                    ui.label(f"Expires in {days} day{'s' if days != 1 else ''}").classes("k-chip k-tone-warn")
                else:
                    ui.label("OK").classes("k-chip k-tone-pos")


def manufacturing_tab():
    items = item_names()
    names = {i: n for n, i in items.items()}
    if not items:
        return empty("Add stock items first.", "precision_manufacturing")
    subhead("Bill of materials", "What goes into making an item")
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
            ui.select(list(items), label="Item to make", with_input=True, value=form["item"], on_change=lambda e: load(e.value)).classes("w-56")
            ui.number("Makes", min=0, value=form["output"]).bind_value(form, "output").classes("w-28")
        for row in form["rows"]:
            with ui.row().classes("k-nest items-center gap-3"):
                ui.select(list(items), label="Component", with_input=True).bind_value(row, "item").classes("w-56")
                ui.number("Quantity", min=0).bind_value(row, "qty").classes("w-28")
                icon_button("close", lambda r=row: (form["rows"].remove(r), bom_ui.refresh()))
        with ui.row().classes("gap-2"):
            secondary("Add component", "add", lambda: (form["rows"].append({"item": None, "qty": None}), bom_ui.refresh()))
            primary("Save bill of materials", "check", lambda: attempt(
                lambda: production.save_bom(items.get(form["item"]), form["output"],
                                            [(items.get(r["item"]), r["qty"]) for r in form["rows"]]),
                *done("Bill of materials saved", "Manufacturing")))

    bom_ui()
    boms = production.boms()
    for item_id, name, output, count in boms:
        with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
            ui.label(name).classes("grow font-semibold")
            ui.label(f"Makes {output:g} from {count} component{'s' if count != 1 else ''}").classes("k-muted")
            icon_button("edit", lambda n=name: load(n), "Edit")
            icon_button("delete_outline", lambda i=item_id: attempt(lambda: production.delete_bom(i), *done("Deleted", "Manufacturing")),
                        "Delete", danger=True)
    if not boms:
        return

    subhead("Make", "Components are used earliest expiry first. The made item is valued at what its components cost.")
    godowns = {n: g for g, n in inv.godowns()}
    made = {name: item_id for item_id, name, *_ in boms}
    job = {"item": next(iter(made)), "qty": None, "godown": next(iter(godowns))}

    @ui.refreshable
    def needs():
        if not job["qty"]:
            return
        for comp, need in production.requirements(made[job["item"]], job["qty"]):
            have = inv.on_hand(comp, godowns[job["godown"]])
            with ui.row().classes("k-nest items-center gap-4"):
                ui.label(names[comp]).classes("w-48")
                ui.label(f"needs {need:g}, {have:g} in {job['godown']}").classes("k-muted num")
                if have < need:
                    ui.label("Short").classes("k-chip k-still k-tone-neg")

    with ui.row().classes("items-end gap-3"):
        ui.select(list(made), label="Item", value=job["item"], on_change=lambda e: (job.update(item=e.value), needs.refresh())).classes("w-56")
        ui.number("Quantity", min=0, value=None, on_change=lambda e: (job.update(qty=e.value), needs.refresh())).classes("w-28")
        ui.select(list(godowns), label="Godown", value=job["godown"], on_change=lambda e: (job.update(godown=e.value), needs.refresh())) \
            .classes("w-40")
        batch = ui.input("Batch").classes("w-28")
        expiry = ui.input("Expiry").props("type=date").classes("w-40")
        date = ui.input("Date", value=today()).props("type=date").classes("w-40")
        primary("Make", "precision_manufacturing", lambda: attempt(
            lambda: production.manufacture(date.value, made[job["item"]], job["qty"], godowns[job["godown"]], batch.value or None,
                                           expiry.value or None),
            *done(lambda r: f"{acc.voucher_info(r[0])['label']} saved", "Manufacturing")))
    needs()
    voucher_rows(acc.daybook(vtype="Manufacturing", limit=8), open_voucher, "Nothing made yet.", show_amount=False)


def reorder_tab():
    rows = inv.reorder()
    if not rows:
        return empty("Everything is above its reorder level. Set reorder levels by clicking an item on the Items tab.", "task_alt")
    for item_id, name, unit, have, coming, level, _, suggest in rows:
        with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
            ui.label(name).classes("grow font-semibold")
            ui.label(f"{have:g} {unit} in stock, level {level:g}").classes("k-muted num")
            if coming:
                ui.label(f"{coming:g} on order").classes("k-chip k-tone-acc")
            if suggest:
                ui.label(f"Order {suggest:g}").classes("k-chip k-tone-warn")
                secondary("Purchase order", "add_shopping_cart",
                          lambda i=item_id, s=suggest: navigate("Orders", tab="Purchase orders", item=i, qty=s)).props("dense")


def price_lists_tab():
    lists = dict(inv.price_lists())
    with ui.row().classes("items-end gap-3"):
        name = ui.input("New price list").classes("w-48")
        primary("Add", "add", lambda: attempt(lambda: inv.add_price_list(name.value), *done("Price list added", "Price lists")))
    if not lists:
        return empty("Create a price list, add item prices, then give customers that list under Ledgers, Edit details.", "sell")
    items = item_names()
    chosen = {"list": next(iter(lists))}

    @ui.refreshable
    def body():
        rows = inv.prices(chosen["list"])
        if not rows:
            hint("No prices on this list yet.")
        for pid, item, since, rate, disc in rows:
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(item).classes("grow font-semibold")
                ui.label(f"from {since}").classes("k-muted num")
                ui.label(money(rate)).classes("w-28 text-right num")
                ui.label(f"{disc:g}% off" if disc else "").classes("w-24 text-right k-muted")
                icon_button("delete_outline", lambda p=pid: (inv.delete_price(p), body.refresh()), "Delete", danger=True)
        with ui.row().classes("items-end gap-3"):
            it = ui.select(list(items), label="Item", with_input=True).classes("w-48")
            rate = ui.number("Rate", min=0).classes("w-28")
            disc = ui.number("Disc %", min=0, max=100).classes("w-24")
            since = ui.input("From", value=today()).props("type=date").classes("w-40")
            primary("Set price", "sell", lambda: attempt(
                lambda: inv.set_price(chosen["list"], items.get(it.value), rate.value, disc.value or 0, since.value), then=body.refresh))

    ui.select(lists, value=chosen["list"], label="Price list", on_change=lambda e: (chosen.update(list=e.value), body.refresh())) \
        .classes("w-56")
    body()


@page("Stock", "inventory_2", "Books", "Items, godowns, batches, manufacturing, reorder levels and price lists")
def stock(tab="Items", new=False):
    with header("Stock"):
        primary("New item", "add", new_item_dialog)
    with card():
        with tabbed(list(TABS), tab):
            for name, render_tab in zip(TABS, (items_tab, godowns_tab, batches_tab, manufacturing_tab, reorder_tab, price_lists_tab)):
                with ui.tab_panel(name).classes("gap-3"):
                    render_tab()
    if new:
        new_item_dialog()
