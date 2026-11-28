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

SCHEMA = """
CREATE TABLE IF NOT EXISTS ledgers(id INTEGER PRIMARY KEY, name TEXT UNIQUE, grp TEXT, opening REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS vouchers(id INTEGER PRIMARY KEY, date TEXT, type TEXT, number INTEGER, narration TEXT);
CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY, voucher_id INTEGER, ledger_id INTEGER, amount REAL);
CREATE TABLE IF NOT EXISTS stock_items(id INTEGER PRIMARY KEY, name TEXT UNIQUE, unit TEXT, opening_qty REAL, opening_rate REAL);
CREATE TABLE IF NOT EXISTS stock_moves(id INTEGER PRIMARY KEY, item_id INTEGER, date TEXT, qty REAL, rate REAL, voucher_id INTEGER);
CREATE TABLE IF NOT EXISTS employees(id INTEGER PRIMARY KEY, name TEXT, basic REAL, hra REAL, allowance REAL, pf INTEGER, tds_pct REAL);
CREATE TABLE IF NOT EXISTS payroll_runs(id INTEGER PRIMARY KEY, month TEXT UNIQUE, gross REAL, pf REAL, tds REAL, net REAL, voucher_id INTEGER, paid_voucher_id INTEGER);
"""


def init():
    conn.executescript(SCHEMA)
    if "voucher_id" not in [r[1] for r in conn.execute("PRAGMA table_info(stock_moves)")]:
        conn.execute("ALTER TABLE stock_moves ADD COLUMN voucher_id INTEGER")
    if not conn.execute("SELECT 1 FROM ledgers").fetchone():
        conn.executemany("INSERT INTO ledgers(name,grp) VALUES(?,?)", [
            ("Cash", "Cash-in-Hand"), ("Bank", "Bank Accounts"), ("Sales", "Sales Accounts"),
            ("Purchases", "Purchase Accounts"), ("Rent", "Indirect Expenses"), ("Capital", "Capital Account")])
        conn.commit()


def q(sql, *args):
    return conn.execute(sql, args).fetchall()


def run(sql, *args):
    cur = conn.execute(sql, args)
    conn.commit()
    return cur
