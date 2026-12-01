from nicegui import ui

from ... import bills, reports as rpt
from ...common import today
from ..components import card, dialog, empty, header, secondary, stat, tabbed
from ..reportview import drill_dialog, export_menu, render
from ..router import page

GROUPS = {"Receivables": "Sundry Debtors", "Payables": "Sundry Creditors"}


def ageing_report(tab, upto):
    rows = bills.ageing(GROUPS[tab], upto)
    rep = rpt.Report(f"{tab} by age", rpt.as_at(upto), ["Party", *bills.BUCKETS, "On account", "Total"],
                     note="Days past the due date. Amounts not matched to a bill, including opening balances, are on account.")
    for lid, name, buckets, on_account, total in rows:
        rep.add(name, *[b or None for b in buckets], on_account or None, total, drill=("bills", lid, name))
    if rows:
        rep.add("Total", *[round(sum(r[2][i] for r in rows), 2) for i in range(len(bills.BUCKETS))],
                round(sum(r[3] for r in rows), 2), round(sum(r[4] for r in rows), 2), style="total")
    return rep


def bills_dialog(lid, name, upto):
    rows = bills.party_bills(lid, upto)
    rep = rpt.Report(f"Open bills of {name}", rpt.as_at(upto), ["Bill", "Date", "Due", "Amount", "Pending", "Overdue"],
                     ["text", "text", "text", "money", "money", "text"])
    for ref, date, due, billed, pending, days in rows:
        rep.add(ref, date, due, billed, pending, f"{days} days" if days > 0 else "Not due")
    rep.add("Total", "", "", None, round(sum(r[4] for r in rows), 2), "", style="total")
    with dialog(rep.title, rep.subtitle, "52rem") as dlg:
        with dlg.actions:
            export_menu(lambda: [rep], rep.title)
        if rows:
            render(rep, titled=False)
        else:
            empty("No open bills. The whole balance is on account.", "receipt_long")
        secondary("Ledger statement", "menu_book", lambda: drill_dialog(("ledger", lid))).classes("self-start")


@page("Outstanding", "receipt_long", "Books", "What customers owe you and what you owe suppliers, bill by bill and by age")
def outstanding(tab="Receivables"):
    with header("Outstanding"):
        asof = ui.input("As at", value=today(), on_change=lambda: [b.refresh() for b in bodies]).props("type=date").classes("w-44")
    bodies = []

    def section(name):
        @ui.refreshable
        def body():
            upto = asof.value or today()
            rows = bills.ageing(GROUPS[name], upto)
            if not rows:
                return empty("Nothing outstanding.", "task_alt")
            total, late = sum(r[4] for r in rows), sum(sum(r[2][1:]) for r in rows)
            with ui.row().classes("w-full gap-5 items-stretch"):
                stat("Total", total, "account_balance_wallet", "acc")
                stat("Overdue", late, "schedule", "neg" if late > 0 else "pos")
                stat("On account", sum(r[3] for r in rows), "help_outline", "warn")
            rep = ageing_report(name, upto)
            with ui.row().classes("w-full justify-end"):
                export_menu(lambda: [ageing_report(name, asof.value or today())], rep.title)
            render(rep, lambda t: bills_dialog(t[1], t[2], upto), titled=False)

        body()
        bodies.append(body)

    with card():
        with tabbed(list(GROUPS), tab):
            for name in GROUPS:
                with ui.tab_panel(name).classes("gap-4"):
                    section(name)
