from nicegui import ui

from ... import accounting as acc, gst, inventory as inv, reports as rpt, tds
from ...common import drcr, today
from ...db import GROUPS, PARTY_GROUPS
from ..components import STATE_OPTIONS, attempt, avatar, card, dialog, empty, footer, header, primary, secondary, subhead
from ..reportview import drill_dialog, export_menu, render
from ..router import navigate, page

PARTY_KEYS = ("gstin", "gst_type", "state", "pan", "deductee", "address", "city", "pin", "price_list_id")
ITEM_KEYS = ("hsn", "gst_rate", "tax_section")
NATURES = {"All": None, "Assets": "A", "Liabilities": "L", "Income": "I", "Expenses": "E"}
TONES = {"A": "pos", "L": "neg", "I": "acc", "E": "warn"}


def details_form(values, grp):
    """GST, TDS and address inputs. `grp` is the group select, or a fixed group name. Returns a reader for the values."""
    sections = {code: f"{code} {name} ({kind})" for code, kind, name, *_ in tds.sections()}
    f = {}
    with ui.expansion("GST, TDS and address", icon="receipt_long").classes("w-full") as box:
        party = ui.column().classes("gap-2 p-3")
        with party:
            with ui.row().classes("items-end gap-3"):
                f["gstin"] = ui.input("GSTIN", value=values.get("gstin") or "").classes("w-48")
                f["gst_type"] = ui.select(list(gst.REG_TYPES), value=values.get("gst_type"), label="GST registration") \
                    .props("clearable").classes("w-44")
                f["state"] = ui.select(STATE_OPTIONS, value=values.get("state"), label="State", with_input=True) \
                    .props("clearable").classes("w-56")
                f["pan"] = ui.input("PAN", value=values.get("pan") or "").classes("w-36")
                f["deductee"] = ui.select(list(acc.DEDUCTEE_TYPES), value=values.get("deductee"), label="Deductee type") \
                    .props("clearable").classes("w-44")
            with ui.row().classes("items-end gap-3"):
                f["address"] = ui.input("Address", value=values.get("address") or "").classes("w-96")
                f["city"] = ui.input("City", value=values.get("city") or "").classes("w-40")
                f["pin"] = ui.input("PIN", value=values.get("pin") or "").classes("w-28")
                f["price_list_id"] = ui.select(dict(inv.price_lists()), value=values.get("price_list_id"), label="Price list") \
                    .props("clearable").classes("w-44")
        item = ui.row().classes("items-end gap-3 p-3")
        with item:
            f["hsn"] = ui.input("HSN/SAC", value=values.get("hsn") or "").classes("w-32")
            f["gst_rate"] = ui.select(list(gst.RATES), value=values.get("gst_rate"), label="GST rate %").props("clearable").classes("w-32")
            f["tax_section"] = ui.select(sections, value=values.get("tax_section"), label="TDS/TCS section") \
                .props("clearable").classes("w-80")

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


def new_dialog():
    base = acc.base_currency()
    codes = [c for c, _, _ in acc.currencies()]
    with dialog("New ledger", "An account such as a customer, supplier, bank, income or expense", "60rem") as dlg:
        with ui.row().classes("items-end gap-3"):
            name = ui.input("Name").props("autofocus").classes("w-56")
            grp = ui.select(list(GROUPS), label="Group", value="Sundry Debtors",
                            on_change=lambda e: billwise.set_value(e.value in PARTY_GROUPS)).classes("w-56")
            cur = ui.select([base, *codes], value=base, label="Currency").classes("w-28") if codes else None
        with ui.row().classes("items-end gap-3"):
            opening = ui.number("Opening balance", value=0, format="%.2f").classes("w-44")
            side = ui.toggle(["Dr", "Cr"], value="Dr").props("no-caps unelevated toggle-color=primary")
            billwise = ui.switch("Bill-by-bill", value=True)
            days = ui.number("Credit days", value=0, min=0, format="%d").classes("w-32")
            days.bind_visibility_from(billwise, "value")
        read = details_form({}, grp)

        def save():
            attempt(lambda: acc.create_ledger(name.value, grp.value, (opening.value or 0) * (1 if side.value == "Dr" else -1),
                                              cur.value if cur else None, billwise.value, days.value or 0, **read()),
                    f"Ledger {(name.value or '').strip()} created", lambda: (dlg.close(), navigate("Ledgers")))

        footer(dlg, save, "Create ledger", "add")


def edit_dialog(lid):
    d = acc.ledger_details(lid)
    with dialog(f"Edit {d['name']}", d["grp"], "60rem") as dlg:
        with ui.row().classes("items-end gap-3"):
            name = ui.input("Name", value=d["name"]).classes("w-64")
            billwise = ui.switch("Bill-by-bill", value=bool(d["billwise"]))
            days = ui.number("Credit days", value=d["credit_days"] or 0, min=0, format="%d").classes("w-32")
        read = details_form(d, d["grp"])
        footer(dlg, lambda: attempt(lambda: acc.update_ledger(lid, name.value, billwise.value, days.value or 0, **read()),
                                    "Ledger updated", lambda: (dlg.close(), navigate("Ledgers"))))


def statement(lid):
    rep = rpt.ledger_vouchers(lid)
    fc = acc.fc_balance(lid)
    with dialog(rep.title, f"{acc.ledger_details(lid)['grp']} · every entry with a running balance", "64rem") as dlg:
        with dlg.actions:
            secondary("Edit details", "edit", lambda: (dlg.close(), edit_dialog(lid)))
            export_menu(lambda: [rep], rep.title)
        render(rep, lambda t: drill_dialog(t), titled=False)
        if fc:
            cur, amount = fc
            base = acc.base_currency()
            subhead("Revalue", f"Balance {drcr(amount)} {cur}, carried at {drcr(rep.rows[-1].cells[5])} {base}. "
                               "Revaluing posts the difference to Exchange Gain/Loss.")
            with ui.row().classes("items-end gap-3"):
                rate = ui.number(f"Rate ({base} per {cur})", value={c: r for c, _, r in acc.currencies()}.get(cur), min=0).classes("w-48")
                date = ui.input("Date", value=today()).props("type=date").classes("w-44")
                primary("Revalue", "currency_exchange", lambda: attempt(
                    lambda: acc.revalue(lid, rate.value, date.value), "Exchange difference posted",
                    lambda: (dlg.close(), navigate("Ledgers"))))


@page("Ledgers", "account_balance", "Books", "Accounts in Tally's groups. Click one for its statement.")
def ledgers(new=False):
    with header("Ledgers"):
        primary("New ledger", "add", new_dialog)
    rows = acc.ledger_overview()
    with card():
        with ui.row().classes("items-end gap-3 w-full"):
            search = ui.input("Search", placeholder="Name or GSTIN", on_change=lambda: body.refresh()) \
                .props("clearable debounce=250").classes("grow min-w-[14rem]")
            nature = ui.toggle(list(NATURES), value="All", on_change=lambda: body.refresh()).props("no-caps unelevated toggle-color=primary")

        @ui.refreshable
        def body():
            text = (search.value or "").strip().lower()
            shown = [r for r in rows if (NATURES[nature.value] in (None, GROUPS[r[2]]))
                     and (not text or text in r[1].lower() or text in (r[6] or "").lower())]
            if not shown:
                return empty("No ledgers match.", "search")
            for grp in GROUPS:
                members = [r for r in shown if r[2] == grp]
                if not members:
                    continue
                with ui.row().classes("w-full items-center justify-between pt-3 px-3"):
                    ui.label(grp).classes("k-label")
                    ui.label(drcr(sum(r[3] for r in members))).classes("k-muted text-sm num")
                for lid, name, _, balance, cur, fc, gstin in members:
                    with ui.row().classes("k-row k-link w-full items-center no-wrap gap-4").on("click", lambda i=lid: statement(i)):
                        avatar(name, TONES[GROUPS[grp]])
                        with ui.column().classes("gap-0 grow min-w-0"):
                            ui.label(name).classes("font-semibold ellipsis")
                            if gstin:
                                ui.label(gstin).classes("k-muted text-xs num")
                        if cur:
                            ui.label(f"{drcr(fc)} {cur}").classes("k-chip k-pill k-still num")
                        ui.label(drcr(balance)).classes("w-40 text-right num font-semibold")
                        ui.icon("chevron_right").classes("k-go")

        body()
    if new:
        new_dialog()
