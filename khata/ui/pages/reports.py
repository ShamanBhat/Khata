from nicegui import ui

from ...accounting import balances, money, profit_loss
from ...db import GROUPS
from ...inventory import valuation
from ..components import header, table
from ..router import page


@page("Reports", "assessment")
def reports():
    b = balances()
    header("Reports", "Trial balance, profit and loss, balance sheet")
    income, expense, profit = profit_loss(b)
    with ui.card().classes("k-card w-full"):
        with ui.tabs().props("no-caps active-color=primary indicator-color=primary align=left") as tabs:
            t1, t2, t3 = ui.tab("Trial balance"), ui.tab("Profit & loss"), ui.tab("Balance sheet")
        with ui.tab_panels(tabs, value=t1).classes("w-full"):
            with ui.tab_panel(t1):
                rows = [{"Ledger": x[1], "Debit": money(x[3]) if x[3] > 0 else "", "Credit": money(-x[3]) if x[3] < 0 else ""} for x in b if x[3]]
                rows.append({"Ledger": "Total", "Debit": money(sum(x[3] for x in b if x[3] > 0)),
                             "Credit": money(-sum(x[3] for x in b if x[3] < 0))})
                table(["Ledger", "Debit", "Credit"], rows)
            with ui.tab_panel(t2):
                rows = [{"Particulars": n, "Expenses": money(v), "Income": ""} for n, v in expense]
                rows += [{"Particulars": n, "Expenses": "", "Income": money(v)} for n, v in income]
                rows.append({"Particulars": "Net profit" if profit >= 0 else "Net loss",
                             "Expenses": money(profit) if profit >= 0 else "", "Income": money(-profit) if profit < 0 else ""})
                table(["Particulars", "Expenses", "Income"], rows)
            with ui.tab_panel(t3):
                assets = [(x[1], x[3]) for x in b if GROUPS[x[2]] == "A"]
                liab = [(x[1], -x[3]) for x in b if GROUPS[x[2]] == "L"] + [("Profit & loss", profit)]
                opening, closing = valuation()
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
