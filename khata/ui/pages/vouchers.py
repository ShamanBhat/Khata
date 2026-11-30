from nicegui import ui

from ... import bills as billing
from ...accounting import (PDC_TYPES, Line, base_currency, currencies, format_ref, load_voucher, lock_date, money,
                           post_voucher, series_for, today)
from ...costing import centres
from ...db import GROUPS, VOUCHER_TYPES, q
from ..components import header
from ..router import navigate, page

NEW, AGST = "New ref", "Against"


def fill(rows, total):
    """Give the first allocation without an amount whatever is left of `total`, and drop empty ones."""
    left = round(total - sum(r[-1] or 0 for r in rows), 2)
    out = []
    for *key, amt in rows:
        if not amt:
            amt, left = left, 0
        if amt and amt > 0:
            out.append((*key, round(amt, 2)))
    return out


@page("Vouchers", "edit_note")
def vouchers(vid=None):
    base = base_currency()
    rates = {code: rate for code, _, rate in currencies()}
    ledgers = {r[0]: r[1:] for r in q("SELECT name,id,grp,billwise,currency FROM ledgers ORDER BY name")}
    names = list(ledgers)
    ledger_names = {v[0]: k for k, v in ledgers.items()}
    cc_ids = {name: cid for cid, name in centres()}
    cc_names = {cid: name for name, cid in cc_ids.items()}
    stock_ids = {r[1]: r[0] for r in q("SELECT id,name FROM stock_items ORDER BY name")}
    stock_names = {v: k for k, v in stock_ids.items()}

    def new_line(side="Dr"):
        return {"side": side, "ledger": None, "amount": None, "currency": base, "rate": 1.0, "instrument": "",
                "costs": [], "bills": []}

    def new_item():
        return {"item": None, "qty": None, "rate": None}

    def from_line(l):
        def loose(allocs):
            # A single allocation covering the whole line follows the line amount when it is edited.
            return [{**allocs[0], "amount": None}] if len(allocs) == 1 and allocs[0]["amount"] == round(abs(l.amount), 2) else allocs

        return {"side": "Dr" if l.amount >= 0 else "Cr", "ledger": ledger_names[l.ledger],
                "amount": abs(l.fc) if l.currency else abs(l.amount), "currency": l.currency or base,
                "rate": l.rate or 1.0, "instrument": l.instrument or "",
                "costs": loose([{"cc": cc_names.get(c), "amount": abs(a)} for c, a in l.costs]),
                "bills": loose([{"kind": NEW if k == "new" else AGST, "ref": r, "due": d or "", "amount": abs(a)}
                                for k, r, d, a in l.bills])}

    try:
        data = load_voucher(vid) if vid else None
    except ValueError as e:
        ui.notify(str(e), type="negative")
        data = vid = None
    if data:
        lines = [from_line(l) for l in data["lines"]]
        items = [{"item": stock_names[i], "qty": abs(qty), "rate": rate} for i, qty, rate in data["stock"]] or [new_item()]
    else:
        lines, items = [new_line(), new_line("Cr")], [new_item()]

    header(f"Edit {data['type']} {data['ref']}" if data else "New voucher", "Debits must equal credits")
    lock = lock_date()
    if data and lock and data["date"] <= lock:
        ui.label(f"This voucher is in a period locked up to {lock}, so it can't be changed.").classes("k-chip k-tone-neg")

    def open_refs(ledger_id):
        return {ref: f"{ref} · due {due} · {money(abs(pending))}"
                for _, ref, _, due, _, pending in billing.open_bills(ledger_id, exclude_voucher=vid)}

    def default_bill(ln, info):
        natural = "Dr" if GROUPS[info[1]] == "A" else "Cr"
        refs = open_refs(info[0])
        if ln["side"] != natural and refs:
            return {"kind": AGST, "ref": next(iter(refs)), "due": "", "amount": None}
        return {"kind": NEW, "ref": "", "due": "", "amount": None}

    def base_amount(ln):
        amt = ln["amount"] or 0
        return round(amt * (ln["rate"] or 0), 2) if ln["currency"] != base else round(amt, 2)

    def refresh():
        line_ui.refresh()
        totals.refresh()

    def ledger_changed(ln, name):
        info = ledgers.get(name)
        ln["ledger"], ln["instrument"] = name, ""
        ln["currency"] = (info and info[3]) or base
        ln["rate"] = rates.get(ln["currency"], 1.0)
        ln["bills"] = [default_bill(ln, info)] if info and info[2] else []
        ln["costs"] = [{"cc": None, "amount": None}] if info and cc_ids and GROUPS[info[1]] in ("I", "E") else []
        refresh()

    def currency_changed(ln, code):
        ln["currency"], ln["rate"] = code, rates.get(code, 1.0)
        refresh()

    def kind_changed(ln, b, kind):
        b["kind"], b["ref"] = kind, None if kind == AGST else ""
        line_ui.refresh()

    with ui.card().classes("k-card w-full gap-4"):
        with ui.row().classes("items-end gap-4"):
            vtype = ui.select(VOUCHER_TYPES, value=data["type"] if data else "Payment", label="Type",
                              on_change=lambda: set_series()).props("outlined dense").classes("w-44")
            series = ui.select({}, label="Series").props("outlined dense").classes("w-56")
            date = ui.input("Date", value=data["date"] if data else today()).props("type=date outlined dense").classes("w-48")
            pdc = ui.switch("Post-dated", value=data["pdc"] if data else False)
            pdc.bind_visibility_from(vtype, "value", backward=lambda v: v in PDC_TYPES)

        def set_series(keep=None):
            opts = {sid: f"{name} · next {format_ref(prefix, nxt, width, suffix)}"
                    for sid, name, prefix, suffix, width, _, nxt in series_for(vtype.value)}
            series.set_options(opts, value=keep if keep in opts else next(iter(opts)))
            series.set_visibility(len(opts) > 1)

        set_series(data["series_id"] if data else None)

        def bills_ui(ln, info):
            refs = open_refs(info[0])
            with ui.column().classes("k-sub gap-1"):
                ui.label("Bills").classes("k-muted text-xs font-bold uppercase")
                for b in ln["bills"]:
                    with ui.row().classes("items-center gap-2"):
                        ui.select([NEW, AGST], value=b["kind"], on_change=lambda e, b=b: kind_changed(ln, b, e.value)) \
                            .bind_value(b, "kind").props("outlined dense").classes("w-32")
                        if b["kind"] == NEW:
                            ui.input("Bill ref", placeholder="Voucher number").bind_value(b, "ref").props("outlined dense").classes("w-40")
                            ui.input("Due date").bind_value(b, "due").props("type=date outlined dense").classes("w-44")
                        else:
                            b["ref"] = b["ref"] or None
                            opts = {**refs, **({b["ref"]: b["ref"]} if b["ref"] and b["ref"] not in refs else {})}
                            ui.select(opts, label="Bill").bind_value(b, "ref").props("outlined dense").classes("w-72")
                        ui.number(f"Amount ({base})", format="%.2f", min=0, placeholder="Rest of line").bind_value(b, "amount") \
                            .props("outlined dense").classes("w-40")
                        ui.button(icon="close", on_click=lambda b=b: (ln["bills"].remove(b), line_ui.refresh())).props("flat round dense")
                ui.button("Add bill", icon="add", on_click=lambda: (ln["bills"].append(default_bill(ln, info)), line_ui.refresh())) \
                    .props("flat dense no-caps")

        def costs_ui(ln):
            with ui.column().classes("k-sub gap-1"):
                ui.label("Cost centres").classes("k-muted text-xs font-bold uppercase")
                for c in ln["costs"]:
                    with ui.row().classes("items-center gap-2"):
                        ui.select(list(cc_ids), label="Cost centre").bind_value(c, "cc").props("outlined dense").classes("w-56")
                        ui.number(f"Amount ({base})", format="%.2f", min=0, placeholder="Rest of line").bind_value(c, "amount") \
                            .props("outlined dense").classes("w-40")
                        ui.button(icon="close", on_click=lambda c=c: (ln["costs"].remove(c), line_ui.refresh())).props("flat round dense")
                ui.button("Add cost centre", icon="add",
                          on_click=lambda: (ln["costs"].append({"cc": None, "amount": None}), line_ui.refresh())).props("flat dense no-caps")

        @ui.refreshable
        def line_ui():
            for ln in lines:
                info = ledgers.get(ln["ledger"])
                foreign = ln["currency"] != base
                with ui.column().classes("w-full gap-1"):
                    with ui.row().classes("items-center gap-3"):
                        ui.toggle(["Dr", "Cr"], value=ln["side"], on_change=lambda: totals.refresh()).bind_value(ln, "side").props("no-caps")
                        ui.select(names, label="Ledger", with_input=True, value=ln["ledger"],
                                  on_change=lambda e, l=ln: ledger_changed(l, e.value)).props("outlined dense").classes("w-72")
                        if rates:
                            ui.select([base, *rates], label="Currency", value=ln["currency"],
                                      on_change=lambda e, l=ln: currency_changed(l, e.value)).props("outlined dense").classes("w-28")
                        ui.number("Amount" + (f" ({ln['currency']})" if foreign else ""), format="%.2f", min=0,
                                  value=ln["amount"], on_change=lambda: totals.refresh()).bind_value(ln, "amount") \
                            .props("outlined dense").classes("w-40")
                        if foreign:
                            ui.number(f"Rate ({base})", min=0, value=ln["rate"], on_change=lambda: totals.refresh()) \
                                .bind_value(ln, "rate").props("outlined dense").classes("w-32")
                        if info and info[1] == "Bank Accounts":
                            ui.input("Cheque / ref no.").bind_value(ln, "instrument").props("outlined dense").classes("w-40")
                        ui.button(icon="close", on_click=lambda l=ln: (lines.remove(l), refresh())).props("flat round dense")
                    if info and info[2]:
                        bills_ui(ln, info)
                    if info and cc_ids and GROUPS[info[1]] in ("I", "E"):
                        costs_ui(ln)

        @ui.refreshable
        def totals():
            dr = round(sum(base_amount(l) for l in lines if l["side"] == "Dr"), 2)
            cr = round(sum(base_amount(l) for l in lines if l["side"] == "Cr"), 2)
            with ui.row().classes("items-center gap-2"):
                ui.label(f"Debit {money(dr)}").classes("k-chip k-still k-pill num")
                ui.label(f"Credit {money(cr)}").classes("k-chip k-still k-pill num")
                if dr != cr:
                    ui.label(f"Difference {money(abs(dr - cr))}").classes("k-chip k-still k-tone-neg num")

        line_ui()
        with ui.row().classes("items-center justify-between w-full"):
            ui.button("Add line", icon="add", on_click=lambda: (lines.append(new_line()), refresh())).props("flat no-caps")
            totals()

        items_box = ui.column().classes("w-full gap-2")
        with items_box:
            ui.separator()
            ui.label("Stock items").classes("font-bold")
            if not stock_ids:
                ui.label("Add items on the Stock page to link them to Sales and Purchase vouchers.").classes("k-muted")

            @ui.refreshable
            def item_ui():
                for it in items if stock_ids else []:
                    with ui.row().classes("items-center gap-3"):
                        ui.select(list(stock_ids), label="Item").bind_value(it, "item").props("outlined dense").classes("w-56")
                        ui.number("Quantity", min=0).bind_value(it, "qty").props("outlined dense").classes("w-32")
                        ui.number("Rate", min=0).bind_value(it, "rate").props("outlined dense").classes("w-32")
                        ui.button(icon="close", on_click=lambda i=it: (items.remove(i), item_ui.refresh())).props("flat round dense")

            def fill_amounts():
                total = round(sum((i["qty"] or 0) * (i["rate"] or 0) for i in items), 2)
                for ln in lines:
                    ln["amount"] = total
                refresh()
                ui.notify(f"Amounts set to {money(total)}")

            item_ui()
            if stock_ids:
                with ui.row().classes("gap-2"):
                    ui.button("Add item", icon="add", on_click=lambda: (items.append(new_item()), item_ui.refresh())).props("flat no-caps")
                    ui.button("Fill amounts from items", icon="calculate", on_click=fill_amounts).props("flat no-caps")
        items_box.bind_visibility_from(vtype, "value", backward=lambda v: v in ("Sales", "Purchase"))
        narration = ui.input("Narration", value=data["narration"] if data else "").props("outlined dense").classes("w-full max-w-2xl")

        def to_line(ln):
            lid, grp, billwise, _ = ledgers[ln["ledger"]]
            sign = 1 if ln["side"] == "Dr" else -1
            foreign = ln["currency"] != base
            total = base_amount(ln)
            costs = fill([(cc_ids[c["cc"]], c["amount"]) for c in ln["costs"] if c["cc"]], total) \
                if GROUPS[grp] in ("I", "E") else []
            bills = fill([("new" if b["kind"] == NEW else "agst", b["ref"] or "", b["due"] or None, b["amount"])
                          for b in ln["bills"] if b["kind"] == NEW or b["ref"]], total) if billwise else []
            return Line(lid, sign * total, ln["currency"] if foreign else None, sign * ln["amount"] if foreign else None,
                        ln["rate"] if foreign else None, ln["instrument"],
                        [(c, sign * a) for c, a in costs], [(k, r, d, sign * a) for k, r, d, a in bills])

        def save():
            used = [l for l in lines if l["ledger"] and l["amount"]]
            if len(used) < 2:
                return ui.notify("Add at least two lines with a ledger and amount", type="negative")
            stock = []
            if vtype.value in ("Sales", "Purchase"):
                stock = [(stock_ids[it["item"]], -it["qty"] if vtype.value == "Sales" else it["qty"], it["rate"] or 0)
                         for it in items if it["item"] and it["qty"]]
            try:
                new_id, _ = post_voucher(date.value, vtype.value, narration.value, [to_line(l) for l in used], stock,
                                         voucher_id=vid, series_id=series.value, pdc=pdc.value and vtype.value in PDC_TYPES)
            except ValueError as e:
                return ui.notify(str(e), type="negative")
            label = q("SELECT type||' '||ref FROM vouchers WHERE id=?", new_id)[0][0]
            ui.notify(f"{label} {'updated' if vid else 'saved'}", type="positive")
            navigate("Day book")

        with ui.row().classes("gap-2 mt-2"):
            ui.button("Update voucher" if vid else "Save voucher", icon="check", on_click=save).props("unelevated no-caps rounded").classes("px-6")
            if vid:
                ui.button("Cancel", on_click=lambda: navigate("Day book")).props("flat no-caps")
