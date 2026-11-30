from nicegui import ui

from ...accounting import money, today
from ...bills import BUCKETS, ageing, party_bills
from ..components import header, table
from ..router import page


def bills_dialog(lid, name, upto):
    data = party_bills(lid, upto)
    rows = [{"Bill": ref, "Date": date, "Due": due, "Amount": money(billed), "Pending": money(pending),
             "Overdue": f"{days} days" if days > 0 else "Not due"} for ref, date, due, billed, pending, days in data]
    rows.append({"Bill": "Total", "Date": "", "Due": "", "Amount": "", "Pending": money(sum(r[4] for r in data)), "Overdue": ""})
    with ui.dialog() as dlg, ui.card().classes("k-card w-[48rem] max-w-full"):
        ui.label(name).classes("text-2xl font-extrabold")
        if data:
            table(["Bill", "Date", "Due", "Amount", "Pending", "Overdue"], rows)
        else:
            ui.label("No open bills. The whole balance is on account.").classes("k-muted")
        ui.button("Close", on_click=dlg.close).props("flat no-caps")
    dlg.open()


@page("Outstanding", "receipt_long")
def outstanding():
    header("Outstanding", "Bill-by-bill receivables and payables, aged by due date")
    with ui.card().classes("k-card w-full"):
        with ui.row().classes("items-end gap-3"):
            asof = ui.input("As at", value=today(), on_change=lambda: body.refresh()).props("type=date outlined dense").classes("w-44")
            ui.label("Click a party to see its open bills. Amounts not matched to a bill show as on account.").classes("k-muted text-sm")
        with ui.tabs().props("no-caps active-color=primary indicator-color=primary align=left") as tabs:
            receivable, payable = ui.tab("Receivables"), ui.tab("Payables")

        @ui.refreshable
        def body(group):
            upto = asof.value or today()
            data = ageing(group, upto)
            if not data:
                ui.label("Nothing outstanding.").classes("k-muted")
                return
            rows = [{"Party": name, **{b: money(v) for b, v in zip(BUCKETS, buckets)}, "On account": money(on_account),
                     "Total": money(total), "_id": lid} for lid, name, buckets, on_account, total in data]
            rows.append({"Party": "Total", **{b: money(sum(d[2][i] for d in data)) for i, b in enumerate(BUCKETS)},
                         "On account": money(sum(d[3] for d in data)), "Total": money(sum(d[4] for d in data))})
            grid = table(["Party", *BUCKETS, "On account", "Total"], rows).classes("cursor-pointer")
            grid.on("rowClick", lambda e: e.args[1].get("_id") and bills_dialog(e.args[1]["_id"], e.args[1]["Party"], upto),
                    [[], ["_id", "Party"], None])

        with ui.tab_panels(tabs, value=receivable).classes("w-full"):
            with ui.tab_panel(receivable):
                body("Sundry Debtors")
            with ui.tab_panel(payable):
                body("Sundry Creditors")
