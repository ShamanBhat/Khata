from nicegui import ui

from ...accounting import balances, group_total, money, profit_loss
from ...db import q
from ..components import header, stat, voucher_list
from ..router import page
from ..theme import current


@page("Overview", "space_dashboard")
def overview():
    b = balances()
    cash = group_total(b, "Cash-in-Hand", "Bank Accounts")
    header("Overview", "Where your books stand today")
    with ui.row().classes("w-full gap-5 items-stretch"):
        with ui.card().classes("k-hero gap-2 grow"):
            ui.label("Cash and bank").classes("opacity-80")
            ui.label(money(cash)).classes("text-5xl font-extrabold num")
            ui.label("Across all cash and bank ledgers").classes("opacity-70 text-sm")
        with ui.row().classes("gap-5 grow"):
            stat("To receive", group_total(b, "Sundry Debtors"), "south_west", "pos")
            stat("To pay", -group_total(b, "Sundry Creditors"), "north_east", "neg")
            stat("Profit so far", profit_loss(b)[2], "trending_up", "acc")
    months = q("""SELECT substr(v.date,1,7),SUM(e.amount) FROM entries e
                  JOIN vouchers v ON v.id=e.voucher_id JOIN ledgers l ON l.id=e.ledger_id
                  WHERE l.grp IN ('Cash-in-Hand','Bank Accounts') GROUP BY 1 ORDER BY 1""")
    with ui.card().classes("k-card w-full"):
        ui.label("Monthly cash movement").classes("text-lg font-bold")
        if months:
            pal = current()
            bar = {"type": "linear", "x": 0, "y": 0, "x2": 0, "y2": 1,
                   "colorStops": [{"offset": 0, "color": pal["accent"]}, {"offset": 1, "color": pal["accent2"]}]}
            ui.echart({
                "textStyle": {"fontFamily": "Plus Jakarta Sans"},
                "grid": {"left": 50, "right": 10, "top": 20, "bottom": 30},
                "tooltip": {"trigger": "axis", "backgroundColor": pal["surface"], "borderColor": pal["border"],
                            "textStyle": {"color": pal["text"]}},
                "xAxis": {"type": "category", "data": [m[0] for m in months],
                          "axisLabel": {"color": pal["muted"]}, "axisLine": {"lineStyle": {"color": pal["border"]}}},
                "yAxis": {"type": "value", "axisLabel": {"color": pal["muted"]},
                          "splitLine": {"lineStyle": {"color": pal["border"]}}},
                "series": [{"type": "bar", "data": [round(m[1], 2) for m in months], "barWidth": 28,
                            "itemStyle": {"color": bar, "borderRadius": [8, 8, 0, 0]}}],
                "animationDuration": 900, "animationEasing": "cubicOut",
            }).classes("w-full h-64")
        else:
            ui.label("Record a payment or receipt to see cash flow here.").classes("k-muted")
    with ui.card().classes("k-card w-full"):
        ui.label("Latest vouchers").classes("text-lg font-bold")
        voucher_list(limit=6, deletable=False)
