import datetime as dt

from nicegui import ui

from ...accounting import ledger_map, money
from ...db import VOUCHER_TYPES, conn, q
from ..components import header
from ..router import navigate, page


@page("Vouchers", "edit_note")
def vouchers():
    names = list(ledger_map())
    new_line = lambda: {"side": "Dr", "ledger": None, "amount": None}
    lines = [new_line(), {**new_line(), "side": "Cr"}]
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
        narration = ui.input("Narration").props("outlined dense").classes("w-full max-w-2xl")

        def save():
            used = [l for l in lines if l["ledger"] and l["amount"]]
            dr = round(sum(l["amount"] for l in used if l["side"] == "Dr"), 2)
            cr = round(sum(l["amount"] for l in used if l["side"] == "Cr"), 2)
            if len(used) < 2:
                return ui.notify("Add at least two lines with a ledger and amount", type="negative")
            if dr != cr:
                return ui.notify(f"Debit {money(dr)} and credit {money(cr)} must match", type="negative")
            lm = ledger_map()
            num = q("SELECT COUNT(*)+1 FROM vouchers WHERE type=?", vtype.value)[0][0]
            cur = conn.execute("INSERT INTO vouchers(date,type,number,narration) VALUES(?,?,?,?)",
                               (date.value, vtype.value, num, narration.value))
            for l in used:
                amt = l["amount"] if l["side"] == "Dr" else -l["amount"]
                conn.execute("INSERT INTO entries(voucher_id,ledger_id,amount) VALUES(?,?,?)", (cur.lastrowid, lm[l["ledger"]], amt))
            conn.commit()
            ui.notify(f"{vtype.value} #{num} saved", type="positive")
            navigate("Day book")

        ui.button("Save voucher", icon="check", on_click=save).props("unelevated no-caps rounded").classes("mt-2 px-6")
