from nicegui import ui

from ... import accounting as acc, bills, costcentres, gst, inventory as inv, orders, tds
from ...accounting import PDC_TYPES, TAX_PAYABLE, Line
from ...common import money, today
from ...db import ACCOUNTING_TYPES, GROUPS, PARTY_GROUPS
from ...gst import GstInfo
from .. import stockrows
from ..components import STATE_OPTIONS, attempt, card, header, hint, icon_button, primary, secondary
from ..router import navigate, page

NEW, AGST = "New ref", "Against"
TAX_LEDGERS = set(gst.TAX_LEDGERS["out"] + gst.TAX_LEDGERS["in"])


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


@page("Vouchers", "edit_note", "Transactions", "Record payments, receipts, contras, journals, sales and purchases")
def vouchers(vid=None, vtype=None, from_order=None, from_delivery=None):
    base = acc.base_currency()
    co = gst.company()
    rates = {code: rate for code, _, rate in acc.currencies()}
    # Ledger name -> (id, group, billwise, currency, hsn, gst rate, TDS/TCS section)
    ledgers = acc.ledger_lookup()
    names = list(ledgers)
    ledger_names = {v[0]: k for k, v in ledgers.items()}
    cc_ids = {name: cid for cid, name in costcentres.centres()}
    cc_names = {cid: name for name, cid in cc_ids.items()}
    item_tax = {name: inv.item(iid) for iid, name, *_ in inv.items()}
    section_kind = {code: kind for code, kind, *_ in tds.sections()}

    def remember(lid):
        """Add a ledger created after the page opened, such as a tax ledger, and return its name."""
        name, row = next(iter(acc.ledger_lookup(lid).items()))
        if name not in ledgers:
            ledgers[name], ledger_names[lid] = row, name
            names.append(name)
        return name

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
        data = acc.load_voucher(vid) if vid else None
    except ValueError as e:
        ui.notify(str(e), type="negative")
        data = vid = None
    start_type = vtype if vtype in ACCOUNTING_TYPES else "Payment"
    narration_text, source = "", None
    if data:
        start_type, narration_text, source = data["type"], data["narration"], data["source"]
        lines = [from_line(l) for l in data["lines"]]
        items = stockrows.from_moves(data["stock"]) or [stockrows.new_row()]
    elif from_order:
        order = acc.voucher_info(from_order)
        start_type = "Sales" if order["type"] == "Sales Order" else "Purchase"
        items = [stockrows.new_row(item=name, qty=left, rate=rate, discount=disc or None, order_line=lid)
                 for lid, _, name, _, _, rate, disc, _, _, left in orders.order_lines(from_order) if left]
        amount = stockrows.value(items)
        sales = start_type == "Sales"
        lines = [{**new_line("Dr" if sales else "Cr"), "ledger": ledger_names[order["party"]], "amount": amount},
                 {**new_line("Cr" if sales else "Dr"), "ledger": book("Sales Accounts" if sales else "Purchase Accounts"), "amount": amount}]
        narration_text = f"Against {order['label']}"
    elif from_delivery:
        note = acc.voucher_info(from_delivery)
        amount, start_type, source, items = orders.delivery_value(from_delivery), "Sales", from_delivery, []
        lines = [{**new_line(), "ledger": ledger_names[note["party"]], "amount": amount},
                 {**new_line("Cr"), "ledger": book("Sales Accounts"), "amount": amount}]
        narration_text = note["label"]
    else:
        lines, items = [new_line(), new_line("Cr")], [stockrows.new_row()]
    gi = data["gst"] if data else None
    g = {"on": bool(gi) if data else bool(co["gstin"]), "party": ledger_names[gi.party] if gi else None,
         "pos": gi.pos if gi else None, "rcm": gi.reverse_charge if gi else False,
         "sref": (gi.supplier_ref or "") if gi else "", "sdate": (gi.supplier_date or "") if gi else "",
         "rows": [new_row(*r) for r in gi.rows] if gi else []}
    taxes = list(data["taxes"]) if data else []

    with header(f"Edit {data['type']} {data['ref']}" if data else "New voucher",
                "Change the voucher and update it" if data else "Debits must equal credits"):
        secondary("Day book", "menu_book", lambda: navigate("Day book"))
    lock = acc.lock_date()
    if data and lock and data["date"] <= lock:
        ui.label(f"This voucher is in a period locked up to {lock}, so it can't be changed.").classes("k-chip k-still k-tone-neg")

    # ---------------------------------------------------------------- amounts and allocations

    def open_refs(ledger_id):
        return {ref: f"{ref} · due {due} · {money(abs(pending))}"
                for _, ref, _, due, _, pending in bills.open_bills(ledger_id, exclude_voucher=vid)}

    def default_bill(ln, info):
        natural = "Dr" if GROUPS[info[1]] == "A" else "Cr"
        refs = open_refs(info[0])
        if ln["side"] != natural and refs:
            return {"kind": AGST, "ref": next(iter(refs)), "due": "", "amount": None}
        return {"kind": NEW, "ref": "", "due": "", "amount": None}

    def base_amount(ln):
        amt = ln["amount"] or 0
        return round(amt * (ln["rate"] or 0), 2) if ln["currency"] != base else round(amt, 2)

    def signed(ln):
        return base_amount(ln) if ln["side"] == "Dr" else -base_amount(ln)

    def refresh():
        line_ui.refresh()
        totals.refresh()
        gst_ui.refresh()
        tax_ui.refresh()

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

    # ---------------------------------------------------------------- GST and TDS/TCS

    def rows_from_voucher():
        stocked = [it for it in items if it["item"] and it["qty"]] if kind.value in ("Sales", "Purchase") else []
        if stocked:
            return [new_row(item_tax[it["item"]]["hsn"] or "", it["item"], item_tax[it["item"]]["uqc"] or "NOS", it["qty"],
                            stockrows.value([it]), item_tax[it["item"]]["gst_rate"]) for it in stocked]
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
        return GstInfo(ledgers[g["party"]][0], g["pos"], rows, bool(g["rcm"]) and kind.value == "Purchase",
                       g["sref"], g["sdate"] or None)

    def calculate_gst():
        if not g["rows"]:
            g["rows"] = rows_from_voucher()
        if g["party"] not in party_options():
            g["party"], g["pos"] = default_party(), None
        if not g["party"]:
            return ui.notify("Add the party's ledger to the voucher first", type="negative")
        g["pos"] = g["pos"] or gst.default_pos(kind.value, ledgers[g["party"]][0])
        try:
            _, inter, tax = gst.expected_lines(kind.value, gst_info())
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
        g["pos"] = gst.default_pos(kind.value, ledgers[name][0]) if name else None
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
        for tax_kind, name in TAX_PAYABLE.items():
            total = sum(t.amount for t in found if t.kind == tax_kind)
            if total:
                lines.append({**new_line("Cr"), "ledger": remember(acc.ensure_ledger(name, "Duties & Taxes")), "amount": total})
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

    # ---------------------------------------------------------------- change handlers

    def type_changed():
        set_series()
        if g["party"] in ledgers:
            g["pos"] = gst.default_pos(kind.value, ledgers[g["party"]][0])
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

    def kind_changed(ln, b, value):
        b["kind"], b["ref"] = value, None if value == AGST else ""
        line_ui.refresh()

    # ---------------------------------------------------------------- the form

    with card():
        kind = ui.toggle(list(ACCOUNTING_TYPES), value=start_type, on_change=lambda: type_changed()) \
            .props("no-caps unelevated toggle-color=primary").classes("self-start")
        with ui.row().classes("items-end gap-4 w-full"):
            date = ui.input("Date", value=data["date"] if data else today()).props("type=date").classes("w-44")
            series = ui.select({}, label="Series").classes("w-56")
            pdc = ui.switch("Post-dated", value=data["pdc"] if data else False)
            pdc.bind_visibility_from(kind, "value", backward=lambda v: v in PDC_TYPES)
            narration = ui.input("Narration", value=narration_text).classes("grow min-w-[16rem]")

    def set_series(keep=None):
        opts = {sid: f"{name} · next {acc.format_ref(prefix, nxt, width, suffix)}"
                for sid, name, prefix, suffix, width, _, nxt in acc.series_for(kind.value)}
        series.set_options(opts, value=keep if keep in opts else next(iter(opts)))
        series.set_visibility(len(opts) > 1)

    set_series(data["series_id"] if data else None)

    def bills_ui(ln, info):
        refs = open_refs(info[0])
        with ui.column().classes("k-nest gap-1"):
            ui.label("Bills").classes("k-label")
            for b in ln["bills"]:
                with ui.row().classes("items-center gap-2"):
                    ui.select([NEW, AGST], value=b["kind"], on_change=lambda e, b=b: kind_changed(ln, b, e.value)) \
                        .bind_value(b, "kind").classes("w-32")
                    if b["kind"] == NEW:
                        ui.input("Bill ref", placeholder="Voucher number").bind_value(b, "ref").classes("w-40")
                        ui.input("Due date").bind_value(b, "due").props("type=date").classes("w-44")
                    else:
                        b["ref"] = b["ref"] or None
                        opts = {**refs, **({b["ref"]: b["ref"]} if b["ref"] and b["ref"] not in refs else {})}
                        ui.select(opts, label="Bill").bind_value(b, "ref").classes("w-72")
                    ui.number(f"Amount ({base})", format="%.2f", min=0, placeholder="Rest of line").bind_value(b, "amount").classes("w-40")
                    icon_button("close", lambda b=b: (ln["bills"].remove(b), line_ui.refresh()))
            secondary("Add bill", "add", lambda: (ln["bills"].append(default_bill(ln, info)), line_ui.refresh())).props("dense")

    def costs_ui(ln):
        with ui.column().classes("k-nest gap-1"):
            ui.label("Cost centres").classes("k-label")
            for c in ln["costs"]:
                with ui.row().classes("items-center gap-2"):
                    ui.select(list(cc_ids), label="Cost centre").bind_value(c, "cc").classes("w-56")
                    ui.number(f"Amount ({base})", format="%.2f", min=0, placeholder="Rest of line").bind_value(c, "amount").classes("w-40")
                    icon_button("close", lambda c=c: (ln["costs"].remove(c), line_ui.refresh()))
            secondary("Add cost centre", "add", lambda: (ln["costs"].append({"cc": None, "amount": None}), line_ui.refresh())) \
                .props("dense")

    with card("Lines", "Dr lines receive, Cr lines give. Party ledgers can settle bills, income and expenses can split by cost centre."):
        @ui.refreshable
        def line_ui():
            for ln in lines:
                info = ledgers.get(ln["ledger"])
                foreign = ln["currency"] != base
                with ui.column().classes("w-full gap-1"):
                    with ui.row().classes("items-center gap-3"):
                        ui.toggle(["Dr", "Cr"], value=ln["side"], on_change=lambda: totals.refresh()).bind_value(ln, "side") \
                            .props("no-caps unelevated toggle-color=primary")
                        ui.select(names, label="Ledger", with_input=True, value=ln["ledger"],
                                  on_change=lambda e, l=ln: ledger_changed(l, e.value)).classes("w-72")
                        if rates:
                            ui.select([base, *rates], label="Currency", value=ln["currency"],
                                      on_change=lambda e, l=ln: currency_changed(l, e.value)).classes("w-28")
                        ui.number("Amount" + (f" ({ln['currency']})" if foreign else ""), format="%.2f", min=0,
                                  value=ln["amount"], on_change=lambda: totals.refresh()).bind_value(ln, "amount").classes("w-40")
                        if foreign:
                            ui.number(f"Rate ({base})", min=0, value=ln["rate"], on_change=lambda: totals.refresh()) \
                                .bind_value(ln, "rate").classes("w-32")
                        if info and info[1] == "Bank Accounts":
                            ui.input("Cheque / ref no.").bind_value(ln, "instrument").classes("w-40")
                        icon_button("close", lambda l=ln: (lines.remove(l), refresh()), "Remove line")
                    if info and info[2]:
                        bills_ui(ln, info)
                    if info and cc_ids and GROUPS[info[1]] in ("I", "E"):
                        costs_ui(ln)

        line_ui()
        secondary("Add line", "add", lambda: (lines.append(new_line()), refresh()))

    with ui.column().classes("w-full") as items_box:
        with card("Stock items", "Items bought or sold on this voucher, valued by each item's method"):
            has_items = bool(item_tax)
            if not has_items:
                hint("Add items on the Stock page to link them to sales and purchases.")

            def price(item_id):
                party = deductee() if kind.value == "Sales" else None
                return inv.price_for(ledgers[party][0], item_id, date.value or today()) if party else None

            def fill_amounts():
                total = stockrows.value(items)
                for ln in lines:
                    ln["amount"] = total
                refresh()
                ui.notify(f"Amounts set to {money(total)}")

            @ui.refreshable
            def item_ui():
                if source:
                    ui.label(f"The stock went out with {acc.voucher_info(source)['label']}; this invoice bills it.") \
                        .classes("k-chip k-still k-tone-acc")
                elif has_items:
                    stockrows.stock_rows(items, lambda: kind.value == "Purchase", price, vid=vid)
                    secondary("Fill amounts from items", "calculate", fill_amounts)

            item_ui()
    items_box.bind_visibility_from(kind, "value", backward=lambda v: v in ("Sales", "Purchase"))

    with ui.column().classes("w-full") as gst_box:
        with card("GST", "Tax on this invoice by HSN, worked out as IGST or CGST and SGST from the place of supply"):
            @ui.refreshable
            def gst_ui():
                if kind.value not in ("Sales", "Purchase"):
                    return
                if not co["gstin"]:
                    hint("Add your GSTIN in Settings to record GST on sales and purchases.")
                    secondary("Open Settings", "tune", lambda: navigate("Settings"))
                    return
                ui.switch("Record GST", value=g["on"], on_change=lambda e: (g.update(on=e.value), gst_ui.refresh()))
                if not g["on"]:
                    return
                opts = party_options()
                if g["party"] not in opts:
                    g["party"] = default_party()
                    g["pos"] = gst.default_pos(kind.value, ledgers[g["party"]][0]) if g["party"] else co["state"]
                with ui.row().classes("items-end gap-3"):
                    ui.select(opts, value=g["party"], label="Party", on_change=lambda e: party_changed(e.value)).classes("w-56")
                    ui.select(STATE_OPTIONS, value=g["pos"], label="Place of supply", with_input=True,
                              on_change=lambda e: (g.update(pos=e.value), gst_ui.refresh())).classes("w-60")
                    if kind.value == "Purchase":
                        ui.switch("Reverse charge").bind_value(g, "rcm")
                        ui.input("Supplier invoice no.").bind_value(g, "sref").classes("w-44")
                        ui.input("Supplier invoice date").bind_value(g, "sdate").props("type=date").classes("w-44")
                    if g["party"] and g["pos"]:
                        inter = gst.is_inter(kind.value, g["pos"], ledgers[g["party"]][0])
                        ui.label("Inter-state: IGST" if inter else "Intra-state: CGST and SGST").classes("k-chip k-still k-tone-acc")
                for r in g["rows"]:
                    with ui.row().classes("items-center gap-2"):
                        ui.input("HSN/SAC").bind_value(r, "hsn").classes("w-28")
                        ui.input("Description").bind_value(r, "desc").classes("w-56")
                        ui.select(list(gst.UQCS), label="Unit").bind_value(r, "uqc").classes("w-24")
                        ui.number("Qty", min=0).bind_value(r, "qty").classes("w-24")
                        ui.number("Taxable value", format="%.2f", min=0).bind_value(r, "taxable").classes("w-36")
                        ui.select(list(gst.RATES), label="Rate %").bind_value(r, "rate").classes("w-24")
                        icon_button("close", lambda r=r: (g["rows"].remove(r), gst_ui.refresh()))
                with ui.row().classes("gap-2"):
                    secondary("Fill from voucher", "playlist_add", fill_rows)
                    secondary("Add GST line", "add", lambda: (g["rows"].append(new_row()), gst_ui.refresh()))
                    primary("Calculate GST", "calculate", calculate_gst)

            gst_ui()
    gst_box.bind_visibility_from(kind, "value", backward=lambda v: v in ("Sales", "Purchase"))

    with ui.column().classes("w-full") as tax_box:
        with card("TDS / TCS", "Worked out from the sections on the voucher's ledgers and the party's PAN"):
            @ui.refreshable
            def tax_ui():
                relevant = bool(taxes) or any(l["ledger"] in ledgers and ledgers[l["ledger"]][6] for l in lines)
                tax_box.set_visibility(relevant)
                if not relevant:
                    return
                for t in taxes:
                    who = ledger_names.get(t.party, "employee")
                    ui.label(f"{t.kind} {t.section} for {who}: {t.rate:g}% on {money(t.taxable)} = {money(t.amount)}") \
                        .classes("k-chip k-still k-tone-acc num self-start")
                if any(not t.taxable for t in taxes):
                    hint("Below the limit, so nothing is deducted now. The amount still counts towards the yearly limit.")
                with ui.row().classes("gap-2"):
                    primary("Calculate TDS/TCS", "calculate", calculate_taxes)
                    if taxes:
                        secondary("Remove", "close", clear_taxes)

            tax_ui()

    # ---------------------------------------------------------------- saving

    def to_line(ln):
        lid, grp, billwise, *_ = ledgers[ln["ledger"]]
        sign = 1 if ln["side"] == "Dr" else -1
        foreign = ln["currency"] != base
        total = base_amount(ln)
        costs = fill([(cc_ids[c["cc"]], c["amount"]) for c in ln["costs"] if c["cc"]], total) if GROUPS[grp] in ("I", "E") else []
        allocs = fill([("new" if b["kind"] == NEW else "agst", b["ref"] or "", b["due"] or None, b["amount"])
                       for b in ln["bills"] if b["kind"] == NEW or b["ref"]], total) if billwise else []
        return Line(lid, sign * total, ln["currency"] if foreign else None, sign * ln["amount"] if foreign else None,
                    ln["rate"] if foreign else None, ln["instrument"],
                    [(c, sign * a) for c, a in costs], [(k, r, d, sign * a) for k, r, d, a in allocs])

    def save():
        used = [l for l in lines if l["ledger"] and l["amount"]]
        if len(used) < 2:
            return ui.notify("Add at least two lines with a ledger and amount", type="negative")
        stock = []
        if kind.value in ("Sales", "Purchase") and not source:
            stock = stockrows.to_moves(items, -1 if kind.value == "Sales" else 1)
        info = None
        if co["gstin"] and g["on"] and kind.value in ("Sales", "Purchase"):
            if not g["rows"]:
                return ui.notify("Press Calculate GST, or turn off Record GST for this voucher", type="negative")
            try:
                info = gst_info()
            except ValueError as e:
                return ui.notify(str(e), type="negative")

        def post():
            return acc.post_voucher(date.value, kind.value, narration.value, [to_line(l) for l in used], stock, voucher_id=vid,
                                    series_id=series.value, pdc=pdc.value and kind.value in PDC_TYPES, gst_info=info, taxes=taxes,
                                    source=source if kind.value == "Sales" else None)[0]

        def after():
            if vid:
                navigate("Day book")
            elif from_order or from_delivery:
                navigate("Orders", tab="Purchase orders" if kind.value == "Purchase" else "Delivery notes" if from_delivery else "Sales orders")
            else:
                navigate("Vouchers", vtype=kind.value)

        attempt(post, lambda new_id: f"{acc.voucher_info(new_id)['label']} {'updated' if vid else 'saved'}", after)

    with ui.row().classes("k-bar w-full items-center gap-2"):
        @ui.refreshable
        def totals():
            dr = round(sum(base_amount(l) for l in lines if l["side"] == "Dr"), 2)
            cr = round(sum(base_amount(l) for l in lines if l["side"] == "Cr"), 2)
            ui.label(f"Debit {money(dr)}").classes("k-chip k-still k-pill num")
            ui.label(f"Credit {money(cr)}").classes("k-chip k-still k-pill num")
            if dr != cr:
                ui.label(f"Difference {money(abs(dr - cr))}").classes("k-chip k-still k-tone-neg num")
            elif dr:
                ui.label("Balanced").classes("k-chip k-still k-tone-pos")

        with ui.row().classes("items-center gap-2"):
            totals()
        ui.space()
        if vid:
            secondary("Cancel", on_click=lambda: navigate("Day book"))
        primary("Update voucher" if vid else "Save voucher", "check", save).classes("px-6")
