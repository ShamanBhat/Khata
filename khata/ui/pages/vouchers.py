from nicegui import ui

from ... import bills as billing, gst, orders, tds
from ...accounting import (PDC_TYPES, TAX_PAYABLE, Line, base_currency, currencies, ensure_ledger, format_ref, load_voucher,
                           lock_date, money, post_voucher, series_for, today)
from ...costing import centres
from ...db import ACCOUNTING_TYPES, GROUPS, PARTY_GROUPS, q
from ...gst import GstInfo
from ...inventory import price_for
from .. import stockrows
from ..components import header
from ..router import navigate, page

NEW, AGST = "New ref", "Against"
STATE_OPTIONS = {code: f"{code} {name}" for code, name in gst.STATES.items()}
TAX_LEDGERS = set(gst.TAX_LEDGERS["out"] + gst.TAX_LEDGERS["in"])
LEDGER_COLUMNS = "SELECT name,id,grp,billwise,currency,hsn,gst_rate,tax_section FROM ledgers"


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
def vouchers(vid=None, from_order=None, from_delivery=None):
    base = base_currency()
    co = gst.company()
    rates = {code: rate for code, _, rate in currencies()}
    # Ledger name -> (id, group, billwise, currency, hsn, gst rate, TDS/TCS section)
    ledgers = {r[0]: r[1:] for r in q(f"{LEDGER_COLUMNS} ORDER BY name")}
    names = list(ledgers)
    ledger_names = {v[0]: k for k, v in ledgers.items()}
    cc_ids = {name: cid for cid, name in centres()}
    cc_names = {cid: name for name, cid in cc_ids.items()}
    item_tax = {r[0]: r[1:] for r in q("SELECT name,hsn,gst_rate,uqc FROM stock_items")}
    section_kind = dict(q("SELECT code,kind FROM tax_sections"))

    def remember(lid):
        """Add a ledger created after the page opened, such as a tax ledger, and return its name."""
        row = q(f"{LEDGER_COLUMNS} WHERE id=?", lid)[0]
        if row[0] not in ledgers:
            ledgers[row[0]], ledger_names[lid] = row[1:], row[0]
            names.append(row[0])
        return row[0]

    def new_row(hsn="", desc="", uqc=None, qty=None, taxable=None, rate=None):
        return {"hsn": hsn, "desc": desc, "uqc": uqc, "qty": qty, "taxable": taxable, "rate": rate}

    def new_line(side="Dr"):
        return {"side": side, "ledger": None, "amount": None, "currency": base, "rate": 1.0, "instrument": "",
                "costs": [], "bills": []}

    def book(grp):
        """The first sales or purchase ledger, for invoices raised from orders and delivery notes."""
        return next((n for n, v in ledgers.items() if v[1] == grp), None)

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
    start_type, narration_text, source = (data["type"], data["narration"], data["source"]) if data else ("Payment", "", None)
    if data:
        lines = [from_line(l) for l in data["lines"]]
        items = stockrows.from_moves(data["stock"]) or [stockrows.new_row()]
    elif from_order:
        otype, oref, party = q("SELECT type,ref,party_id FROM vouchers WHERE id=?", from_order)[0]
        start_type = "Sales" if otype == "Sales Order" else "Purchase"
        items = [stockrows.new_row(item=name, qty=left, rate=rate, discount=disc or None, order_line=lid)
                 for lid, _, name, _, _, rate, disc, _, _, left in orders.order_lines(from_order) if left]
        amount = stockrows.value(items)
        sales = start_type == "Sales"
        lines = [{**new_line("Dr" if sales else "Cr"), "ledger": ledger_names[party], "amount": amount},
                 {**new_line("Cr" if sales else "Dr"), "ledger": book("Sales Accounts" if sales else "Purchase Accounts"), "amount": amount}]
        narration_text = f"Against {otype} {oref}"
    elif from_delivery:
        dref, party = q("SELECT ref,party_id FROM vouchers WHERE id=?", from_delivery)[0]
        amount, start_type, source, items = orders.delivery_value(from_delivery), "Sales", from_delivery, []
        lines = [{**new_line(), "ledger": ledger_names[party], "amount": amount},
                 {**new_line("Cr"), "ledger": book("Sales Accounts"), "amount": amount}]
        narration_text = f"Delivery Note {dref}"
    else:
        lines, items = [new_line(), new_line("Cr")], [stockrows.new_row()]
    gi = data["gst"] if data else None
    g = {"on": bool(gi) if data else bool(co["gstin"]), "party": ledger_names[gi.party] if gi else None,
         "pos": gi.pos if gi else None, "rcm": gi.reverse_charge if gi else False,
         "sref": (gi.supplier_ref or "") if gi else "", "sdate": (gi.supplier_date or "") if gi else "",
         "rows": [new_row(*r) for r in gi.rows] if gi else []}
    taxes = list(data["taxes"]) if data else []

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
        gst_ui.refresh()
        tax_ui.refresh()

    def signed(ln):
        return base_amount(ln) if ln["side"] == "Dr" else -base_amount(ln)

    def party_options():
        payables = set(TAX_PAYABLE.values())
        return [l["ledger"] for l in lines if l["ledger"] in ledgers and GROUPS[ledgers[l["ledger"]][1]] in ("A", "L")
                and l["ledger"] not in TAX_LEDGERS and l["ledger"] not in payables]

    def default_party():
        opts = party_options()
        return next((n for n in opts if ledgers[n][1] in PARTY_GROUPS), opts[0] if opts else None)

    def rebalance(party):
        """Set the party's line to whatever balances the voucher."""
        others = round(sum(signed(l) for l in lines if l["ledger"] != party), 2)
        ln = next(l for l in lines if l["ledger"] == party)
        ln["side"] = "Cr" if others > 0 else "Dr"
        ln["amount"] = round(abs(others) / ln["rate"], 2) if ln["currency"] != base and ln["rate"] else abs(others)

    def rows_from_voucher():
        stocked = [it for it in items if it["item"] and it["qty"]] if vtype.value in ("Sales", "Purchase") else []
        if stocked:
            return [new_row(item_tax[it["item"]][0] or "", it["item"], item_tax[it["item"]][2] or "NOS", it["qty"],
                            stockrows.value([it]), item_tax[it["item"]][1]) for it in stocked]
        return [new_row(ledgers[l["ledger"]][4] or "", l["ledger"], "NA" if gst.is_service(ledgers[l["ledger"]][4]) else "OTH",
                        None, base_amount(l), ledgers[l["ledger"]][5])
                for l in lines if l["ledger"] in ledgers and GROUPS[ledgers[l["ledger"]][1]] in ("I", "E") and l["amount"]]

    def fill_rows():
        g["rows"] = rows_from_voucher()
        if not g["rows"]:
            ui.notify("Add stock items or an income or expense line first", type="warning")
        gst_ui.refresh()

    def gst_info():
        if not g["party"]:
            raise ValueError("Choose the GST party")
        if not g["pos"]:
            raise ValueError("Choose the place of supply")
        rows = []
        for r in g["rows"]:
            if r["rate"] is None:
                raise ValueError("Choose a GST rate on every GST line")
            rows.append(((r["hsn"] or "").strip(), (r["desc"] or "").strip(), r["uqc"], r["qty"] or 0,
                         round(r["taxable"] or 0, 2), r["rate"]))
        return GstInfo(ledgers[g["party"]][0], g["pos"], rows, bool(g["rcm"]) and vtype.value == "Purchase",
                       g["sref"], g["sdate"] or None)

    def calculate_gst():
        if not g["rows"]:
            g["rows"] = rows_from_voucher()
        if g["party"] not in party_options():
            g["party"], g["pos"] = default_party(), None
        if not g["party"]:
            return ui.notify("Add the party's ledger to the voucher first", type="negative")
        g["pos"] = g["pos"] or gst.default_pos(vtype.value, ledgers[g["party"]][0])
        try:
            _, inter, tax = gst.expected_lines(vtype.value, gst_info())
        except ValueError as e:
            return ui.notify(str(e), type="negative")
        lines[:] = [l for l in lines if l["ledger"] not in TAX_LEDGERS]
        for lid, amt in tax.items():
            lines.append({**new_line("Dr" if amt > 0 else "Cr"), "ledger": remember(lid), "amount": abs(amt)})
        rebalance(g["party"])
        refresh()
        ui.notify(f"{'IGST' if inter else 'CGST and SGST'} worked out", type="positive")

    def party_changed(name):
        g["party"] = name
        g["pos"] = gst.default_pos(vtype.value, ledgers[name][0]) if name else None
        gst_ui.refresh()

    def deductee():
        if g["on"] and g["party"] in party_options() and ledgers[g["party"]][1] in PARTY_GROUPS:
            return g["party"]
        return next((l["ledger"] for l in lines if l["ledger"] in ledgers and ledgers[l["ledger"]][1] in PARTY_GROUPS), None)

    def calculate_taxes():
        party = deductee()
        if not party:
            return ui.notify("Add the deductee's ledger (a debtor or creditor) to the voucher", type="negative")
        payables = set(TAX_PAYABLE.values())
        per_section = {}
        for l in lines:
            sec = ledgers[l["ledger"]][6] if l["ledger"] in ledgers else None
            if sec:
                per_section[sec] = per_section.get(sec, 0) + base_amount(l)
        if not per_section:
            return ui.notify("None of the voucher's ledgers has a TDS or TCS section", type="negative")
        # TCS is on the whole amount received from the buyer, TDS on the expense line.
        gross = abs(round(sum(signed(l) for l in lines if l["ledger"] not in (party, *payables)), 2))
        try:
            found = [tds.suggest(sec, ledgers[party][0], amt if section_kind.get(sec) == "TDS" else gross, date.value, vid)
                     for sec, amt in per_section.items()]
        except ValueError as e:
            return ui.notify(str(e), type="negative")
        lines[:] = [l for l in lines if l["ledger"] not in payables]
        for kind, name in TAX_PAYABLE.items():
            total = sum(t.amount for t in found if t.kind == kind)
            if total:
                lines.append({**new_line("Cr"), "ledger": remember(ensure_ledger(name, "Duties & Taxes")), "amount": total})
        taxes[:] = found
        rebalance(party)
        refresh()

    def clear_taxes():
        payables = set(TAX_PAYABLE.values())
        lines[:] = [l for l in lines if l["ledger"] not in payables]
        taxes.clear()
        if deductee():
            rebalance(deductee())
        refresh()

    def type_changed():
        set_series()
        if g["party"] in ledgers:
            g["pos"] = gst.default_pos(vtype.value, ledgers[g["party"]][0])
        gst_ui.refresh()
        tax_ui.refresh()
        item_ui.refresh()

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
            vtype = ui.select(list(ACCOUNTING_TYPES), value=start_type, label="Type",
                              on_change=lambda: type_changed()).props("outlined dense").classes("w-44")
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
            has_items = bool(q("SELECT 1 FROM stock_items"))
            if not has_items:
                ui.label("Add items on the Stock page to link them to Sales and Purchase vouchers.").classes("k-muted")

            def price(item_id):
                party = deductee() if vtype.value == "Sales" else None
                return price_for(ledgers[party][0], item_id, date.value or today()) if party else None

            def fill_amounts():
                total = stockrows.value(items)
                for ln in lines:
                    ln["amount"] = total
                refresh()
                ui.notify(f"Amounts set to {money(total)}")

            @ui.refreshable
            def item_ui():
                if source:
                    dref = q("SELECT ref FROM vouchers WHERE id=?", source)[0][0]
                    ui.label(f"The stock went out with Delivery Note {dref}; this invoice bills it.").classes("k-chip k-still k-tone-acc")
                elif has_items:
                    stockrows.stock_rows(items, lambda: vtype.value == "Purchase", price, vid=vid)
                    ui.button("Fill amounts from items", icon="calculate", on_click=fill_amounts).props("flat no-caps")

            item_ui()
        items_box.bind_visibility_from(vtype, "value", backward=lambda v: v in ("Sales", "Purchase"))

        @ui.refreshable
        def gst_ui():
            if vtype.value not in ("Sales", "Purchase"):
                return
            ui.separator()
            with ui.row().classes("items-center gap-3"):
                ui.label("GST").classes("font-bold")
                if co["gstin"]:
                    ui.switch("Record GST", value=g["on"], on_change=lambda e: (g.update(on=e.value), gst_ui.refresh()))
            if not co["gstin"]:
                ui.label("Add your GSTIN in Settings to record GST on sales and purchases.").classes("k-muted")
                return
            if not g["on"]:
                return
            opts = party_options()
            if g["party"] not in opts:
                g["party"] = default_party()
                g["pos"] = gst.default_pos(vtype.value, ledgers[g["party"]][0]) if g["party"] else co["state"]
            with ui.row().classes("items-end gap-3"):
                ui.select(opts, value=g["party"], label="Party", on_change=lambda e: party_changed(e.value)) \
                    .props("outlined dense").classes("w-56")
                ui.select(STATE_OPTIONS, value=g["pos"], label="Place of supply", with_input=True,
                          on_change=lambda e: (g.update(pos=e.value), gst_ui.refresh())).props("outlined dense").classes("w-60")
                if vtype.value == "Purchase":
                    ui.switch("Reverse charge").bind_value(g, "rcm")
                    ui.input("Supplier invoice no.").bind_value(g, "sref").props("outlined dense").classes("w-44")
                    ui.input("Supplier invoice date").bind_value(g, "sdate").props("type=date outlined dense").classes("w-44")
                if g["party"] and g["pos"]:
                    inter = gst.is_inter(vtype.value, g["pos"], ledgers[g["party"]][0])
                    ui.label("Inter-state: IGST" if inter else "Intra-state: CGST and SGST").classes("k-chip k-still k-tone-acc")
            for r in g["rows"]:
                with ui.row().classes("items-center gap-2"):
                    ui.input("HSN/SAC").bind_value(r, "hsn").props("outlined dense").classes("w-28")
                    ui.input("Description").bind_value(r, "desc").props("outlined dense").classes("w-56")
                    ui.select(list(gst.UQCS), label="Unit").bind_value(r, "uqc").props("outlined dense").classes("w-24")
                    ui.number("Qty", min=0).bind_value(r, "qty").props("outlined dense").classes("w-24")
                    ui.number("Taxable value", format="%.2f", min=0).bind_value(r, "taxable").props("outlined dense").classes("w-36")
                    ui.select(list(gst.RATES), label="Rate %").bind_value(r, "rate").props("outlined dense").classes("w-24")
                    ui.button(icon="close", on_click=lambda r=r: (g["rows"].remove(r), gst_ui.refresh())).props("flat round dense")
            with ui.row().classes("gap-2"):
                ui.button("Fill from voucher", icon="playlist_add", on_click=fill_rows).props("flat no-caps")
                ui.button("Add GST line", icon="add", on_click=lambda: (g["rows"].append(new_row()), gst_ui.refresh())) \
                    .props("flat no-caps")
                ui.button("Calculate GST", icon="calculate", on_click=calculate_gst).props("unelevated no-caps rounded")

        @ui.refreshable
        def tax_ui():
            if not taxes and not any(l["ledger"] in ledgers and ledgers[l["ledger"]][6] for l in lines):
                return
            ui.separator()
            ui.label("TDS / TCS").classes("font-bold")
            for t in taxes:
                who = ledger_names.get(t.party, "employee")
                ui.label(f"{t.kind} {t.section} for {who}: {t.rate:g}% on {money(t.taxable)} = {money(t.amount)}") \
                    .classes("k-chip k-still k-tone-acc num")
            if any(not t.taxable for t in taxes):
                ui.label("Below the limit, so nothing is deducted now. The amount still counts towards the yearly limit.") \
                    .classes("k-muted text-sm")
            with ui.row().classes("gap-2"):
                ui.button("Calculate TDS/TCS", icon="calculate", on_click=calculate_taxes).props("unelevated no-caps rounded")
                if taxes:
                    ui.button("Remove", icon="close", on_click=clear_taxes).props("flat no-caps")

        with ui.column().classes("w-full gap-2"):
            gst_ui()
        with ui.column().classes("w-full gap-2"):
            tax_ui()
        narration = ui.input("Narration", value=narration_text).props("outlined dense").classes("w-full max-w-2xl")

        def to_line(ln):
            lid, grp, billwise, *_ = ledgers[ln["ledger"]]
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
            if vtype.value in ("Sales", "Purchase") and not source:
                stock = stockrows.to_moves(items, -1 if vtype.value == "Sales" else 1)
            info = None
            if co["gstin"] and g["on"] and vtype.value in ("Sales", "Purchase"):
                if not g["rows"]:
                    return ui.notify("Press Calculate GST, or turn off Record GST for this voucher", type="negative")
                try:
                    info = gst_info()
                except ValueError as e:
                    return ui.notify(str(e), type="negative")
            try:
                new_id, _ = post_voucher(date.value, vtype.value, narration.value, [to_line(l) for l in used], stock,
                                         voucher_id=vid, series_id=series.value, pdc=pdc.value and vtype.value in PDC_TYPES,
                                         gst_info=info, taxes=taxes, source=source if vtype.value == "Sales" else None)
            except ValueError as e:
                return ui.notify(str(e), type="negative")
            label = q("SELECT type||' '||ref FROM vouchers WHERE id=?", new_id)[0][0]
            ui.notify(f"{label} {'updated' if vid else 'saved'}", type="positive")
            navigate("Day book")

        with ui.row().classes("gap-2 mt-2"):
            ui.button("Update voucher" if vid else "Save voucher", icon="check", on_click=save).props("unelevated no-caps rounded").classes("px-6")
            if vid:
                ui.button("Cancel", on_click=lambda: navigate("Day book")).props("flat no-caps")
