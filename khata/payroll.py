import calendar
import re

from .accounting import Deduction, ensure_ledger, post_voucher
from .common import today
from .db import conn, q, run

PF_RATE = 0.12  # employee PF, as a share of basic


# ---------------------------------------------------------------- employees

def employees():
    """[(id, name, basic, hra, allowance, pf, tds %, pan)] ordered by name."""
    return q("SELECT id,name,basic,hra,allowance,pf,tds_pct,pan FROM employees ORDER BY name")


def add_employee(name, basic=0, hra=0, allowance=0, pf=True, tds_pct=0, pan=None):
    name = (name or "").strip()
    if not name:
        raise ValueError("Enter the employee's name")
    if any((v or 0) < 0 for v in (basic, hra, allowance)):
        raise ValueError("Pay can't be negative")
    if not 0 <= (tds_pct or 0) <= 100:
        raise ValueError("TDS is a percentage from 0 to 100")
    pan = (pan or "").strip().upper() or None
    if pan and not re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", pan):
        raise ValueError("A PAN has 5 letters, 4 digits and a letter")
    return run("INSERT INTO employees(name,basic,hra,allowance,pf,tds_pct,pan) VALUES(?,?,?,?,?,?,?)", name, basic or 0, hra or 0,
               allowance or 0, int(bool(pf)), tds_pct or 0, pan).lastrowid


def delete_employee(employee_id):
    if q("SELECT 1 FROM tds_entries WHERE employee_id=?", employee_id):
        raise ValueError("This employee has salary TDS on record, so they stay for the TDS register")
    run("DELETE FROM employees WHERE id=?", employee_id)


def compute(emp):
    """emp: (id, name, basic, hra, allowance, pf, tds %, ...) -> gross, pf, tds, net."""
    basic, hra, allow, pf_on, tds_pct = emp[2:7]
    gross = round(basic + hra + allow, 2)
    pf = round(basic * PF_RATE, 2) if pf_on else 0.0
    tds = round(gross * tds_pct / 100, 2)
    return {"gross": gross, "pf": pf, "tds": tds, "net": round(gross - pf - tds, 2)}


# ---------------------------------------------------------------- monthly runs

def runs():
    """[(id, month, gross, net, payment voucher id or None)], newest first."""
    return q("SELECT id,month,gross,net,paid_voucher_id FROM payroll_runs ORDER BY month DESC")


def post_run(month):
    """Post a Journal: Dr Salary Expense; Cr Salary Payable, PF Payable, TDS Payable."""
    if q("SELECT 1 FROM payroll_runs WHERE month=?", month):
        raise ValueError(f"Payroll for {month} is already posted")
    emps = employees()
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
    vid, _ = post_voucher(today(), "Payment", f"Salary paid for {month}",
                          [(ensure_ledger("Salary Payable", "Current Liabilities"), net), (from_ledger_id, -net)])
    conn.execute("UPDATE payroll_runs SET paid_voucher_id=? WHERE id=?", (vid, run_id))
    conn.commit()
