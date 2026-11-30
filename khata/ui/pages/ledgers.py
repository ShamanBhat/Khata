from nicegui import ui

from ...accounting import balances, base_currency, create_ledger, currencies, drcr, fc_balance, money, revalue, today
from ...db import GROUPS, PARTY_GROUPS, q
from ..components import header, table
from ..router import navigate, page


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

            def add():
                try:
                    create_ledger(name.value, grp.value, (opening.value or 0) * (1 if side.value == "Dr" else -1),
                                  cur.value if cur else None, billwise.value, days.value or 0)
                except ValueError as e:
                    return ui.notify(str(e), type="negative")
                navigate("Ledgers")

            ui.button("Create ledger", icon="add", on_click=add).props("unelevated no-caps rounded")
    fx = dict(q("SELECT id,currency FROM ledgers WHERE currency IS NOT NULL"))
    with ui.card().classes("k-card w-full"):
        for lid, nm, g, bal in balances():
            with ui.row().classes("k-row w-full items-center no-wrap gap-4 cursor-pointer").on("click", lambda i=lid: statement(i)):
                ui.label(nm[:1].upper()).classes("k-icon k-tone-acc font-bold")
                ui.label(nm).classes("w-48 font-semibold")
                ui.label(g).classes("grow k-muted")
                if lid in fx:
                    ui.label(f"{drcr(fc_balance(lid)[1])} {fx[lid]}").classes("w-44 text-right num k-muted")
                ui.label(drcr(bal)).classes("w-40 text-right num font-semibold")
