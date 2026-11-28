from .db import GROUPS, q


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
    return income, expense, sum(v for _, v in income) - sum(v for _, v in expense)
