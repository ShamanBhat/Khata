from nicegui import ui

from ... import gst, tds
from ...accounting import money, today
from ...db import q
from ..components import download, header, table
from ..router import page


def deductions_tab(kind):
    start, _ = tds.financial_year(today())
    with ui.row().classes("items-end gap-3"):
        since = ui.input("From", value=start, on_change=lambda: body.refresh()).props("type=date outlined dense").classes("w-44")
        upto = ui.input("To", value=today(), on_change=lambda: body.refresh()).props("type=date outlined dense").classes("w-44")
        ui.button("Download CSV", icon="download", on_click=lambda: download(
            tds.register_csv(kind.value, since.value, upto.value), f"{kind.value}_{since.value}_{upto.value}.csv")).props("flat no-caps")

    @ui.refreshable
    def body():
        k = kind.value
        rows = tds.register(k, since.value or "0001-01-01", upto.value or "9999-12-31")
        if not rows:
            ui.label(f"No {k} recorded in these dates.").classes("k-muted")
            return
        data = [{"Date": d, "Voucher": v, "Deductee": who or "", "PAN": pan or "Missing", "Section": s, "Amount": money(base),
                 "Rate": f"{rate:g}%", k: money(amount),
                 "Challan": f"{bsr}/{serial} on {cdate}" if bsr else ("Below limit" if not amount else "Unpaid")}
                for d, v, who, pan, s, base, rate, amount, bsr, serial, cdate in rows]
        data.append({"Date": "Total", "Voucher": "", "Deductee": "", "PAN": "", "Section": "", "Amount": money(sum(r[5] for r in rows)),
                     "Rate": "", k: money(sum(r[7] for r in rows)), "Challan": ""})
        table(["Date", "Voucher", "Deductee", "PAN", "Section", "Amount", "Rate", k, "Challan"], data)

    body()
    return body


def challans_tab(kind):
    banks = {name: lid for lid, name in q("SELECT id,name FROM ledgers WHERE grp IN ('Cash-in-Hand','Bank Accounts') ORDER BY name")}

    def pay_dialog(section, month, amount):
        if not banks:
            return ui.notify("Create a cash or bank ledger first", type="negative")
        k = kind.value

        def suggested(date):
            try:
                return tds.interest(k, section, month, date or today())
            except ValueError:
                return 0

        with ui.dialog() as dlg, ui.card().classes("k-card w-[44rem] max-w-full gap-3"):
            ui.label(f"Pay {k} under {section} for {month}").classes("text-2xl font-extrabold")
            ui.label(f"Tax {money(amount)}, due by {tds.due_date(f'{month}-01')}").classes("k-muted")
            with ui.row().classes("items-end gap-3"):
                date = ui.input("Challan date", value=today(), on_change=lambda e: interest.set_value(suggested(e.value))) \
                    .props("type=date outlined dense").classes("w-44")
                bank = ui.select(list(banks), value=next(iter(banks)), label="Paid from").props("outlined dense").classes("w-48")
                bsr = ui.input("BSR code").props("outlined dense").classes("w-32")
                serial = ui.input("Challan serial no.").props("outlined dense").classes("w-40")
                interest = ui.number("Interest", value=suggested(today()), min=0, format="%.2f").props("outlined dense").classes("w-32")
            ui.label(f"Interest is suggested at {tds.INTEREST[k]:g}% a month or part of a month when paid after the due date.") \
                .classes("k-muted text-sm")

            def go():
                try:
                    tds.pay_challan(k, section, month, date.value, banks[bank.value], bsr.value, serial.value, interest.value or 0)
                except ValueError as e:
                    return ui.notify(str(e), type="negative")
                dlg.close()
                ui.notify("Challan recorded and payment posted", type="positive")
                body.refresh()

            with ui.row().classes("gap-2"):
                ui.button("Record challan", icon="check", on_click=go).props("unelevated no-caps rounded")
                ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
        dlg.open()

    def remove(challan_id):
        try:
            tds.delete_challan(challan_id)
        except ValueError as e:
            return ui.notify(str(e), type="negative")
        ui.notify("Challan deleted; its deductions are unpaid again")
        body.refresh()

    @ui.refreshable
    def body():
        k = kind.value
        ui.label("Waiting to be paid").classes("text-lg font-bold")
        pending = tds.pending(k)
        if not pending:
            ui.label("Nothing pending.").classes("k-muted")
        for section, month, count, amount in pending:
            due = tds.due_date(f"{month}-01")
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(section).classes("k-chip k-tone-acc")
                ui.label(month).classes("w-24 num")
                ui.label(f"{count} deduction{'s' if count != 1 else ''}").classes("grow k-muted")
                ui.label(f"Due {due}").classes(f"k-chip k-tone-{'neg' if today() > due else 'pos'}")
                ui.label(money(amount)).classes("w-32 text-right font-semibold num")
                ui.button("Pay", icon="payments", on_click=lambda s=section, m=month, a=amount: pay_dialog(s, m, a)).props("flat no-caps")
        ui.label("Challans").classes("text-lg font-bold pt-4")
        paid = tds.challans(k)
        if not paid:
            ui.label("No challans yet.").classes("k-muted")
        for cid, section, month, date, bsr, serial, tax, interest, _, count in paid:
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(date).classes("w-24 k-muted num")
                ui.label(section).classes("k-chip k-tone-acc")
                ui.label(month).classes("w-24 num")
                ui.label(f"BSR {bsr}, serial {serial}, {count} deduction{'s' if count != 1 else ''}").classes("grow k-muted")
                ui.label(money(tax + interest)).classes("w-32 text-right font-semibold num")
                ui.button(icon="delete_outline", on_click=lambda c=cid: remove(c)).props("flat round dense color=negative")

    body()
    return body


def sections_tab(kind):
    def save(code, k, fields):
        try:
            tds.save_section(code, k, *(f.value for f in fields))
        except ValueError as e:
            return ui.notify(str(e), type="negative")
        ui.notify(f"Section {code} saved", type="positive")
        body.refresh()

    def remove(code):
        try:
            tds.delete_section(code)
        except ValueError as e:
            return ui.notify(str(e), type="negative")
        body.refresh()

    def inputs(name="", ri=None, ro=None, rn=None, single=0, annual=0, excess=False):
        return [ui.input("Nature of payment", value=name).props("outlined dense").classes("grow min-w-[14rem]"),
                ui.number("Individual/HUF %", value=ri, min=0, max=100).props("outlined dense").classes("w-32"),
                ui.number("Others %", value=ro, min=0, max=100).props("outlined dense").classes("w-24"),
                ui.number("No PAN %", value=rn, min=0, max=100).props("outlined dense").classes("w-24"),
                ui.number("Per payment above", value=single, min=0, format="%.0f").props("outlined dense").classes("w-36"),
                ui.number("Per year above", value=annual, min=0, format="%.0f").props("outlined dense").classes("w-36"),
                ui.switch("Only the excess", value=bool(excess))]

    @ui.refreshable
    def body():
        k = kind.value
        for code, _, name, ri, ro, rn, single, annual, excess in tds.sections(k):
            with ui.row().classes("k-row w-full items-end no-wrap gap-3"):
                ui.label(code).classes("w-20 font-semibold")
                fields = inputs(name, ri, ro, rn, single, annual, excess)
                ui.button(icon="save", on_click=lambda c=code, f=fields: save(c, k, f)).props("flat round dense").tooltip("Save")
                ui.button(icon="delete_outline", on_click=lambda c=code: remove(c)).props("flat round dense color=negative")
        ui.separator()
        with ui.row().classes("w-full items-end no-wrap gap-3"):
            code = ui.input("Section").props("outlined dense").classes("w-28")
            fields = inputs()
            ui.button("Add", icon="add", on_click=lambda: save(code.value, k, fields)).props("unelevated no-caps rounded")
        ui.label("A deduction applies when one payment is above the per-payment limit or the year's total goes above the yearly "
                 "limit, which also taxes the earlier untaxed amounts unless only the excess is taxed. 0 means no limit.") \
            .classes("k-muted text-sm")
        ui.label("Defaults follow the Income-tax Act, 1961 as amended for FY 2025-26. The Income-tax Act, 2025 renumbers these "
                 "sections from 1 April 2026, so review codes, rates and limits before relying on them.").classes("k-muted text-sm")

    body()
    return body


@page("TDS/TCS", "percent")
def tds_page():
    header("TDS and TCS", "Deductions, challans and sections")
    if not gst.company()["tan"]:
        ui.label("Add your TAN in Settings. You need it for challans and returns.").classes("k-chip k-tone-neg")
    bodies = []
    with ui.card().classes("k-card w-full"):
        kind = ui.toggle(["TDS", "TCS"], value="TDS", on_change=lambda: [b.refresh() for b in bodies]).props("no-caps")
        with ui.tabs().props("no-caps active-color=primary indicator-color=primary align=left") as tabs:
            t1, t2, t3 = ui.tab("Deductions"), ui.tab("Challans"), ui.tab("Sections")
        with ui.tab_panels(tabs, value=t1).classes("w-full"):
            with ui.tab_panel(t1).classes("gap-3"):
                bodies.append(deductions_tab(kind))
            with ui.tab_panel(t2).classes("gap-2"):
                bodies.append(challans_tab(kind))
            with ui.tab_panel(t3).classes("gap-2"):
                bodies.append(sections_tab(kind))
