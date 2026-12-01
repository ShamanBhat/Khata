import datetime as dt

from nicegui import ui

from ... import accounting as acc, payroll as pay
from ...common import money
from ...db import CASH_BANK
from ..components import (attempt, avatar, card, colhead, confirm, dialog, empty, footer, header, hint, icon_button, primary,
                          secondary)
from ..reportview import open_voucher
from ..router import navigate, page


def employee_dialog():
    with dialog("New employee", "Monthly pay. PF is 12% of basic; TDS is a flat percentage of gross pay.", "52rem") as dlg:
        with ui.row().classes("items-end gap-3"):
            name = ui.input("Name").props("autofocus").classes("w-56")
            pan = ui.input("PAN").classes("w-36")
            pf = ui.switch("PF on basic", value=True)
        with ui.row().classes("items-end gap-3"):
            basic = ui.number("Basic", value=0, min=0).classes("w-32")
            hra = ui.number("HRA", value=0, min=0).classes("w-28")
            allowance = ui.number("Allowances", value=0, min=0).classes("w-32")
            tds = ui.number("TDS %", value=0, min=0, max=100).classes("w-24")
        footer(dlg, lambda: attempt(lambda: pay.add_employee(name.value, basic.value, hra.value, allowance.value, pf.value, tds.value,
                                                             pan.value),
                                    "Employee added", lambda: (dlg.close(), navigate("Payroll"))), "Add employee", "person_add")


def pay_dialog(run_id, month, net):
    banks = {name: lid for lid, name in acc.ledgers(*CASH_BANK)}
    if not banks:
        return ui.notify("Create a cash or bank ledger first", type="negative")
    with dialog(f"Pay salaries for {month}", f"Net pay {money(net)}", "30rem") as dlg:
        source = ui.select(list(banks), value=next(iter(banks)), label="Pay from").classes("w-full")
        footer(dlg, lambda: attempt(lambda: pay.pay_run(run_id, banks[source.value]), "Salary payment recorded",
                                    lambda: (dlg.close(), navigate("Payroll"))), "Pay", "payments")


@page("Payroll", "payments", "Books", "Employees, the monthly salary run with PF and TDS, and payment")
def payroll():
    with header("Payroll"):
        primary("New employee", "person_add", employee_dialog)
    staff = pay.employees()
    with card("Employees", "Monthly pay for each employee"):
        if not staff:
            empty("No employees yet. Add one to calculate salaries.", "badge", ("New employee", "person_add", employee_dialog))
        else:
            colhead(("", "w-9"), ("Name", "grow"), ("Gross", "w-28 text-right"), ("PF", "w-24 text-right"), ("TDS", "w-24 text-right"),
                    ("Net", "w-32 text-right"), ("", "w-8"))
        total = 0
        for e in staff:
            c = pay.compute(e)
            total += c["net"]
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                avatar(e[1])
                with ui.column().classes("gap-0 grow min-w-0"):
                    ui.label(e[1]).classes("font-semibold")
                    ui.label(e[7] or "No PAN").classes("k-muted text-xs num")
                for key, width in (("gross", "w-28"), ("pf", "w-24"), ("tds", "w-24")):
                    ui.label(money(c[key])).classes(f"{width} text-right k-muted num")
                ui.label(money(c["net"])).classes("w-32 text-right font-bold num")
                icon_button("delete_outline", lambda i=e[0], n=e[1]: confirm(
                    f"Remove {n}?", lambda: attempt(lambda: pay.delete_employee(i), "Employee removed", lambda: navigate("Payroll")),
                    "Remove"), "Remove", danger=True)
        if staff:
            with ui.row().classes("w-full items-end justify-between pt-2"):
                with ui.row().classes("items-end gap-3"):
                    month = ui.input("Month", value=dt.date.today().strftime("%Y-%m")).props("type=month").classes("w-44")
                    primary("Post payroll", "task_alt", lambda: attempt(lambda: pay.post_run(month.value),
                                                                         f"Payroll for {month.value} posted", lambda: navigate("Payroll")))
                ui.label(f"Net pay per month {money(total)}").classes("font-bold num")
            hint("Posting makes a Journal: salary expense against salary, PF and TDS payable. Pay it below when the money goes out.")

    with card("Payroll history"):
        runs = pay.runs()
        if not runs:
            empty("Posted payrolls will appear here.", "history")
        for rid, month, gross, net, paid in runs:
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(month).classes("w-24 font-semibold num")
                ui.label("Paid" if paid else "Unpaid").classes(f"k-chip k-tone-{'pos' if paid else 'warn'}")
                ui.label(f"Gross {money(gross)}").classes("grow k-muted num")
                ui.label(money(net)).classes("w-32 text-right font-bold num")
                if paid:
                    icon_button("visibility", lambda v=paid: open_voucher(v), "View payment")
                else:
                    secondary("Pay", "payments", lambda r=rid, m=month, n=net: pay_dialog(r, m, n)).props("dense")
