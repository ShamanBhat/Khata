import datetime as dt
import sqlite3

from nicegui import ui

from ...accounting import money
from ...db import q, run
from ...inventory import position
from ..components import header, table
from ..router import navigate, page


@page("Stock", "inventory_2")
def stock():
    header("Stock", "Items, movements and valuation")
    with ui.card().classes("k-card w-full"):
        with ui.row().classes("items-end gap-3"):
            n = ui.input("Item").props("outlined dense").classes("w-48")
            u = ui.input("Unit", value="pcs").props("outlined dense").classes("w-24")
            oq = ui.number("Opening qty", value=0).props("outlined dense").classes("w-32")
            orate = ui.number("Opening rate", value=0).props("outlined dense").classes("w-32")

            def add_item():
                if not n.value or not n.value.strip():
                    return ui.notify("Enter an item name", type="negative")
                try:
                    run("INSERT INTO stock_items(name,unit,opening_qty,opening_rate) VALUES(?,?,?,?)",
                        n.value.strip(), u.value, oq.value or 0, orate.value or 0)
                except sqlite3.IntegrityError:
                    return ui.notify("That item already exists", type="negative")
                navigate("Stock")

            ui.button("Add item", icon="add", on_click=add_item).props("unelevated no-caps rounded")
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
                    run("INSERT INTO stock_moves(item_id,date,qty,rate) VALUES(?,?,?,?)", items[it.value],
                        dt.date.today().isoformat(), qty.value if direction.value == "In" else -qty.value, rate.value or 0)
                    navigate("Stock")

                ui.button("Record movement", icon="swap_vert", on_click=move).props("unelevated no-caps rounded")
    rows = []
    for iid, nm, unit, oq_, or_ in q("SELECT * FROM stock_items"):
        ins = q("SELECT COALESCE(SUM(qty),0),COALESCE(SUM(qty*rate),0) FROM stock_moves WHERE item_id=? AND qty>0", iid)[0]
        outs = q("SELECT COALESCE(SUM(-qty),0) FROM stock_moves WHERE item_id=? AND qty<0", iid)[0][0]
        in_qty, in_val = ins[0] + oq_, ins[1] + oq_ * or_
        avg = in_val / in_qty if in_qty else 0
        left = in_qty - outs
        rows.append({"Item": nm, "Quantity": f"{left:g} {unit}", "Avg rate": money(avg), "Value": money(left * avg)})
    with ui.card().classes("k-card w-full"):
        ui.label("Stock summary").classes("text-lg font-bold")
        table(["Item", "Quantity", "Avg rate", "Value"], rows)
