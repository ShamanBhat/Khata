from nicegui import ui

from ... import gst, inventory as inv
from ...accounting import money
from ...db import q
from .. import stock_tabs
from ..components import header, table
from ..router import navigate, page

TABS = ("Items", "Godowns", "Batches", "Manufacturing", "Reorder", "Price lists")


def item_dialog(item_id):
    d = inv.item(item_id)
    with ui.dialog() as dlg, ui.card().classes("k-card w-[44rem] max-w-full gap-3"):
        ui.label(d["name"]).classes("text-2xl font-extrabold")
        with ui.row().classes("items-end gap-3"):
            hsn = ui.input("HSN", value=d["hsn"] or "").props("outlined dense").classes("w-32")
            rate = ui.select(list(gst.RATES), value=d["gst_rate"], label="GST rate %").props("outlined dense clearable").classes("w-32")
            uqc = ui.select(list(gst.UQCS), value=d["uqc"], label="GST unit").props("outlined dense clearable").classes("w-28")
            method = ui.select(inv.METHODS, value=d["costing"] or "avg", label="Valuation").props("outlined dense").classes("w-44")
        with ui.row().classes("items-end gap-3"):
            batches = ui.switch("Track batches and expiry", value=bool(d["batches"]))
            level = ui.number("Reorder level", value=d["reorder_level"], min=0).props("outlined dense").classes("w-36")
            minimum = ui.number("Minimum order", value=d["reorder_qty"], min=0).props("outlined dense").classes("w-36")

        def save():
            try:
                inv.update_item(item_id, hsn.value, rate.value, uqc.value, method.value, batches.value, level.value, minimum.value)
            except ValueError as e:
                return ui.notify(str(e), type="negative")
            dlg.close()
            navigate("Stock")

        with ui.row().classes("gap-2"):
            ui.button("Save", icon="check", on_click=save).props("unelevated no-caps rounded")
            ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
    dlg.open()


def items_tab():
    ui.label("New item").classes("font-bold")
    with ui.row().classes("items-end gap-3"):
        name = ui.input("Item").props("outlined dense").classes("w-48")
        unit = ui.input("Unit", value="pcs").props("outlined dense").classes("w-24")
        oq = ui.number("Opening qty", value=0).props("outlined dense").classes("w-32")
        orate = ui.number("Opening rate", value=0).props("outlined dense").classes("w-32")
        hsn = ui.input("HSN").props("outlined dense").classes("w-28")
        gst_rate = ui.select(list(gst.RATES), label="GST rate %").props("outlined dense clearable").classes("w-32")
        uqc = ui.select(list(gst.UQCS), value="NOS", label="GST unit").props("outlined dense").classes("w-28")
    with ui.row().classes("items-end gap-3"):
        method = ui.select(inv.METHODS, value="avg", label="Valuation").props("outlined dense").classes("w-44")
        batches = ui.switch("Track batches and expiry")
        level = ui.number("Reorder level", value=0, min=0).props("outlined dense").classes("w-36")
        minimum = ui.number("Minimum order", value=0, min=0).props("outlined dense").classes("w-36")

        def add():
            try:
                inv.add_item(name.value, unit.value, oq.value, orate.value, hsn.value, gst_rate.value, uqc.value, method.value,
                             batches.value, level.value, minimum.value)
            except ValueError as e:
                return ui.notify(str(e), type="negative")
            navigate("Stock")

        ui.button("Add item", icon="add", on_click=add).props("unelevated no-caps rounded")

    items = {n: i for i, n in q("SELECT id,name FROM stock_items ORDER BY name")}
    if items:
        ui.separator()
        ui.label("Stock count adjustment").classes("font-bold")
        godowns = {n: g for g, n in inv.godowns()}
        with ui.row().classes("items-end gap-3"):
            it = ui.select(list(items), label="Item", with_input=True).props("outlined dense").classes("w-48")
            where = ui.select(list(godowns), value=next(iter(godowns)), label="Godown").props("outlined dense").classes("w-40")
            direction = ui.toggle(["In", "Out"], value="In")
            qty = ui.number("Quantity", min=0).props("outlined dense").classes("w-28")
            rate = ui.number("Rate", min=0).props("outlined dense").classes("w-28")
            batch = ui.input("Batch").props("outlined dense").classes("w-28")
            expiry = ui.input("Expiry").props("type=date outlined dense").classes("w-40")

            def move():
                if not it.value or not qty.value:
                    return ui.notify("Choose an item and quantity", type="negative")
                try:
                    inv.manual_move(items[it.value], qty.value if direction.value == "In" else -qty.value, rate.value or 0,
                                    godowns[where.value], batch.value, expiry.value)
                except ValueError as e:
                    return ui.notify(str(e), type="negative")
                navigate("Stock")

            ui.button("Record", icon="swap_vert", on_click=move).props("unelevated no-caps rounded")
        ui.label("For found, damaged or counted stock. Use vouchers when stock is bought, sold, moved or made. "
                 "Leave the batch blank on the way out to take the earliest expiry first.").classes("k-muted text-sm")

    details = {r[0]: r[1:] for r in q("SELECT id,hsn,gst_rate,costing FROM stock_items")}
    rows = [{"Item": nm, "HSN": details[iid][0] or "", "GST": f"{details[iid][1]:g}%" if details[iid][1] is not None else "",
             "Valuation": inv.METHODS[details[iid][2] or "avg"], "Quantity": f"{left:g} {unit}", "Avg cost": money(avg),
             "Value": money(value), "Sold": f"{sold:g}", "Sales": money(sales), "Cost of sales": money(cost),
             "Margin": money(sales - cost), "_id": iid}
            for iid, nm, unit, left, avg, value, sold, sales, cost in inv.summary()]
    ui.separator()
    ui.label("Stock summary").classes("font-bold")
    ui.label("Click an item to change its HSN, GST, valuation method, batch tracking or reorder level.").classes("k-muted text-sm")
    grid = table(["Item", "HSN", "GST", "Valuation", "Quantity", "Avg cost", "Value", "Sold", "Sales", "Cost of sales", "Margin"], rows) \
        .classes("cursor-pointer")
    grid.on("rowClick", lambda e: item_dialog(e.args[1]["_id"]), [[], ["_id"], None])


@page("Stock", "inventory_2")
def stock(tab="Items"):
    header("Stock", "Items, godowns, batches, manufacturing, reorder levels and price lists")
    with ui.card().classes("k-card w-full"):
        with ui.tabs().props("no-caps active-color=primary indicator-color=primary align=left") as tabs:
            panes = {name: ui.tab(name) for name in TABS}
        with ui.tab_panels(tabs, value=panes[tab if tab in panes else "Items"]).classes("w-full"):
            for name, render in zip(TABS, (items_tab, stock_tabs.godowns_tab, stock_tabs.batches_tab,
                                           stock_tabs.manufacturing_tab, stock_tabs.reorder_tab, stock_tabs.price_lists_tab)):
                with ui.tab_panel(panes[name]).classes("gap-3"):
                    render()
