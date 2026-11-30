from .accounting import check_open, iso, today
from .db import q, run

# Other ledgers on the same voucher, as a short description of an entry.
PARTICULARS = """(SELECT GROUP_CONCAT(l.name, ', ') FROM entries o JOIN ledgers l ON l.id=o.ledger_id
                  WHERE o.voucher_id=v.id AND o.ledger_id<>{ledger})"""


def bank_ledgers():
    return q("SELECT id,name FROM ledgers WHERE grp='Bank Accounts' ORDER BY name")


def summary(ledger_id, upto):
    """(balance as per books, amount not yet in the bank, balance as per bank) as at `upto`."""
    opening = q("SELECT opening FROM ledgers WHERE id=?", ledger_id)[0][0]
    books, pending = q("""SELECT COALESCE(SUM(amount),0),COALESCE(SUM(CASE WHEN bank_date IS NULL OR bank_date>?2 THEN amount END),0)
                          FROM posted WHERE ledger_id=?1 AND date<=?2""", ledger_id, upto)[0]
    books += opening
    return round(books, 2), round(pending, 2), round(books - pending, 2)


def statement(ledger_id, upto, show_cleared=False):
    """[(entry_id, date, voucher, particulars, instrument, amount, bank_date)] for posted entries up to `upto`."""
    return q(f"""SELECT p.id,p.date,v.type||' '||v.ref,{PARTICULARS.format(ledger='p.ledger_id')},p.instrument,p.amount,p.bank_date
                 FROM posted p JOIN vouchers v ON v.id=p.voucher_id
                 WHERE p.ledger_id=?1 AND p.date<=?2 AND (?3 OR p.bank_date IS NULL OR p.bank_date>?2)
                 ORDER BY p.date,p.id""", ledger_id, upto, int(show_cleared))


def reconcile(entry_id, bank_date):
    """Record the date an entry cleared in the bank, or clear it with an empty date."""
    row = q("SELECT v.date FROM entries e JOIN vouchers v ON v.id=e.voucher_id WHERE e.id=?", entry_id)
    if not row:
        raise ValueError("That entry no longer exists")
    if bank_date:
        bank_date = iso(bank_date, "Enter a valid bank date")
        if bank_date < row[0][0]:
            raise ValueError("The bank date can't be before the voucher date")
    run("UPDATE entries SET bank_date=? WHERE id=?", bank_date or None, entry_id)


def pending_pdcs():
    """[(voucher_id, date, voucher, particulars, instrument, amount)] for post-dated vouchers not yet due."""
    return q(f"""SELECT v.id,v.date,v.type||' '||v.ref,
                 {PARTICULARS.format(ledger="(SELECT MIN(e.ledger_id) FROM entries e JOIN ledgers l ON l.id=e.ledger_id WHERE e.voucher_id=v.id AND l.grp IN ('Cash-in-Hand','Bank Accounts'))")},
                 (SELECT GROUP_CONCAT(instrument, ', ') FROM entries WHERE voucher_id=v.id AND instrument IS NOT NULL),
                 (SELECT SUM(amount) FROM entries WHERE voucher_id=v.id AND amount>0)
                 FROM vouchers v WHERE v.pdc=1 AND v.date>date('now','localtime') ORDER BY v.date,v.id""")


def clear_pdc(voucher_id):
    """Bring a post-dated voucher into the books today, for example when the cheque is banked early."""
    check_open(today())
    run("UPDATE vouchers SET pdc=0,date=? WHERE id=? AND pdc=1", today(), voucher_id)
