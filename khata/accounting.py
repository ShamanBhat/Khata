import datetime as dt
import re
import sqlite3
from dataclasses import dataclass, field, replace

from . import gst, inventory
from .common import iso, money, today
from .db import (ACCOUNTING_TYPES, CASH_BANK, GROUPS, ORDER_TYPES, VOUCHER_TYPES, check_open, conn, ensure_ledger, lock_date, q,
                 run, set_setting, setting)
from .inventory import Move, valuation

PDC_TYPES = ("Payment", "Receipt", "Contra")
TAX_PAYABLE = {"TDS": "TDS Payable", "TCS": "TCS Payable"}
DEDUCTEE_TYPES = ("Individual/HUF", "Company", "Firm/LLP", "Others")


@dataclass
class Line:
    """One voucher line. `amount` is in base currency, debit positive; allocations carry the same sign."""
    ledger: int
    amount: float
    currency: str | None = None
    fc: float | None = None
    rate: float | None = None
    instrument: str | None = None
    costs: list = field(default_factory=list)  # [(cost_centre_id, amount)]
    bills: list = field(default_factory=list)  # [("new" | "agst", ref, due_date, amount)]


@dataclass
class Deduction:
    """TDS or TCS on a voucher, for a party ledger or (salary) an employee."""
    kind: str
    section: str
    base: float
    rate: float
    taxable: float
    amount: float
    party: int | None = None
    employee: int | None = None


# ---------------------------------------------------------------- ledgers and balances

def ledger_map():
    return {r[1]: r[0] for r in q("SELECT id,name FROM ledgers ORDER BY name")}


def ledgers(*groups):
    """[(id, name)] of the ledgers in `groups`, or of every ledger."""
    return [(lid, name) for lid, name, grp in q("SELECT id,name,grp FROM ledgers ORDER BY name") if not groups or grp in groups]


def ledger_lookup(ledger_id=None):
    """{name: (id, group, bill-by-bill, currency, hsn, gst rate, TDS/TCS section)} of every ledger, or of one."""
    return {r[0]: r[1:] for r in q("""SELECT name,id,grp,billwise,currency,hsn,gst_rate,tax_section FROM ledgers
                                       WHERE ?1 IS NULL OR id=?1 ORDER BY name""", ledger_id)}


def ledger_overview():
    """[(id, name, group, balance, currency, balance in that currency, gstin)] for every ledger."""
    extra = {lid: (cur, gstin) for lid, cur, gstin in q("SELECT id,currency,gstin FROM ledgers")}
    return [(lid, name, grp, amt, extra[lid][0], fc_balance(lid)[1] if extra[lid][0] else None, extra[lid][1])
            for lid, name, grp, amt in balances()]


def balances(upto=None, since=None):
    """[(id, name, group, amount)] with debit positive and credit negative.

    Opening balance plus posted entries up to `upto`; with `since`, only the movement from `since` to `upto`.
    """
    return q("""SELECT l.id,l.name,l.grp,(CASE WHEN ?1 IS NULL THEN l.opening ELSE 0 END)+COALESCE(SUM(p.amount),0)
                FROM ledgers l LEFT JOIN posted p ON p.ledger_id=l.id AND (?1 IS NULL OR p.date>=?1) AND (?2 IS NULL OR p.date<=?2)
                GROUP BY l.id ORDER BY l.name""", since, upto)


def group_total(b, *groups):
    return sum(x[3] for x in b if x[2] in groups)


def profit_loss(b, upto=None):
    income = [(x[1], -x[3]) for x in b if GROUPS[x[2]] == "I"]
    expense = [(x[1], x[3]) for x in b if GROUPS[x[2]] == "E"]
    opening, closing = valuation(upto)
    if opening:
        expense.append(("Opening stock", opening))
    if closing:
        income.append(("Closing stock", closing))
    return income, expense, sum(v for _, v in income) - sum(v for _, v in expense)


def trading(since=None, upto=None):
    """Trading and profit & loss account for a period, with cost of goods sold taken from stock values."""
    b = balances(upto, since)
    if since:
        opening = valuation((dt.date.fromisoformat(since) - dt.timedelta(days=1)).isoformat())[1]
    else:
        opening = valuation()[0]
    closing = valuation(upto)[1]

    def pick(grp, sign):
        return [(x[1], round(sign * x[3], 2)) for x in b if x[2] == grp and round(x[3], 2)]

    s = {"sales": pick("Sales Accounts", -1), "direct_incomes": pick("Direct Incomes", -1),
         "purchases": pick("Purchase Accounts", 1), "direct_expenses": pick("Direct Expenses", 1),
         "indirect_incomes": pick("Indirect Incomes", -1), "indirect_expenses": pick("Indirect Expenses", 1),
         "opening_stock": opening, "closing_stock": closing}
    tot = {k: sum(v for _, v in s[k]) for k in ("sales", "direct_incomes", "purchases", "direct_expenses",
                                                  "indirect_incomes", "indirect_expenses")}
    s["cogs"] = round(opening + tot["purchases"] - closing, 2)
    s["gross"] = round(tot["sales"] + tot["direct_incomes"] - s["cogs"] - tot["direct_expenses"], 2)
    s["net"] = round(s["gross"] + tot["indirect_incomes"] - tot["indirect_expenses"], 2)
    return s


def create_ledger(name, grp, opening=0, currency=None, billwise=False, credit_days=0, **details):
    """`opening` is signed (debit positive) and in the ledger's own currency. `details` are GST, TDS and address fields."""
    name = (name or "").strip()
    if not name:
        raise ValueError("Enter a ledger name")
    if grp not in GROUPS:
        raise ValueError("Choose a group")
    if currency == base_currency():
        currency = None
    opening_fc = 0
    if currency:
        rate = q("SELECT rate FROM currencies WHERE code=?", currency)
        if not rate:
            raise ValueError("Add that currency in Settings first")
        opening_fc, opening = opening, round(opening * rate[0][0], 2)
    d = _details(grp, **details)
    try:
        return run(f"INSERT INTO ledgers(name,grp,opening,currency,opening_fc,billwise,credit_days,{','.join(d)}) "
                   f"VALUES(?,?,?,?,?,?,?{',?' * len(d)})", name, grp, opening, currency, opening_fc, int(bool(billwise)),
                   max(int(credit_days or 0), 0), *d.values()).lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("A ledger with that name already exists") from None


def update_ledger(ledger_id, name, billwise=False, credit_days=0, **details):
    """Change a ledger's name, bill-by-bill settings and GST, TDS and address details."""
    name = (name or "").strip()
    if not name:
        raise ValueError("Enter a ledger name")
    grp = q("SELECT grp FROM ledgers WHERE id=?", ledger_id)[0][0]
    d = _details(grp, **details)
    if not billwise and q("SELECT 1 FROM bill_allocs a JOIN entries e ON e.id=a.entry_id WHERE e.ledger_id=?", ledger_id):
        raise ValueError("This ledger has bills, so bill-by-bill tracking must stay on")
    try:
        run(f"UPDATE ledgers SET name=?,billwise=?,credit_days=?,{','.join(f'{k}=?' for k in d)} WHERE id=?",
            name, int(bool(billwise)), max(int(credit_days or 0), 0), *d.values(), ledger_id)
    except sqlite3.IntegrityError:
        raise ValueError("A ledger with that name already exists") from None


def ledger_details(ledger_id):
    keys = ("name", "grp", "billwise", "credit_days", "gstin", "state", "gst_type", "pan", "deductee", "hsn", "gst_rate",
            "tax_section", "address", "city", "pin", "price_list_id")
    return dict(zip(keys, q(f"SELECT {','.join(keys)} FROM ledgers WHERE id=?", ledger_id)[0]))


def _details(grp, gstin=None, state=None, gst_type=None, pan=None, deductee=None, hsn=None, gst_rate=None,
             tax_section=None, address=None, city=None, pin=None, price_list_id=None):
    gstin = gst.clean_gstin(gstin)
    state = gstin[:2] if gstin else (state or None)
    if state and state not in gst.STATES:
        raise ValueError("Choose a state")
    gst_type = gst_type or ("Regular" if gstin else None)
    if gst_type and gst_type not in gst.REG_TYPES:
        raise ValueError("Choose a GST registration type")
    if gstin and gst_type in ("Unregistered", "Consumer"):
        raise ValueError("A party with a GSTIN is registered")
    pan = (pan or "").strip().upper() or (gstin[2:12] if gstin else None)
    if pan and not re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", pan):
        raise ValueError("A PAN has 5 letters, 4 digits and a letter")
    if deductee and deductee not in DEDUCTEE_TYPES:
        raise ValueError("Choose a deductee type")
    hsn = (hsn or "").strip() or None
    if hsn and not gst.hsn_ok(hsn):
        raise ValueError("HSN/SAC codes have 4 to 8 digits")
    if gst_rate is not None and gst_rate not in gst.RATES:
        raise ValueError(f"{gst_rate}% is not a GST rate")
    if (hsn or gst_rate is not None or tax_section) and GROUPS[grp] not in ("I", "E"):
        raise ValueError("HSN, GST rate and TDS/TCS section apply to income and expense ledgers")
    if tax_section and not q("SELECT 1 FROM tax_sections WHERE code=?", tax_section):
        raise ValueError("Choose a TDS or TCS section")
    pin = (pin or "").strip() or None
    if pin and not re.fullmatch(r"[1-9]\d{5}", pin):
        raise ValueError("PIN codes have 6 digits")
    if price_list_id and not q("SELECT 1 FROM price_lists WHERE id=?", price_list_id):
        raise ValueError("Choose a price list")
    return {"gstin": gstin, "state": state, "gst_type": gst_type, "pan": pan, "deductee": deductee, "hsn": hsn,
            "gst_rate": gst_rate, "tax_section": tax_section or None, "address": (address or "").strip() or None,
            "city": (city or "").strip() or None, "pin": pin, "price_list_id": price_list_id or None}


# ---------------------------------------------------------------- period lock

def set_lock_date(date):
    set_setting("lock_date", iso(date) if date else None)


# ---------------------------------------------------------------- number series

def format_ref(prefix, number, width, suffix):
    return f"{prefix or ''}{str(number).zfill(width or 0)}{suffix or ''}"


def series_for(vtype):
    """[(id, name, prefix, suffix, width, first_no, next_no)] for a voucher type, default first."""
    return [(*r[:6], max(r[6], r[5] or 1)) for r in q(
        """SELECT s.id,s.name,s.prefix,s.suffix,s.width,s.first_no,
                  (SELECT COALESCE(MAX(number),0)+1 FROM vouchers WHERE series_id=s.id)
           FROM series s WHERE s.vtype=? ORDER BY s.id""", vtype)]


def add_series(vtype, name, prefix="", suffix="", width=0, first_no=1):
    name = (name or "").strip()
    if vtype not in VOUCHER_TYPES:
        raise ValueError("Choose a voucher type")
    if not name:
        raise ValueError("Enter a series name")
    if not 0 <= int(width or 0) <= 10:
        raise ValueError("Digits must be between 0 and 10")
    if int(first_no or 1) < 1:
        raise ValueError("The first number must be 1 or more")
    try:
        return run("INSERT INTO series(vtype,name,prefix,suffix,width,first_no) VALUES(?,?,?,?,?,?)", vtype, name,
                   (prefix or "").strip(), (suffix or "").strip(), int(width or 0), int(first_no or 1)).lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("That series already exists for this voucher type") from None


def delete_series(series_id):
    if q("SELECT 1 FROM vouchers WHERE series_id=?", series_id):
        raise ValueError("This series has vouchers, so it can't be deleted")
    if q("SELECT COUNT(*) FROM series WHERE vtype=(SELECT vtype FROM series WHERE id=?)", series_id)[0][0] <= 1:
        raise ValueError("Each voucher type needs at least one series")
    run("DELETE FROM series WHERE id=?", series_id)


# ---------------------------------------------------------------- currencies

def base_currency():
    return setting("base_currency", "INR")


def set_base_currency(code):
    code = (code or "").strip().upper()
    if not re.fullmatch("[A-Z]{3}", code):
        raise ValueError("Use a three-letter currency code, like INR")
    if q("SELECT 1 FROM currencies WHERE code=?", code):
        raise ValueError("That code is already a foreign currency")
    set_setting("base_currency", code)


def currencies():
    return q("SELECT code,name,rate FROM currencies ORDER BY code")


def save_currency(code, name, rate):
    """Add a foreign currency or update its name and rate (base currency per unit)."""
    code = (code or "").strip().upper()
    if not re.fullmatch("[A-Z]{3}", code):
        raise ValueError("Use a three-letter currency code, like USD")
    if code == base_currency():
        raise ValueError("That is the base currency")
    if not rate or rate <= 0:
        raise ValueError("Enter an exchange rate above zero")
    run("INSERT OR REPLACE INTO currencies(code,name,rate) VALUES(?,?,?)", code, (name or "").strip(), rate)


def fc_balance(ledger_id):
    """(currency, balance in that currency) for a foreign currency ledger, else None."""
    cur, opening = q("SELECT currency,opening_fc FROM ledgers WHERE id=?", ledger_id)[0]
    if not cur:
        return None
    moved = q("SELECT COALESCE(SUM(fc_amount),0) FROM posted WHERE ledger_id=? AND currency=?", ledger_id, cur)[0][0]
    return cur, round((opening or 0) + moved, 2)


def revalue(ledger_id, rate, date):
    """Post the exchange difference that brings a foreign ledger's base balance to its balance at `rate`."""
    fc = fc_balance(ledger_id)
    if not fc:
        raise ValueError("This ledger is in the base currency")
    if not rate or rate <= 0:
        raise ValueError("Enter an exchange rate above zero")
    name, base = q("""SELECT name,opening+COALESCE((SELECT SUM(amount) FROM posted WHERE ledger_id=l.id),0)
                      FROM ledgers l WHERE id=?""", ledger_id)[0]
    diff = round(fc[1] * rate - base, 2)
    if not diff:
        raise ValueError("The ledger is already at this rate")
    fx = ensure_ledger("Exchange Gain/Loss", "Indirect Expenses")
    return post_voucher(date, "Journal", f"Revaluation of {name} at {rate:g}", [(ledger_id, diff), (fx, -diff)])


# ---------------------------------------------------------------- vouchers

def post_voucher(date, vtype, narration, lines, stock=(), voucher_id=None, series_id=None, pdc=False, gst_info=None, taxes=(),
                 party=None, source=None, order_lines=()):
    """Create a voucher, or replace voucher `voucher_id` in place, keeping its number within the same series.

    lines: Line objects or (ledger_id, signed_amount) tuples; stock: inventory.Move objects or (item_id, signed_qty, rate);
    gst_info: a gst.GstInfo for sales and purchases; taxes: Deduction objects for TDS and TCS;
    party: the customer or supplier of an order or delivery note; source: the delivery note a sales invoice bills;
    order_lines: [(line id or None, item_id, qty, rate, discount, due_date)] for orders.
    """
    if vtype not in VOUCHER_TYPES:
        raise ValueError("Choose a voucher type")
    lines = [l if isinstance(l, Line) else Line(*l) for l in lines]
    for i, l in enumerate(lines):
        if l.currency:
            if not l.fc or not l.rate or l.rate <= 0:
                raise ValueError("Foreign currency lines need an amount and an exchange rate")
            lines[i] = replace(l, amount=round(l.fc * l.rate, 2))
    if vtype in ACCOUNTING_TYPES:
        if len(lines) < 2:
            raise ValueError("A voucher needs at least two lines")
        if any(not round(l.amount, 2) for l in lines):
            raise ValueError("Every line needs an amount")
        if round(sum(l.amount for l in lines), 2) != 0:
            raise ValueError("Debits and credits do not match")
    elif lines:
        raise ValueError(f"{vtype} vouchers have no ledger lines")
    date = iso(date)
    ids = {l.ledger for l in lines}
    info = {r[0]: r[1:] for r in q(f"SELECT id,grp,billwise,credit_days FROM ledgers WHERE id IN ({','.join('?' * len(ids))})", *ids)} \
        if ids else {}
    if len(info) < len(ids):
        raise ValueError("Choose a ledger for every line")
    cash_bank = [info[l.ledger][0] in CASH_BANK for l in lines]
    if vtype == "Contra" and not all(cash_bank):
        raise ValueError("Contra vouchers can only use cash and bank ledgers")
    if vtype in ("Payment", "Receipt") and not any(cash_bank):
        raise ValueError(f"{vtype} vouchers need a cash or bank ledger")
    if pdc and vtype not in PDC_TYPES:
        raise ValueError("Only payments, receipts and contras can be post-dated")
    if pdc and date <= today():
        raise ValueError("A post-dated voucher needs a future date")
    check_open(date)

    old = None
    if voucher_id:
        old = q("SELECT date,type,series_id,number FROM vouchers WHERE id=?", voucher_id)
        if not old:
            raise ValueError("That voucher no longer exists")
        old = old[0]
        check_open(old[0])
        _check_editable(voucher_id, editing=True)
    sid = series_id or (old[2] if old and old[1] == vtype else q("SELECT MIN(id) FROM series WHERE vtype=?", vtype)[0][0])
    srow = q("SELECT vtype,prefix,suffix,width,first_no FROM series WHERE id=?", sid)
    if not srow or srow[0][0] != vtype:
        raise ValueError("Choose a number series for this voucher type")
    _, prefix, suffix, width, first_no = srow[0]
    if old and old[2] == sid:
        num = old[3]
    else:
        num = max(q("SELECT COALESCE(MAX(number),0)+1 FROM vouchers WHERE series_id=?", sid)[0][0], first_no or 1)
    ref = format_ref(prefix, num, width, suffix)

    new_refs = set()
    for i, l in enumerate(lines):
        lines[i] = _check_line(l, info[l.ledger], date, f"{vtype} {ref}", voucher_id)
        for kind, bref, _, _ in lines[i].bills:
            if kind != "new":
                continue
            if (l.ledger, bref) in new_refs:
                raise ValueError(f"Bill {bref} is used twice in this voucher")
            new_refs.add((l.ledger, bref))
    moves = inventory.check_moves(stock, voucher_id, vtype, date)
    _check_party(vtype, party, source, voucher_id, moves)
    order_rows, removed = _check_order_lines(vtype, order_lines, voucher_id)
    gst_rows = gst.check(vtype, ref, lines, gst_info, voucher_id) if gst_info else None
    taxes = _check_taxes(lines, taxes)

    try:
        cleared = {}
        if old:
            for lid, amt, bank_date in q("SELECT ledger_id,amount,bank_date FROM entries WHERE voucher_id=? AND bank_date>=?",
                                         voucher_id, date):
                cleared[(lid, round(amt, 2))] = bank_date
            _delete_lines(voucher_id)
            conn.execute("UPDATE vouchers SET date=?,type=?,series_id=?,number=?,ref=?,narration=?,pdc=?,party_id=?,source_id=? WHERE id=?",
                         (date, vtype, sid, num, ref, narration, int(pdc), party, source, voucher_id))
            vid = voucher_id
        else:
            vid = conn.execute("""INSERT INTO vouchers(date,type,series_id,number,ref,narration,pdc,party_id,source_id)
                                  VALUES(?,?,?,?,?,?,?,?,?)""", (date, vtype, sid, num, ref, narration, int(pdc), party, source)).lastrowid
        for l in lines:
            eid = conn.execute(
                "INSERT INTO entries(voucher_id,ledger_id,amount,currency,fc_amount,rate,instrument,bank_date) VALUES(?,?,?,?,?,?,?,?)",
                (vid, l.ledger, l.amount, l.currency, l.fc if l.currency else None, l.rate if l.currency else None,
                 (l.instrument or "").strip() or None, cleared.pop((l.ledger, round(l.amount, 2)), None))).lastrowid
            conn.executemany("INSERT INTO cost_allocs(entry_id,cost_centre_id,amount) VALUES(?,?,?)",
                             [(eid, cc, amt) for cc, amt in l.costs])
            conn.executemany("INSERT INTO bill_allocs(entry_id,kind,ref,due_date,amount) VALUES(?,?,?,?,?)",
                             [(eid, *b) for b in l.bills])
        inventory.write_moves(moves, vid, date)
        for line_id, item_id, qty, rate, discount, due in order_rows:
            if line_id:
                conn.execute("UPDATE order_lines SET item_id=?,qty=?,rate=?,discount=?,due_date=? WHERE id=?",
                             (item_id, qty, rate, discount, due, line_id))
            else:
                conn.execute("INSERT INTO order_lines(voucher_id,item_id,qty,rate,discount,due_date) VALUES(?,?,?,?,?,?)",
                             (vid, item_id, qty, rate, discount, due))
        conn.executemany("DELETE FROM order_lines WHERE id=?", [(i,) for i in removed])
        if gst_rows:
            rows, inter, gstin = gst_rows
            conn.execute("""INSERT INTO gst_docs(voucher_id,party_id,party_gstin,pos,inter,reverse_charge,supplier_ref,supplier_date)
                            VALUES(?,?,?,?,?,?,?,?)""", (vid, gst_info.party, gstin, gst_info.pos, int(inter),
                                                       int(gst_info.reverse_charge), (gst_info.supplier_ref or "").strip() or None,
                                                       gst_info.supplier_date or None))
            conn.executemany("INSERT INTO gst_lines(voucher_id,hsn,description,uqc,qty,taxable,rate,igst,cgst,sgst) VALUES(?,?,?,?,?,?,?,?,?,?)",
                             [(vid, *r) for r in rows])
        conn.executemany("""INSERT INTO tds_entries(voucher_id,kind,section,party_id,employee_id,base,taxable,rate,amount)
                            VALUES(?,?,?,?,?,?,?,?,?)""",
                         [(vid, t.kind, t.section, t.party, t.employee, t.base, t.taxable, t.rate, t.amount) for t in taxes])
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return vid, num


def _check_line(l, info, date, label, vid):
    grp, billwise, credit_days = info
    if l.costs:
        if GROUPS[grp] not in ("I", "E"):
            raise ValueError("Cost centres apply only to income and expense ledgers")
        if any(a * l.amount <= 0 for _, a in l.costs):
            raise ValueError("Cost centre amounts must be on the same side as their line")
        if round(sum(a for _, a in l.costs) - l.amount, 2):
            raise ValueError("Cost centre amounts must add up to the line amount")
        ccs = {c for c, _ in l.costs}
        if len(q(f"SELECT id FROM cost_centres WHERE id IN ({','.join('?' * len(ccs))})", *ccs)) < len(ccs):
            raise ValueError("Choose a cost centre for every allocation")
    bills = []
    for kind, ref, due, amt in l.bills:
        if not billwise:
            raise ValueError("Turn on bill-by-bill tracking for this ledger first")
        ref = (ref or "").strip() or (label if kind == "new" else "")
        if kind not in ("new", "agst") or not ref:
            raise ValueError("Each bill needs a reference")
        if amt * l.amount <= 0:
            raise ValueError("Bill amounts must be on the same side as their line")
        exists = q("""SELECT 1 FROM bill_allocs a JOIN entries e ON e.id=a.entry_id
                      WHERE e.ledger_id=? AND a.ref=? AND a.kind='new' AND e.voucher_id IS NOT ?""", l.ledger, ref, vid)
        if kind == "new" and exists:
            raise ValueError(f"Bill {ref} already exists for this ledger")
        if kind == "agst" and not exists:
            raise ValueError(f"There is no bill {ref} to settle")
        if kind == "new":
            due = iso(due, "Enter a valid due date") if due else \
                (dt.date.fromisoformat(date) + dt.timedelta(days=credit_days or 0)).isoformat()
        bills.append((kind, ref, due if kind == "new" else None, amt))
    if round(abs(sum(b[3] for b in bills)) - abs(l.amount), 2) > 0:
        raise ValueError("Bill amounts add up to more than the line amount")
    return replace(l, bills=bills)


def _check_taxes(lines, taxes):
    """Each kind of deduction must match the voucher's credit to its payable ledger."""
    taxes = [t if isinstance(t, Deduction) else Deduction(*t) for t in taxes]
    ledgers = {l.ledger for l in lines}
    for t in taxes:
        sec = q("SELECT kind FROM tax_sections WHERE code=?", t.section)
        if not sec or sec[0][0] != t.kind:
            raise ValueError(f"{t.section} is not a {t.kind} section")
        if t.amount < 0 or t.base < 0:
            raise ValueError("TDS and TCS amounts can't be negative")
        if not (t.party in ledgers or t.employee):
            raise ValueError("The deductee must be one of the voucher's ledgers")
    for kind, name in TAX_PAYABLE.items():
        if any(t.kind == kind for t in taxes):
            total = round(sum(t.amount for t in taxes if t.kind == kind), 2)
            lid = ensure_ledger(name, "Duties & Taxes")
            if round(-sum(l.amount for l in lines if l.ledger == lid), 2) != total:
                raise ValueError(f"{name} should be {money(total)} Cr for the {kind} worked out")
    return taxes


def _check_editable(vid, editing):
    if editing and q("SELECT 1 FROM payroll_runs WHERE voucher_id=?1 OR paid_voucher_id=?1", vid):
        raise ValueError("Payroll vouchers can't be edited. Delete the payroll run and post it again.")
    if editing and q("SELECT 1 FROM challans WHERE voucher_id=?", vid):
        raise ValueError("Challan payments can't be edited. Delete the challan and record it again.")
    if q("SELECT 1 FROM einvoices WHERE voucher_id=? AND irn IS NOT NULL", vid):
        raise ValueError("This invoice has an IRN. Cancel the e-invoice on the portal and clear the IRN first.")
    if q("SELECT 1 FROM tds_entries WHERE voucher_id=? AND challan_id IS NOT NULL", vid):
        raise ValueError("Tax deducted on this voucher is already paid by a challan. Delete the challan first.")
    invoice = q("SELECT type||' '||ref FROM vouchers WHERE source_id=?", vid)
    if invoice:
        raise ValueError(f"This delivery note is billed by {invoice[0][0]}. Delete that invoice first.")
    if not editing and q("SELECT 1 FROM stock_moves m JOIN order_lines ol ON ol.id=m.order_line_id WHERE ol.voucher_id=?", vid):
        raise ValueError("Deliveries or invoices are linked to this order. Delete them first.")


def _check_party(vtype, party, source, vid, moves):
    if vtype in (*ORDER_TYPES, "Delivery Note"):
        grp = q("SELECT grp FROM ledgers WHERE id=?", party) if party else None
        if not grp or GROUPS[grp[0][0]] not in ("A", "L"):
            raise ValueError("Choose the customer or supplier")
    if source:
        if vtype != "Sales":
            raise ValueError("Only a sales invoice can bill a delivery note")
        if q("SELECT type FROM vouchers WHERE id=?", source) != [("Delivery Note",)]:
            raise ValueError("That delivery note no longer exists")
        if q("SELECT 1 FROM vouchers WHERE source_id=? AND id IS NOT ?", source, vid):
            raise ValueError("That delivery note is already billed")
        if moves:
            raise ValueError("The stock went out with the delivery note, so leave stock items off the invoice")


def _check_order_lines(vtype, rows, vid):
    """Normalised order lines and the ids of removed ones. Lines already delivered keep their item and at least the
    delivered quantity."""
    if vtype not in ORDER_TYPES:
        if rows:
            raise ValueError("Only orders have order lines")
        return [], []
    if not rows:
        raise ValueError("Add at least one item to the order")
    existing = dict(q("SELECT id,item_id FROM order_lines WHERE voucher_id=?", vid)) if vid else {}
    out = []
    for line_id, item_id, qty, rate, discount, due in rows:
        if not q("SELECT 1 FROM stock_items WHERE id=?", item_id):
            raise ValueError("Choose a stock item")
        if not qty or qty <= 0:
            raise ValueError("Order quantities must be above zero")
        if (rate or 0) < 0 or not 0 <= (discount or 0) < 100:
            raise ValueError("Check the rates and discounts")
        if line_id and line_id not in existing:
            raise ValueError("That order line no longer exists")
        done = inventory.fulfilled(line_id) if line_id else 0
        if done and existing[line_id] != item_id:
            raise ValueError("A line that has been delivered can't change its item")
        if qty < done - 1e-9:
            raise ValueError(f"{done:g} of this line is already delivered or received")
        out.append((line_id, item_id, qty, rate or 0, discount or 0, iso(due, "Enter a valid due date") if due else None))
    removed = set(existing) - {r[0] for r in out if r[0]}
    if any(inventory.fulfilled(i) for i in removed):
        raise ValueError("A line that has been delivered can't be removed")
    return out, removed


def _delete_lines(vid):
    conn.execute("DELETE FROM cost_allocs WHERE entry_id IN (SELECT id FROM entries WHERE voucher_id=?)", (vid,))
    conn.execute("DELETE FROM bill_allocs WHERE entry_id IN (SELECT id FROM entries WHERE voucher_id=?)", (vid,))
    conn.execute("DELETE FROM entries WHERE voucher_id=?", (vid,))
    conn.execute("DELETE FROM stock_moves WHERE voucher_id=?", (vid,))
    for table in ("gst_docs", "gst_lines", "tds_entries"):
        conn.execute(f"DELETE FROM {table} WHERE voucher_id=?", (vid,))


def delete_voucher(vid):
    """Delete a voucher. A payroll posting takes its payment with it, so Salary Payable stays consistent."""
    vids = [vid] + [r[0] for r in q("SELECT paid_voucher_id FROM payroll_runs WHERE voucher_id=? AND paid_voucher_id IS NOT NULL", vid)]
    for v in vids:
        for (date,) in q("SELECT date FROM vouchers WHERE id=?", v):
            check_open(date)
        inventory.check_levels([], v)
        _check_editable(v, editing=False)
    try:
        for v in vids:
            _delete_lines(v)
            conn.execute("DELETE FROM order_lines WHERE voucher_id=?", (v,))
            conn.execute("DELETE FROM einvoices WHERE voucher_id=?", (v,))
            conn.execute("UPDATE tds_entries SET challan_id=NULL WHERE challan_id IN (SELECT id FROM challans WHERE voucher_id=?)", (v,))
            conn.execute("DELETE FROM challans WHERE voucher_id=?", (v,))
            conn.execute("DELETE FROM payroll_runs WHERE voucher_id=?", (v,))
            conn.execute("UPDATE payroll_runs SET paid_voucher_id=NULL WHERE paid_voucher_id=?", (v,))
            conn.execute("DELETE FROM vouchers WHERE id=?", (v,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def load_voucher(vid):
    """Everything needed to edit a voucher: header fields, Line objects, stock Moves, GST, deductions and order lines."""
    row = q("SELECT date,type,series_id,narration,pdc,ref,party_id,source_id FROM vouchers WHERE id=?", vid)
    if not row:
        raise ValueError("That voucher no longer exists")
    date, vtype, sid, narration, pdc, ref, party, source = row[0]
    lines = [Line(lid, amt, cur, fc, rate, inst,
                  [tuple(r) for r in q("SELECT cost_centre_id,amount FROM cost_allocs WHERE entry_id=? ORDER BY id", eid)],
                  [tuple(r) for r in q("SELECT kind,ref,due_date,amount FROM bill_allocs WHERE entry_id=? ORDER BY id", eid)])
             for eid, lid, amt, cur, fc, rate, inst in
             q("SELECT id,ledger_id,amount,currency,fc_amount,rate,instrument FROM entries WHERE voucher_id=? ORDER BY id", vid)]
    stock = [Move(*r) for r in q("""SELECT m.item_id,m.qty,m.rate,m.godown_id,b.name,NULL,m.discount,m.order_line_id
                                     FROM stock_moves m LEFT JOIN batches b ON b.id=m.batch_id
                                     WHERE m.voucher_id=? ORDER BY m.id""", vid)]
    taxes = [Deduction(*r) for r in q("""SELECT kind,section,base,rate,taxable,amount,party_id,employee_id FROM tds_entries
                                         WHERE voucher_id=? ORDER BY id""", vid)]
    order_lines = q("SELECT id,item_id,qty,rate,discount,due_date FROM order_lines WHERE voucher_id=? ORDER BY id", vid)
    return {"date": date, "type": vtype, "series_id": sid, "narration": narration or "", "pdc": bool(pdc),
            "ref": ref, "lines": lines, "stock": stock, "gst": gst.load(vid), "taxes": taxes, "party": party,
            "source": source, "order_lines": order_lines}


def voucher_info(vid):
    """A voucher's date, type, ref, `label` (type and ref), party and narration."""
    date, vtype, ref, party, narration = q("SELECT date,type,ref,party_id,narration FROM vouchers WHERE id=?", vid)[0]
    return {"date": date, "type": vtype, "ref": ref, "label": f"{vtype} {ref}", "party": party, "narration": narration or ""}


def daybook(since=None, upto=None, vtype=None, text=None, limit=300):
    """[(id, date, type, ref, narration, post-dated and not yet due, amount)], newest first. `text` matches the
    reference, narration or a ledger on the voucher. The amount is the debit total, order value or stock value out."""
    like = f"%{text.strip()}%" if text and text.strip() else None
    return q("""SELECT v.id,v.date,v.type,v.ref,v.narration,v.pdc AND v.date>date('now','localtime'),
                COALESCE((SELECT SUM(amount) FROM entries WHERE voucher_id=v.id AND amount>0),
                         (SELECT SUM(qty*rate*(1-discount/100.0)) FROM order_lines WHERE voucher_id=v.id),
                         (SELECT SUM(-qty*rate*(1-COALESCE(discount,0)/100.0)) FROM stock_moves WHERE voucher_id=v.id AND qty<0))
                FROM vouchers v
                WHERE (?1 IS NULL OR v.date>=?1) AND (?2 IS NULL OR v.date<=?2) AND (?3 IS NULL OR v.type=?3)
                  AND (?4 IS NULL OR v.ref LIKE ?4 OR v.narration LIKE ?4
                       OR EXISTS(SELECT 1 FROM entries e JOIN ledgers l ON l.id=e.ledger_id WHERE e.voucher_id=v.id AND l.name LIKE ?4)
                       OR EXISTS(SELECT 1 FROM ledgers l WHERE l.id=v.party_id AND l.name LIKE ?4))
                ORDER BY v.date DESC, v.id DESC LIMIT ?5""", since, upto, vtype, like, limit)
