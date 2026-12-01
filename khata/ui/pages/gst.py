import datetime as dt
import json

from nicegui import ui

from ... import gst, reports as rpt
from ...common import money
from ..components import (attempt, card, colhead, dialog, download, empty, header, hint, icon_button, primary, secondary, stat,
                          subhead, tabbed)
from ..reportview import export_menu, open_voucher, render
from ..router import navigate, page

TABS = ("Returns", "E-invoices and e-way bills", "Input tax credit")
TONES = {"Matched": "pos", "Mismatch": "neg", "Probable": "acc", "Only in books": "warn", "Only in GSTR-2B": "acc"}


def previous_month():
    return (dt.date.today().replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")


def tax(d):
    return round(sum(d.get(k, 0) for k in ("iamt", "camt", "samt")), 2)


def returns_reports(period):
    """(GSTR-1 JSON, GSTR-3B JSON, [GSTR-1 summary, GSTR-3B summary] as reports)."""
    r1, r3 = gst.gstr1(period), gst.gstr3b(period)
    month = dt.date.fromisoformat(f"{period}-01").strftime("%B %Y")

    def invoices(label, invs):
        items = [i["itm_det"] for inv in invs for i in inv["itms"]]
        return label, len(invs), sum(i["txval"] for i in items), sum(tax(i) for i in items)

    b2cs, nil = r1.get("b2cs", []), r1.get("nil", {}).get("inv", [])
    sections = [invoices("4A B2B invoices", [i for x in r1.get("b2b", []) for i in x["inv"]]),
                invoices("5 B2C large invoices", [i for x in r1.get("b2cl", []) for i in x["inv"]]),
                ("7 B2C others", len(b2cs), sum(x["txval"] for x in b2cs), sum(tax(x) for x in b2cs)),
                ("8 Nil rated", len(nil), sum(x["nil_amt"] for x in nil), 0)]
    one = rpt.Report("GSTR-1", month, ["Section", "Count", "Taxable value", "Tax"], ["text", "qty", "money", "money"])
    for label, count, taxable, amount in sections:
        one.add(label, count, round(taxable, 2), round(amount, 2))
    one.add("Total", sum(s[1] for s in sections), round(sum(s[2] for s in sections), 2), round(sum(s[3] for s in sections), 2),
            style="total")
    hsn = [h for rows in r1.get("hsn", {}).values() for h in rows]
    issued = sum(d["net_issue"] for d in r1.get("doc_issue", {}).get("doc_det", [{}])[0].get("docs", []))
    one.note = f"HSN summary: {len(hsn)} lines. Documents issued: {issued}."

    sup, itc = r3["sup_details"], r3["itc_elg"]
    avl = {x["ty"]: x for x in itc["itc_avl"]}
    unreg = r3["inter_sup"]["unreg_details"]
    three = rpt.Report("GSTR-3B", month, ["Table", "Taxable value", "IGST", "CGST", "SGST"], widths=[None, 80, 70, 70, 70])
    for label, d in (("3.1(a) Outward taxable supplies", sup["osup_det"]),
                     ("3.1(c) Nil rated and exempt supplies", sup["osup_nil_exmp"]),
                     ("3.1(d) Inward supplies on reverse charge", sup["isup_rev"]),
                     ("3.2 Inter-state supplies to unregistered persons",
                      {"txval": sum(x["txval"] for x in unreg), "iamt": sum(x["iamt"] for x in unreg)}),
                     ("4(A)(3) Input tax credit on reverse charge", avl["ISRC"]),
                     ("4(A)(5) All other input tax credit", avl["OTH"]),
                     ("4(C) Net input tax credit", itc["itc_net"])):
        three.add(label, d.get("txval"), d.get("iamt", 0), d.get("camt", 0), d.get("samt", 0),
                  style="total" if label.startswith("4(C)") else "item")
    return r1, r3, [one, three]


def returns_tab(period):
    @ui.refreshable
    def body():
        if not period.value:
            return
        r1, r3, reps = returns_reports(period.value)
        sup, itc = r3["sup_details"], r3["itc_elg"]
        output, credit = tax(sup["osup_det"]) + tax(sup["isup_rev"]), tax(itc["itc_net"])
        with ui.row().classes("w-full gap-5 items-stretch"):
            stat("Output tax", output, "north_east", "neg")
            stat("Input tax credit", credit, "south_west", "pos")
            stat("Net GST payable", output - credit, "account_balance", "acc")
        with ui.row().classes("w-full justify-end gap-2"):
            export_menu(lambda: reps, f"GST returns {period.value}", "Export summary")
            primary("GSTR-1 JSON", "download", lambda: download(json.dumps(r1, indent=2).encode(), f"GSTR1_{r1['gstin']}_{r1['fp']}.json"))
            primary("GSTR-3B JSON", "download", lambda: download(json.dumps(r3, indent=2).encode(),
                                                                 f"GSTR3B_{r3['gstin']}_{r3['ret_period']}.json"))
        for rep in reps:
            render(rep)
        hint("Check both files with the GST offline tool before uploading, and claim only input tax credit that appears in GSTR-2B.")

    body()
    return body


def transport_dialog(d, on_saved):
    t = gst.transport(d["id"])

    def act(fn, message):
        attempt(fn, message, lambda: (dlg.close(), on_saved()))

    with dialog(f"Invoice {d['number']}", d["party"], "52rem") as dlg:
        with dlg.actions:
            secondary("View voucher", "visibility", lambda: open_voucher(d["id"]))
        subhead("Transport", "Needed for the e-way bill")
        with ui.row().classes("items-end gap-3"):
            mode = ui.select(gst.TRANSPORT_MODES, value=t["trans_mode"] or "1", label="Mode").classes("w-28")
            dist = ui.number("Distance (km)", value=t["distance"] or 0, min=0, max=4000, format="%d").classes("w-32")
            vehicle = ui.input("Vehicle number", value=t["vehicle_no"] or "").classes("w-40")
            tid = ui.input("Transporter ID", value=t["transporter_id"] or "").classes("w-44")
            tname = ui.input("Transporter name", value=t["transporter_name"] or "").classes("w-48")
            tdoc = ui.input("Transport doc no.", value=t["trans_doc_no"] or "").classes("w-40")
            tdate = ui.input("Transport doc date", value=t["trans_doc_date"] or "").props("type=date").classes("w-44")
        secondary("Save transport", "local_shipping", lambda: act(lambda: gst.save_transport(
            d["id"], mode.value, dist.value, vehicle.value, tid.value, tname.value, tdoc.value, tdate.value), "Transport details saved"))
        subhead("E-invoice details from the IRP")
        with ui.row().classes("items-end gap-3"):
            irn = ui.input("IRN", value=t["irn"] or "").classes("w-[30rem]")
            ack = ui.input("Ack no.", value=t["ack_no"] or "").classes("w-44")
            ack_date = ui.input("Ack date", value=t["ack_date"] or "").props("type=date").classes("w-44")
        with ui.row().classes("gap-2"):
            secondary("Save IRN", "verified", lambda: act(lambda: gst.record_irn(d["id"], irn.value, ack.value, ack_date.value), "IRN saved"))
            if t["irn"]:
                secondary("Clear IRN after cancelling", "block", lambda: act(lambda: gst.clear_irn(d["id"]), "IRN cleared")) \
                    .props("color=negative")
        subhead("E-way bill")
        with ui.row().classes("items-end gap-3"):
            ewb = ui.input("E-way bill no.", value=t["ewb_no"] or "").classes("w-44")
            ewb_date = ui.input("Date", value=t["ewb_date"] or "").props("type=date").classes("w-44")
            secondary("Save e-way bill", "check", lambda: act(lambda: gst.record_ewb(d["id"], ewb.value, ewb_date.value), "E-way bill saved"))
        if t["ewb_no"]:
            hint(f"Valid until the end of {gst.ewb_valid_until(t['ewb_date'], t['distance'])}")


def einvoice_tab(period):
    co = gst.company()

    def export(kind, vids):
        out, errors = [], []
        for v in vids:
            try:
                out.append(gst.einvoice_json(v) if kind == "e-invoice" else gst.ewaybill_json(v)["billLists"][0])
            except ValueError as e:
                errors.append(str(e))
        if errors:
            ui.notify(errors[0], type="negative")
        if not out:
            return
        if kind == "e-invoice":
            download(json.dumps(out, indent=2).encode(), f"einvoices_{period.value}.json")
        else:
            download(json.dumps({"version": gst.EWB_VERSION, "billLists": out}, indent=2).encode(), f"ewaybills_{period.value}.json")

    @ui.refreshable
    def body():
        if not period.value:
            return
        docs = gst.docs("Sales", *gst.month_bounds(period.value))
        if not docs:
            return empty("No GST sales invoices in this month.", "receipt",
                         ("New sales invoice", "add", lambda: navigate("Vouchers", vtype="Sales")))
        transport = {d["id"]: gst.transport(d["id"]) for d in docs}
        pending = [d["id"] for d in docs if d["gstin"] and not transport[d["id"]]["irn"]]
        ready = [d["id"] for d in docs if transport[d["id"]]["trans_mode"] and not transport[d["id"]]["ewb_no"]]
        with ui.row().classes("w-full items-center gap-2"):
            hint("Upload the JSON on the IRP or e-way bill portal, then record the IRN and e-way bill number here.")
            ui.space()
            if ready:
                secondary(f"E-way bill JSON for {len(ready)} with transport", "download", lambda: export("e-way bill", ready))
            if pending:
                primary(f"E-invoice JSON for {len(pending)} without IRN", "download", lambda: export("e-invoice", pending))
        colhead(("Date", "w-24"), ("Invoice", "w-28"), ("Party", "grow"), ("Status", "w-64"), ("Value", "w-32 text-right"), ("", "w-28"))
        for d in docs:
            t = transport[d["id"]]
            goods = any(not gst.is_service(r[0]) for r in d["rows"])
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(d["date"]).classes("w-24 k-muted num")
                ui.label(d["number"]).classes("w-28 font-semibold")
                ui.label(d["party"]).classes("grow min-w-0 ellipsis")
                with ui.row().classes("w-64 gap-1"):
                    if t["irn"]:
                        ui.label("IRN").classes("k-chip k-tone-pos")
                    elif d["gstin"] and co["einvoicing"]:
                        ui.label("IRN pending").classes("k-chip k-tone-neg")
                    elif not d["gstin"]:
                        ui.label("B2C").classes("k-chip k-pill")
                    if t["ewb_no"]:
                        ui.label(f"EWB {t['ewb_no']}").classes("k-chip k-tone-pos")
                    elif goods and d["value"] > gst.EWAY_LIMIT:
                        ui.label("E-way bill needed").classes("k-chip k-tone-warn")
                ui.label(money(d["value"])).classes("w-32 text-right font-semibold num")
                with ui.row().classes("w-28 justify-end gap-0 no-wrap"):
                    if d["gstin"]:
                        icon_button("description", lambda v=d["id"]: export("e-invoice", [v]), "E-invoice JSON")
                    if goods:
                        icon_button("local_shipping", lambda v=d["id"]: export("e-way bill", [v]), "E-way bill JSON")
                    icon_button("edit_note", lambda d=d: transport_dialog(d, body.refresh), "Transport, IRN and e-way bill")

    body()
    return body


def itc_tab(period):
    async def upload(e):
        if hasattr(e, "file"):
            content, name = await e.file.read(), e.file.name
        else:
            content, name = e.content.read(), e.name
        try:
            month, count = gst.import_2b(content, name, period.value)
        except (ValueError, KeyError) as err:
            return ui.notify(f"Couldn't read that file: {err}", type="negative")
        ui.notify(f"{count} invoices imported for {month}", type="positive")
        body.refresh()

    ui.upload(label="Import GSTR-2B (JSON from the portal, or CSV)", on_upload=upload, auto_upload=True) \
        .props("accept=.json,.csv flat bordered").classes("w-full")
    hint("CSV columns: gstin, name, invoice_no, invoice_date (YYYY-MM-DD), taxable, igst, cgst, sgst. "
         "CSV files are stored against the month above.")

    @ui.refreshable
    def body():
        if not period.value:
            return
        rows = gst.reconcile(period.value)
        books = round(sum(r["books_tax"] or 0 for r in rows), 2)
        portal = round(sum(r["portal_tax"] or 0 for r in rows), 2)
        with ui.row().classes("w-full gap-5 items-stretch"):
            stat("Input tax in books", books, "menu_book", "acc")
            stat("Input tax in GSTR-2B", portal, "cloud_done", "pos")
            stat("Difference", books - portal, "difference", "neg" if round(books - portal, 2) else "pos")
        if not rows:
            return empty("No purchases with a GSTIN or GSTR-2B rows for this month.", "fact_check")
        with ui.row().classes("gap-2"):
            for status, tone in TONES.items():
                n = sum(r["status"] == status for r in rows)
                if n:
                    ui.label(f"{status}: {n}").classes(f"k-chip k-tone-{tone}")
        colhead(("Status", "w-32"), ("Supplier", "grow"), ("Invoice", "w-28"), ("Date", "w-24"),
                ("Books", "w-48 text-right"), ("GSTR-2B", "w-48 text-right"))
        for r in rows:
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                with ui.element("div").classes("w-32"):
                    ui.label(r["status"]).classes(f"k-chip k-tone-{TONES[r['status']]}")
                with ui.column().classes("grow gap-0 min-w-0"):
                    ui.label(r["supplier"] or "").classes("ellipsis")
                    ui.label(r["gstin"]).classes("k-muted text-xs num")
                ui.label(r["number"] or "").classes("w-28 font-semibold")
                ui.label(r["date"] or "").classes("w-24 k-muted num")
                for taxable, amount in ((r["books_taxable"], r["books_tax"]), (r["portal_taxable"], r["portal_tax"])):
                    ui.label("" if taxable is None else f"{money(taxable)} + {money(amount)}").classes("w-48 text-right num")

    body()
    return body


@page("GST", "receipt", "Tax", "GSTR-1 and GSTR-3B, e-invoices, e-way bills and input tax credit matching")
def gst_page(tab="Returns"):
    co = gst.company()
    actions = header("GST", f"GSTIN {co['gstin']}" if co["gstin"] else None)
    if not co["gstin"]:
        with card():
            empty("Add your GSTIN, address and state in Settings to start.", "receipt",
                  ("Open Settings", "tune", lambda: navigate("Settings")))
        return
    bodies = []
    with actions:
        period = ui.input("Month", value=previous_month(), on_change=lambda: [b.refresh() for b in bodies]) \
            .props("type=month").classes("w-44")
    with card():
        with tabbed(list(TABS), tab):
            with ui.tab_panel("Returns").classes("gap-4"):
                bodies.append(returns_tab(period))
            with ui.tab_panel("E-invoices and e-way bills").classes("gap-2"):
                bodies.append(einvoice_tab(period))
            with ui.tab_panel("Input tax credit").classes("gap-3"):
                bodies.append(itc_tab(period))
