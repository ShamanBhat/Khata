import csv
import datetime as dt
import io
import math
import re

from .accounting import TAX_PAYABLE, Deduction, delete_voucher, ensure_ledger, post_voucher
from .common import iso
from .db import q, run

INTEREST = {"TDS": 1.5, "TCS": 1.0}  # percent per month or part of a month, from deduction to payment, when paid late


def sections(kind=None):
    return q("""SELECT code,kind,name,rate_ind,rate_other,rate_no_pan,single_limit,annual_limit,excess_only FROM tax_sections
                WHERE ?1 IS NULL OR kind=?1 ORDER BY kind DESC,code""", kind)


def save_section(code, kind, name, rate_ind, rate_other, rate_no_pan, single_limit=0, annual_limit=0, excess_only=False):
    """Add or change a section. Limits are per transaction and per financial year; 0 means no limit."""
    code = (code or "").strip()
    if not code:
        raise ValueError("Enter a section code")
    if kind not in TAX_PAYABLE:
        raise ValueError("Choose TDS or TCS")
    rates = (rate_ind, rate_other, rate_no_pan)
    if any(r is None or not 0 <= r <= 100 for r in rates):
        raise ValueError("Rates must be between 0 and 100")
    if (single_limit or 0) < 0 or (annual_limit or 0) < 0:
        raise ValueError("Limits can't be negative")
    run("INSERT OR REPLACE INTO tax_sections VALUES(?,?,?,?,?,?,?,?,?)", code, kind, (name or "").strip(), *rates,
        single_limit or 0, annual_limit or 0, int(bool(excess_only)))


def delete_section(code):
    if code == "192":
        raise ValueError("Section 192 is used by payroll")
    if q("SELECT 1 FROM tds_entries WHERE section=?", code) or q("SELECT 1 FROM ledgers WHERE tax_section=?", code):
        raise ValueError("This section is in use")
    run("DELETE FROM tax_sections WHERE code=?", code)


def financial_year(date):
    d = dt.date.fromisoformat(date)
    y = d.year if d.month >= 4 else d.year - 1
    return f"{y}-04-01", f"{y + 1}-03-31"


def round_rupee(x):
    return float(math.floor(x + 0.5))


def suggest(section, party_id, base, date, exclude_voucher=None):
    """The deduction on `base` paid to (TDS) or received from (TCS) a party, given its earlier amounts this financial year.

    Crossing the annual limit taxes the untaxed earlier amounts too, except for sections that tax only the excess.
    """
    sec = q("SELECT kind,rate_ind,rate_other,rate_no_pan,single_limit,annual_limit,excess_only FROM tax_sections WHERE code=?", section)
    if not sec:
        raise ValueError("Choose a TDS or TCS section")
    kind, rate_ind, rate_other, rate_no_pan, single, annual, excess = sec[0]
    pan, deductee = q("SELECT pan,deductee FROM ledgers WHERE id=?", party_id)[0]
    rate = rate_no_pan if not pan else (rate_ind if deductee == "Individual/HUF" else rate_other)
    start, end = financial_year(iso(date))
    prior, taxed = q("""SELECT COALESCE(SUM(t.base),0),COALESCE(SUM(t.taxable),0) FROM tds_entries t
                        JOIN vouchers v ON v.id=t.voucher_id
                        WHERE t.party_id=? AND t.section=? AND v.date BETWEEN ? AND ? AND t.voucher_id IS NOT ?""",
                     party_id, section, start, end, exclude_voucher)[0]
    total = prior + base
    if excess:
        taxable = max(0.0, total - annual - taxed)
    elif annual and total > annual:
        taxable = total - taxed
    elif (single and base > single) or not (single or annual):
        taxable = base
    else:
        taxable = 0.0
    taxable = round(taxable, 2)
    return Deduction(kind, section, round(base, 2), rate, taxable, round_rupee(taxable * rate / 100), party_id)


def register(kind, start, end):
    """[(date, voucher, deductee, PAN, section, base, rate, amount, challan BSR, serial, challan date)]."""
    return q("""SELECT v.date,v.type||' '||v.ref,COALESCE(l.name,e.name),COALESCE(l.pan,e.pan),t.section,t.base,t.rate,t.amount,
                       c.bsr,c.serial,c.date
                FROM tds_entries t JOIN vouchers v ON v.id=t.voucher_id LEFT JOIN ledgers l ON l.id=t.party_id
                LEFT JOIN employees e ON e.id=t.employee_id LEFT JOIN challans c ON c.id=t.challan_id
                WHERE t.kind=? AND v.date BETWEEN ? AND ? ORDER BY v.date,v.id""", kind, start, end)


def register_csv(kind, start, end):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Date", "Voucher", "Deductee", "PAN", "Section", "Amount", "Rate", kind, "BSR code", "Challan serial", "Challan date"])
    w.writerows(register(kind, start, end))
    return out.getvalue().encode()


def due_date(date):
    """Tax deducted in a month is due by the 7th of the next month; March deductions by 30 April."""
    d = dt.date.fromisoformat(date)
    if d.month == 3:
        return f"{d.year}-04-30"
    return ((d.replace(day=28) + dt.timedelta(days=4)).replace(day=7)).isoformat()


def pending(kind):
    """[(section, month, count, amount)] of deductions not yet paid, oldest first."""
    return q("""SELECT t.section,substr(v.date,1,7),COUNT(*),ROUND(SUM(t.amount),2) FROM tds_entries t
                JOIN vouchers v ON v.id=t.voucher_id WHERE t.kind=? AND t.challan_id IS NULL AND t.amount>0
                GROUP BY 1,2 ORDER BY 2,1""", kind)


def _unpaid(kind, section, month):
    return q("""SELECT t.id,t.amount,v.date FROM tds_entries t JOIN vouchers v ON v.id=t.voucher_id
                WHERE t.kind=? AND t.section=? AND substr(v.date,1,7)=? AND t.challan_id IS NULL AND t.amount>0""",
             kind, section, month)


def interest(kind, section, month, pay_date):
    """Interest for paying a month's deductions on `pay_date`, counting each month or part from deduction to payment."""
    p = dt.date.fromisoformat(iso(pay_date))
    total = 0.0
    for _, amount, date in _unpaid(kind, section, month):
        if p.isoformat() > due_date(date):
            d = dt.date.fromisoformat(date)
            total += amount * INTEREST[kind] / 100 * ((p.year - d.year) * 12 + p.month - d.month + 1)
    return round_rupee(total)


def pay_challan(kind, section, month, date, bank_id, bsr, serial, interest_amount=0):
    """Record a challan for a section's unpaid deductions in a month and post the payment from a bank ledger."""
    date = iso(date, "Enter the challan date")
    bsr, serial = (bsr or "").strip(), (serial or "").strip()
    if not re.fullmatch(r"\d{7}", bsr):
        raise ValueError("A BSR code has 7 digits")
    if not re.fullmatch(r"\d{1,5}", serial):
        raise ValueError("The challan serial number has up to 5 digits")
    rows = _unpaid(kind, section, month)
    if not rows:
        raise ValueError("Nothing is pending for this section and month")
    tax, extra = round(sum(r[1] for r in rows), 2), round(interest_amount or 0, 2)
    if extra < 0:
        raise ValueError("Interest can't be negative")
    lines = [(ensure_ledger(TAX_PAYABLE[kind], "Duties & Taxes"), tax)]
    if extra:
        lines.append((ensure_ledger(f"Interest on {kind}", "Indirect Expenses"), extra))
    lines.append((bank_id, -round(tax + extra, 2)))
    vid, _ = post_voucher(date, "Payment", f"{kind} challan {section} for {month}, BSR {bsr} serial {serial}", lines)
    cid = run("INSERT INTO challans(kind,section,period,date,bsr,serial,tax,interest,voucher_id) VALUES(?,?,?,?,?,?,?,?,?)",
              kind, section, month, date, bsr, serial, tax, extra, vid).lastrowid
    run(f"UPDATE tds_entries SET challan_id=? WHERE id IN ({','.join('?' * len(rows))})", cid, *[r[0] for r in rows])
    return cid


def challans(kind):
    """[(id, section, month, date, BSR, serial, tax, interest, voucher_id, deductions covered)], newest first."""
    return q("""SELECT c.id,c.section,c.period,c.date,c.bsr,c.serial,c.tax,c.interest,c.voucher_id,
                       (SELECT COUNT(*) FROM tds_entries WHERE challan_id=c.id)
                FROM challans c WHERE c.kind=? ORDER BY c.date DESC,c.id DESC""", kind)


def delete_challan(challan_id):
    """Delete a challan and its payment voucher; its deductions become unpaid again."""
    delete_voucher(q("SELECT voucher_id FROM challans WHERE id=?", challan_id)[0][0])
