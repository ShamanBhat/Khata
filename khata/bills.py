import datetime as dt

from .accounting import balances
from .common import today
from .db import q

BUCKETS = ("Not due", "1-30", "31-60", "61-90", "Over 90")


def open_bills(ledger_id=None, upto=None, exclude_voucher=None):
    """[(ledger_id, ref, date, due_date, billed, pending)] for bills not fully settled, oldest due first."""
    return q("""SELECT p.ledger_id,a.ref,MIN(p.date),COALESCE(MAX(a.due_date),MIN(p.date)),
                       ROUND(COALESCE(SUM(CASE WHEN a.kind='new' THEN a.amount END),0),2),ROUND(SUM(a.amount),2)
                FROM bill_allocs a JOIN posted p ON p.id=a.entry_id
                WHERE (?1 IS NULL OR p.ledger_id=?1) AND (?2 IS NULL OR p.date<=?2) AND (?3 IS NULL OR p.voucher_id IS NOT ?3)
                GROUP BY p.ledger_id,a.ref HAVING ROUND(SUM(a.amount),2)<>0
                ORDER BY 4,3,2""", ledger_id, upto, exclude_voucher)


def bucket(days_overdue):
    """Index into BUCKETS."""
    return 0 if days_overdue <= 0 else min((days_overdue - 1) // 30 + 1, 4)


def ageing(group, upto=None):
    """Per party in `group`: (ledger_id, name, bucket totals, on account, total).

    Amounts are signed so that what the party owes (debtors) or is owed (creditors) is positive.
    Anything not allocated to a bill, including opening balances, is shown as on account.
    """
    upto = upto or today()
    asof = dt.date.fromisoformat(upto)
    sign = 1 if group == "Sundry Debtors" else -1
    by_ledger = {}
    for lid, _, _, due, _, pending in open_bills(upto=upto):
        by_ledger.setdefault(lid, []).append((due, pending))
    out = []
    for lid, name, grp, amount in balances(upto):
        if grp != group:
            continue
        buckets = [0.0] * len(BUCKETS)
        for due, pending in by_ledger.get(lid, []):
            buckets[bucket((asof - dt.date.fromisoformat(due)).days)] += sign * pending
        total = round(sign * amount, 2)
        if total or any(round(b, 2) for b in buckets):
            out.append((lid, name, [round(b, 2) for b in buckets], round(total - sum(buckets), 2), total))
    return out


def party_bills(ledger_id, upto=None):
    """[(ref, date, due_date, billed, pending, days_overdue)] for one party, signed as in ageing()."""
    upto = upto or today()
    asof = dt.date.fromisoformat(upto)
    grp = q("SELECT grp FROM ledgers WHERE id=?", ledger_id)[0][0]
    sign = -1 if grp == "Sundry Creditors" else 1
    return [(ref, date, due, sign * billed, sign * pending, (asof - dt.date.fromisoformat(due)).days)
            for _, ref, date, due, billed, pending in open_bills(ledger_id, upto)]
