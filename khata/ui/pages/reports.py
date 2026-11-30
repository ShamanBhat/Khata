from nicegui import ui

from ...accounting import balances, money, profit_loss, trading
from ...db import GROUPS
from ...inventory import valuation
from ..components import header, table
from ..router import page


def statement(rows):
    """rows: (label, amount or None, style), style being 'head', 'item', 'sub' or 'total'."""
    with ui.column().classes("w-full gap-0"):
        for label, amount, style in rows:
            with ui.row().classes(f"k-stmt k-stmt-{style} w-full items-center no-wrap"):
                ui.label(label).classes("grow")
                ui.label("" if amount is None else money(amount)).classes("num text-right")


def pnl_rows(t):
    rows = []

    def section(title, items):
        if items:
            rows.append((title, None, "head"))
            rows.extend((n, v, "item") for n, v in items)

    section("Sales", t["sales"])
    section("Direct incomes", t["direct_incomes"])
    rows.append(("Cost of goods sold", None, "head"))
    rows.append(("Opening stock", t["opening_stock"], "item"))
    rows.extend((f"Add: {n}", v, "item") for n, v in t["purchases"])
    rows.append(("Less: closing stock", -t["closing_stock"], "item"))
    rows.append(("Cost of goods sold", t["cogs"], "sub"))
    section("Direct expenses", t["direct_expenses"])
    rows.append(("Gross profit" if t["gross"] >= 0 else "Gross loss", abs(t["gross"]), "sub"))
    section("Indirect incomes", t["indirect_incomes"])
    section("Indirect expenses", t["indirect_expenses"])
    rows.append(("Net profit" if t["net"] >= 0 else "Net loss", abs(t["net"]), "total"))
    return rows


@page("Reports", "assessment")
def reports():
    header("Reports", "Trial balance, trading and profit & loss, balance sheet")

    def refresh():
        trial.refresh()
        pnl.refresh()
        sheet.refresh()

    with ui.card().classes("k-card w-full"):
        with ui.row().classes("items-end gap-3 w-full"):
            since = ui.input("From", value="", on_change=refresh).props("type=date outlined dense").classes("w-44")
            upto = ui.input("To", value="", on_change=refresh).props("type=date outlined dense").classes("w-44")
            ui.label("Leave blank for all dates. Trial balance and balance sheet are as at the To date.").classes("k-muted text-sm")
        with ui.tabs().props("no-caps active-color=primary indicator-color=primary align=left") as tabs:
            t1, t2, t3 = ui.tab("Trial balance"), ui.tab("Profit & loss"), ui.tab("Balance sheet")

        @ui.refreshable
        def trial():
            b = balances(upto.value or None)
            rows = [{"Ledger": x[1], "Debit": money(x[3]) if x[3] > 0 else "", "Credit": money(-x[3]) if x[3] < 0 else ""}
                    for x in b if round(x[3], 2)]
            rows.append({"Ledger": "Total", "Debit": money(sum(x[3] for x in b if x[3] > 0)),
                         "Credit": money(-sum(x[3] for x in b if x[3] < 0))})
            table(["Ledger", "Debit", "Credit"], rows)

        @ui.refreshable
        def pnl():
            statement(pnl_rows(trading(since.value or None, upto.value or None)))

        @ui.refreshable
        def sheet():
            u = upto.value or None
            b = balances(u)
            profit = profit_loss(b, u)[2]
            assets = [(x[1], x[3]) for x in b if GROUPS[x[2]] == "A"]
            liab = [(x[1], -x[3]) for x in b if GROUPS[x[2]] == "L"] + [("Profit & loss", profit)]
            opening, closing = valuation(u)
            if closing:
                assets.append(("Closing stock", closing))
            if opening:
                liab.append(("Opening stock", opening))
            diff = round(sum(x[3] for x in b), 2)
            if diff:
                liab.append(("Difference in opening balances", diff))
            rows = [{"Liabilities": n, "Amount": money(v), "Assets": "", "Value": ""} for n, v in liab]
            rows += [{"Liabilities": "", "Amount": "", "Assets": n, "Value": money(v)} for n, v in assets]
            rows.append({"Liabilities": "Total", "Amount": money(sum(v for _, v in liab)),
                         "Assets": "Total", "Value": money(sum(v for _, v in assets))})
            table(["Liabilities", "Amount", "Assets", "Value"], rows)

        with ui.tab_panels(tabs, value=t1).classes("w-full"):
            with ui.tab_panel(t1):
                trial()
            with ui.tab_panel(t2):
                pnl()
            with ui.tab_panel(t3):
                sheet()
