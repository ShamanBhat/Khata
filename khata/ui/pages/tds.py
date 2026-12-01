from nicegui import ui

from ... import accounting as acc, gst, reports as rpt, tds
from ...common import money, today
from ...db import CASH_BANK
from ..components import (attempt, card, confirm, dialog, download, empty, footer, header, hint, icon_button, period_picker, primary,
                          secondary, subhead, tabbed)
from ..reportview import export_menu, open_voucher, render
from ..router import page

TABS = ("Deductions", "Challans", "Sections")


def bounds(since, upto):
    return since or "0001-01-01", upto or "9999-12-31"


def register_report(kind, since, upto):
    rows = tds.register(kind, *bounds(since, upto))
    rep = rpt.Report(f"{kind} register", rpt.period_label(since, upto),
                     ["Date", "Voucher", "Deductee", "PAN", "Section", "Amount", "Rate", kind, "Challan"],
                     ["text", "text", "text", "text", "text", "money", "text", "money", "text"], grow=2,
                     widths=[52, 64, None, 62, 44, 62, 30, 52, 70])
    for d, v, who, pan, s, base, rate, amount, bsr, serial, cdate in rows:
        rep.add(d, v, who or "", pan or "Missing", s, base, f"{rate:g}%", amount,
                f"{bsr}/{serial} on {cdate}" if bsr else ("Below limit" if not amount else "Unpaid"))
    if rows:
        rep.add("Total", "", "", "", "", round(sum(r[5] for r in rows), 2), "", round(sum(r[7] for r in rows), 2), "", style="total")
    return rep


def deductions_tab(kind):
    with ui.row().classes("items-end gap-3 w-full"):
        span = period_picker(lambda: body.refresh())
        ui.space()
        secondary("Register CSV", "download", lambda: download(tds.register_csv(kind.value, *bounds(*span())),
                                                              f"{kind.value}_register.csv"))
        export_menu(lambda: [register_report(kind.value, *span())], "Register")

    @ui.refreshable
    def body():
        rep = register_report(kind.value, *span())
        if not rep.rows:
            return empty(f"No {kind.value} recorded in these dates. Give expense or income ledgers a section, then calculate "
                         "it on the voucher.", "percent")
        render(rep, titled=False)

    body()
    return body


def pay_dialog(kind, section, month, amount, on_done):
    banks = {name: lid for lid, name in acc.ledgers(*CASH_BANK)}
    if not banks:
        return ui.notify("Create a cash or bank ledger first", type="negative")

    def suggested(date):
        try:
            return tds.interest(kind, section, month, date or today())
        except ValueError:
            return 0

    with dialog(f"Pay {kind} under {section} for {month}", f"Tax {money(amount)}, due by {tds.due_date(f'{month}-01')}", "44rem") as dlg:
        with ui.row().classes("items-end gap-3"):
            date = ui.input("Challan date", value=today(), on_change=lambda e: interest.set_value(suggested(e.value))) \
                .props("type=date").classes("w-44")
            bank = ui.select(list(banks), value=next(iter(banks)), label="Paid from").classes("w-48")
            bsr = ui.input("BSR code").classes("w-32")
            serial = ui.input("Challan serial no.").classes("w-40")
            interest = ui.number("Interest", value=suggested(today()), min=0, format="%.2f").classes("w-32")
        hint(f"Interest is suggested at {tds.INTEREST[kind]:g}% a month or part of a month when paid after the due date.")
        footer(dlg, lambda: attempt(
            lambda: tds.pay_challan(kind, section, month, date.value, banks[bank.value], bsr.value, serial.value, interest.value or 0),
            "Challan recorded and payment posted", lambda: (dlg.close(), on_done())), "Record challan", "check")


def challans_tab(kind):
    @ui.refreshable
    def body():
        k = kind.value
        subhead("Waiting to be paid", "Deductions by section and month, due on the 7th of the next month (30 April for March)")
        pending = tds.pending(k)
        if not pending:
            empty("Nothing pending.", "task_alt")
        for section, month, count, amount in pending:
            due = tds.due_date(f"{month}-01")
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(section).classes("k-chip k-tone-acc")
                ui.label(month).classes("w-24 num")
                ui.label(f"{count} deduction{'s' if count != 1 else ''}").classes("grow k-muted")
                ui.label(f"Due {due}").classes(f"k-chip k-tone-{'neg' if today() > due else 'pos'}")
                ui.label(money(amount)).classes("w-32 text-right font-semibold num")
                secondary("Pay", "payments", lambda s=section, m=month, a=amount: pay_dialog(k, s, m, a, body.refresh)).props("dense")
        subhead("Challans")
        paid = tds.challans(k)
        if not paid:
            hint("No challans yet.")
        for cid, section, month, date, bsr, serial, tax, interest, vid, count in paid:
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(date).classes("w-24 k-muted num")
                ui.label(section).classes("k-chip k-tone-acc")
                ui.label(month).classes("w-24 num")
                ui.label(f"BSR {bsr}, serial {serial}, {count} deduction{'s' if count != 1 else ''}").classes("grow k-muted")
                ui.label(money(tax + interest)).classes("w-32 text-right font-semibold num")
                icon_button("visibility", lambda v=vid: open_voucher(v), "View payment")
                icon_button("delete_outline", lambda c=cid: confirm("Delete this challan? Its deductions become unpaid again.", lambda: attempt(
                    lambda: tds.delete_challan(c), "Challan deleted", body.refresh)), "Delete", danger=True)

    body()
    return body


def sections_tab(kind):
    def inputs(name="", ri=None, ro=None, rn=None, single=0, annual=0, excess=False):
        return [ui.input("Nature of payment", value=name).classes("grow min-w-[14rem]"),
                ui.number("Individual/HUF %", value=ri, min=0, max=100).classes("w-32"),
                ui.number("Others %", value=ro, min=0, max=100).classes("w-24"),
                ui.number("No PAN %", value=rn, min=0, max=100).classes("w-24"),
                ui.number("Per payment above", value=single, min=0, format="%.0f").classes("w-36"),
                ui.number("Per year above", value=annual, min=0, format="%.0f").classes("w-36"),
                ui.switch("Only the excess", value=bool(excess))]

    def save(code, k, fields):
        attempt(lambda: tds.save_section(code, k, *(f.value for f in fields)), f"Section {code} saved", body.refresh)

    @ui.refreshable
    def body():
        k = kind.value
        for code, _, name, ri, ro, rn, single, annual, excess in tds.sections(k):
            with ui.row().classes("k-row w-full items-end no-wrap gap-3"):
                ui.label(code).classes("w-20 font-semibold")
                fields = inputs(name, ri, ro, rn, single, annual, excess)
                icon_button("save", lambda c=code, f=fields: save(c, k, f), "Save")
                icon_button("delete_outline", lambda c=code: attempt(lambda: tds.delete_section(c), "Section deleted", body.refresh),
                            "Delete", danger=True)
        subhead("Add a section")
        with ui.row().classes("w-full items-end no-wrap gap-3"):
            code = ui.input("Section").classes("w-28")
            fields = inputs()
            primary("Add", "add", lambda: save(code.value, k, fields))
        hint("A deduction applies when one payment is above the per-payment limit or the year's total goes above the yearly "
             "limit, which also taxes the earlier untaxed amounts unless only the excess is taxed. 0 means no limit.")
        hint("Defaults follow the Income-tax Act, 1961 as amended for FY 2025-26. The Income-tax Act, 2025 renumbers these "
             "sections from 1 April 2026, so review codes, rates and limits before relying on them.")

    body()
    return body


@page("TDS/TCS", "percent", "Tax", "Tax deducted and collected at source: register, challans and sections")
def tds_page(tab="Deductions", kind="TDS"):
    bodies = []
    with header("TDS/TCS", None if gst.company()["tan"] else "Add your TAN in Settings; you need it for challans and returns."):
        which = ui.toggle(["TDS", "TCS"], value=kind if kind in ("TDS", "TCS") else "TDS",
                          on_change=lambda: [b.refresh() for b in bodies]).props("no-caps unelevated toggle-color=primary")
    with card():
        with tabbed(list(TABS), tab):
            with ui.tab_panel("Deductions").classes("gap-3"):
                bodies.append(deductions_tab(which))
            with ui.tab_panel("Challans").classes("gap-2"):
                bodies.append(challans_tab(which))
            with ui.tab_panel("Sections").classes("gap-2"):
                bodies.append(sections_tab(which))
