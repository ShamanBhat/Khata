from nicegui import ui

from ... import accounting as acc, gst
from ...db import VOUCHER_TYPES
from ..components import header
from ..router import navigate, page
from ..theme import chip

STATE_OPTIONS = {code: f"{code} {name}" for code, name in gst.STATES.items()}


def attempt(action, message):
    """Run a settings change, show the outcome and redraw the page."""
    try:
        action()
    except ValueError as e:
        return ui.notify(str(e), type="negative")
    ui.notify(message, type="positive")
    navigate("Settings")


@page("Settings", "tune")
def settings():
    header("Settings", "Business details, period lock, voucher numbering and currencies")

    with ui.card().classes("k-card w-full gap-3"):
        ui.label("Business and GST").classes("text-lg font-bold")
        ui.label("Used on GST returns, e-invoices, e-way bills and TDS challans. The state comes from the GSTIN.") \
            .classes("k-muted text-sm")
        co = gst.company()
        with ui.row().classes("items-end gap-3"):
            legal = ui.input("Legal name", value=co["name"]).props("outlined dense").classes("w-64")
            trade = ui.input("Trade name", value=co["trade_name"]).props("outlined dense").classes("w-56")
            gstin = ui.input("GSTIN", value=co["gstin"]).props("outlined dense").classes("w-48")
            state = ui.select(STATE_OPTIONS, value=co["state"] or None, label="State", with_input=True) \
                .props("outlined dense").classes("w-56")
            tan = ui.input("TAN", value=co["tan"]).props("outlined dense").classes("w-36")
        with ui.row().classes("items-end gap-3"):
            address = ui.input("Address", value=co["address"]).props("outlined dense").classes("w-96")
            city = ui.input("City", value=co["city"]).props("outlined dense").classes("w-40")
            pin = ui.input("PIN", value=co["pin"]).props("outlined dense").classes("w-28")
            einv = ui.switch("E-invoicing applies", value=co["einvoicing"])
            ui.button("Save", icon="check", on_click=lambda: attempt(lambda: gst.save_company(
                legal.value, trade.value, gstin.value, state.value, address.value, city.value, pin.value, tan.value, einv.value),
                "Business details saved")).props("unelevated no-caps rounded")

    with ui.card().classes("k-card w-full gap-3"):
        ui.label("Period lock").classes("text-lg font-bold")
        lock = acc.lock_date()
        ui.label(f"Books are locked up to {lock}." if lock else "No period is locked.").classes("font-semibold")
        ui.label("Vouchers dated on or before the lock date can't be added, edited or deleted.").classes("k-muted text-sm")
        with ui.row().classes("items-end gap-3"):
            upto = ui.input("Lock books up to", value=lock or "").props("type=date outlined dense").classes("w-48")

            def set_lock():
                if not upto.value:
                    return ui.notify("Choose a date to lock up to", type="negative")
                attempt(lambda: acc.set_lock_date(upto.value), "Period locked")

            ui.button("Lock", icon="lock", on_click=set_lock).props("unelevated no-caps rounded")
            if lock:
                ui.button("Unlock", icon="lock_open", on_click=lambda: attempt(lambda: acc.set_lock_date(None), "Period unlocked")) \
                    .props("flat no-caps")

    with ui.card().classes("k-card w-full gap-3"):
        ui.label("Voucher number series").classes("text-lg font-bold")
        ui.label("Each series numbers its vouchers separately, with an optional prefix, suffix and fixed digits, such as INV-0001.") \
            .classes("k-muted text-sm")
        for vtype in VOUCHER_TYPES:
            for sid, name, prefix, suffix, width, _, nxt in acc.series_for(vtype):
                with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                    ui.label(vtype).classes(f"{chip(vtype)} w-28 text-center")
                    ui.label(name).classes("w-40 font-semibold")
                    ui.label(f"Next number {acc.format_ref(prefix, nxt, width, suffix)}").classes("grow k-muted num")
                    ui.button(icon="delete_outline", on_click=lambda s=sid: attempt(lambda: acc.delete_series(s), "Series deleted")) \
                        .props("flat round dense color=negative")
        ui.separator()
        with ui.row().classes("items-end gap-3"):
            vt = ui.select(VOUCHER_TYPES, value="Sales", label="Type").props("outlined dense").classes("w-36")
            name = ui.input("Series name").props("outlined dense").classes("w-40")
            prefix = ui.input("Prefix", placeholder="INV-").props("outlined dense").classes("w-28")
            suffix = ui.input("Suffix", placeholder="/26").props("outlined dense").classes("w-28")
            width = ui.number("Digits", value=4, min=0, max=10, format="%d").props("outlined dense").classes("w-24")
            first = ui.number("First number", value=1, min=1, format="%d").props("outlined dense").classes("w-32")
            ui.button("Add series", icon="add", on_click=lambda: attempt(
                lambda: acc.add_series(vt.value, name.value, prefix.value, suffix.value, width.value or 0, first.value or 1),
                "Series added")).props("unelevated no-caps rounded")

    with ui.card().classes("k-card w-full gap-3"):
        ui.label("Currencies").classes("text-lg font-bold")
        base = acc.base_currency()
        ui.label(f"Books are kept in {base}. Rates are {base} per unit and fill in on vouchers, where you can change them.") \
            .classes("k-muted text-sm")
        with ui.row().classes("items-end gap-3"):
            code = ui.input("Base currency", value=base).props("outlined dense").classes("w-36")
            ui.button("Save", on_click=lambda: attempt(lambda: acc.set_base_currency(code.value), "Base currency saved")) \
                .props("flat no-caps")
        for cur, cur_name, rate in acc.currencies():
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(cur).classes("k-chip k-tone-acc")
                ui.label(cur_name or "").classes("grow")
                new_rate = ui.number(f"Rate ({base})", value=rate, min=0).props("outlined dense").classes("w-40")
                ui.button("Update", on_click=lambda c=cur, n=cur_name, r=new_rate: attempt(
                    lambda: acc.save_currency(c, n, r.value), f"{c} rate updated")).props("flat no-caps")
        ui.separator()
        with ui.row().classes("items-end gap-3"):
            new_code = ui.input("Code", placeholder="USD").props("outlined dense").classes("w-28")
            new_name = ui.input("Name", placeholder="US dollar").props("outlined dense").classes("w-48")
            rate_in = ui.number(f"Rate ({base})", min=0).props("outlined dense").classes("w-40")
            ui.button("Add currency", icon="add", on_click=lambda: attempt(
                lambda: acc.save_currency(new_code.value, new_name.value, rate_in.value), "Currency added")) \
                .props("unelevated no-caps rounded")
