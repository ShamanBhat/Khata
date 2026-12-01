import datetime as dt

from nicegui import ui

from ... import accounting as acc, costcentres as cc, reports as rpt
from ...common import money
from ...db import GROUPS
from ..components import attempt, card, confirm, dialog, empty, footer, header, icon_button, period_picker, primary, secondary
from ..reportview import export_menu, render
from ..router import navigate, page


def summary_report(since, upto):
    data = cc.summary(since, upto)
    rep = rpt.Report("Cost centres", rpt.period_label(since, upto), ["Cost centre", "Income", "Expense", "Net"])
    for cid, name, income, expense, net in data:
        rep.add(name, income, expense, net, drill=("centre", cid, name))
    rep.add("Total", *(round(sum(d[i] for d in data), 2) for i in (2, 3, 4)), style="total")
    return rep


def breakdown_dialog(centre_id, name, since, upto):
    data = cc.breakdown(centre_id, since, upto)
    rep = rpt.Report(name, f"{rpt.period_label(since, upto)} · income positive, expenses negative", ["Ledger", "Group", "Amount"],
                     ["text", "text", "money"])
    for ledger, grp, amount in data:
        rep.add(ledger, grp, amount)
    rep.add("Net", "", round(sum(a for *_, a in data), 2), style="total")
    with dialog(rep.title, rep.subtitle, "44rem") as dlg:
        with dlg.actions:
            export_menu(lambda: [rep], rep.title)
        render(rep, titled=False)


def centre_dialog():
    with dialog("New cost centre", "A department, branch or project to split income and expenses by", "30rem") as dlg:
        name = ui.input("Name").props("autofocus").classes("w-full")
        footer(dlg, lambda: attempt(lambda: cc.add_centre(name.value), "Cost centre added", lambda: (dlg.close(), navigate("Cost centres"))),
               "Add", "add")


def budget_dialog():
    first = dt.date.today().replace(day=1)
    with dialog("New budget", "Targets for income and expense ledgers over a period", "40rem") as dlg:
        with ui.row().classes("items-end gap-3"):
            name = ui.input("Budget name").props("autofocus").classes("w-48")
            start = ui.input("From", value=first.isoformat()).props("type=date").classes("w-44")
            end = ui.input("To").props("type=date").classes("w-44")

        def save():
            made = {}
            if attempt(lambda: made.update(id=cc.add_budget(name.value, start.value, end.value)), "Budget created"):
                dlg.close()
                navigate("Cost centres", budget=made["id"])

        footer(dlg, save, "Create", "add")


def budgets_card(budget):
    options = {bid: f"{n} ({s} to {e})" for bid, n, s, e in cc.budgets()}
    with card("Budgets", "Actuals against targets; green when income meets its target or spending stays within it") as actions:
        with actions:
            secondary("New budget", "add", budget_dialog)
        if not options:
            return empty("Create a budget, then add income and expense targets to compare against actuals.", "savings",
                         ("New budget", "add", budget_dialog))
        ledgers = {lid: n for lid, n in acc.ledgers(*(g for g, nature in GROUPS.items() if nature in ("I", "E")))}
        centres = {0: "All cost centres", **dict(cc.centres())}
        with ui.row().classes("items-end gap-3"):
            pick = ui.select(options, value=budget if budget in options else next(iter(options)), label="Budget",
                             on_change=lambda: lines.refresh()).classes("w-80")
            secondary("Delete budget", "delete_outline", lambda: confirm(
                "Delete this budget and its lines?", lambda: (cc.delete_budget(pick.value), navigate("Cost centres")))) \
                .props("color=negative")

        @ui.refreshable
        def lines():
            rows = cc.budget_report(pick.value)
            if not rows:
                empty("No budget lines yet. Add one below.", "playlist_add")
            for line_id, line_ledger, line_centre, target, actual, variance, good in rows:
                with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                    ui.label(line_ledger).classes("w-40 font-semibold")
                    ui.label(line_centre or "All cost centres").classes("grow k-muted")
                    ui.linear_progress(value=max(0, min(actual / target, 1)), show_value=False, size="8px",
                                       color="positive" if good else "negative").classes("w-32")
                    ui.label(f"{money(actual)} of {money(target)}").classes("w-56 text-right num")
                    ui.label(f"{'+' if variance > 0 else ''}{money(variance)}").classes(f"k-chip k-tone-{'pos' if good else 'neg'} num")
                    icon_button("delete_outline", lambda i=line_id: (cc.delete_budget_line(i), lines.refresh()), "Delete", danger=True)
            with ui.row().classes("items-end gap-3 pt-2"):
                ledger = ui.select(ledgers, label="Income or expense ledger", with_input=True).classes("w-64")
                centre = ui.select(centres, value=0, label="Cost centre").classes("w-48")
                amount = ui.number("Budget", min=0, format="%.2f").classes("w-40")

                def add_line():
                    if not ledger.value:
                        return ui.notify("Choose a ledger", type="negative")
                    attempt(lambda: cc.add_budget_line(pick.value, ledger.value, centre.value or None, amount.value), then=lines.refresh)

                secondary("Add line", "add", add_line)

        lines()


@page("Cost centres", "pie_chart", "Books", "Income and expenses by department or project, with budgets")
def cost_centres(budget=None):
    with header("Cost centres"):
        primary("New cost centre", "add", centre_dialog)
    with card("Income and expenses by cost centre", "Split income and expense lines across centres on the Vouchers screen") as actions:
        with actions:
            export_menu(lambda: [summary_report(*span())], "Cost centres")
        with ui.row().classes("items-end gap-3"):
            span = period_picker(lambda: body.refresh())

        @ui.refreshable
        def body():
            if not cc.centres():
                return empty("No cost centres yet.", "pie_chart", ("New cost centre", "add", centre_dialog))
            since, upto = span()
            render(summary_report(since, upto), lambda t: breakdown_dialog(t[1], t[2], since, upto), titled=False)

        body()
    budgets_card(budget)
