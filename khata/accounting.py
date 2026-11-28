import datetime as dt

from .db import GROUPS, conn, q
from .inventory import valuation

CASH_BANK = ("Cash-in-Hand", "Bank Accounts")


def money(x):
    return f"{x:,.2f}"


def drcr(x):
    return f"{abs(x):,.2f} {'Dr' if x >= 0 else 'Cr'}"


def ledger_map():
    return {r[1]: r[0] for r in q("SELECT id,name FROM ledgers ORDER BY name")}


def balances():
    """[(id, name, group, closing)] with debit positive and credit negative."""
    return q("""SELECT l.id,l.name,l.grp,l.opening+COALESCE(SUM(e.amount),0)
                FROM ledgers l LEFT JOIN entries e ON e.ledger_id=l.id GROUP BY l.id ORDER BY l.name""")


def group_total(b, *groups):
    return sum(x[3] for x in b if x[2] in groups)


def profit_loss(b):
    income = [(x[1], -x[3]) for x in b if GROUPS[x[2]] == "I"]
    expense = [(x[1], x[3]) for x in b if GROUPS[x[2]] == "E"]
    opening, closing = valuation()
    if opening:
        expense.append(("Opening stock", opening))
    if closing:
        income.append(("Closing stock", closing))
    return income, expense, sum(v for _, v in income) - sum(v for _, v in expense)


def ensure_ledger(name, grp):
    conn.execute("INSERT OR IGNORE INTO ledgers(name,grp) VALUES(?,?)", (name, grp))
    conn.commit()
    return q("SELECT id FROM ledgers WHERE name=?", name)[0][0]


def post_voucher(date, vtype, narration, lines, stock=()):
    """lines: [(ledger_id, signed_amount)] with debit positive; stock: [(item_id, signed_qty, rate)]."""
    if round(sum(a for _, a in lines), 2) != 0:
        raise ValueError("Debits and credits do not match")
    try:
        dt.date.fromisoformat(date)
    except (TypeError, ValueError):
        raise ValueError("Enter a valid date")
    grps = [r[0] for r in q(f"SELECT grp FROM ledgers WHERE id IN ({','.join('?' * len(lines))})", *[l for l, _ in lines])]
    cash_bank = [g in CASH_BANK for g in grps]
    if vtype == "Contra" and not all(cash_bank):
        raise ValueError("Contra vouchers can only use cash and bank ledgers")
    if vtype in ("Payment", "Receipt") and not any(cash_bank):
        raise ValueError(f"{vtype} vouchers need a cash or bank ledger")
    try:
        num = q("SELECT COALESCE(MAX(number),0)+1 FROM vouchers WHERE type=?", vtype)[0][0]
        vid = conn.execute("INSERT INTO vouchers(date,type,number,narration) VALUES(?,?,?,?)",
                           (date, vtype, num, narration)).lastrowid
        for lid, amt in lines:
            conn.execute("INSERT INTO entries(voucher_id,ledger_id,amount) VALUES(?,?,?)", (vid, lid, amt))
        for item, qty, rate in stock:
            conn.execute("INSERT INTO stock_moves(item_id,date,qty,rate,voucher_id) VALUES(?,?,?,?,?)", (item, date, qty, rate, vid))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return vid, num
