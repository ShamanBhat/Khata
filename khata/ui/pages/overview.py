import datetime as dt

from nicegui import ui

from ... import accounting as acc, banking, bills, gst, inventory as inv, orders, payroll, reports as rpt, tds
from ...common import money, today
from ...db import CASH_BANK
from ..components import card, empty, header, secondary, stat, voucher_rows
from ..reportview import drill_dialog, open_voucher
from ..router import SHORTCUTS, navigate, page
from ..theme import current, series_colors

TILES = {"New receipt": "south_west", "New payment": "north_east", "New sales invoice": "receipt", "New purchase bill": "shopping_bag",
         "New sales order": "assignment", "Reconcile bank": "account_balance", "GST returns": "receipt_long",
         "Financial statements": "assessment"}


def attention():
    """[(tone, icon, headline, detail, screen, arguments)] for things that need doing, across every part of the books."""
    out = []
    for group, who, tab in (("Sundry Debtors", "customers", "Receivables"), ("Sundry Creditors", "suppliers", "Payables")):
        late = [(name, sum(buckets[1:])) for _, name, buckets, _, _ in bills.ageing(group) if round(sum(buckets[1:]), 2) > 0]
        if late:
            headline = f"{money(sum(v for _, v in late))} overdue {'from' if who == 'customers' else 'to'} {who}"
            out.append(("neg", "schedule", headline, ", ".join(n for n, _ in late[:3]) + (" and others" if len(late) > 3 else ""),
                        "Outstanding", {"tab": tab}))
    for kind in ("TDS", "TCS"):
        due = [(section, month, amount, tds.due_date(f"{month}-01")) for section, month, _, amount in tds.pending(kind)]
        if due:
            late = [d for d in due if d[3] < today()]
            detail = f"{len(late)} past the due date" if late else f"Next due {min(d[3] for d in due)}"
            out.append(("neg" if late else "warn", "percent", f"{kind} of {money(sum(d[2] for d in due))} to pay", detail,
                        "TDS/TCS", {"tab": "Challans"}))
    week = (dt.date.today() + dt.timedelta(days=7)).isoformat()
    cheques = [p for p in banking.pending_pdcs() if p[1] <= week]
    if cheques:
        out.append(("acc", "event", f"{len(cheques)} post-dated cheque{'s' if len(cheques) != 1 else ''} due this week",
                    money(sum(p[5] or 0 for p in cheques)), "Banking", {"tab": "Post-dated cheques"}))
    unpaid = [r for r in payroll.runs() if not r[4]]
    if unpaid:
        out.append(("warn", "payments", f"Salary of {money(sum(r[3] for r in unpaid))} not paid", ", ".join(r[1] for r in unpaid),
                    "Payroll", {}))
    low = inv.reorder()
    if low:
        out.append(("warn", "inventory", f"{len(low)} item{'s' if len(low) != 1 else ''} at the reorder level",
                    ", ".join(r[1] for r in low[:3]), "Stock", {"tab": "Reorder"}))
    expiring = inv.expiring(30)
    if expiring:
        expired = sum(r[5] < 0 for r in expiring)
        out.append(("neg" if expired else "warn", "event_busy", f"{len(expiring)} batch{'es' if len(expiring) != 1 else ''} expiring",
                    f"{expired} already expired" if expired else "Within 30 days", "Stock", {"tab": "Batches"}))
    unbilled = [d for d in orders.deliveries() if not d[5]]
    if unbilled:
        out.append(("warn", "local_shipping", f"{len(unbilled)} delivery note{'s' if len(unbilled) != 1 else ''} not invoiced",
                    money(sum(d[4] or 0 for d in unbilled)), "Orders", {"tab": "Delivery notes"}))
    for vtype, tab, verb in (("Sales Order", "Sales orders", "to deliver"), ("Purchase Order", "Purchase orders", "to receive")):
        pending = [o for o in orders.orders(vtype) if o[6] != "Complete"]
        if pending:
            out.append(("acc", "assignment", f"{len(pending)} {vtype.lower()}{'s' if len(pending) != 1 else ''} {verb}",
                        f"{money(sum(o[5] for o in pending))} pending", "Orders", {"tab": tab}))
    co = gst.company()
    if co["gstin"] and co["einvoicing"]:
        last = (dt.date.today().replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")
        need = [d for d in gst.docs("Sales", f"{last}-01", today()) if d["gstin"] and not gst.transport(d["id"])["irn"]]
        if need:
            out.append(("neg", "verified", f"{len(need)} invoice{'s' if len(need) != 1 else ''} without an IRN",
                        "Upload them to the IRP", "GST", {"tab": "E-invoices and e-way bills"}))
    order = {"neg": 0, "warn": 1, "acc": 2}
    return sorted(out, key=lambda a: order[a[0]])


def trend(fy):
    months = rpt.monthly(*fy)
    if not months:
        return empty("Record a few vouchers to see the year take shape here.", "insights")
    pal = current()
    colors = series_colors(pal, 3)
    labels = [dt.date.fromisoformat(f"{m[0]}-01").strftime("%b") for m in months]
    axis = {"axisLabel": {"color": pal["muted"]}, "axisLine": {"lineStyle": {"color": pal["border"]}},
            "splitLine": {"lineStyle": {"color": pal["border"]}}}
    ui.echart({
        "textStyle": {"fontFamily": "Plus Jakarta Sans", "color": pal["muted"]},
        "legend": {"top": 0, "textStyle": {"color": pal["muted"]}},
        "tooltip": {"trigger": "axis", "backgroundColor": pal["surface"], "borderColor": pal["border"], "textStyle": {"color": pal["text"]}},
        "grid": {"left": 60, "right": 60, "top": 36, "bottom": 28},
        "xAxis": {"type": "category", "data": labels, **axis},
        "yAxis": [{"type": "value", **axis}, {"type": "value", **axis, "splitLine": {"show": False}}],
        "series": [
            {"name": "Sales", "type": "bar", "data": [m[1] for m in months], "barMaxWidth": 18,
             "itemStyle": {"color": colors[0], "borderRadius": [6, 6, 0, 0]}},
            {"name": "Expenses", "type": "bar", "data": [m[3] for m in months], "barMaxWidth": 18,
             "itemStyle": {"color": colors[1], "borderRadius": [6, 6, 0, 0]}},
            {"name": "Cash and bank", "type": "line", "yAxisIndex": 1, "smooth": True, "symbolSize": 7, "data": [m[4] for m in months],
             "lineStyle": {"width": 3, "color": colors[2]}, "itemStyle": {"color": colors[2]}},
        ],
        "animationDuration": 900, "animationEasing": "cubicOut",
    }, on_point_click=lambda: navigate("Reports")).classes("w-full h-72")


@page("Overview", "space_dashboard", "Home", "Where your books stand today and what needs your attention")
def overview():
    name = gst.company()["name"]
    header("Overview", f"{name}: where your books stand today" if name else None)
    fy = rpt.periods()["This financial year"]
    figures = rpt.key_figures(*fy)
    b = acc.balances()

    with ui.row().classes("w-full gap-5 items-stretch"):
        with ui.card().classes("k-hero gap-2 grow basis-0 cursor-pointer").on("click", lambda: drill_dialog(("group", CASH_BANK))):
            ui.label("Cash and bank").classes("opacity-80")
            ui.label(money(figures["cash"])).classes("text-5xl font-extrabold num")
            ui.label("Across all cash and bank ledgers. Click for the detail.").classes("opacity-70 text-sm")
        with ui.column().classes("grow basis-0 gap-5 min-w-[300px]"):
            with ui.row().classes("w-full gap-5"):
                stat("To receive", acc.group_total(b, "Sundry Debtors"), "south_west", "pos", lambda: navigate("Outstanding"))
                stat("To pay", -acc.group_total(b, "Sundry Creditors"), "north_east", "neg",
                     lambda: navigate("Outstanding", tab="Payables"))
            with ui.row().classes("w-full gap-5"):
                stat("Profit this year", figures["net"], "trending_up", "acc", lambda: navigate("Reports", tab="Profit & loss"))
                stat("Stock value", inv.valuation()[1], "inventory_2", "warn", lambda: navigate("Stock"))

    with card("Quick actions", "Press / anywhere to jump to any screen or task"):
        with ui.element("div").classes("grid grid-cols-2 md:grid-cols-4 gap-3 w-full"):
            for label, icon in TILES.items():
                target, args = SHORTCUTS[label]
                with ui.row().classes("k-action items-center gap-3 no-wrap").on("click", lambda t=target, a=args: navigate(t, **a)):
                    with ui.element("div").classes("k-icon k-small k-tone-acc"):
                        ui.icon(icon)
                    ui.label(label).classes("font-semibold leading-tight")

    with ui.row().classes("w-full gap-5 items-stretch"):
        with ui.column().classes("grow basis-0 min-w-[320px]"):
            with card("Needs attention", "Across customers, suppliers, tax, banking, stock and payroll"):
                items = attention()
                if not items:
                    empty("All clear. Nothing is overdue or waiting.", "task_alt")
                for tone, icon, headline, detail, target, args in items:
                    with ui.row().classes("k-alert w-full items-center no-wrap gap-3") \
                            .on("click", lambda t=target, a=args: navigate(t, **a)):
                        with ui.element("div").classes(f"k-icon k-small k-tone-{tone}"):
                            ui.icon(icon)
                        with ui.column().classes("gap-0 grow min-w-0"):
                            ui.label(headline).classes("font-semibold")
                            ui.label(detail).classes("k-muted text-sm ellipsis")
                        ui.icon("chevron_right").classes("k-go")
        with ui.column().classes("grow basis-0 min-w-[320px]"):
            with card("This financial year", rpt.period_label(*fy)) as actions:
                with actions:
                    secondary("Reports", "assessment", lambda: navigate("Reports"))
                trend(fy)

    with card("Latest vouchers") as actions:
        with actions:
            secondary("Day book", "menu_book", lambda: navigate("Day book"))
        voucher_rows(acc.daybook(limit=6), open_voucher, "No vouchers yet. Record your first one to see it here.")
