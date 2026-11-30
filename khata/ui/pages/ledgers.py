from nicegui import ui

from ... import gst, tds
from ...accounting import (DEDUCTEE_TYPES, balances, base_currency, create_ledger, currencies, drcr, fc_balance, ledger_details,
                           money, revalue, today, update_ledger)
from ...db import GROUPS, PARTY_GROUPS, q
from ...inventory import price_lists
from ..components import header, table
from ..router import navigate, page

STATE_OPTIONS = {code: f"{code} {name}" for code, name in gst.STATES.items()}
PARTY_KEYS = ("gstin", "gst_type", "state", "pan", "deductee", "address", "city", "pin", "price_list_id")
ITEM_KEYS = ("hsn", "gst_rate", "tax_section")


def details_form(values, grp):
    """GST, TDS and address inputs. `grp` is the group select, or a fixed group name. Returns a reader for the values."""
    sections = {code: f"{code} {name} ({kind})" for code, kind, name, *_ in tds.sections()}
    f = {}
    with ui.expansion("GST, TDS and address", icon="receipt_long").classes("w-full") as box:
        party = ui.column().classes("gap-2")
        with party:
            with ui.row().classes("items-end gap-3"):
                f["gstin"] = ui.input("GSTIN", value=values.get("gstin") or "").props("outlined dense").classes("w-48")
                f["gst_type"] = ui.select(list(gst.REG_TYPES), value=values.get("gst_type"), label="GST registration") \
                    .props("outlined dense clearable").classes("w-44")
                f["state"] = ui.select(STATE_OPTIONS, value=values.get("state"), label="State", with_input=True) \
                    .props("outlined dense clearable").classes("w-56")
                f["pan"] = ui.input("PAN", value=values.get("pan") or "").props("outlined dense").classes("w-36")
                f["deductee"] = ui.select(list(DEDUCTEE_TYPES), value=values.get("deductee"), label="Deductee type") \
                    .props("outlined dense clearable").classes("w-44")
            with ui.row().classes("items-end gap-3"):
                f["address"] = ui.input("Address", value=values.get("address") or "").props("outlined dense").classes("w-96")
                f["city"] = ui.input("City", value=values.get("city") or "").props("outlined dense").classes("w-40")
                f["pin"] = ui.input("PIN", value=values.get("pin") or "").props("outlined dense").classes("w-28")
                f["price_list_id"] = ui.select(dict(price_lists()), value=values.get("price_list_id"), label="Price list") \
                    .props("outlined dense clearable").classes("w-44")
        item = ui.row().classes("items-end gap-3")
        with item:
            f["hsn"] = ui.input("HSN/SAC", value=values.get("hsn") or "").props("outlined dense").classes("w-32")
            f["gst_rate"] = ui.select(list(gst.RATES), value=values.get("gst_rate"), label="GST rate %") \
                .props("outlined dense clearable").classes("w-32")
            f["tax_section"] = ui.select(sections, value=values.get("tax_section"), label="TDS/TCS section") \
                .props("outlined dense clearable").classes("w-80")

    def income_or_expense(g):
        return GROUPS.get(g) in ("I", "E")

    if isinstance(grp, str):
        party.set_visibility(not income_or_expense(grp))
        item.set_visibility(income_or_expense(grp))
    else:
        party.bind_visibility_from(grp, "value", backward=lambda g: not income_or_expense(g))
        item.bind_visibility_from(grp, "value", backward=income_or_expense)
    box.value = any(values.get(k) for k in PARTY_KEYS + ITEM_KEYS)

    def read():
        g = grp if isinstance(grp, str) else grp.value
        keys = ITEM_KEYS if income_or_expense(g) else PARTY_KEYS
        return {k: f[k].value if k == "gst_rate" else (f[k].value or None) for k in keys}

    return read


def edit_dialog(lid):
    d = ledger_details(lid)
    with ui.dialog() as dlg, ui.card().classes("k-card w-[60rem] max-w-full gap-3"):
        ui.label(f"Edit {d['name']}").classes("text-2xl font-extrabold")
        ui.label(d["grp"]).classes("k-muted")
        with ui.row().classes("items-end gap-3"):
            name = ui.input("Name", value=d["name"]).props("outlined dense").classes("w-64")
            billwise = ui.switch("Bill-by-bill", value=bool(d["billwise"]))
            days = ui.number("Credit days", value=d["credit_days"] or 0, min=0, format="%d").props("outlined dense").classes("w-32")
        read = details_form(d, d["grp"])

        def save():
            try:
                update_ledger(lid, name.value, billwise.value, days.value or 0, **read())
            except ValueError as e:
                return ui.notify(str(e), type="negative")
            dlg.close()
            ui.notify("Ledger updated", type="positive")
            navigate("Ledgers")

        with ui.row().classes("gap-2"):
            ui.button("Save", icon="check", on_click=save).props("unelevated no-caps rounded")
            ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
    dlg.open()


def statement(lid):
    name, opening, cur, opening_fc = q("SELECT name,opening,currency,opening_fc FROM ledgers WHERE id=?", lid)[0]
    rows = q("""SELECT p.date,v.type||' '||v.ref,p.amount,p.currency,p.fc_amount FROM posted p
                JOIN vouchers v ON v.id=p.voucher_id WHERE p.ledger_id=? ORDER BY p.date,p.id""", lid)
    run_bal = opening
    out = [{"Date": "", "Particulars": "Opening balance", "Debit": "", "Credit": "", "Balance": drcr(opening)}]
    if cur:
        out[0][cur] = money(opening_fc or 0)
    for d, p, a, c, fc in rows:
        run_bal += a
        row = {"Date": d, "Particulars": p, "Debit": money(a) if a > 0 else "", "Credit": money(-a) if a < 0 else "", "Balance": drcr(run_bal)}
        if cur:
            row[cur] = money(fc) if c == cur and fc is not None else ""
        out.append(row)
    with ui.dialog() as dlg, ui.card().classes("k-card w-[56rem] max-w-full"):
        ui.label(name).classes("text-2xl font-extrabold")
        table(["Date", "Particulars", "Debit", "Credit", "Balance"] + ([cur] if cur else []), out)
        if cur:
            base = base_currency()
            fc = fc_balance(lid)[1]
            ui.label(f"Balance {drcr(fc)} {cur}, carried at {drcr(run_bal)} {base}").classes("font-bold")
            with ui.row().classes("items-end gap-3"):
                rate = ui.number(f"Rate ({base} per {cur})", value={c: r for c, _, r in currencies()}.get(cur), min=0) \
                    .props("outlined dense").classes("w-48")
                date = ui.input("Date", value=today()).props("type=date outlined dense").classes("w-44")

                def go():
                    try:
                        revalue(lid, rate.value, date.value)
                    except ValueError as e:
                        return ui.notify(str(e), type="negative")
                    dlg.close()
                    ui.notify("Exchange difference posted to Exchange Gain/Loss", type="positive")
                    navigate("Ledgers")

                ui.button("Revalue", icon="currency_exchange", on_click=go).props("unelevated no-caps rounded")
        with ui.row().classes("gap-2"):
            ui.button("Edit details", icon="edit", on_click=lambda: (dlg.close(), edit_dialog(lid))).props("flat no-caps")
            ui.button("Close", on_click=dlg.close).props("flat no-caps")
    dlg.open()


@page("Ledgers", "account_balance")
def ledgers():
    header("Ledgers", "Accounts grouped the way Tally does")
    base = base_currency()
    codes = [c for c, _, _ in currencies()]
    with ui.card().classes("k-card w-full"):
        with ui.row().classes("items-end gap-3"):
            name = ui.input("Name").props("outlined dense").classes("w-56")
            grp = ui.select(list(GROUPS), label="Group", value="Sundry Debtors",
                            on_change=lambda e: billwise.set_value(e.value in PARTY_GROUPS)).props("outlined dense").classes("w-56")
            cur = ui.select([base, *codes], value=base, label="Currency").props("outlined dense").classes("w-28") if codes else None
            opening = ui.number("Opening balance", value=0, format="%.2f").props("outlined dense").classes("w-44")
            side = ui.toggle(["Dr", "Cr"], value="Dr")
            billwise = ui.switch("Bill-by-bill", value=True)
            days = ui.number("Credit days", value=0, min=0, format="%d").props("outlined dense").classes("w-32")
            days.bind_visibility_from(billwise, "value")
        read = details_form({}, grp)

        def add():
            try:
                create_ledger(name.value, grp.value, (opening.value or 0) * (1 if side.value == "Dr" else -1),
                              cur.value if cur else None, billwise.value, days.value or 0, **read())
            except ValueError as e:
                return ui.notify(str(e), type="negative")
            navigate("Ledgers")

        ui.button("Create ledger", icon="add", on_click=add).props("unelevated no-caps rounded")
    fx = dict(q("SELECT id,currency FROM ledgers WHERE currency IS NOT NULL"))
    gstins = dict(q("SELECT id,gstin FROM ledgers WHERE gstin IS NOT NULL"))
    with ui.card().classes("k-card w-full"):
        for lid, nm, g, bal in balances():
            with ui.row().classes("k-row w-full items-center no-wrap gap-4 cursor-pointer").on("click", lambda i=lid: statement(i)):
                ui.label(nm[:1].upper()).classes("k-icon k-tone-acc font-bold")
                ui.label(nm).classes("w-48 font-semibold")
                ui.label(f"{g} · {gstins[lid]}" if lid in gstins else g).classes("grow k-muted")
                if lid in fx:
                    ui.label(f"{drcr(fc_balance(lid)[1])} {fx[lid]}").classes("w-44 text-right num k-muted")
                ui.label(drcr(bal)).classes("w-40 text-right num font-semibold")
