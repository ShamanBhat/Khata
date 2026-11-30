from nicegui import ui

from ... import accounting as acc, inventory as inv, orders
from ...db import GROUPS, q
from .. import stockrows
from ..components import header
from ..router import navigate, page
from ..theme import chip

TABS = {"Sales orders": "Sales Order", "Purchase orders": "Purchase Order", "Delivery notes": "Delivery Note"}
TAB_OF = {v: k for k, v in TABS.items()}
TONES = {"Open": "acc", "Part done": "neg", "Complete": "pos"}


def parties(vtype):
    groups = ("Sundry Creditors",) if vtype == "Purchase Order" else ("Sundry Debtors",)
    rows = q("SELECT id,name,grp FROM ledgers ORDER BY name")
    preferred = {n: i for i, n, g in rows if g in groups}
    return preferred or {n: i for i, n, g in rows if GROUPS[g] in ("A", "L")}


def remove(vid, tab):
    try:
        acc.delete_voucher(vid)
    except ValueError as e:
        return ui.notify(str(e), type="negative")
    ui.notify("Deleted")
    navigate("Orders", tab=tab)


def order_dialog(vtype, vid=None, item=None, qty=None):
    data = acc.load_voucher(vid) if vid else None
    who = parties(vtype)
    ids = {i: n for n, i in who.items()}
    items = {n: i for i, n in q("SELECT id,name FROM stock_items ORDER BY name")}
    names = {i: n for n, i in items.items()}
    rows = [{"id": lid, "item": names[iid], "qty": oq, "rate": rate, "discount": disc or None, "due": due or ""}
            for lid, iid, oq, rate, disc, due in data["order_lines"]] if data else \
        [{"id": None, "item": names.get(item), "qty": qty, "rate": None, "discount": None, "due": ""}]
    form = {"party": ids.get(data["party"]) if data else None, "date": data["date"] if data else acc.today()}

    def priced(row, name):
        row["item"] = name
        party = who.get(form["party"])
        found = inv.price_for(party, items[name], form["date"]) if vtype == "Sales Order" and party and name else None
        if found:
            row["rate"], row["discount"] = found
        lines_ui.refresh()

    with ui.dialog() as dlg, ui.card().classes("k-card w-[60rem] max-w-full gap-3"):
        ui.label(f"Edit {vtype} {data['ref']}" if data else f"New {vtype.lower()}").classes("text-2xl font-extrabold")
        with ui.row().classes("items-end gap-3"):
            ui.select(list(who), label="Customer" if vtype == "Sales Order" else "Supplier", with_input=True) \
                .bind_value(form, "party").props("outlined dense").classes("w-64")
            ui.input("Date").bind_value(form, "date").props("type=date outlined dense").classes("w-44")

        @ui.refreshable
        def lines_ui():
            for row in rows:
                with ui.row().classes("items-center gap-3"):
                    ui.select(list(items), label="Item", with_input=True, value=row["item"],
                              on_change=lambda e, r=row: priced(r, e.value)).props("outlined dense").classes("w-56")
                    ui.number("Quantity", min=0).bind_value(row, "qty").props("outlined dense").classes("w-28")
                    ui.number("Rate", min=0).bind_value(row, "rate").props("outlined dense").classes("w-28")
                    ui.number("Disc %", min=0, max=100).bind_value(row, "discount").props("outlined dense").classes("w-24")
                    ui.input("Due").bind_value(row, "due").props("type=date outlined dense").classes("w-40")
                    ui.button(icon="close", on_click=lambda r=row: (rows.remove(r), lines_ui.refresh())).props("flat round dense")
            ui.button("Add item", icon="add", on_click=lambda: (rows.append({"id": None, "item": None, "qty": None, "rate": None,
                                                                            "discount": None, "due": ""}), lines_ui.refresh())) \
                .props("flat no-caps")

        lines_ui()
        narration = ui.input("Narration", value=data["narration"] if data else "").props("outlined dense").classes("w-full")

        def save():
            lines = [(r["id"], items[r["item"]], r["qty"], r["rate"] or 0, r["discount"] or 0, r["due"] or None)
                     for r in rows if r["item"] and r["qty"]]
            try:
                orders.post_order(form["date"], vtype, who.get(form["party"]), lines, narration.value, voucher_id=vid)
            except ValueError as e:
                return ui.notify(str(e), type="negative")
            dlg.close()
            ui.notify(f"{vtype} saved", type="positive")
            navigate("Orders", tab=TAB_OF[vtype])

        with ui.row().classes("gap-2"):
            ui.button("Save", icon="check", on_click=save).props("unelevated no-caps rounded")
            ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
    dlg.open()


def delivery_dialog(vid=None, order=None):
    data = acc.load_voucher(vid) if vid else None
    who = parties("Sales Order")
    ids = {i: n for n, i in who.items()}
    if data:
        party, rows = data["party"], stockrows.from_moves(data["stock"])
    elif order:
        party = q("SELECT party_id FROM vouchers WHERE id=?", order)[0][0]
        rows = [stockrows.new_row(item=name, qty=left, rate=rate, discount=disc or None, order_line=lid)
                for lid, _, name, _, _, rate, disc, _, _, left in orders.order_lines(order) if left]
    else:
        party, rows = None, [stockrows.new_row()]
    form = {"party": ids.get(party), "date": data["date"] if data else acc.today()}

    def price(item_id):
        return inv.price_for(who[form["party"]], item_id, form["date"]) if form["party"] else None

    with ui.dialog() as dlg, ui.card().classes("k-card w-[64rem] max-w-full gap-3"):
        ui.label(f"Edit Delivery Note {data['ref']}" if data else "New delivery note").classes("text-2xl font-extrabold")
        with ui.row().classes("items-end gap-3"):
            ui.select(list(who), label="Customer", with_input=True).bind_value(form, "party").props("outlined dense").classes("w-64")
            ui.input("Date").bind_value(form, "date").props("type=date outlined dense").classes("w-44")
        stockrows.stock_rows(rows, lambda: False, price, vid=vid)
        narration = ui.input("Narration", value=data["narration"] if data else "").props("outlined dense").classes("w-full")

        def save():
            try:
                orders.post_delivery(form["date"], who.get(form["party"]), stockrows.to_moves(rows, -1), narration.value, voucher_id=vid)
            except ValueError as e:
                return ui.notify(str(e), type="negative")
            dlg.close()
            ui.notify("Delivery note saved", type="positive")
            navigate("Orders", tab="Delivery notes")

        with ui.row().classes("gap-2"):
            ui.button("Save", icon="check", on_click=save).props("unelevated no-caps rounded")
            ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
    dlg.open()


def orders_tab(vtype):
    tab = TAB_OF[vtype]
    ui.button(f"New {vtype.lower()}", icon="add", on_click=lambda: order_dialog(vtype)).props("unelevated no-caps rounded")
    rows = orders.orders(vtype)
    if not rows:
        ui.label(f"No {vtype.lower()}s yet.").classes("k-muted")
    for vid, date, ref, party, value, pending, status in rows:
        with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
            ui.label(date).classes("w-24 k-muted num")
            ui.label(f"{vtype} {ref}").classes(chip(vtype))
            ui.label(party or "").classes("grow")
            ui.label(status).classes(f"k-chip k-tone-{TONES[status]}")
            ui.label(f"{acc.money(pending)} of {acc.money(value)} pending" if status != "Complete" else acc.money(value)) \
                .classes("w-60 text-right num")
            if status != "Complete":
                if vtype == "Sales Order":
                    ui.button("Deliver", icon="local_shipping", on_click=lambda v=vid: delivery_dialog(order=v)).props("flat no-caps dense")
                    ui.button("Invoice", icon="receipt", on_click=lambda v=vid: navigate("Vouchers", from_order=v)).props("flat no-caps dense")
                else:
                    ui.button("Receive", icon="inventory", on_click=lambda v=vid: navigate("Vouchers", from_order=v)).props("flat no-caps dense")
            ui.button(icon="edit", on_click=lambda v=vid: order_dialog(vtype, v)).props("flat round dense")
            ui.button(icon="delete_outline", on_click=lambda v=vid: remove(v, tab)).props("flat round dense color=negative")


def deliveries_tab():
    ui.button("New delivery note", icon="add", on_click=lambda: delivery_dialog()).props("unelevated no-caps rounded")
    rows = orders.deliveries()
    if not rows:
        ui.label("No delivery notes yet. Deliver against a sales order, or create one here.").classes("k-muted")
    for vid, date, ref, party, value, billed in rows:
        with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
            ui.label(date).classes("w-24 k-muted num")
            ui.label(f"Delivery Note {ref}").classes(chip("Delivery Note"))
            ui.label(party or "").classes("grow")
            ui.label(f"Billed by {billed}" if billed else "Not billed").classes(f"k-chip k-tone-{'pos' if billed else 'neg'}")
            ui.label(acc.money(value or 0)).classes("w-32 text-right num")
            if not billed:
                ui.button("Invoice", icon="receipt", on_click=lambda v=vid: navigate("Vouchers", from_delivery=v)).props("flat no-caps dense")
                ui.button(icon="edit", on_click=lambda v=vid: delivery_dialog(v)).props("flat round dense")
            ui.button(icon="delete_outline", on_click=lambda v=vid: remove(v, "Delivery notes")).props("flat round dense color=negative")


@page("Orders", "assignment")
def orders_page(vid=None, tab="Sales orders", item=None, qty=None):
    header("Orders", "Sales and purchase orders, and delivery notes")
    with ui.card().classes("k-card w-full"):
        with ui.tabs().props("no-caps active-color=primary indicator-color=primary align=left") as tabs:
            panes = {name: ui.tab(name) for name in TABS}
        if vid:
            tab = TAB_OF.get(q("SELECT type FROM vouchers WHERE id=?", vid)[0][0], tab)
        with ui.tab_panels(tabs, value=panes[tab]).classes("w-full"):
            for name, vtype in TABS.items():
                with ui.tab_panel(panes[name]).classes("gap-3"):
                    deliveries_tab() if vtype == "Delivery Note" else orders_tab(vtype)
    if vid:
        delivery_dialog(vid) if TABS[tab] == "Delivery Note" else order_dialog(TABS[tab], vid)
    elif item:
        order_dialog("Purchase Order", item=item, qty=qty)
