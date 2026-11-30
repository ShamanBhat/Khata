import calendar
import datetime as dt

from .accounting import Deduction, ensure_ledger, post_voucher
from .db import conn, q

PF_RATE = 0.12  # employee PF, as a share of basic


def compute(emp):
    """emp: (id, name, basic, hra, allowance, pf, tds_pct) -> gross, pf, tds, net."""
    _, _, basic, hra, allow, pf_on, tds_pct = emp
    gross = round(basic + hra + allow, 2)
    pf = round(basic * PF_RATE, 2) if pf_on else 0.0
    tds = round(gross * tds_pct / 100, 2)
    return {"gross": gross, "pf": pf, "tds": tds, "net": round(gross - pf - tds, 2)}


def post_run(month):
    """Post a Journal: Dr Salary Expense; Cr Salary Payable, PF Payable, TDS Payable."""
    if q("SELECT 1 FROM payroll_runs WHERE month=?", month):
        raise ValueError(f"Payroll for {month} is already posted")
    emps = q("SELECT id,name,basic,hra,allowance,pf,tds_pct FROM employees")
    if not emps:
        raise ValueError("Add at least one employee first")
    parts = [compute(e) for e in emps]
    t = {k: round(sum(p[k] for p in parts), 2) for k in ("gross", "pf", "tds", "net")}
    lines = [(ensure_ledger("Salary Expense", "Indirect Expenses"), t["gross"]),
             (ensure_ledger("Salary Payable", "Current Liabilities"), -t["net"])]
    if t["pf"]:
        lines.append((ensure_ledger("PF Payable", "Duties & Taxes"), -t["pf"]))
    if t["tds"]:
        lines.append((ensure_ledger("TDS Payable", "Duties & Taxes"), -t["tds"]))
    y, m = map(int, month.split("-"))
    taxes = [Deduction("TDS", "192", p["gross"], e[6], p["gross"], p["tds"], employee=e[0]) for e, p in zip(emps, parts) if p["tds"]]
    vid, _ = post_voucher(f"{month}-{calendar.monthrange(y, m)[1]:02d}", "Journal", f"Salary for {month}", lines, taxes=taxes)
    conn.execute("INSERT INTO payroll_runs(month,gross,pf,tds,net,voucher_id) VALUES(?,?,?,?,?,?)",
                 (month, t["gross"], t["pf"], t["tds"], t["net"], vid))
    conn.commit()


def pay_run(run_id, from_ledger_id):
    """Post a Payment: Dr Salary Payable; Cr cash or bank."""
    month, net, paid = q("SELECT month,net,paid_voucher_id FROM payroll_runs WHERE id=?", run_id)[0]
    if paid:
        raise ValueError("This payroll is already paid")
    vid, _ = post_voucher(dt.date.today().isoformat(), "Payment", f"Salary paid for {month}",
                          [(ensure_ledger("Salary Payable", "Current Liabilities"), net), (from_ledger_id, -net)])
    conn.execute("UPDATE payroll_runs SET paid_voucher_id=? WHERE id=?", (vid, run_id))
    conn.commit()
