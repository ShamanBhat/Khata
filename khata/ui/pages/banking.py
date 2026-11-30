import datetime as dt

from nicegui import ui

from ... import banking as bank
from ...accounting import delete_voucher, money, today
from ..components import header, stat
from ..router import navigate, page


def reconcile_tab():
    banks = {name: lid for lid, name in bank.bank_ledgers()}
    if not banks:
        ui.label("Create a ledger in the Bank Accounts group to reconcile it.").classes("k-muted")
        return
    with ui.row().classes("items-end gap-3"):
        acct = ui.select(list(banks), value=next(iter(banks)), label="Bank", on_change=lambda: body.refresh()) \
            .props("outlined dense").classes("w-56")
        asof = ui.input("As at", value=today(), on_change=lambda: body.refresh()).props("type=date outlined dense").classes("w-44")
        cleared = ui.switch("Show cleared entries", value=False, on_change=lambda: body.refresh())

    def set_bank_date(entry_id, value):
        try:
            bank.reconcile(entry_id, value)
        except ValueError as e:
            return ui.notify(str(e), type="negative")
        body.refresh()

    @ui.refreshable
    def body():
        lid, upto = banks[acct.value], asof.value or today()
        books, pending, at_bank = bank.summary(lid, upto)
        with ui.row().classes("w-full gap-5 items-stretch"):
            stat("Balance as per books", books, "menu_book", "acc")
            stat("Not yet in the bank", pending, "hourglass_top", "neg")
            stat("Balance as per bank", at_bank, "account_balance", "pos")
        rows = bank.statement(lid, upto, cleared.value)
        if not rows:
            ui.label("Everything up to this date has cleared the bank.").classes("k-muted")
            return
        with ui.row().classes("w-full no-wrap gap-4 px-[14px] k-muted text-xs font-bold uppercase"):
            for text, cls in (("Date", "w-24"), ("Voucher", "w-36"), ("Particulars", "grow"), ("Cheque", "w-28"),
                              ("Deposit", "w-28 text-right"), ("Withdrawal", "w-28 text-right"), ("Bank date", "w-44")):
                ui.label(text).classes(cls)
        for eid, date, voucher, particulars, instrument, amount, bank_date in rows:
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(date).classes("w-24 k-muted num")
                ui.label(voucher).classes("w-36 font-semibold")
                ui.label(particulars or "").classes("grow")
                ui.label(instrument or "").classes("w-28 k-muted")
                ui.label(money(amount) if amount > 0 else "").classes("w-28 text-right num")
                ui.label(money(-amount) if amount < 0 else "").classes("w-28 text-right num")
                ui.input(value=bank_date or "", on_change=lambda e, i=eid: set_bank_date(i, e.value)) \
                    .props("type=date outlined dense").classes("w-44")

    body()


def pdc_tab():
    def clear(vid):
        try:
            bank.clear_pdc(vid)
        except ValueError as e:
            return ui.notify(str(e), type="negative")
        ui.notify("Cheque brought into the books today", type="positive")
        body.refresh()

    def cancel(vid):
        try:
            delete_voucher(vid)
        except ValueError as e:
            return ui.notify(str(e), type="negative")
        ui.notify("Post-dated cheque cancelled")
        body.refresh()

    @ui.refreshable
    def body():
        rows = bank.pending_pdcs()
        if not rows:
            ui.label("No post-dated cheques waiting. Mark a payment, receipt or contra as post-dated to see it here.").classes("k-muted")
            return
        for vid, date, voucher, particulars, instrument, amount in rows:
            days = (dt.date.fromisoformat(date) - dt.date.today()).days
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(date).classes("w-24 k-muted num")
                ui.label(voucher).classes(f"k-chip k-{voucher.split()[0]}")
                ui.label(particulars or "").classes("grow")
                ui.label(instrument or "").classes("w-28 k-muted")
                ui.label(f"in {days} day{'s' if days != 1 else ''}").classes("k-chip k-tone-acc")
                ui.label(money(amount or 0)).classes("w-32 text-right font-semibold num")
                ui.button("Clear now", icon="done_all", on_click=lambda v=vid: clear(v)).props("flat no-caps dense")
                ui.button(icon="edit", on_click=lambda v=vid: navigate("Vouchers", vid=v)).props("flat round dense")
                ui.button(icon="delete_outline", on_click=lambda v=vid: cancel(v)).props("flat round dense color=negative")
        ui.label("Post-dated vouchers stay out of balances and reports until their date, then count automatically.").classes("k-muted text-sm")

    body()


@page("Banking", "account_balance_wallet")
def banking():
    header("Banking", "Bank reconciliation and post-dated cheques")
    with ui.card().classes("k-card w-full"):
        with ui.tabs().props("no-caps active-color=primary indicator-color=primary align=left") as tabs:
            t1, t2 = ui.tab("Reconcile"), ui.tab("Post-dated cheques")
        with ui.tab_panels(tabs, value=t1).classes("w-full"):
            with ui.tab_panel(t1).classes("gap-4"):
                reconcile_tab()
            with ui.tab_panel(t2).classes("gap-2"):
                pdc_tab()
