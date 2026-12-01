import datetime as dt

from nicegui import ui

from ... import accounting as acc, db, gst
from ...db import VOUCHER_TYPES
from ..components import STATE_OPTIONS, attempt, card, download, header, hint, icon_button, primary, secondary
from ..router import navigate, page
from ..theme import chip


def done(message):
    return message, lambda: navigate("Settings")


@page("Settings", "tune", "Setup", "Business details, period lock, voucher numbering, currencies and backups")
def settings():
    header("Settings")

    with card("Business and GST", "Used on GST returns, e-invoices, e-way bills, TDS challans and PDF exports. "
                                  "The state comes from the GSTIN."):
        co = gst.company()
        with ui.row().classes("items-end gap-3"):
            legal = ui.input("Legal name", value=co["name"]).classes("w-64")
            trade = ui.input("Trade name", value=co["trade_name"]).classes("w-56")
            gstin = ui.input("GSTIN", value=co["gstin"]).classes("w-48")
            state = ui.select(STATE_OPTIONS, value=co["state"] or None, label="State", with_input=True).classes("w-56")
            tan = ui.input("TAN", value=co["tan"]).classes("w-36")
        with ui.row().classes("items-end gap-3"):
            address = ui.input("Address", value=co["address"]).classes("w-96")
            city = ui.input("City", value=co["city"]).classes("w-40")
            pin = ui.input("PIN", value=co["pin"]).classes("w-28")
            einv = ui.switch("E-invoicing applies", value=co["einvoicing"])
        primary("Save business details", "check", lambda: attempt(lambda: gst.save_company(
            legal.value, trade.value, gstin.value, state.value, address.value, city.value, pin.value, tan.value, einv.value),
            *done("Business details saved"))).classes("self-start")

    with card("Period lock", "Vouchers dated on or before the lock date can't be added, edited or deleted"):
        lock = acc.lock_date()
        ui.label(f"Books are locked up to {lock}." if lock else "No period is locked.").classes(
            f"k-chip k-still self-start k-tone-{'warn' if lock else 'pos'}")
        with ui.row().classes("items-end gap-3"):
            upto = ui.input("Lock books up to", value=lock or "").props("type=date").classes("w-48")

            def set_lock():
                if not upto.value:
                    return ui.notify("Choose a date to lock up to", type="negative")
                attempt(lambda: acc.set_lock_date(upto.value), *done("Period locked"))

            primary("Lock", "lock", set_lock)
            if lock:
                secondary("Unlock", "lock_open", lambda: attempt(lambda: acc.set_lock_date(None), *done("Period unlocked")))

    with card("Voucher number series", "Each series numbers its vouchers separately, with an optional prefix, suffix and fixed "
                                       "digits, such as INV-0001"):
        for vtype in VOUCHER_TYPES:
            for sid, name, prefix, suffix, width, _, nxt in acc.series_for(vtype):
                with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                    with ui.element("div").classes("w-36"):
                        ui.label(vtype).classes(chip(vtype))
                    ui.label(name).classes("w-40 font-semibold")
                    ui.label(f"Next number {acc.format_ref(prefix, nxt, width, suffix)}").classes("grow k-muted num")
                    icon_button("delete_outline", lambda s=sid: attempt(lambda: acc.delete_series(s), *done("Series deleted")),
                                "Delete", danger=True)
        with ui.row().classes("items-end gap-3 pt-2"):
            vt = ui.select(VOUCHER_TYPES, value="Sales", label="Type").classes("w-40")
            name = ui.input("Series name").classes("w-40")
            prefix = ui.input("Prefix", placeholder="INV-").classes("w-28")
            suffix = ui.input("Suffix", placeholder="/26").classes("w-28")
            width = ui.number("Digits", value=4, min=0, max=10, format="%d").classes("w-24")
            first = ui.number("First number", value=1, min=1, format="%d").classes("w-32")
            primary("Add series", "add", lambda: attempt(
                lambda: acc.add_series(vt.value, name.value, prefix.value, suffix.value, width.value or 0, first.value or 1),
                *done("Series added")))

    base = acc.base_currency()
    with card("Currencies", f"Books are kept in {base}. Rates are {base} per unit and fill in on vouchers, where you can change them."):
        with ui.row().classes("items-end gap-3"):
            code = ui.input("Base currency", value=base).classes("w-36")
            secondary("Save", "check", lambda: attempt(lambda: acc.set_base_currency(code.value), *done("Base currency saved")))
        for cur, cur_name, rate in acc.currencies():
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(cur).classes("k-chip k-tone-acc")
                ui.label(cur_name or "").classes("grow")
                new_rate = ui.number(f"Rate ({base})", value=rate, min=0).classes("w-40")
                secondary("Update", on_click=lambda c=cur, n=cur_name, r=new_rate: attempt(
                    lambda: acc.save_currency(c, n, r.value), *done(f"{c} rate updated")))
        with ui.row().classes("items-end gap-3 pt-2"):
            new_code = ui.input("Code", placeholder="USD").classes("w-28")
            new_name = ui.input("Name", placeholder="US dollar").classes("w-48")
            rate_in = ui.number(f"Rate ({base})", min=0).classes("w-40")
            primary("Add currency", "add", lambda: attempt(
                lambda: acc.save_currency(new_code.value, new_name.value, rate_in.value), *done("Currency added")))

    with card("Data", "Everything is kept in one SQLite file on this computer"):
        ui.label(db.DB_PATH).classes("k-chip k-pill k-still num self-start")
        secondary("Download a backup", "backup", lambda: download(db.backup(), f"khata-{dt.date.today().isoformat()}.db")) \
            .classes("self-start")
        hint("To restore, stop Khata and replace the file above with a backup.")
