import csv
import datetime as dt
import io
import json
import math
import re
from dataclasses import dataclass, field

from .db import ensure_ledger, q, run, set_setting, setting

STATES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura", "17": "Meghalaya",
    "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka", "30": "Goa",
    "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry", "35": "Andaman and Nicobar Islands",
    "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh", "97": "Other Territory",
}
RATES = (0, 0.1, 0.25, 1, 1.5, 3, 5, 6, 7.5, 12, 18, 28, 40)
UQCS = ("NOS", "PCS", "KGS", "GMS", "TON", "LTR", "MLT", "MTR", "SQM", "SQF", "BOX", "BTL", "SET", "PAC", "DOZ", "UNT", "OTH", "NA")
REG_TYPES = ("Regular", "Composition", "Unregistered", "Consumer")
HEADS = ("igst", "cgst", "sgst")
TAX_LEDGERS = {"out": ("Output IGST", "Output CGST", "Output SGST"), "in": ("Input IGST", "Input CGST", "Input SGST")}
TRANSPORT_MODES = {"1": "Road", "2": "Rail", "3": "Air", "4": "Ship"}
B2CL_LIMIT = 100000  # inter-state B2C invoices above this go to B2CL (from August 2024)
EWAY_LIMIT = 50000  # consignments of goods above this need an e-way bill
EWB_VERSION = "1.0.0621"  # bulk generation JSON version accepted by the e-way bill portal
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


@dataclass
class GstInfo:
    """GST details of a sales or purchase voucher. Rows are (hsn, description, uqc, qty, taxable value, rate)."""
    party: int
    pos: str
    rows: list = field(default_factory=list)
    reverse_charge: bool = False
    supplier_ref: str | None = None
    supplier_date: str | None = None


# ---------------------------------------------------------------- masters

def gstin_ok(gstin):
    if not re.fullmatch(r"\d{2}[0-9A-Z]{13}", gstin or "") or gstin[:2] not in STATES:
        return False
    total = 0
    for i, c in enumerate(gstin[:14]):
        p = CHARS.index(c) * (2 if i % 2 else 1)
        total += p // 36 + p % 36
    return CHARS[(36 - total % 36) % 36] == gstin[14]


def clean_gstin(gstin):
    """Upper-cased GSTIN, None when blank; raises ValueError when the format or check digit is wrong."""
    g = (gstin or "").strip().upper()
    if g and not gstin_ok(g):
        raise ValueError(f"{g} is not a valid GSTIN")
    return g or None


def hsn_ok(code):
    return bool(re.fullmatch(r"\d{4,8}", code or ""))


def is_service(hsn):
    return (hsn or "").startswith("99")


def doc_no(ref):
    """A voucher reference as a GST document number: letters, digits, - and / only."""
    return re.sub(r"[^A-Za-z0-9/-]", "", ref or "")


def _iso(date, message):
    try:
        return dt.date.fromisoformat(date).isoformat()
    except (TypeError, ValueError):
        raise ValueError(message) from None


def _dmy(date, sep="/"):
    return dt.date.fromisoformat(date).strftime(f"%d{sep}%m{sep}%Y")


def company():
    c = {k: setting(f"co_{k}", "") for k in ("name", "trade_name", "gstin", "state", "address", "city", "pin", "tan")}
    c["einvoicing"] = setting("co_einvoicing") == "1"
    return c


def save_company(name, trade_name, gstin, state, address, city, pin, tan, einvoicing):
    gstin = clean_gstin(gstin)
    state = gstin[:2] if gstin else (state or "")
    if state and state not in STATES:
        raise ValueError("Choose a state")
    pin, tan = (pin or "").strip(), (tan or "").strip().upper()
    if pin and not re.fullmatch(r"[1-9]\d{5}", pin):
        raise ValueError("PIN codes have 6 digits")
    if tan and not re.fullmatch(r"[A-Z]{4}\d{5}[A-Z]", tan):
        raise ValueError("A TAN has 4 letters, 5 digits and a letter")
    values = {"name": name, "trade_name": trade_name, "gstin": gstin, "state": state, "address": address,
              "city": city, "pin": pin, "tan": tan}
    for k, v in values.items():
        set_setting(f"co_{k}", (v or "").strip() or None)
    set_setting("co_einvoicing", "1" if einvoicing else None)


def party(ledger_id):
    keys = ("name", "gstin", "state", "gst_type", "address", "city", "pin")
    p = dict(zip(keys, q(f"SELECT {','.join(keys)} FROM ledgers WHERE id=?", ledger_id)[0]))
    p["state"] = p["gstin"][:2] if p["gstin"] else p["state"]
    return p


def default_pos(vtype, party_id):
    """Sales go to the buyer's state; purchases are received in your own state."""
    home = company()["state"]
    return (party(party_id)["state"] or home) if vtype == "Sales" and party_id else home


def is_inter(vtype, pos, party_id):
    """Inter-state when the supplier's state differs from the place of supply."""
    home = company()["state"]
    supplier = home if vtype == "Sales" else (party(party_id)["state"] or home)
    return supplier != pos


def tax_ledger_ids():
    return {(d, h): ensure_ledger(TAX_LEDGERS[d][i], "Duties & Taxes") for d in TAX_LEDGERS for i, h in enumerate(HEADS)}


# ---------------------------------------------------------------- vouchers

def split(rows, inter):
    """Add IGST, or CGST and SGST halves, to each (hsn, description, uqc, qty, taxable, rate) row."""
    out = []
    for hsn, desc, uqc, qty, taxable, rate in rows:
        tax = taxable * rate / 100
        half = round(tax / 2, 2)
        out.append((hsn, desc, uqc, qty, round(taxable, 2), rate, round(tax, 2) if inter else 0.0,
                    0.0 if inter else half, 0.0 if inter else half))
    return out


def expected_lines(vtype, info):
    """(rows with tax, inter-state flag, {tax ledger id: signed amount}) for a voucher's GST rows."""
    inter = is_inter(vtype, info.pos, info.party)
    rows = split(info.rows, inter)
    ids = tax_ledger_ids()
    out = {}
    for i, h in enumerate(HEADS):
        total = round(sum(r[6 + i] for r in rows), 2)
        if not total:
            continue
        if vtype == "Sales" or info.reverse_charge:
            out[ids[("out", h)]] = -total
        if vtype == "Purchase":
            out[ids[("in", h)]] = total
    return rows, inter, out


def check(vtype, ref, lines, info, vid):
    """Validate GST details against the voucher and return (rows with tax, inter-state flag, party GSTIN)."""
    if not company()["gstin"]:
        raise ValueError("Enter your GSTIN in Settings to record GST")
    if vtype not in ("Sales", "Purchase"):
        raise ValueError("GST applies only to sales and purchases")
    if info.party not in {l.ledger for l in lines}:
        raise ValueError("The GST party must be one of the voucher's ledgers")
    if info.pos not in STATES:
        raise ValueError("Choose the place of supply")
    if not info.rows:
        raise ValueError("Add at least one GST line")
    for hsn, _, uqc, qty, taxable, rate in info.rows:
        if not hsn_ok(hsn):
            raise ValueError("HSN/SAC codes have 4 to 8 digits")
        if rate not in RATES:
            raise ValueError(f"{rate}% is not a GST rate")
        if not taxable or taxable <= 0:
            raise ValueError("Each GST line needs a taxable value")
        if uqc and uqc not in UQCS:
            raise ValueError(f"{uqc} is not a GST unit")
        if qty and qty < 0:
            raise ValueError("Quantities can't be negative")
    if info.reverse_charge and vtype != "Purchase":
        raise ValueError("Reverse charge applies to purchases")
    gstin = party(info.party)["gstin"]
    if vtype == "Sales":
        number = doc_no(ref)
        if not number or len(number) > 16:
            raise ValueError("GST invoice numbers need 1 to 16 letters, digits, - or /. Add a series such as INV- in Settings.")
        others = q("SELECT v.ref FROM gst_docs g JOIN vouchers v ON v.id=g.voucher_id WHERE v.type='Sales' AND v.id IS NOT ?", vid)
        if any(doc_no(r) == number for (r,) in others):
            raise ValueError(f"GST invoice number {number} is already used")
    elif gstin and not (info.supplier_ref or "").strip():
        raise ValueError("Enter the supplier's invoice number so input tax credit can be reconciled")
    if info.supplier_date:
        _iso(info.supplier_date, "Enter a valid supplier invoice date")
    rows, inter, expected = expected_lines(vtype, info)
    for (d, h), lid in tax_ledger_ids().items():
        actual = round(sum(l.amount for l in lines if l.ledger == lid), 2)
        want = round(expected.get(lid, 0), 2)
        if round(actual - want, 2):
            raise ValueError(f"{TAX_LEDGERS[d][HEADS.index(h)]} should be {abs(want):,.2f} {'Dr' if want >= 0 else 'Cr'} "
                             "for these GST lines")
    return rows, inter, gstin


def load(vid):
    row = q("SELECT party_id,pos,reverse_charge,supplier_ref,supplier_date FROM gst_docs WHERE voucher_id=?", vid)
    if not row:
        return None
    party_id, pos, rcm, sref, sdate = row[0]
    rows = q("SELECT hsn,description,uqc,qty,taxable,rate FROM gst_lines WHERE voucher_id=? ORDER BY id", vid)
    return GstInfo(party_id, pos, [tuple(r) for r in rows], bool(rcm), sref, sdate)


# ---------------------------------------------------------------- documents and returns

def month_bounds(period):
    """('YYYY-MM-01', last day) for a 'YYYY-MM' period."""
    start = dt.date.fromisoformat(f"{period}-01")
    nxt = (start.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return start.isoformat(), (nxt - dt.timedelta(days=1)).isoformat()


def docs(vtype, start=None, end=None, vid=None):
    """GST documents with their rows and invoice value (the party's line)."""
    out = []
    for v, date, ref, sid, seq, pid, pname, gstin, pos, inter, rcm, sref, sdate in q(
            """SELECT v.id,v.date,v.ref,v.series_id,v.number,g.party_id,l.name,g.party_gstin,g.pos,g.inter,g.reverse_charge,
                      g.supplier_ref,g.supplier_date
               FROM gst_docs g JOIN vouchers v ON v.id=g.voucher_id JOIN ledgers l ON l.id=g.party_id
               WHERE v.type=?1 AND (?2 IS NULL OR v.date>=?2) AND (?3 IS NULL OR v.date<=?3) AND (?4 IS NULL OR v.id=?4)
               ORDER BY v.date,v.id""", vtype, start, end, vid):
        rows = q("SELECT hsn,description,uqc,qty,taxable,rate,igst,cgst,sgst FROM gst_lines WHERE voucher_id=? ORDER BY id", v)
        value = abs(q("SELECT COALESCE(SUM(amount),0) FROM entries WHERE voucher_id=? AND ledger_id=?", v, pid)[0][0])
        out.append({"id": v, "date": date, "ref": ref, "series": sid, "seq": seq, "number": doc_no(ref) if vtype == "Sales" else sref,
                    "party_id": pid, "party": pname, "gstin": gstin, "pos": pos, "inter": bool(inter), "rcm": bool(rcm),
                    "supplier_date": sdate, "value": round(value, 2), "rows": rows})
    return out


def _tax(rows):
    t = {"txval": 0.0, "iamt": 0.0, "camt": 0.0, "samt": 0.0}
    for r in rows:
        t["txval"] += r[4]
        t["iamt"] += r[6]
        t["camt"] += r[7]
        t["samt"] += r[8]
    return {k: round(v, 2) for k, v in t.items()}


def _by_rate(rows):
    rates = {}
    for r in rows:
        rates.setdefault(r[5], []).append(r)
    return [(rate, _tax(rs)) for rate, rs in sorted(rates.items())]


def gstr1(period):
    """GSTR-1 for a 'YYYY-MM' period in the GSTN offline tool JSON layout."""
    start, end = month_bounds(period)
    b2b, b2cl, b2cs, hsn, nil, series = {}, {}, {}, {}, {}, {}
    for d in docs("Sales", start, end):
        taxed = [r for r in d["rows"] if r[5] > 0]
        inv = {"inum": d["number"], "idt": _dmy(d["date"], "-"), "val": d["value"]}
        if d["gstin"] and taxed:
            items = [{"num": i, "itm_det": {"txval": t["txval"], "rt": rate, "iamt": t["iamt"], "camt": t["camt"],
                                             "samt": t["samt"], "csamt": 0}} for i, (rate, t) in enumerate(_by_rate(taxed), 1)]
            b2b.setdefault(d["gstin"], []).append({**inv, "pos": d["pos"], "rchrg": "N", "inv_typ": "R", "itms": items})
        elif d["inter"] and d["value"] > B2CL_LIMIT and taxed:
            items = [{"num": i, "itm_det": {"txval": t["txval"], "rt": rate, "iamt": t["iamt"], "csamt": 0}}
                     for i, (rate, t) in enumerate(_by_rate(taxed), 1)]
            b2cl.setdefault(d["pos"], []).append({**inv, "itms": items})
        elif taxed:
            for rate, t in _by_rate(taxed):
                key = (d["pos"], rate, "INTER" if d["inter"] else "INTRA")
                agg = b2cs.setdefault(key, {"txval": 0.0, "iamt": 0.0, "camt": 0.0, "samt": 0.0})
                for k in agg:
                    agg[k] += t[k]
        for r in d["rows"]:
            if r[5] == 0:
                key = ("INTR" if d["inter"] else "INTRA") + ("B2B" if d["gstin"] else "B2C")
                nil[key] = nil.get(key, 0) + r[4]
            key = ("hsn_b2b" if d["gstin"] else "hsn_b2c", r[0], r[2] or ("NA" if is_service(r[0]) else "OTH"), r[5])
            agg = hsn.setdefault(key, {"desc": r[1] or "", "qty": 0.0, "txval": 0.0, "iamt": 0.0, "camt": 0.0, "samt": 0.0})
            for k, v in zip(("qty", "txval", "iamt", "camt", "samt"), (r[3] or 0, r[4], r[6], r[7], r[8])):
                agg[k] += v
        series.setdefault(d["series"], []).append(d)
    out = {"gstin": company()["gstin"], "fp": period[5:] + period[:4]}
    if b2b:
        out["b2b"] = [{"ctin": g, "inv": invs} for g, invs in b2b.items()]
    if b2cl:
        out["b2cl"] = [{"pos": p, "inv": invs} for p, invs in b2cl.items()]
    if b2cs:
        out["b2cs"] = [{"sply_ty": ty, "pos": pos, "typ": "OE", "rt": rate, "csamt": 0, **{k: round(v, 2) for k, v in a.items()}}
                       for (pos, rate, ty), a in b2cs.items()]
    if nil:
        out["nil"] = {"inv": [{"sply_ty": k, "expt_amt": 0, "nil_amt": round(v, 2), "ngsup_amt": 0} for k, v in nil.items()]}
    if hsn:
        out["hsn"] = {}
        for (table, code, uqc, rate), a in hsn.items():
            rows = out["hsn"].setdefault(table, [])
            rows.append({"num": len(rows) + 1, "hsn_sc": code, "desc": a["desc"], "uqc": uqc, "qty": round(a["qty"], 3),
                         "rt": rate, "txval": round(a["txval"], 2), "iamt": round(a["iamt"], 2), "camt": round(a["camt"], 2),
                         "samt": round(a["samt"], 2), "csamt": 0})
    if series:
        numbered = []
        for i, (sid, ds) in enumerate(series.items(), 1):
            ds = sorted(ds, key=lambda d: d["seq"])
            first, last = ds[0]["seq"], ds[-1]["seq"]
            issued = q("SELECT COUNT(*) FROM vouchers WHERE series_id=? AND number BETWEEN ? AND ?", sid, first, last)[0][0]
            numbered.append({"num": i, "from": ds[0]["number"], "to": ds[-1]["number"], "totnum": last - first + 1,
                             "cancel": last - first + 1 - issued, "net_issue": issued})
        out["doc_issue"] = {"doc_det": [{"doc_num": 1, "docs": numbered}]}
    return out


def gstr3b(period):
    """GSTR-3B tables 3.1, 3.2, 4 and 5 for a 'YYYY-MM' period in the GSTN JSON layout."""
    start, end = month_bounds(period)
    sales, purchases = docs("Sales", start, end), docs("Purchase", start, end)
    sale_rows = [r for d in sales for r in d["rows"]]
    rcm_rows = [r for d in purchases if d["rcm"] for r in d["rows"] if r[5] > 0]
    itc_rows = [r for d in purchases if not d["rcm"] for r in d["rows"] if r[5] > 0]
    zero = {"txval": 0, "iamt": 0, "camt": 0, "samt": 0, "csamt": 0}

    def amounts(rows, txval=True):
        t = _tax(rows)
        out = {k: t[k] for k in ("iamt", "camt", "samt")}
        out["csamt"] = 0
        return {"txval": t["txval"], **out} if txval else out

    unreg = {}
    for d in sales:
        if d["inter"] and not d["gstin"]:
            t = _tax([r for r in d["rows"] if r[5] > 0])
            agg = unreg.setdefault(d["pos"], {"txval": 0.0, "iamt": 0.0})
            agg["txval"] += t["txval"]
            agg["iamt"] += t["iamt"]
    nil_in = {"inter": 0.0, "intra": 0.0}
    for d in purchases:
        for r in d["rows"]:
            if r[5] == 0:
                nil_in["inter" if d["inter"] else "intra"] += r[4]
    itc_oth, itc_rcm = amounts(itc_rows, False), amounts(rcm_rows, False)
    net = {k: round(itc_oth[k] + itc_rcm[k], 2) for k in itc_oth}
    no_tax = {k: 0 for k in ("iamt", "camt", "samt", "csamt")}
    return {
        "gstin": company()["gstin"], "ret_period": period[5:] + period[:4],
        "sup_details": {"osup_det": amounts([r for r in sale_rows if r[5] > 0]),
                        "osup_zero": {"txval": 0, "iamt": 0, "csamt": 0},
                        "osup_nil_exmp": {"txval": round(sum(r[4] for r in sale_rows if r[5] == 0), 2)},
                        "isup_rev": amounts(rcm_rows) if rcm_rows else zero,
                        "osup_nongst": {"txval": 0}},
        "inter_sup": {"unreg_details": [{"pos": p, "txval": round(a["txval"], 2), "iamt": round(a["iamt"], 2)}
                                        for p, a in unreg.items()], "comp_details": [], "uin_details": []},
        "itc_elg": {"itc_avl": [{"ty": "IMPG", **no_tax}, {"ty": "IMPS", **no_tax}, {"ty": "ISRC", **itc_rcm},
                                {"ty": "ISD", **no_tax}, {"ty": "OTH", **itc_oth}],
                    "itc_rev": [{"ty": "RUL", **no_tax}, {"ty": "OTH", **no_tax}],
                    "itc_net": net,
                    "itc_inelg": [{"ty": "RUL", **no_tax}, {"ty": "OTH", **no_tax}]},
        "inward_sup": {"isup_details": [{"ty": "GST", "inter": round(nil_in["inter"], 2), "intra": round(nil_in["intra"], 2)},
                                        {"ty": "NONGST", "inter": 0, "intra": 0}]},
    }


# ---------------------------------------------------------------- e-invoice and e-way bill

def transport(vid):
    keys = ("irn", "ack_no", "ack_date", "ewb_no", "ewb_date", "trans_mode", "distance", "vehicle_no", "transporter_id",
            "transporter_name", "trans_doc_no", "trans_doc_date")
    row = q(f"SELECT {','.join(keys)} FROM einvoices WHERE voucher_id=?", vid)
    return dict(zip(keys, row[0])) if row else dict.fromkeys(keys)


def _save(vid, **values):
    run("INSERT OR IGNORE INTO einvoices(voucher_id) VALUES(?)", vid)
    run(f"UPDATE einvoices SET {','.join(f'{k}=?' for k in values)} WHERE voucher_id=?", *values.values(), vid)


def save_transport(vid, mode, distance, vehicle_no, transporter_id, transporter_name, doc_no_, doc_date):
    if mode not in TRANSPORT_MODES:
        raise ValueError("Choose a mode of transport")
    distance = int(distance or 0)
    if not 0 <= distance <= 4000:
        raise ValueError("Distance must be between 0 and 4000 km")
    vehicle_no = re.sub(r"\s", "", vehicle_no or "").upper() or None
    if vehicle_no and not re.fullmatch(r"[A-Z0-9]{4,15}", vehicle_no):
        raise ValueError("Enter the vehicle number without symbols, like KA01AB1234")
    transporter_id = (transporter_id or "").strip().upper() or None
    if transporter_id and not re.fullmatch(r"[0-9A-Z]{15}", transporter_id):
        raise ValueError("A transporter ID has 15 characters")
    if doc_date:
        _iso(doc_date, "Enter a valid transport document date")
    _save(vid, trans_mode=mode, distance=distance, vehicle_no=vehicle_no, transporter_id=transporter_id,
          transporter_name=(transporter_name or "").strip() or None, trans_doc_no=(doc_no_ or "").strip() or None,
          trans_doc_date=doc_date or None)


def record_irn(vid, irn, ack_no, ack_date):
    irn = (irn or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", irn):
        raise ValueError("An IRN has 64 letters and digits")
    if not re.fullmatch(r"\d{1,20}", (ack_no or "").strip()):
        raise ValueError("Enter the acknowledgement number")
    _save(vid, irn=irn, ack_no=ack_no.strip(), ack_date=_iso(ack_date, "Enter the acknowledgement date"))


def clear_irn(vid):
    """Forget an IRN after the e-invoice has been cancelled on the portal."""
    _save(vid, irn=None, ack_no=None, ack_date=None)


def record_ewb(vid, ewb_no, ewb_date):
    if not re.fullmatch(r"\d{12}", (ewb_no or "").strip()):
        raise ValueError("An e-way bill number has 12 digits")
    _save(vid, ewb_no=ewb_no.strip(), ewb_date=_iso(ewb_date, "Enter the e-way bill date"))


def ewb_valid_until(ewb_date, distance):
    """Regular cargo gets one day per 200 km, ending at midnight after the last day."""
    return (dt.date.fromisoformat(ewb_date) + dt.timedelta(days=max(1, math.ceil((distance or 0) / 200)))).isoformat()


def _sales_doc(vid):
    found = docs("Sales", vid=vid)
    if not found:
        raise ValueError("Only sales vouchers with GST details can be exported")
    return found[0]


def _need_address(who, d, where):
    if not (d.get("address") and d.get("city") and re.fullmatch(r"[1-9]\d{5}", d.get("pin") or "")):
        raise ValueError(f"Add the address, city and PIN of {who} {where}")


def einvoice_json(vid):
    """One invoice in the IRP's INV-01 (version 1.1) JSON schema."""
    d, co = _sales_doc(vid), company()
    p = party(d["party_id"])
    if not d["gstin"]:
        raise ValueError("E-invoices are only for buyers with a GSTIN")
    _need_address("your business", co, "in Settings")
    _need_address(p["name"], p, "on the Ledgers page")
    items = []
    for i, (hsn, desc, uqc, qty, taxable, rate, igst, cgst, sgst) in enumerate(d["rows"], 1):
        qty = qty or 1
        items.append({"SlNo": str(i), "PrdDesc": desc or hsn, "IsServc": "Y" if is_service(hsn) else "N", "HsnCd": hsn,
                      "Qty": qty, "Unit": uqc if uqc and uqc != "NA" else "OTH", "UnitPrice": round(taxable / qty, 3),
                      "TotAmt": taxable, "Discount": 0, "AssAmt": taxable, "GstRt": rate, "IgstAmt": igst, "CgstAmt": cgst,
                      "SgstAmt": sgst, "CesRt": 0, "CesAmt": 0, "CesNonAdvlAmt": 0, "StateCesRt": 0, "StateCesAmt": 0,
                      "StateCesNonAdvlAmt": 0, "OthChrg": 0, "TotItemVal": round(taxable + igst + cgst + sgst, 2)})
    t = _tax(d["rows"])
    diff = round(d["value"] - t["txval"] - t["iamt"] - t["camt"] - t["samt"], 2)
    inv = {"Version": "1.1",
           "TranDtls": {"TaxSch": "GST", "SupTyp": "B2B", "RegRev": "N", "IgstOnIntra": "N"},
           "DocDtls": {"Typ": "INV", "No": d["number"], "Dt": _dmy(d["date"])},
           "SellerDtls": {"Gstin": co["gstin"], "LglNm": co["name"], "TrdNm": co["trade_name"] or co["name"],
                          "Addr1": co["address"][:100], "Loc": co["city"], "Pin": int(co["pin"]), "Stcd": co["state"]},
           "BuyerDtls": {"Gstin": d["gstin"], "LglNm": p["name"], "Pos": d["pos"], "Addr1": p["address"][:100],
                         "Loc": p["city"], "Pin": int(p["pin"]), "Stcd": d["gstin"][:2]},
           "ItemList": items,
           "ValDtls": {"AssVal": t["txval"], "CgstVal": t["camt"], "SgstVal": t["samt"], "IgstVal": t["iamt"], "CesVal": 0,
                       "StCesVal": 0, "Discount": 0, "OthChrg": diff if abs(diff) >= 1 else 0,
                       "RndOffAmt": diff if abs(diff) < 1 else 0, "TotInvVal": d["value"]}}
    tr = transport(vid)
    if tr["trans_mode"] and (tr["vehicle_no"] or tr["transporter_id"]):
        ewb = {"TransId": tr["transporter_id"], "TransName": tr["transporter_name"], "Distance": tr["distance"] or 0,
               "TransDocNo": tr["trans_doc_no"], "TransDocDt": tr["trans_doc_date"] and _dmy(tr["trans_doc_date"]),
               "VehNo": tr["vehicle_no"], "VehType": "R" if tr["vehicle_no"] else None, "TransMode": tr["trans_mode"]}
        inv["EwbDtls"] = {k: v for k, v in ewb.items() if v not in (None, "")}
    return inv


def ewaybill_json(vid):
    """One e-way bill in the portal's bulk generation JSON layout."""
    d, co = _sales_doc(vid), company()
    p, tr = party(d["party_id"]), transport(vid)
    goods = [r for r in d["rows"] if not is_service(r[0])]
    if not goods:
        raise ValueError("E-way bills are for goods, and this invoice has only services")
    if not tr["trans_mode"] or not (tr["vehicle_no"] or tr["transporter_id"]):
        raise ValueError("Add the transport details first: mode, distance and a vehicle number or transporter ID")
    _need_address("your business", co, "in Settings")
    _need_address(p["name"], p, "on the Ledgers page")
    t = _tax(d["rows"])
    items = [{"itemNo": i, "productName": desc or hsn, "productDesc": desc or hsn, "hsnCode": int(hsn), "quantity": qty or 0,
              "qtyUnit": uqc or "OTH", "taxableAmount": taxable, "igstRate": rate if d["inter"] else 0,
              "cgstRate": 0 if d["inter"] else rate / 2, "sgstRate": 0 if d["inter"] else rate / 2, "cessRate": 0,
              "cessNonAdvol": 0}
             for i, (hsn, desc, uqc, qty, taxable, rate, *_) in enumerate(d["rows"], 1)]
    bill = {"userGstin": co["gstin"], "supplyType": "O", "subSupplyType": 1, "docType": "INV", "docNo": d["number"],
            "docDate": _dmy(d["date"]), "transType": 1,
            "fromGstin": co["gstin"], "fromTrdName": co["trade_name"] or co["name"], "fromAddr1": co["address"], "fromAddr2": "",
            "fromPlace": co["city"], "fromPincode": int(co["pin"]), "fromStateCode": int(co["state"]),
            "actualFromStateCode": int(co["state"]),
            "toGstin": d["gstin"] or "URP", "toTrdName": p["name"], "toAddr1": p["address"], "toAddr2": "", "toPlace": p["city"],
            "toPincode": int(p["pin"]), "toStateCode": int(d["pos"]), "actualToStateCode": int(d["pos"]),
            "totalValue": t["txval"], "cgstValue": t["camt"], "sgstValue": t["samt"], "igstValue": t["iamt"], "cessValue": 0,
            "TotNonAdvolVal": 0, "OthValue": round(d["value"] - t["txval"] - t["iamt"] - t["camt"] - t["samt"], 2),
            "totInvValue": d["value"], "transMode": int(tr["trans_mode"]), "transDistance": str(tr["distance"] or 0),
            "transporterName": tr["transporter_name"] or "", "transporterId": tr["transporter_id"] or "",
            "transDocNo": tr["trans_doc_no"] or "", "transDocDate": tr["trans_doc_date"] and _dmy(tr["trans_doc_date"]) or "",
            "vehicleNo": tr["vehicle_no"] or "", "vehicleType": "R",
            "mainHsnCode": int(max(goods, key=lambda r: r[4])[0]), "itemList": items}
    return {"version": EWB_VERSION, "billLists": [bill]}


# ---------------------------------------------------------------- input tax credit

def import_2b(content, filename, period=None):
    """Load GSTR-2B B2B invoices from the portal's JSON, or a CSV with columns
    gstin, name, invoice_no, invoice_date, taxable, igst, cgst, sgst. Replaces that period's rows; returns (period, count)."""
    rows = []
    if filename.lower().endswith(".json"):
        data = json.loads(content)
        data = data.get("data", data)
        rp = data.get("rtnprd", "")
        period = f"{rp[2:]}-{rp[:2]}" if re.fullmatch(r"\d{6}", rp) else period
        for sup in data.get("docdata", {}).get("b2b", []):
            for inv in sup.get("inv", []):
                parts = inv.get("items") or [inv]
                tot = {k: round(sum(float(x.get(k, 0) or 0) for x in parts), 2) for k in ("txval", "igst", "cgst", "sgst")}
                d, m, y = inv["dt"].split("-")
                rows.append((sup["ctin"], sup.get("trdnm", ""), inv["inum"], f"{y}-{m}-{d}", tot["txval"], tot["igst"],
                             tot["cgst"], tot["sgst"], inv.get("itcavl", "Y")))
    else:
        for r in csv.DictReader(io.StringIO(content.decode("utf-8-sig") if isinstance(content, bytes) else content)):
            r = {k.strip().lower(): (v or "").strip() for k, v in r.items()}
            rows.append((r["gstin"].upper(), r.get("name", ""), r["invoice_no"], _iso(r["invoice_date"], "Use YYYY-MM-DD dates"),
                         float(r["taxable"] or 0), float(r.get("igst") or 0), float(r.get("cgst") or 0),
                         float(r.get("sgst") or 0), "Y"))
    if not period or not re.fullmatch(r"\d{4}-\d{2}", period):
        raise ValueError("Choose the GSTR-2B month")
    run("DELETE FROM gstr2b WHERE period=?", period)
    for r in rows:
        run("INSERT INTO gstr2b(period,gstin,name,inv_no,inv_date,taxable,igst,cgst,sgst,itc) VALUES(?,?,?,?,?,?,?,?,?,?)", period, *r)
    return period, len(rows)


def _key(gstin, number):
    return (gstin or "").upper(), re.sub(r"[^A-Z0-9]", "", (number or "").upper()).lstrip("0")


def reconcile(period=None):
    """Match purchases with GSTIN against GSTR-2B rows. Each result is a dict with a status of
    Matched, Mismatch, Probable (same supplier and amounts, different number), Only in books or Only in GSTR-2B."""
    books = q("""SELECT v.id,v.date,g.party_gstin,l.name,g.supplier_ref,SUM(x.taxable),SUM(x.igst+x.cgst+x.sgst)
                 FROM gst_docs g JOIN vouchers v ON v.id=g.voucher_id JOIN ledgers l ON l.id=g.party_id
                 JOIN gst_lines x ON x.voucher_id=v.id
                 WHERE v.type='Purchase' AND g.party_gstin IS NOT NULL GROUP BY v.id ORDER BY v.date""")
    portal = q("SELECT id,period,gstin,name,inv_no,inv_date,taxable,igst+cgst+sgst FROM gstr2b ORDER BY inv_date")
    by_key = {}
    for p in portal:
        by_key.setdefault(_key(p[2], p[4]), []).append(p)
    used, pairs, loose = set(), [], []
    for b in books:
        hit = next((p for p in by_key.get(_key(b[2], b[4]), []) if p[0] not in used), None)
        if hit:
            used.add(hit[0])
            same = abs(b[5] - hit[6]) <= 1 and abs(b[6] - hit[7]) <= 1
            pairs.append(("Matched" if same else "Mismatch", b, hit))
        else:
            loose.append(b)
    rest = [p for p in portal if p[0] not in used]
    for b in loose:
        hit = next((p for p in rest if p[2] == b[2] and abs(b[5] - p[6]) <= 1 and abs(b[6] - p[7]) <= 1), None)
        if hit:
            rest.remove(hit)
        pairs.append(("Probable" if hit else "Only in books", b, hit))
    pairs += [("Only in GSTR-2B", None, p) for p in rest]
    if period:
        start, end = month_bounds(period)
        pairs = [x for x in pairs if (x[1] and start <= x[1][1] <= end) or (x[2] and x[2][1] == period)]
    return [{"status": s, "gstin": (b or p)[2], "supplier": b[3] if b else p[3], "number": b[4] if b else p[4],
             "date": b[1] if b else p[5], "books_taxable": b and round(b[5], 2), "books_tax": b and round(b[6], 2),
             "portal_taxable": p and round(p[6], 2), "portal_tax": p and round(p[7], 2), "voucher_id": b and b[0]}
            for s, b, p in pairs]
