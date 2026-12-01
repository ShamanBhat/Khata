import sqlite3

from .common import iso
from .db import GROUPS, q, run

# Cost centre allocations on posted entries within an optional date range.
ALLOCS = """FROM cost_allocs a JOIN posted p ON p.id=a.entry_id JOIN ledgers l ON l.id=p.ledger_id
            WHERE (?1 IS NULL OR p.date>=?1) AND (?2 IS NULL OR p.date<=?2)"""


# ---------------------------------------------------------------- cost centres

def centres():
    return q("SELECT id,name FROM cost_centres ORDER BY name")


def add_centre(name):
    name = (name or "").strip()
    if not name:
        raise ValueError("Enter a cost centre name")
    try:
        return run("INSERT INTO cost_centres(name) VALUES(?)", name).lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("That cost centre already exists") from None


def summary(since=None, upto=None):
    """[(id, name, income, expense, net)] for every cost centre."""
    out = {cid: [cid, name, 0.0, 0.0] for cid, name in centres()}
    for cid, grp, amt in q(f"SELECT a.cost_centre_id,l.grp,SUM(a.amount) {ALLOCS} GROUP BY 1,2", since, upto):
        if cid not in out:
            continue
        if GROUPS[grp] == "I":
            out[cid][2] -= amt
        else:
            out[cid][3] += amt
    return [(cid, name, round(i, 2), round(e, 2), round(i - e, 2)) for cid, name, i, e in out.values()]


def breakdown(centre_id, since=None, upto=None):
    """[(ledger, group, amount)] for one cost centre; income positive, expenses negative."""
    return [(name, grp, round(-amt, 2)) for name, grp, amt in
            q(f"SELECT l.name,l.grp,SUM(a.amount) {ALLOCS} AND a.cost_centre_id=?3 GROUP BY l.id ORDER BY l.name",
              since, upto, centre_id)]


# ---------------------------------------------------------------- budgets

def budgets():
    return q("SELECT id,name,start_date,end_date FROM budgets ORDER BY start_date DESC,name")


def add_budget(name, start, end):
    name = (name or "").strip()
    if not name:
        raise ValueError("Enter a budget name")
    start, end = iso(start, "Enter a valid start date"), iso(end, "Enter a valid end date")
    if start > end:
        raise ValueError("The budget must end after it starts")
    try:
        return run("INSERT INTO budgets(name,start_date,end_date) VALUES(?,?,?)", name, start, end).lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("A budget with that name already exists") from None


def delete_budget(budget_id):
    run("DELETE FROM budget_lines WHERE budget_id=?", budget_id)
    run("DELETE FROM budgets WHERE id=?", budget_id)


def add_budget_line(budget_id, ledger_id, centre_id, amount):
    """`amount` is the budgeted income or expense for the period, as a positive number."""
    grp = q("SELECT grp FROM ledgers WHERE id=?", ledger_id)
    if not grp or GROUPS[grp[0][0]] not in ("I", "E"):
        raise ValueError("Budgets apply to income and expense ledgers")
    if not amount or amount <= 0:
        raise ValueError("Enter a budget amount above zero")
    if q("SELECT 1 FROM budget_lines WHERE budget_id=? AND ledger_id=? AND cost_centre_id IS ?", budget_id, ledger_id, centre_id):
        raise ValueError("This ledger already has a budget line for that cost centre")
    run("INSERT INTO budget_lines(budget_id,ledger_id,cost_centre_id,amount) VALUES(?,?,?,?)", budget_id, ledger_id, centre_id, amount)


def delete_budget_line(line_id):
    run("DELETE FROM budget_lines WHERE id=?", line_id)


def budget_report(budget_id):
    """[(line_id, ledger, cost centre or None, budget, actual, variance, favourable)] for the budget period.

    Variance is actual minus budget. It is favourable when income beats or expenses stay within the budget.
    """
    start, end = q("SELECT start_date,end_date FROM budgets WHERE id=?", budget_id)[0]
    out = []
    for line_id, ledger_id, ledger, grp, centre_id, centre, amount in q(
            """SELECT b.id,b.ledger_id,l.name,l.grp,b.cost_centre_id,c.name,b.amount FROM budget_lines b
               JOIN ledgers l ON l.id=b.ledger_id LEFT JOIN cost_centres c ON c.id=b.cost_centre_id
               WHERE b.budget_id=? ORDER BY l.name,c.name""", budget_id):
        if centre_id:
            act = q(f"SELECT COALESCE(SUM(a.amount),0) {ALLOCS} AND p.ledger_id=?3 AND a.cost_centre_id=?4",
                    start, end, ledger_id, centre_id)[0][0]
        else:
            act = q("SELECT COALESCE(SUM(amount),0) FROM posted WHERE ledger_id=? AND date BETWEEN ? AND ?",
                    ledger_id, start, end)[0][0]
        income = GROUPS[grp] == "I"
        actual = round(-act if income else act, 2)
        variance = round(actual - amount, 2)
        out.append((line_id, ledger, centre, amount, actual, variance, variance >= 0 if income else variance <= 0))
    return out
