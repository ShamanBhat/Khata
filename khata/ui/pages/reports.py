import calendar
import datetime as dt

from nicegui import ui

from ... import reports as rpt
from ...db import CASH_BANK
from ..components import card, empty, header, period_picker, primary, stat, tab_bar
from ..reportview import drill_dialog, render, save
from ..router import navigate, page
from ..theme import current, series_colors

TABS = ("Dashboard", "Trial balance", "Group summary", "Profit & loss", "Balance sheet", "Cash flow", "Fund flow", "Ratios")
BUILDERS = {
    "Trial balance": lambda s, u: [rpt.trial_balance(u)],
    "Group summary": lambda s, u: [rpt.group_summary(s, u)],
    "Profit & loss": lambda s, u: [rpt.profit_and_loss(s, u)],
    "Balance sheet": lambda s, u: [rpt.balance_sheet(u)],
    "Cash flow": lambda s, u: [rpt.cash_flow(s, u)],
    "Fund flow": rpt.fund_flow,
    "Ratios": lambda s, u: [rpt.ratios(s, u)],
}


# ---------------------------------------------------------------- dashboard

def _month_span(month, since, upto):
    first = dt.date.fromisoformat(f"{month}-01")
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    return max(first.isoformat(), since or ""), min(last.isoformat(), upto or "9999-12-31")


def _chart(title, hint, options, on_click):
    pal = current()
    base = {
        "textStyle": {"fontFamily": "Plus Jakarta Sans", "color": pal["muted"]},
        "tooltip": {"backgroundColor": pal["surface"], "borderColor": pal["border"], "textStyle": {"color": pal["text"]}},
        "animationDuration": 900, "animationEasing": "cubicOut",
    }
    for axis in ("xAxis", "yAxis"):
        if axis in options:
            options[axis] = {"axisLabel": {"color": pal["muted"]}, "axisLine": {"lineStyle": {"color": pal["border"]}},
                             "splitLine": {"lineStyle": {"color": pal["border"]}}, **options[axis]}
    with card(title, hint):
        ui.echart({**base, **options}, on_point_click=on_click).classes("w-full h-72")


def _empty_card(title, text, icon):
    with card(title):
        empty(text, icon)


def dashboard(since, upto):
    pal = current()
    colors = series_colors(pal, 8)
    figures = rpt.key_figures(since, upto)
    with ui.row().classes("w-full gap-5"):
        stat("Sales", figures["sales"], "point_of_sale", "acc", lambda: drill_dialog(("group", ("Sales Accounts",)), since, upto))
        stat("Gross profit", figures["gross"], "trending_up", "pos" if figures["gross"] >= 0 else "neg",
             lambda: drill_dialog(("report", "pnl"), since, upto))
        stat("Net profit", figures["net"], "savings", "pos" if figures["net"] >= 0 else "neg",
             lambda: drill_dialog(("report", "pnl"), since, upto))
        stat("Cash and bank", figures["cash"], "account_balance_wallet", "acc", lambda: drill_dialog(("group", CASH_BANK), since, upto))

    with ui.element("div").classes("w-full grid grid-cols-1 xl:grid-cols-2 gap-5"):
        months = rpt.monthly(since, upto)
        if months:
            labels = [dt.date.fromisoformat(f"{m[0]}-01").strftime("%b %y") for m in months]
            groups = {"Sales": ("Sales Accounts",), "Purchases": ("Purchase Accounts",), "Expenses": rpt.EXPENSES, "Cash and bank": CASH_BANK}

            def month_click(e):
                drill_dialog(("group", groups[e.series_name]), *_month_span(months[e.data_index][0], since, upto))

            _chart("Sales, purchases and expenses", "Click a bar to see that month's ledgers", {
                "legend": {"top": 0, "textStyle": {"color": pal["muted"]}},
                "tooltip": {"trigger": "axis"},
                "grid": {"left": 60, "right": 10, "top": 36, "bottom": 30},
                "xAxis": {"type": "category", "data": labels},
                "yAxis": {"type": "value"},
                "series": [{"name": name, "type": "bar", "data": [m[i] for m in months], "barMaxWidth": 22,
                            "itemStyle": {"color": color, "borderRadius": [6, 6, 0, 0]}, "emphasis": {"focus": "series"}}
                           for i, (name, color) in enumerate((("Sales", colors[0]), ("Purchases", colors[1]), ("Expenses", colors[2])), 1)],
            }, month_click)
            _chart("Cash and bank", "Balance at each month end; click a point for that month's movements", {
                "tooltip": {"trigger": "axis"},
                "grid": {"left": 60, "right": 16, "top": 20, "bottom": 30},
                "xAxis": {"type": "category", "data": labels, "boundaryGap": False},
                "yAxis": {"type": "value"},
                "series": [{"name": "Cash and bank", "type": "line", "smooth": True, "symbolSize": 9, "data": [m[4] for m in months],
                            "lineStyle": {"width": 3, "color": pal["accent"]}, "itemStyle": {"color": pal["accent"]},
                            "areaStyle": {"color": {"type": "linear", "x": 0, "y": 0, "x2": 0, "y2": 1, "colorStops": [
                                {"offset": 0, "color": pal["glow"]}, {"offset": 1, "color": "rgba(0,0,0,0)"}]}}}],
            }, month_click)
        else:
            _empty_card("Monthly trend", "No vouchers in this period yet.", "insights")

        expenses = rpt.expense_breakdown(since, upto)
        if expenses:
            def expense_click(e):
                lid = expenses[e.data_index][0]
                drill_dialog(("ledger", lid) if lid else ("group", rpt.EXPENSES), since, upto)

            _chart("Where the money went", "Expenses for the period; click a slice for its vouchers", {
                "tooltip": {"trigger": "item"},
                "legend": {"orient": "vertical", "right": 0, "top": "middle", "textStyle": {"color": pal["muted"]}},
                "color": colors,
                "series": [{"type": "pie", "radius": ["48%", "74%"], "center": ["38%", "50%"], "label": {"show": False},
                            "itemStyle": {"borderRadius": 8, "borderColor": pal["surface"], "borderWidth": 2},
                            "data": [{"name": name, "value": value} for _, name, value in expenses]}],
            }, expense_click)
        else:
            _empty_card("Where the money went", "No expenses in this period.", "pie_chart")

        customers = rpt.top_customers(since, upto)
        if customers:
            _chart("Top customers", "Invoiced in the period; click a bar for the customer's ledger", {
                "tooltip": {"trigger": "axis"},
                "grid": {"left": 110, "right": 20, "top": 10, "bottom": 30},
                "xAxis": {"type": "value"},
                "yAxis": {"type": "category", "inverse": True, "data": [c[1] for c in customers]},
                "series": [{"name": "Sales", "type": "bar", "barMaxWidth": 20, "data": [c[2] for c in customers],
                            "itemStyle": {"color": colors[3], "borderRadius": [0, 6, 6, 0]}}],
            }, lambda e: drill_dialog(("ledger", customers[e.data_index][0]), since, upto))
        else:
            _empty_card("Top customers", "No sales to customers in this period.", "groups")

        ageing = rpt.receivable_ageing(upto)
        if any(v for _, v in ageing):
            _chart("What customers owe", "By days past due; click a bar to open Outstanding", {
                "tooltip": {"trigger": "axis"},
                "grid": {"left": 60, "right": 10, "top": 20, "bottom": 30},
                "xAxis": {"type": "category", "data": [b for b, _ in ageing]},
                "yAxis": {"type": "value"},
                "series": [{"name": "Receivable", "type": "bar", "barMaxWidth": 34,
                            "data": [{"value": v, "itemStyle": {"color": pal["pos"] if i == 0 else colors[(i + 4) % 8]}}
                                     for i, (_, v) in enumerate(ageing)],
                            "itemStyle": {"borderRadius": [6, 6, 0, 0]}}],
            }, lambda: navigate("Outstanding"))
        else:
            _empty_card("What customers owe", "Nothing outstanding from customers.", "task_alt")


# ---------------------------------------------------------------- page

@page("Reports", "assessment", "Insights",
      "Statements, cash and fund flow, ratios and a dashboard. Click any figure to see what makes it up.")
def reports(tab="Dashboard"):
    def current_reports():
        s, u = span()
        return BUILDERS[tabs.value](s, u) if tabs.value in BUILDERS else rpt.all_reports(s, u)

    with header("Reports"):
        with primary("Export", "download"):
            with ui.menu():
                ui.menu_item("This report as Excel", on_click=lambda: save(current_reports(), tabs.value, "xlsx"))
                ui.menu_item("This report as PDF", on_click=lambda: save(current_reports(), tabs.value, "pdf"))
                ui.menu_item("All reports as Excel", on_click=lambda: save(rpt.all_reports(*span()), "Reports", "xlsx"))
                ui.menu_item("All reports as PDF", on_click=lambda: save(rpt.all_reports(*span()), "Reports", "pdf"))

    with card():
        with ui.row().classes("items-end gap-3 w-full"):
            span = period_picker(lambda: body.refresh())
            ui.label("Balance sheet and trial balance are as at the To date.").classes("k-muted text-sm grow")
        tabs = tab_bar(list(TABS), tab, lambda: body.refresh())

    @ui.refreshable
    def body():
        s, u = span()
        if s and u and s > u:
            return empty("The From date is after the To date.", "event_busy")
        if tabs.value == "Dashboard":
            return dashboard(s, u)
        with card():
            for rep in BUILDERS[tabs.value](s, u):
                render(rep, lambda t: drill_dialog(t, s, u))

    body()
