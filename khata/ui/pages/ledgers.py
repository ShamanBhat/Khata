import sqlite3

from nicegui import ui

from ...accounting import balances, drcr, money
from ...db import GROUPS, q, run
from ..components import header, table
from ..router import navigate, page


def statement(lid):
    name, opening = q("SELECT name,opening FROM ledgers WHERE id=?", lid)[0]
    rows = q("""SELECT v.date,v.type||' #'||v.number,e.amount FROM entries e JOIN vouchers v ON v.id=e.voucher_id
                WHERE e.ledger_id=? ORDER BY v.date,v.id""", lid)
    run_bal, out = opening, [{"Date": "", "Particulars": "Opening balance", "Debit": "", "Credit": "", "Balance": drcr(opening)}]
    for d, p, a in rows:
        run_bal += a
        out.append({"Date": d, "Particulars": p, "Debit": money(a) if a > 0 else "",
                    "Credit": money(-a) if a < 0 else "", "Balance": drcr(run_bal)})
    with ui.dialog() as dlg, ui.card().classes("k-card w-[48rem] max-w-full"):
        ui.label(name).classes("text-2xl font-extrabold")
        table(["Date", "Particulars", "Debit", "Credit", "Balance"], out)
        ui.button("Close", on_click=dlg.close).props("flat no-caps")
    dlg.open()


@page("Ledgers", "account_balance")
def ledgers():
    header("Ledgers", "Accounts grouped the way Tally does")
    with ui.card().classes("k-card w-full"):
        with ui.row().classes("items-end gap-3"):
            name = ui.input("Name").props("outlined dense").classes("w-56")
            grp = ui.select(list(GROUPS), label="Group", value="Sundry Debtors").props("outlined dense").classes("w-56")
            opening = ui.number("Opening balance", value=0, format="%.2f").props("outlined dense").classes("w-44")
            side = ui.toggle(["Dr", "Cr"], value="Dr")

            def add():
                if not name.value or not name.value.strip():
                    return ui.notify("Enter a ledger name", type="negative")
                try:
                    run("INSERT INTO ledgers(name,grp,opening) VALUES(?,?,?)",
                        name.value.strip(), grp.value, (opening.value or 0) * (1 if side.value == "Dr" else -1))
                except sqlite3.IntegrityError:
                    return ui.notify("A ledger with that name already exists", type="negative")
                navigate("Ledgers")

            ui.button("Create ledger", icon="add", on_click=add).props("unelevated no-caps rounded")
    with ui.card().classes("k-card w-full"):
        for lid, nm, g, bal in balances():
            with ui.row().classes("k-row w-full items-center no-wrap gap-4 cursor-pointer").on("click", lambda i=lid: statement(i)):
                ui.label(nm[:1].upper()).classes("k-icon font-bold").style("background:#e8e1ff;color:#5136d6")
                ui.label(nm).classes("w-48 font-semibold")
                ui.label(g).classes("grow k-muted")
                ui.label(drcr(bal)).classes("w-40 text-right num font-semibold")
