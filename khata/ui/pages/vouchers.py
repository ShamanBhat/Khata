import datetime as dt

from nicegui import ui

from ...accounting import ledger_map, money, post_voucher
from ...db import VOUCHER_TYPES, q
from ...inventory import position
from ..components import header
from ..router import navigate, page


@page("Vouchers", "edit_note")
def vouchers():
    names = list(ledger_map())
    stock_ids = {r[1]: r[0] for r in q("SELECT id,name FROM stock_items ORDER BY name")}
    new_line = lambda: {"side": "Dr", "ledger": None, "amount": None}
    new_item = lambda: {"item": None, "qty": None, "rate": None}
    lines, items = [new_line(), {**new_line(), "side": "Cr"}], [new_item()]
    header("New voucher", "Debits must equal credits")
    with ui.card().classes("k-card w-full gap-4"):
        with ui.row().classes("items-end gap-4"):
            vtype = ui.select(VOUCHER_TYPES, value="Payment", label="Type").props("outlined dense").classes("w-44")
            date = ui.input("Date", value=dt.date.today().isoformat()).props("type=date outlined dense").classes("w-48")

        @ui.refreshable
        def line_ui():
            for ln in lines:
                with ui.row().classes("items-center gap-3"):
                    ui.toggle(["Dr", "Cr"]).bind_value(ln, "side").props("no-caps")
                    ui.select(names, label="Ledger", with_input=True).bind_value(ln, "ledger").props("outlined dense").classes("w-80")
                    ui.number("Amount", format="%.2f", min=0).bind_value(ln, "amount").props("outlined dense").classes("w-44")
                    ui.button(icon="close", on_click=lambda l=ln: (lines.remove(l), line_ui.refresh())).props("flat round dense")

        line_ui()
        ui.button("Add line", icon="add", on_click=lambda: (lines.append(new_line()), line_ui.refresh())).props("flat no-caps")

        items_box = ui.column().classes("w-full gap-2")
        with items_box:
            ui.separator()
            ui.label("Stock items").classes("font-bold")
            if not stock_ids:
                ui.label("Add items on the Stock page to link them to Sales and Purchase vouchers.").classes("k-muted")

            @ui.refreshable
            def item_ui():
                for it in items if stock_ids else []:
                    with ui.row().classes("items-center gap-3"):
                        ui.select(list(stock_ids), label="Item").bind_value(it, "item").props("outlined dense").classes("w-56")
                        ui.number("Quantity", min=0).bind_value(it, "qty").props("outlined dense").classes("w-32")
                        ui.number("Rate", min=0).bind_value(it, "rate").props("outlined dense").classes("w-32")
                        ui.button(icon="close", on_click=lambda i=it: (items.remove(i), item_ui.refresh())).props("flat round dense")

            def fill_amounts():
                total = round(sum((i["qty"] or 0) * (i["rate"] or 0) for i in items), 2)
                for ln in lines:
                    ln["amount"] = total
                line_ui.refresh()
                ui.notify(f"Amounts set to {money(total)}")

            item_ui()
            if stock_ids:
                with ui.row().classes("gap-2"):
                    ui.button("Add item", icon="add", on_click=lambda: (items.append(new_item()), item_ui.refresh())).props("flat no-caps")
                    ui.button("Fill amounts from items", icon="calculate", on_click=fill_amounts).props("flat no-caps")
        items_box.bind_visibility_from(vtype, "value", backward=lambda v: v in ("Sales", "Purchase"))
        narration = ui.input("Narration").props("outlined dense").classes("w-full max-w-2xl")

        def save():
            used = [l for l in lines if l["ledger"] and l["amount"]]
            dr = round(sum(l["amount"] for l in used if l["side"] == "Dr"), 2)
            cr = round(sum(l["amount"] for l in used if l["side"] == "Cr"), 2)
            if len(used) < 2:
                return ui.notify("Add at least two lines with a ledger and amount", type="negative")
            if dr != cr:
                return ui.notify(f"Debit {money(dr)} and credit {money(cr)} must match", type="negative")
            stock = []
            if vtype.value in ("Sales", "Purchase"):
                need = {}
                for it in items:
                    if it["item"] and it["qty"]:
                        iid = stock_ids[it["item"]]
                        need[iid] = need.get(iid, 0) + it["qty"]
                        stock.append((iid, -it["qty"] if vtype.value == "Sales" else it["qty"], it["rate"] or 0))
                if vtype.value == "Sales":
                    for iid, n in need.items():
                        have = position(iid)[0]
                        if n > have:
                            nm = next(k for k, v in stock_ids.items() if v == iid)
                            return ui.notify(f"Only {have:g} of {nm} in stock", type="negative")
            lm = ledger_map()
            try:
                _, num = post_voucher(date.value, vtype.value, narration.value,
                                      [(lm[l["ledger"]], l["amount"] if l["side"] == "Dr" else -l["amount"]) for l in used], stock)
            except ValueError as e:
                return ui.notify(str(e), type="negative")
            ui.notify(f"{vtype.value} #{num} saved", type="positive")
            navigate("Day book")

        ui.button("Save voucher", icon="check", on_click=save).props("unelevated no-caps rounded").classes("mt-2 px-6")
