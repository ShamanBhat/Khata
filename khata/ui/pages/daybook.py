from nicegui import ui

from ... import accounting as acc, reports as rpt
from ...db import VOUCHER_TYPES
from ..components import card, header, period_picker, primary, voucher_rows
from ..reportview import export_menu, open_voucher
from ..router import navigate, page


@page("Day book", "menu_book", "Transactions", "Every voucher, newest first. Click one to see it, edit it or delete it.")
def daybook(vtype=None):
    def rows():
        since, upto = span()
        return acc.daybook(since, upto, kind.value or None, search.value, limit=500)

    def as_report():
        rep = rpt.Report("Day book", rpt.period_label(*span()), ["Date", "Voucher", "Narration", "Amount"],
                         ["text", "text", "text", "money"], grow=2, widths=[60, 110, None, 90])
        for vid, date, typ, ref, narration, _, total in rows():
            rep.add(date, f"{typ} {ref}", narration or "", total or 0, drill=("voucher", vid))
        return rep

    with header("Day book"):
        export_menu(lambda: [as_report()], "Day book")
        primary("New voucher", "add", lambda: navigate("Vouchers"))

    with card():
        with ui.row().classes("items-end gap-3 w-full"):
            span = period_picker(lambda: body.refresh(), preset="All dates")
            kind = ui.select({"": "All types", **{t: t for t in VOUCHER_TYPES}}, value=vtype if vtype in VOUCHER_TYPES else "",
                             label="Type", on_change=lambda: body.refresh()).classes("w-44")
            search = ui.input("Search", placeholder="Ref, narration or ledger", on_change=lambda: body.refresh()) \
                .props("clearable debounce=300").classes("grow min-w-[12rem]")

        @ui.refreshable
        def body():
            found = rows()
            if found:
                ui.label(f"{len(found)} voucher{'s' if len(found) != 1 else ''}").classes("k-label")
            voucher_rows(found, open_voucher, "No vouchers match. Change the filters or record a new one.")

        body()
