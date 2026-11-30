from nicegui import ui

from ... import gst
from ...accounting import check_open, money, today
from ...db import q, run
from ...inventory import add_item, position, summary, update_item_tax
from ..components import header, table
from ..router import navigate, page


def tax_dialog(item_id):
    name, hsn, rate, uqc = q("SELECT name,hsn,gst_rate,uqc FROM stock_items WHERE id=?", item_id)[0]
    with ui.dialog() as dlg, ui.card().classes("k-card gap-3"):
        ui.label(name).classes("text-2xl font-extrabold")
        with ui.row().classes("items-end gap-3"):
            h = ui.input("HSN", value=hsn or "").props("outlined dense").classes("w-32")
            r = ui.select(list(gst.RATES), value=rate, label="GST rate %").props("outlined dense clearable").classes("w-32")
            u = ui.select(list(gst.UQCS), value=uqc, label="GST unit").props("outlined dense clearable").classes("w-28")

        def save():
            try:
                update_item_tax(item_id, h.value, r.value, u.value)
            except ValueError as e:
                return ui.notify(str(e), type="negative")
            dlg.close()
            navigate("Stock")

        with ui.row().classes("gap-2"):
            ui.button("Save", icon="check", on_click=save).props("unelevated no-caps rounded")
            ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
    dlg.open()


@page("Stock", "inventory_2")
def stock():
    header("Stock", "Items, movements, valuation and cost of goods sold")
    with ui.card().classes("k-card w-full"):
        with ui.row().classes("items-end gap-3"):
            n = ui.input("Item").props("outlined dense").classes("w-48")
            u = ui.input("Unit", value="pcs").props("outlined dense").classes("w-24")
            oq = ui.number("Opening qty", value=0).props("outlined dense").classes("w-32")
            orate = ui.number("Opening rate", value=0).props("outlined dense").classes("w-32")
            hsn = ui.input("HSN").props("outlined dense").classes("w-28")
            gst_rate = ui.select(list(gst.RATES), label="GST rate %").props("outlined dense clearable").classes("w-32")
            uqc = ui.select(list(gst.UQCS), value="NOS", label="GST unit").props("outlined dense").classes("w-28")

            def new_item():
                try:
                    add_item(n.value, u.value, oq.value, orate.value, hsn.value, gst_rate.value, uqc.value)
                except ValueError as e:
                    return ui.notify(str(e), type="negative")
                navigate("Stock")

            ui.button("Add item", icon="add", on_click=new_item).props("unelevated no-caps rounded")
        items = {r[1]: r[0] for r in q("SELECT id,name FROM stock_items")}
        if items:
            ui.separator()
            with ui.row().classes("items-end gap-3"):
                it = ui.select(list(items), label="Item").props("outlined dense").classes("w-48")
                direction = ui.toggle(["In", "Out"], value="In")
                qty = ui.number("Quantity", min=0).props("outlined dense").classes("w-32")
                rate = ui.number("Rate", min=0).props("outlined dense").classes("w-32")

                def move():
                    if not it.value or not qty.value:
                        return ui.notify("Choose an item and quantity", type="negative")
                    if direction.value == "Out" and qty.value > position(items[it.value])[0]:
                        return ui.notify(f"Only {position(items[it.value])[0]:g} of {it.value} in stock", type="negative")
                    try:
                        check_open(today())
                    except ValueError as e:
                        return ui.notify(str(e), type="negative")
                    run("INSERT INTO stock_moves(item_id,date,qty,rate) VALUES(?,?,?,?)", items[it.value],
                        today(), qty.value if direction.value == "In" else -qty.value, rate.value or 0)
                    navigate("Stock")

                ui.button("Record movement", icon="swap_vert", on_click=move).props("unelevated no-caps rounded")
    hsns = {r[0]: (r[1], r[2]) for r in q("SELECT id,hsn,gst_rate FROM stock_items")}
    rows = [{"Item": nm, "HSN": hsns[iid][0] or "", "GST": f"{hsns[iid][1]:g}%" if hsns[iid][1] is not None else "",
             "Quantity": f"{left:g} {unit}", "Avg cost": money(avg), "Value": money(value), "Sold": f"{sold:g}",
             "Sales": money(sales), "Cost of sales": money(cost), "Margin": money(sales - cost), "_id": iid}
            for iid, nm, unit, left, avg, value, sold, sales, cost in summary()]
    with ui.card().classes("k-card w-full"):
        ui.label("Stock summary").classes("text-lg font-bold")
        ui.label("Cost of sales uses the weighted average cost of each item. Click an item to set its HSN and GST rate.") \
            .classes("k-muted text-sm")
        grid = table(["Item", "HSN", "GST", "Quantity", "Avg cost", "Value", "Sold", "Sales", "Cost of sales", "Margin"], rows) \
            .classes("cursor-pointer")
        grid.on("rowClick", lambda e: tax_dialog(e.args[1]["_id"]), [[], ["_id"], None])
