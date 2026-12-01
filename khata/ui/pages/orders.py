from nicegui import ui

from ... import accounting as acc, inventory as inv, orders
from ...common import money, today
from .. import stockrows
from ..components import (attempt, card, colhead, confirm, dialog, empty, footer, header, icon_button, primary, secondary,
                          tabbed)
from ..router import navigate, page
from ..theme import chip

TABS = {"Sales orders": "Sales Order", "Purchase orders": "Purchase Order", "Delivery notes": "Delivery Note"}
TAB_OF = {v: k for k, v in TABS.items()}
TONES = {"Open": "acc", "Part done": "warn", "Complete": "pos"}


def remove(vid, tab):
    confirm("This deletes it and its lines.",
            lambda: attempt(lambda: acc.delete_voucher(vid), "Deleted", lambda: navigate("Orders", tab=tab)))


def order_dialog(vtype, vid=None, item=None, qty=None):
    data = acc.load_voucher(vid) if vid else None
    who = orders.parties(vtype)
    ids = {i: n for n, i in who.items()}
    items = {n: i for i, n, *_ in inv.items()}
    names = {i: n for n, i in items.items()}
    rows = [{"id": lid, "item": names[iid], "qty": oq, "rate": rate, "discount": disc or None, "due": due or ""}
            for lid, iid, oq, rate, disc, due in data["order_lines"]] if data else \
        [{"id": None, "item": names.get(item), "qty": qty, "rate": None, "discount": None, "due": ""}]
    form = {"party": ids.get(data["party"]) if data else None, "date": data["date"] if data else today()}

    def priced(row, name):
        row["item"] = name
        party = who.get(form["party"])
        found = inv.price_for(party, items[name], form["date"]) if vtype == "Sales Order" and party and name else None
        if found:
            row["rate"], row["discount"] = found
        lines_ui.refresh()

    title = f"Edit {vtype} {data['ref']}" if data else f"New {vtype.lower()}"
    with dialog(title, "Items, quantities, rates and due dates", "60rem") as dlg:
        with ui.row().classes("items-end gap-3"):
            ui.select(list(who), label="Customer" if vtype == "Sales Order" else "Supplier", with_input=True) \
                .bind_value(form, "party").classes("w-64")
            ui.input("Date").bind_value(form, "date").props("type=date").classes("w-44")

        @ui.refreshable
        def lines_ui():
            for row in rows:
                with ui.row().classes("items-center gap-3"):
                    ui.select(list(items), label="Item", with_input=True, value=row["item"],
                              on_change=lambda e, r=row: priced(r, e.value)).classes("w-56")
                    ui.number("Quantity", min=0).bind_value(row, "qty").classes("w-28")
                    ui.number("Rate", min=0).bind_value(row, "rate").classes("w-28")
                    ui.number("Disc %", min=0, max=100).bind_value(row, "discount").classes("w-24")
                    ui.input("Due").bind_value(row, "due").props("type=date").classes("w-40")
                    icon_button("close", lambda r=row: (rows.remove(r), lines_ui.refresh()), "Remove item")
            secondary("Add item", "add", lambda: (rows.append({"id": None, "item": None, "qty": None, "rate": None,
                                                               "discount": None, "due": ""}), lines_ui.refresh()))

        lines_ui()
        narration = ui.input("Narration", value=data["narration"] if data else "").classes("w-full")

        def save():
            lines = [(r["id"], items[r["item"]], r["qty"], r["rate"] or 0, r["discount"] or 0, r["due"] or None)
                     for r in rows if r["item"] and r["qty"]]
            attempt(lambda: orders.post_order(form["date"], vtype, who.get(form["party"]), lines, narration.value, voucher_id=vid),
                    f"{vtype} saved", lambda: (dlg.close(), navigate("Orders", tab=TAB_OF[vtype])))

        footer(dlg, save)


def delivery_dialog(vid=None, order=None):
    data = acc.load_voucher(vid) if vid else None
    who = orders.parties("Sales Order")
    ids = {i: n for n, i in who.items()}
    if data:
        party, rows = data["party"], stockrows.from_moves(data["stock"])
    elif order:
        party = acc.voucher_info(order)["party"]
        rows = [stockrows.new_row(item=name, qty=left, rate=rate, discount=disc or None, order_line=lid)
                for lid, _, name, _, _, rate, disc, _, _, left in orders.order_lines(order) if left]
    else:
        party, rows = None, [stockrows.new_row()]
    form = {"party": ids.get(party), "date": data["date"] if data else today()}

    def price(item_id):
        return inv.price_for(who[form["party"]], item_id, form["date"]) if form["party"] else None

    title = f"Edit Delivery Note {data['ref']}" if data else "New delivery note"
    with dialog(title, "Stock goes out to the customer now and is invoiced later", "64rem") as dlg:
        with ui.row().classes("items-end gap-3"):
            ui.select(list(who), label="Customer", with_input=True).bind_value(form, "party").classes("w-64")
            ui.input("Date").bind_value(form, "date").props("type=date").classes("w-44")
        stockrows.stock_rows(rows, lambda: False, price, vid=vid)
        narration = ui.input("Narration", value=data["narration"] if data else "").classes("w-full")

        def save():
            attempt(lambda: orders.post_delivery(form["date"], who.get(form["party"]), stockrows.to_moves(rows, -1), narration.value,
                                                 voucher_id=vid),
                    "Delivery note saved", lambda: (dlg.close(), navigate("Orders", tab="Delivery notes")))

        footer(dlg, save)


def orders_tab(vtype):
    tab = TAB_OF[vtype]
    rows = orders.orders(vtype)
    if not rows:
        return empty(f"No {vtype.lower()}s yet.", "assignment", (f"New {vtype.lower()}", "add", lambda: order_dialog(vtype)))
    colhead(("Date", "w-24"), ("Order", "w-36"), ("Party", "grow"), ("Status", "w-24"), ("Pending", "w-56 text-right"), ("", "w-64"))
    for vid, date, ref, party, value, pending, status in rows:
        with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
            ui.label(date).classes("w-24 k-muted num")
            with ui.element("div").classes("w-36"):
                ui.label(f"{vtype} {ref}").classes(chip(vtype))
            ui.label(party or "").classes("grow min-w-0 ellipsis")
            with ui.element("div").classes("w-24"):
                ui.label(status).classes(f"k-chip k-tone-{TONES[status]}")
            ui.label(f"{money(pending)} of {money(value)}" if status != "Complete" else money(value)).classes("w-56 text-right num")
            with ui.row().classes("w-64 justify-end items-center gap-1 no-wrap"):
                if status != "Complete":
                    if vtype == "Sales Order":
                        secondary("Deliver", "local_shipping", lambda v=vid: delivery_dialog(order=v)).props("dense")
                        secondary("Invoice", "receipt", lambda v=vid: navigate("Vouchers", from_order=v)).props("dense")
                    else:
                        secondary("Receive", "inventory", lambda v=vid: navigate("Vouchers", from_order=v)).props("dense")
                icon_button("edit", lambda v=vid: order_dialog(vtype, v), "Edit")
                icon_button("delete_outline", lambda v=vid: remove(v, tab), "Delete", danger=True)


def deliveries_tab():
    rows = orders.deliveries()
    if not rows:
        return empty("No delivery notes yet. Deliver against a sales order, or create one here.", "local_shipping",
                     ("New delivery note", "add", lambda: delivery_dialog()))
    colhead(("Date", "w-24"), ("Note", "w-36"), ("Customer", "grow"), ("Billing", "w-40"), ("Value", "w-32 text-right"), ("", "w-44"))
    for vid, date, ref, party, value, billed in rows:
        with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
            ui.label(date).classes("w-24 k-muted num")
            with ui.element("div").classes("w-36"):
                ui.label(f"Delivery Note {ref}").classes(chip("Delivery Note"))
            ui.label(party or "").classes("grow min-w-0 ellipsis")
            with ui.element("div").classes("w-40"):
                ui.label(f"Billed by {billed}" if billed else "Not billed").classes(f"k-chip k-tone-{'pos' if billed else 'warn'}")
            ui.label(money(value or 0)).classes("w-32 text-right num")
            with ui.row().classes("w-44 justify-end items-center gap-1 no-wrap"):
                if not billed:
                    secondary("Invoice", "receipt", lambda v=vid: navigate("Vouchers", from_delivery=v)).props("dense")
                    icon_button("edit", lambda v=vid: delivery_dialog(v), "Edit")
                icon_button("delete_outline", lambda v=vid: remove(v, "Delivery notes"), "Delete", danger=True)


@page("Orders", "assignment", "Transactions", "Sales and purchase orders, deliveries against them, and invoicing")
def orders_page(vid=None, tab="Sales orders", item=None, qty=None, new=False):
    if vid:
        tab = TAB_OF.get(acc.voucher_info(vid)["type"], tab)
    tab = tab if tab in TABS else "Sales orders"

    def create(name):
        delivery_dialog() if TABS[name] == "Delivery Note" else order_dialog(TABS[name])

    with header("Orders"):
        with primary("New", "add"):
            with ui.menu():
                for name, vtype in TABS.items():
                    ui.menu_item(vtype, on_click=lambda n=name: create(n))
    with card():
        with tabbed(list(TABS), tab):
            for name, vtype in TABS.items():
                with ui.tab_panel(name).classes("gap-2"):
                    deliveries_tab() if vtype == "Delivery Note" else orders_tab(vtype)
    if vid:
        delivery_dialog(vid) if TABS[tab] == "Delivery Note" else order_dialog(TABS[tab], vid)
    elif item:
        order_dialog("Purchase Order", item=item, qty=qty)
    elif new:
        create(tab)
