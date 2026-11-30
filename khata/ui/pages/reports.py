import calendar
import datetime as dt
import re

from nicegui import ui

from ... import export, gst, reports as rpt
from ...db import q
from ..components import EDITORS, download, header, stat
from ..router import navigate, page
from ..theme import current, series_colors

TABS = ("Dashboard", "Trial balance", "Group summary", "Profit & loss", "Balance sheet", "Cash flow", "Fund flow", "Ratios")
DEFAULT_PERIOD = "This financial year"
BUILDERS = {
    "Trial balance": lambda s, u: [rpt.trial_balance(u)],
    "Group summary": lambda s, u: [rpt.group_summary(s, u)],
    "Profit & loss": lambda s, u: [rpt.profit_and_loss(s, u)],
    "Balance sheet": lambda s, u: [rpt.balance_sheet(u)],
    "Cash flow": lambda s, u: [rpt.cash_flow(s, u)],
    "Fund flow": rpt.fund_flow,
    "Ratios": lambda s, u: [rpt.ratios(s, u)],
}


def save(reports, name, kind):
    """Download reports as an Excel workbook or a PDF."""
    filename = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower() or "report"
    if kind == "xlsx":
        download(export.xlsx(reports), f"{filename}.xlsx")
    else:
        download(export.pdf(reports, gst.company()["name"] or "Khata"), f"{filename}.pdf")


def export_menu(make, name):
    """An Export button whose menu builds the reports only when chosen."""
    with ui.button("Export", icon="download").props("flat no-caps"):
        with ui.menu():
            ui.menu_item("Excel workbook", on_click=lambda: save(make(), name, "xlsx"))
            ui.menu_item("PDF", on_click=lambda: save(make(), name, "pdf"))


def _cells(rep, values, drillable=False):
    for i, (value, kind) in enumerate(zip(values, rep.kinds)):
        label = ui.label(rpt.fmt(value, kind))
        if i == rep.grow:
            label.classes("grow min-w-0 ellipsis")
        elif rep.widths and rep.widths[i]:
            label.classes("shrink-0").style(f"width:{rep.widths[i] * 1.25:.0f}px")
        else:
            label.classes("w-36 shrink-0" if kind != "text" else "w-28 shrink-0")
        if kind != "text":
            label.classes("text-right num")
    if drillable:
        ui.icon("chevron_right").classes("k-go w-5 shrink-0")
    else:
        ui.element("div").classes("w-5 shrink-0")


def render_report(rep, on_drill, titled=True):
    """A report as statement rows; rows that drill down are clickable."""
    with ui.column().classes("w-full gap-0"):
        if titled:
            ui.label(rep.title).classes("text-xl font-bold")
            ui.label(rep.subtitle).classes("k-muted text-sm mb-2")
        if len(rep.columns) > 2:
            with ui.row().classes("k-stmt k-stmt-cols w-full items-center no-wrap gap-3"):
                _cells(rep, rep.columns)
        for row in rep.rows:
            line = ui.row().classes(f"k-stmt k-stmt-{row.style} w-full items-center no-wrap gap-3") \
                .style(f"padding-left:{14 + 24 * row.level}px")
            if row.drill:
                line.classes("k-drill").on("click", lambda t=row.drill: on_drill(t))
            with line:
                _cells(rep, row.cells, bool(row.drill))
        if rep.note:
            ui.label(rep.note).classes("k-muted text-sm mt-2")


def drill_dialog(target, since, upto):
    """What makes up a figure; rows inside drill further, down to single vouchers."""
    reps = rpt.drill(target, since, upto)
    with ui.dialog() as dlg, ui.card().classes("k-card w-[64rem] max-w-full gap-3"):
        with ui.row().classes("w-full items-center no-wrap gap-2"):
            with ui.column().classes("gap-0 grow min-w-0"):
                ui.label(reps[0].title).classes("text-2xl font-extrabold")
                ui.label(reps[0].subtitle).classes("k-muted")
            if target[0] == "voucher":
                vtype = q("SELECT type FROM vouchers WHERE id=?", target[1])[0][0]
                if vtype in EDITORS:
                    ui.button("Open voucher", icon="edit", on_click=lambda: navigate(EDITORS[vtype], vid=target[1])) \
                        .props("flat no-caps")
            export_menu(lambda: reps, reps[0].title)
            ui.button(icon="close", on_click=dlg.close).props("flat round dense")
        for i, rep in enumerate(reps):
            render_report(rep, lambda t: drill_dialog(t, since, upto), titled=i > 0)
    dlg.open()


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
    with ui.card().classes("k-card w-full gap-1"):
        ui.label(title).classes("text-lg font-bold")
        ui.label(hint).classes("k-muted text-sm")
        ui.echart({**base, **options}, on_point_click=on_click).classes("w-full h-72")


def _empty(title, text):
    with ui.card().classes("k-card w-full gap-1"):
        ui.label(title).classes("text-lg font-bold")
        ui.label(text).classes("k-muted")


def dashboard(since, upto):
    pal = current()
    colors = series_colors(pal, 8)
    figures = rpt.key_figures(since, upto)
    with ui.row().classes("w-full gap-5"):
        stat("Sales", figures["sales"], "point_of_sale", "acc").classes("cursor-pointer") \
            .on("click", lambda: drill_dialog(("group", ("Sales Accounts",)), since, upto))
        stat("Gross profit", figures["gross"], "trending_up", "pos" if figures["gross"] >= 0 else "neg") \
            .classes("cursor-pointer").on("click", lambda: drill_dialog(("report", "pnl"), since, upto))
        stat("Net profit", figures["net"], "savings", "pos" if figures["net"] >= 0 else "neg") \
            .classes("cursor-pointer").on("click", lambda: drill_dialog(("report", "pnl"), since, upto))
        stat("Cash and bank", figures["cash"], "account_balance_wallet", "acc").classes("cursor-pointer") \
            .on("click", lambda: drill_dialog(("group", rpt.CASH), since, upto))

    with ui.element("div").classes("w-full grid grid-cols-1 xl:grid-cols-2 gap-5"):
        months = rpt.monthly(since, upto)
        if months:
            labels = [dt.date.fromisoformat(f"{m[0]}-01").strftime("%b %y") for m in months]
            groups = {"Sales": ("Sales Accounts",), "Purchases": ("Purchase Accounts",), "Expenses": rpt.EXPENSES,
                      "Cash and bank": rpt.CASH}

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
            _empty("Monthly trend", "No vouchers in this period yet.")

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
            _empty("Where the money went", "No expenses in this period.")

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
            _empty("Top customers", "No sales to customers in this period.")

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
            _empty("What customers owe", "Nothing outstanding from customers.")


# ---------------------------------------------------------------- page


@page("Reports", "assessment")
def reports(tab="Dashboard"):
    header("Reports", "Statements, cash and fund flow, ratios and a dashboard. Click any figure to see what makes it up.")
    presets = rpt.periods()
    first, last = presets[DEFAULT_PERIOD]
    syncing = {"on": False}

    def span():
        return since.value or None, upto.value or None

    def pick_period(e):
        if e.value not in presets:
            return
        syncing["on"] = True
        since.value, upto.value = (d or "" for d in presets[e.value])
        syncing["on"] = False
        body.refresh()

    def typed_date():
        if syncing["on"]:
            return
        if period.value != "Custom":
            period.value = "Custom"
        body.refresh()

    def current_reports():
        s, u = span()
        return BUILDERS[tabs.value](s, u) if tabs.value in BUILDERS else rpt.all_reports(s, u)

    with ui.card().classes("k-card w-full"):
        with ui.row().classes("items-end gap-3 w-full"):
            period = ui.select([*presets, "Custom"], value=DEFAULT_PERIOD, label="Period", on_change=pick_period) \
                .props("outlined dense").classes("w-52")
            since = ui.input("From", value=first, on_change=typed_date).props("type=date outlined dense").classes("w-44")
            upto = ui.input("To", value=last, on_change=typed_date).props("type=date outlined dense").classes("w-44")
            ui.label("Balance sheet and trial balance are as at the To date.").classes("k-muted text-sm grow")
            with ui.button("Export", icon="download").props("unelevated no-caps rounded"):
                with ui.menu():
                    ui.menu_item("This report as Excel", on_click=lambda: save(current_reports(), tabs.value, "xlsx"))
                    ui.menu_item("This report as PDF", on_click=lambda: save(current_reports(), tabs.value, "pdf"))
                    ui.menu_item("All reports as Excel", on_click=lambda: save(rpt.all_reports(*span()), "Reports", "xlsx"))
                    ui.menu_item("All reports as PDF", on_click=lambda: save(rpt.all_reports(*span()), "Reports", "pdf"))
        with ui.tabs(value=tab if tab in TABS else "Dashboard", on_change=lambda: body.refresh()) \
                .props("no-caps active-color=primary indicator-color=primary align=left outside-arrows mobile-arrows") as tabs:
            for name in TABS:
                ui.tab(name)

    @ui.refreshable
    def body():
        s, u = span()
        if s and u and s > u:
            return ui.label("The From date is after the To date.").classes("k-muted")
        if tabs.value == "Dashboard":
            return dashboard(s, u)
        with ui.card().classes("k-card w-full gap-6"):
            for rep in BUILDERS[tabs.value](s, u):
                render_report(rep, lambda t: drill_dialog(t, s, u))

    body()
