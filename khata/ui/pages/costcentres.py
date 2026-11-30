import datetime as dt

from nicegui import ui

from ... import costing
from ...accounting import money
from ...db import GROUPS, q
from ..components import header, table
from ..router import navigate, page


def breakdown_dialog(centre_id, name, since, upto):
    data = costing.breakdown(centre_id, since, upto)
    rows = [{"Ledger": n, "Group": g, "Amount": money(a)} for n, g, a in data]
    rows.append({"Ledger": "Net", "Group": "", "Amount": money(sum(a for *_, a in data))})
    with ui.dialog() as dlg, ui.card().classes("k-card w-[40rem] max-w-full"):
        ui.label(name).classes("text-2xl font-extrabold")
        ui.label("Income is positive and expenses are negative.").classes("k-muted text-sm")
        table(["Ledger", "Group", "Amount"], rows)
        ui.button("Close", on_click=dlg.close).props("flat no-caps")
    dlg.open()


def budget_section(budget):
    with ui.row().classes("items-end gap-3"):
        name = ui.input("Budget name").props("outlined dense").classes("w-48")
        first = dt.date.today().replace(day=1)
        start = ui.input("From", value=first.isoformat()).props("type=date outlined dense").classes("w-44")
        end = ui.input("To").props("type=date outlined dense").classes("w-44")

        def add_budget():
            try:
                bid = costing.add_budget(name.value, start.value, end.value)
            except ValueError as e:
                return ui.notify(str(e), type="negative")
            navigate("Cost centres", budget=bid)

        ui.button("Create budget", icon="add", on_click=add_budget).props("unelevated no-caps rounded")
    options = {bid: f"{n} ({s} to {e})" for bid, n, s, e in costing.budgets()}
    if not options:
        ui.label("Create a budget, then add income and expense targets to compare against actuals.").classes("k-muted")
        return
    ledgers = {lid: n for lid, n, g in q("SELECT id,name,grp FROM ledgers ORDER BY name") if GROUPS[g] in ("I", "E")}
    centres = {0: "All cost centres", **dict(costing.centres())}
    ui.separator()
    with ui.row().classes("items-end gap-3"):
        pick = ui.select(options, value=budget if budget in options else next(iter(options)), label="Budget",
                         on_change=lambda: lines.refresh()).props("outlined dense").classes("w-80")

        def remove_budget():
            costing.delete_budget(pick.value)
            navigate("Cost centres")

        ui.button("Delete budget", icon="delete_outline", on_click=remove_budget).props("flat no-caps color=negative")

    def remove_line(line_id):
        costing.delete_budget_line(line_id)
        lines.refresh()

    @ui.refreshable
    def lines():
        rows = costing.budget_report(pick.value)
        if not rows:
            ui.label("No budget lines yet.").classes("k-muted")
        for line_id, line_ledger, line_centre, target, actual, variance, good in rows:
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(line_ledger).classes("w-40 font-semibold")
                ui.label(line_centre or "All cost centres").classes("grow k-muted")
                ui.linear_progress(value=max(0, min(actual / target, 1)), show_value=False, size="8px",
                                   color="positive" if good else "negative").props("rounded").classes("w-32")
                ui.label(f"{money(actual)} of {money(target)}").classes("w-56 text-right num")
                ui.label(f"{'+' if variance > 0 else ''}{money(variance)}").classes(f"k-chip k-tone-{'pos' if good else 'neg'} num")
                ui.button(icon="delete_outline", on_click=lambda i=line_id: remove_line(i)).props("flat round dense color=negative")
        with ui.row().classes("items-end gap-3 pt-2"):
            ledger = ui.select(ledgers, label="Income or expense ledger", with_input=True).props("outlined dense").classes("w-64")
            centre = ui.select(centres, value=0, label="Cost centre").props("outlined dense").classes("w-48")
            amount = ui.number("Budget", min=0, format="%.2f").props("outlined dense").classes("w-40")

            def add_line():
                if not ledger.value:
                    return ui.notify("Choose a ledger", type="negative")
                try:
                    costing.add_budget_line(pick.value, ledger.value, centre.value or None, amount.value)
                except ValueError as e:
                    return ui.notify(str(e), type="negative")
                lines.refresh()

            ui.button("Add line", icon="add", on_click=add_line).props("flat no-caps")

    lines()


@page("Cost centres", "pie_chart")
def cost_centres(budget=None):
    header("Cost centres", "Income and expenses by department or project, with budgets")
    with ui.card().classes("k-card w-full gap-3"):
        with ui.row().classes("items-end gap-3 w-full"):
            name = ui.input("New cost centre").props("outlined dense").classes("w-56")

            def add():
                try:
                    costing.add_centre(name.value)
                except ValueError as e:
                    return ui.notify(str(e), type="negative")
                navigate("Cost centres")

            ui.button("Add", icon="add", on_click=add).props("unelevated no-caps rounded")
            ui.space()
            since = ui.input("From", value="", on_change=lambda: summary.refresh()).props("type=date outlined dense").classes("w-44")
            upto = ui.input("To", value="", on_change=lambda: summary.refresh()).props("type=date outlined dense").classes("w-44")

        @ui.refreshable
        def summary():
            s, u = since.value or None, upto.value or None
            data = costing.summary(s, u)
            if not data:
                ui.label("Add a cost centre, then split income and expense lines across centres on the Vouchers page.").classes("k-muted")
                return
            rows = [{"Cost centre": n, "Income": money(i), "Expense": money(e), "Net": money(net), "_id": cid}
                    for cid, n, i, e, net in data]
            rows.append({"Cost centre": "Total", "Income": money(sum(d[2] for d in data)),
                         "Expense": money(sum(d[3] for d in data)), "Net": money(sum(d[4] for d in data))})
            grid = table(["Cost centre", "Income", "Expense", "Net"], rows).classes("cursor-pointer")
            grid.on("rowClick", lambda e: e.args[1].get("_id") and breakdown_dialog(e.args[1]["_id"], e.args[1]["Cost centre"], s, u),
                    [[], ["_id", "Cost centre"], None])

        summary()
    with ui.card().classes("k-card w-full gap-3"):
        ui.label("Budgets").classes("text-lg font-bold")
        budget_section(budget)
