import datetime as dt

from nicegui import ui

from ... import accounting as acc, banking as bank
from ...common import money, today
from ..components import attempt, card, colhead, confirm, empty, hint, icon_button, header, secondary, stat, tabbed
from ..reportview import open_voucher
from ..router import navigate, page
from ..theme import chip

TABS = ("Reconcile", "Post-dated cheques")


def reconcile_tab():
    banks = {name: lid for lid, name in bank.bank_ledgers()}
    if not banks:
        return empty("Create a ledger in the Bank Accounts group to reconcile it.", "account_balance",
                     ("New ledger", "add", lambda: navigate("Ledgers", new=True)))
    with ui.row().classes("items-end gap-3"):
        acct = ui.select(list(banks), value=next(iter(banks)), label="Bank", on_change=lambda: body.refresh()).classes("w-56")
        asof = ui.input("As at", value=today(), on_change=lambda: body.refresh()).props("type=date").classes("w-44")
        cleared = ui.switch("Show cleared entries", value=False, on_change=lambda: body.refresh())

    @ui.refreshable
    def body():
        lid, upto = banks[acct.value], asof.value or today()
        books, pending, at_bank = bank.summary(lid, upto)
        with ui.row().classes("w-full gap-5 items-stretch"):
            stat("Balance as per books", books, "menu_book", "acc")
            stat("Not yet in the bank", pending, "hourglass_top", "warn")
            stat("Balance as per bank", at_bank, "account_balance", "pos")
        rows = bank.statement(lid, upto, cleared.value)
        if not rows:
            return empty("Everything up to this date has cleared the bank.", "task_alt")
        hint("Enter the date each entry shows on your bank statement. Clear the date to undo.")
        colhead(("Date", "w-24"), ("Voucher", "w-36"), ("Particulars", "grow"), ("Cheque", "w-28"),
                ("Deposit", "w-28 text-right"), ("Withdrawal", "w-28 text-right"), ("Bank date", "w-44"))
        for eid, date, voucher, particulars, instrument, amount, bank_date in rows:
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(date).classes("w-24 k-muted num")
                ui.label(voucher).classes("w-36 font-semibold")
                ui.label(particulars or "").classes("grow min-w-0 ellipsis")
                ui.label(instrument or "").classes("w-28 k-muted")
                ui.label(money(amount) if amount > 0 else "").classes("w-28 text-right num")
                ui.label(money(-amount) if amount < 0 else "").classes("w-28 text-right num")
                ui.input(value=bank_date or "", on_change=lambda e, i=eid: attempt(lambda: bank.reconcile(i, e.value), then=body.refresh)) \
                    .props("type=date").classes("w-44")

    body()


def pdc_tab():
    @ui.refreshable
    def body():
        rows = bank.pending_pdcs()
        if not rows:
            return empty("No post-dated cheques waiting. Mark a payment, receipt or contra as post-dated to see it here.", "event",
                         ("New receipt", "add", lambda: navigate("Vouchers", vtype="Receipt")))
        hint("Post-dated vouchers stay out of balances and reports until their date, then count automatically.")
        for vid, date, voucher, particulars, instrument, amount in rows:
            days = (dt.date.fromisoformat(date) - dt.date.today()).days
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(date).classes("w-24 k-muted num")
                ui.label(voucher).classes(chip(voucher.split()[0]))
                ui.label(particulars or "").classes("grow min-w-0 ellipsis")
                ui.label(instrument or "").classes("w-28 k-muted")
                ui.label(f"in {days} day{'s' if days != 1 else ''}").classes("k-chip k-tone-acc")
                ui.label(money(amount or 0)).classes("w-32 text-right font-semibold num")
                secondary("Clear now", "done_all", lambda v=vid: attempt(lambda: bank.clear_pdc(v), "Cheque brought into the books today",
                                                                         body.refresh)).props("dense")
                icon_button("visibility", lambda v=vid: open_voucher(v), "View")
                icon_button("edit", lambda v=vid: navigate("Vouchers", vid=v), "Edit")
                icon_button("delete_outline", lambda v=vid: confirm("Cancel this post-dated cheque?", lambda: attempt(
                    lambda: acc.delete_voucher(v), "Post-dated cheque cancelled", body.refresh), "Cancel cheque"), "Cancel", danger=True)

    body()


@page("Banking", "account_balance_wallet", "Transactions", "Match your books to the bank statement and track post-dated cheques")
def banking(tab="Reconcile"):
    header("Banking")
    with card():
        with tabbed(list(TABS), tab):
            with ui.tab_panel("Reconcile").classes("gap-4"):
                reconcile_tab()
            with ui.tab_panel("Post-dated cheques").classes("gap-2"):
                pdc_tab()
