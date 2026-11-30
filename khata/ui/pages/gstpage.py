import datetime as dt
import json

from nicegui import ui

from ... import gst
from ...accounting import money
from ..components import download, header, stat, table
from ..router import navigate, page

TONES = {"Matched": "pos", "Mismatch": "neg", "Probable": "acc", "Only in books": "neg", "Only in GSTR-2B": "acc"}


def previous_month():
    return (dt.date.today().replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")


def tax(d):
    return round(sum(d.get(k, 0) for k in ("iamt", "camt", "samt")), 2)


def returns_tab(period):
    @ui.refreshable
    def body():
        if not period.value:
            return
        r1, r3 = gst.gstr1(period.value), gst.gstr3b(period.value)
        sup, itc = r3["sup_details"], r3["itc_elg"]
        output, credit = tax(sup["osup_det"]) + tax(sup["isup_rev"]), tax(itc["itc_net"])
        with ui.row().classes("w-full gap-5 items-stretch"):
            stat("Output tax", output, "north_east", "neg")
            stat("Input tax credit", credit, "south_west", "pos")
            stat("Net GST payable", output - credit, "account_balance", "acc")

        ui.label("GSTR-1").classes("text-lg font-bold pt-2")

        def invoices(label, invs):
            items = [i["itm_det"] for inv in invs for i in inv["itms"]]
            return {"Section": label, "Count": len(invs), "Taxable value": sum(i["txval"] for i in items), "Tax": sum(tax(i) for i in items)}

        b2cs, nil = r1.get("b2cs", []), r1.get("nil", {}).get("inv", [])
        sections = [invoices("4A B2B invoices", [i for x in r1.get("b2b", []) for i in x["inv"]]),
                    invoices("5 B2C large invoices", [i for x in r1.get("b2cl", []) for i in x["inv"]]),
                    {"Section": "7 B2C others", "Count": len(b2cs), "Taxable value": sum(x["txval"] for x in b2cs),
                     "Tax": sum(tax(x) for x in b2cs)},
                    {"Section": "8 Nil rated", "Count": len(nil), "Taxable value": sum(x["nil_amt"] for x in nil), "Tax": 0}]
        sections.append({"Section": "Total", "Count": sum(s["Count"] for s in sections),
                         "Taxable value": sum(s["Taxable value"] for s in sections), "Tax": sum(s["Tax"] for s in sections)})
        table(["Section", "Count", "Taxable value", "Tax"],
              [{**s, "Taxable value": money(s["Taxable value"]), "Tax": money(s["Tax"])} for s in sections])
        hsn = [h for rows in r1.get("hsn", {}).values() for h in rows]
        issued = sum(d["net_issue"] for d in r1.get("doc_issue", {}).get("doc_det", [{}])[0].get("docs", []))
        ui.label(f"HSN summary: {len(hsn)} lines. Documents issued: {issued}.").classes("k-muted text-sm")
        ui.button("Download GSTR-1 JSON", icon="download", on_click=lambda: download(
            json.dumps(r1, indent=2).encode(), f"GSTR1_{r1['gstin']}_{r1['fp']}.json")).props("unelevated no-caps rounded")

        ui.label("GSTR-3B").classes("text-lg font-bold pt-4")
        avl = {x["ty"]: x for x in itc["itc_avl"]}
        unreg = r3["inter_sup"]["unreg_details"]
        rows = [("3.1(a) Outward taxable supplies", sup["osup_det"]),
                ("3.1(c) Nil rated and exempt supplies", sup["osup_nil_exmp"]),
                ("3.1(d) Inward supplies on reverse charge", sup["isup_rev"]),
                ("3.2 Inter-state supplies to unregistered persons",
                 {"txval": sum(x["txval"] for x in unreg), "iamt": sum(x["iamt"] for x in unreg)}),
                ("4(A)(3) Input tax credit on reverse charge", avl["ISRC"]),
                ("4(A)(5) All other input tax credit", avl["OTH"]),
                ("4(C) Net input tax credit", itc["itc_net"])]
        table(["Table", "Taxable value", "IGST", "CGST", "SGST"],
              [{"Table": t, "Taxable value": money(d["txval"]) if "txval" in d else "", "IGST": money(d.get("iamt", 0)),
                "CGST": money(d.get("camt", 0)), "SGST": money(d.get("samt", 0))} for t, d in rows])
        ui.button("Download GSTR-3B JSON", icon="download", on_click=lambda: download(
            json.dumps(r3, indent=2).encode(), f"GSTR3B_{r3['gstin']}_{r3['ret_period']}.json")).props("unelevated no-caps rounded")
        ui.label("Check both files with the GST offline tool before uploading, and claim only input tax credit that appears "
                 "in GSTR-2B.").classes("k-muted text-sm")

    body()
    return body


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

    def details(d):
        t = gst.transport(d["id"])
        with ui.dialog() as dlg, ui.card().classes("k-card w-[52rem] max-w-full gap-3"):
            def act(fn, message):
                try:
                    fn()
                except ValueError as e:
                    return ui.notify(str(e), type="negative")
                ui.notify(message, type="positive")
                dlg.close()
                body.refresh()

            ui.label(f"Invoice {d['number']} for {d['party']}").classes("text-2xl font-extrabold")
            ui.label("Transport").classes("font-bold")
            with ui.row().classes("items-end gap-3"):
                mode = ui.select(gst.TRANSPORT_MODES, value=t["trans_mode"] or "1", label="Mode").props("outlined dense").classes("w-28")
                dist = ui.number("Distance (km)", value=t["distance"] or 0, min=0, max=4000, format="%d").props("outlined dense").classes("w-32")
                vehicle = ui.input("Vehicle number", value=t["vehicle_no"] or "").props("outlined dense").classes("w-40")
                tid = ui.input("Transporter ID", value=t["transporter_id"] or "").props("outlined dense").classes("w-44")
                tname = ui.input("Transporter name", value=t["transporter_name"] or "").props("outlined dense").classes("w-48")
                tdoc = ui.input("Transport doc no.", value=t["trans_doc_no"] or "").props("outlined dense").classes("w-40")
                tdate = ui.input("Transport doc date", value=t["trans_doc_date"] or "").props("type=date outlined dense").classes("w-44")
            ui.button("Save transport", icon="local_shipping", on_click=lambda: act(lambda: gst.save_transport(
                d["id"], mode.value, dist.value, vehicle.value, tid.value, tname.value, tdoc.value, tdate.value),
                "Transport details saved")).props("flat no-caps")
            ui.separator()
            ui.label("E-invoice details from the IRP").classes("font-bold")
            with ui.row().classes("items-end gap-3"):
                irn = ui.input("IRN", value=t["irn"] or "").props("outlined dense").classes("w-[30rem]")
                ack = ui.input("Ack no.", value=t["ack_no"] or "").props("outlined dense").classes("w-44")
                ack_date = ui.input("Ack date", value=t["ack_date"] or "").props("type=date outlined dense").classes("w-44")
            with ui.row().classes("gap-2"):
                ui.button("Save IRN", icon="verified", on_click=lambda: act(lambda: gst.record_irn(d["id"], irn.value, ack.value,
                                                                                               ack_date.value), "IRN saved")).props("flat no-caps")
                if t["irn"]:
                    ui.button("Clear IRN after cancelling", icon="block", on_click=lambda: act(lambda: gst.clear_irn(d["id"]), "IRN cleared")) \
                        .props("flat no-caps color=negative")
            ui.separator()
            ui.label("E-way bill").classes("font-bold")
            with ui.row().classes("items-end gap-3"):
                ewb = ui.input("E-way bill no.", value=t["ewb_no"] or "").props("outlined dense").classes("w-44")
                ewb_date = ui.input("Date", value=t["ewb_date"] or "").props("type=date outlined dense").classes("w-44")
                ui.button("Save e-way bill", icon="check", on_click=lambda: act(lambda: gst.record_ewb(d["id"], ewb.value, ewb_date.value),
                                                                                 "E-way bill saved")).props("flat no-caps")
            if t["ewb_no"]:
                ui.label(f"Valid until the end of {gst.ewb_valid_until(t['ewb_date'], t['distance'])}").classes("k-muted")
            ui.button("Close", on_click=dlg.close).props("flat no-caps")
        dlg.open()

    @ui.refreshable
    def body():
        if not period.value:
            return
        docs = gst.docs("Sales", *gst.month_bounds(period.value))
        if not docs:
            ui.label("No GST sales invoices in this month.").classes("k-muted")
            return
        transport = {d["id"]: gst.transport(d["id"]) for d in docs}
        pending = [d["id"] for d in docs if d["gstin"] and not transport[d["id"]]["irn"]]
        ready = [d["id"] for d in docs if transport[d["id"]]["trans_mode"] and not transport[d["id"]]["ewb_no"]]
        with ui.row().classes("gap-2"):
            if pending:
                ui.button(f"E-invoice JSON for {len(pending)} without IRN", icon="download",
                          on_click=lambda: export("e-invoice", pending)).props("unelevated no-caps rounded")
            if ready:
                ui.button(f"E-way bill JSON for {len(ready)} with transport", icon="download",
                          on_click=lambda: export("e-way bill", ready)).props("flat no-caps")
        for d in docs:
            t = transport[d["id"]]
            goods = any(not gst.is_service(r[0]) for r in d["rows"])
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(d["date"]).classes("w-24 k-muted num")
                ui.label(d["number"]).classes("w-28 font-semibold")
                ui.label(d["party"]).classes("grow")
                if t["irn"]:
                    ui.label("IRN").classes("k-chip k-tone-pos")
                elif d["gstin"] and co["einvoicing"]:
                    ui.label("IRN pending").classes("k-chip k-tone-neg")
                elif not d["gstin"]:
                    ui.label("B2C").classes("k-chip k-pill")
                if t["ewb_no"]:
                    ui.label(f"EWB {t['ewb_no']}").classes("k-chip k-tone-pos")
                elif goods and d["value"] > gst.EWAY_LIMIT:
                    ui.label("E-way bill needed").classes("k-chip k-tone-neg")
                ui.label(money(d["value"])).classes("w-32 text-right font-semibold num")
                if d["gstin"]:
                    ui.button(icon="description", on_click=lambda v=d["id"]: export("e-invoice", [v])).props("flat round dense") \
                        .tooltip("E-invoice JSON")
                if goods:
                    ui.button(icon="local_shipping", on_click=lambda v=d["id"]: export("e-way bill", [v])).props("flat round dense") \
                        .tooltip("E-way bill JSON")
                ui.button(icon="edit_note", on_click=lambda d=d: details(d)).props("flat round dense").tooltip("Transport, IRN and e-way bill")
        ui.label("Upload the JSON on the IRP or e-way bill portal, then record the IRN and e-way bill number here.").classes("k-muted text-sm")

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
    ui.label("CSV columns: gstin, name, invoice_no, invoice_date (YYYY-MM-DD), taxable, igst, cgst, sgst. "
             "CSV files are stored against the month above.").classes("k-muted text-sm")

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
            stat("Difference", books - portal, "difference", "neg")
        if not rows:
            ui.label("No purchases with a GSTIN or GSTR-2B rows for this month.").classes("k-muted")
            return
        with ui.row().classes("gap-2"):
            for status, tone in TONES.items():
                n = sum(r["status"] == status for r in rows)
                if n:
                    ui.label(f"{status}: {n}").classes(f"k-chip k-tone-{tone}")
        with ui.row().classes("w-full no-wrap gap-4 px-[14px] k-muted text-xs font-bold uppercase"):
            for text, cls in (("Status", "w-32"), ("Supplier", "grow"), ("Invoice", "w-28"), ("Date", "w-24"),
                              ("Books", "w-48 text-right"), ("GSTR-2B", "w-48 text-right")):
                ui.label(text).classes(cls)
        for r in rows:
            with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
                ui.label(r["status"]).classes(f"k-chip k-tone-{TONES[r['status']]} w-32 text-center")
                with ui.column().classes("grow gap-0"):
                    ui.label(r["supplier"] or "")
                    ui.label(r["gstin"]).classes("k-muted text-xs num")
                ui.label(r["number"] or "").classes("w-28 font-semibold")
                ui.label(r["date"] or "").classes("w-24 k-muted num")
                for taxable, amount in ((r["books_taxable"], r["books_tax"]), (r["portal_taxable"], r["portal_tax"])):
                    ui.label("" if taxable is None else f"{money(taxable)} + {money(amount)}").classes("w-48 text-right num")

    body()
    return body


@page("GST", "receipt")
def gst_page():
    header("GST", "Returns, e-invoices, e-way bills and input tax credit")
    if not gst.company()["gstin"]:
        with ui.card().classes("k-card w-full gap-3"):
            ui.label("Add your GSTIN, address and state in Settings to start.").classes("k-muted")
            ui.button("Open Settings", icon="tune", on_click=lambda: navigate("Settings")).props("unelevated no-caps rounded")
        return
    bodies = []
    with ui.card().classes("k-card w-full"):
        with ui.row().classes("items-end gap-3"):
            period = ui.input("Month", value=previous_month(), on_change=lambda: [b.refresh() for b in bodies]) \
                .props("type=month outlined dense").classes("w-44")
        with ui.tabs().props("no-caps active-color=primary indicator-color=primary align=left") as tabs:
            t1, t2, t3 = ui.tab("Returns"), ui.tab("E-invoices and e-way bills"), ui.tab("Input tax credit")
        with ui.tab_panels(tabs, value=t1).classes("w-full"):
            with ui.tab_panel(t1).classes("gap-3"):
                bodies.append(returns_tab(period))
            with ui.tab_panel(t2).classes("gap-2"):
                bodies.append(einvoice_tab(period))
            with ui.tab_panel(t3).classes("gap-3"):
                bodies.append(itc_tab(period))
