import os
import sqlite3
from pathlib import Path

DB_PATH = os.environ.get("KHATA_DB") or str(Path(__file__).resolve().parent.parent / "khata.db")
conn = sqlite3.connect(DB_PATH, check_same_thread=False)

# group -> nature (A asset, L liability, I income, E expense)
GROUPS = {
    "Capital Account": "L", "Loans (Liability)": "L", "Current Liabilities": "L",
    "Duties & Taxes": "L", "Sundry Creditors": "L",
    "Fixed Assets": "A", "Current Assets": "A", "Bank Accounts": "A",
    "Cash-in-Hand": "A", "Sundry Debtors": "A",
    "Sales Accounts": "I", "Direct Incomes": "I", "Indirect Incomes": "I",
    "Purchase Accounts": "E", "Direct Expenses": "E", "Indirect Expenses": "E",
}
VOUCHER_TYPES = ["Payment", "Receipt", "Contra", "Journal", "Sales", "Purchase"]
PARTY_GROUPS = ("Sundry Debtors", "Sundry Creditors")

SCHEMA = """
CREATE TABLE IF NOT EXISTS ledgers(id INTEGER PRIMARY KEY, name TEXT UNIQUE, grp TEXT, opening REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS vouchers(id INTEGER PRIMARY KEY, date TEXT, type TEXT, number INTEGER, narration TEXT);
CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY, voucher_id INTEGER, ledger_id INTEGER, amount REAL);
CREATE TABLE IF NOT EXISTS stock_items(id INTEGER PRIMARY KEY, name TEXT UNIQUE, unit TEXT, opening_qty REAL, opening_rate REAL);
CREATE TABLE IF NOT EXISTS stock_moves(id INTEGER PRIMARY KEY, item_id INTEGER, date TEXT, qty REAL, rate REAL, voucher_id INTEGER);
CREATE TABLE IF NOT EXISTS employees(id INTEGER PRIMARY KEY, name TEXT, basic REAL, hra REAL, allowance REAL, pf INTEGER, tds_pct REAL);
CREATE TABLE IF NOT EXISTS payroll_runs(id INTEGER PRIMARY KEY, month TEXT UNIQUE, gross REAL, pf REAL, tds REAL, net REAL, voucher_id INTEGER, paid_voucher_id INTEGER);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS series(id INTEGER PRIMARY KEY, vtype TEXT, name TEXT, prefix TEXT DEFAULT '', suffix TEXT DEFAULT '',
    width INTEGER DEFAULT 0, first_no INTEGER DEFAULT 1, UNIQUE(vtype, name));
CREATE TABLE IF NOT EXISTS currencies(code TEXT PRIMARY KEY, name TEXT, rate REAL);
CREATE TABLE IF NOT EXISTS cost_centres(id INTEGER PRIMARY KEY, name TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS cost_allocs(id INTEGER PRIMARY KEY, entry_id INTEGER, cost_centre_id INTEGER, amount REAL);
CREATE TABLE IF NOT EXISTS bill_allocs(id INTEGER PRIMARY KEY, entry_id INTEGER, kind TEXT, ref TEXT, due_date TEXT, amount REAL);
CREATE TABLE IF NOT EXISTS budgets(id INTEGER PRIMARY KEY, name TEXT UNIQUE, start_date TEXT, end_date TEXT);
CREATE TABLE IF NOT EXISTS budget_lines(id INTEGER PRIMARY KEY, budget_id INTEGER, ledger_id INTEGER, cost_centre_id INTEGER, amount REAL);
CREATE INDEX IF NOT EXISTS entries_voucher ON entries(voucher_id);
CREATE INDEX IF NOT EXISTS entries_ledger ON entries(ledger_id);
CREATE INDEX IF NOT EXISTS cost_allocs_entry ON cost_allocs(entry_id);
CREATE INDEX IF NOT EXISTS bill_allocs_entry ON bill_allocs(entry_id);
"""

# Columns added after the first release; init() adds any that an older file is missing.
COLUMNS = {
    "stock_moves": {"voucher_id": "INTEGER"},
    "vouchers": {"series_id": "INTEGER", "ref": "TEXT", "pdc": "INTEGER DEFAULT 0"},
    "entries": {"currency": "TEXT", "fc_amount": "REAL", "rate": "REAL", "instrument": "TEXT", "bank_date": "TEXT"},
    "ledgers": {"billwise": "INTEGER DEFAULT 0", "credit_days": "INTEGER DEFAULT 0", "currency": "TEXT", "opening_fc": "REAL DEFAULT 0"},
}

# Entries that count in the books: a post-dated voucher stays out until its date arrives.
VIEWS = """
DROP VIEW IF EXISTS posted;
CREATE VIEW posted AS SELECT e.*, v.date AS date FROM entries e JOIN vouchers v ON v.id=e.voucher_id
    WHERE COALESCE(v.pdc,0)=0 OR v.date<=date('now','localtime');
"""


def init():
    conn.executescript(SCHEMA)
    added = set()
    for table, cols in COLUMNS.items():
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for col, decl in cols.items():
            if col not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
                added.add(f"{table}.{col}")
    if "ledgers.billwise" in added:
        conn.execute("UPDATE ledgers SET billwise=1 WHERE grp IN (?,?)", PARTY_GROUPS)
    conn.executescript(VIEWS)
    if not conn.execute("SELECT 1 FROM ledgers").fetchone():
        conn.executemany("INSERT INTO ledgers(name,grp) VALUES(?,?)", [
            ("Cash", "Cash-in-Hand"), ("Bank", "Bank Accounts"), ("Sales", "Sales Accounts"),
            ("Purchases", "Purchase Accounts"), ("Rent", "Indirect Expenses"), ("Capital", "Capital Account")])
    for t in VOUCHER_TYPES:
        conn.execute("INSERT OR IGNORE INTO series(vtype,name,prefix) VALUES(?,'Default','#')", (t,))
    conn.execute("""UPDATE vouchers SET series_id=(SELECT MIN(id) FROM series s WHERE s.vtype=vouchers.type)
                    WHERE series_id IS NULL""")
    conn.execute("UPDATE vouchers SET ref='#'||number WHERE ref IS NULL")
    conn.commit()


def q(sql, *args):
    return conn.execute(sql, args).fetchall()


def run(sql, *args):
    cur = conn.execute(sql, args)
    conn.commit()
    return cur


def setting(key, default=None):
    r = q("SELECT value FROM settings WHERE key=?", key)
    return r[0][0] if r else default


def set_setting(key, value):
    if value is None:
        run("DELETE FROM settings WHERE key=?", key)
    else:
        run("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", key, value)
