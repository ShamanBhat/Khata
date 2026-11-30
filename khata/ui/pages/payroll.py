import datetime as dt
import re

from nicegui import ui

from ... import salary
from ...accounting import money
from ...db import q, run
from ..components import header
from ..router import navigate, page


def pay_dialog(rid, net):
    banks = {r[1]: r[0] for r in q("SELECT id,name FROM ledgers WHERE grp IN ('Cash-in-Hand','Bank Accounts') ORDER BY name")}
    if not banks:
        return ui.notify("Create a cash or bank ledger first", type="negative")
    with ui.dialog() as dlg, ui.card().classes("k-card gap-3"):
        ui.label(f"Pay {money(net)}").classes("text-xl font-extrabold")
        src = ui.select(list(banks), value=list(banks)[0], label="Pay from").props("outlined dense").classes("w-64")

        def go():
            try:
                salary.pay_run(rid, banks[src.value])
            except ValueError as e:
                return ui.notify(str(e), type="negative")
            dlg.close()
            ui.notify("Salary payment recorded", type="positive")
            navigate("Payroll")

        with ui.row():
            ui.button("Pay", on_click=go).props("unelevated no-caps rounded")
            ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
    dlg.open()


@page("Payroll", "payments")
def payroll():
    header("Payroll", "Employees, monthly salary run and payment")
    with ui.card().classes("k-card w-full gap-3"):
        ui.label("Add employee").classes("text-lg font-bold")
        with ui.row().classes("items-end gap-3"):
            name = ui.input("Name").props("outlined dense").classes("w-48")
            basic = ui.number("Basic", value=0, min=0).props("outlined dense").classes("w-32")
            hra = ui.number("HRA", value=0, min=0).props("outlined dense").classes("w-28")
            allow = ui.number("Allowances", value=0, min=0).props("outlined dense").classes("w-32")
            tds = ui.number("TDS %", value=0, min=0, max=100).props("outlined dense").classes("w-24")
            pan = ui.input("PAN").props("outlined dense").classes("w-36")
            pf = ui.switch("PF on basic", value=True)

            def add():
                if not name.value or not name.value.strip():
                    return ui.notify("Enter the employee's name", type="negative")
                pan_no = (pan.value or "").strip().upper() or None
                if pan_no and not re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", pan_no):
                    return ui.notify("A PAN has 5 letters, 4 digits and a letter", type="negative")
                run("INSERT INTO employees(name,basic,hra,allowance,pf,tds_pct,pan) VALUES(?,?,?,?,?,?,?)", name.value.strip(),
                    basic.value or 0, hra.value or 0, allow.value or 0, int(pf.value), tds.value or 0, pan_no)
                navigate("Payroll")

            ui.button("Add", icon="add", on_click=add).props("unelevated no-caps rounded")
    emps = q("SELECT id,name,basic,hra,allowance,pf,tds_pct FROM employees ORDER BY name")
    with ui.card().classes("k-card w-full"):
        ui.label("Monthly pay").classes("text-lg font-bold")
        if not emps:
            ui.label("No employees yet. Add one above to calculate salaries.").classes("k-muted")
        tot = 0
        for e in emps:
            c = salary.compute(e)
            tot += c["net"]
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(e[1][:1].upper()).classes("k-icon k-tone-acc font-bold")
                ui.label(e[1]).classes("grow font-semibold")
                for label, key in (("Gross", "gross"), ("PF", "pf"), ("TDS", "tds")):
                    ui.label(f"{label} {money(c[key])}").classes("k-muted num w-36 text-right")
                ui.label(money(c["net"])).classes("w-32 text-right font-bold num")
                ui.button(icon="delete_outline", on_click=lambda i=e[0]: (run("DELETE FROM employees WHERE id=?", i), navigate("Payroll"))).props("flat round dense color=negative")
        if emps:
            ui.label(f"Net payable per month: {money(tot)}").classes("font-bold text-right w-full pt-2")
            with ui.row().classes("items-end gap-3 pt-2"):
                month = ui.input("Month", value=dt.date.today().strftime("%Y-%m")).props("type=month outlined dense").classes("w-44")

                def post():
                    try:
                        salary.post_run(month.value)
                    except ValueError as e:
                        return ui.notify(str(e), type="negative")
                    ui.notify(f"Payroll for {month.value} posted", type="positive")
                    navigate("Payroll")

                ui.button("Post payroll", icon="task_alt", on_click=post).props("unelevated no-caps rounded")
    runs = q("SELECT id,month,gross,net,paid_voucher_id FROM payroll_runs ORDER BY month DESC")
    with ui.card().classes("k-card w-full"):
        ui.label("Payroll history").classes("text-lg font-bold")
        if not runs:
            ui.label("Posted payrolls will appear here.").classes("k-muted")
        for rid, m, gross, net, paid in runs:
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(m).classes("w-28 font-semibold num")
                ui.label("Paid" if paid else "Unpaid").classes(f"k-chip {'k-Receipt' if paid else 'k-Purchase'}")
                ui.label(f"Gross {money(gross)}").classes("grow k-muted num")
                ui.label(money(net)).classes("w-32 text-right font-bold num")
                if not paid:
                    ui.button("Pay", icon="payments", on_click=lambda r=rid, n=net: pay_dialog(r, n)).props("flat no-caps")
