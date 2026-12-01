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
ACCOUNTING_TYPES = ("Payment", "Receipt", "Contra", "Journal", "Sales", "Purchase")
STOCK_TYPES = ("Stock Journal", "Manufacturing", "Delivery Note")  # move stock, no ledger lines
ORDER_TYPES = ("Sales Order", "Purchase Order")  # neither
VOUCHER_TYPES = [*ACCOUNTING_TYPES, *STOCK_TYPES, *ORDER_TYPES]
PARTY_GROUPS = ("Sundry Debtors", "Sundry Creditors")
CASH_BANK = ("Cash-in-Hand", "Bank Accounts")
MAIN_GODOWN = "Main Location"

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
CREATE TABLE IF NOT EXISTS gst_docs(voucher_id INTEGER PRIMARY KEY, party_id INTEGER, party_gstin TEXT, pos TEXT, inter INTEGER,
    reverse_charge INTEGER DEFAULT 0, supplier_ref TEXT, supplier_date TEXT);
CREATE TABLE IF NOT EXISTS gst_lines(id INTEGER PRIMARY KEY, voucher_id INTEGER, hsn TEXT, description TEXT, uqc TEXT, qty REAL,
    taxable REAL, rate REAL, igst REAL, cgst REAL, sgst REAL);
CREATE TABLE IF NOT EXISTS einvoices(voucher_id INTEGER PRIMARY KEY, irn TEXT, ack_no TEXT, ack_date TEXT, ewb_no TEXT, ewb_date TEXT,
    trans_mode TEXT, distance INTEGER, vehicle_no TEXT, transporter_id TEXT, transporter_name TEXT, trans_doc_no TEXT, trans_doc_date TEXT);
CREATE TABLE IF NOT EXISTS gstr2b(id INTEGER PRIMARY KEY, period TEXT, gstin TEXT, name TEXT, inv_no TEXT, inv_date TEXT,
    taxable REAL, igst REAL, cgst REAL, sgst REAL, itc TEXT);
CREATE TABLE IF NOT EXISTS tax_sections(code TEXT PRIMARY KEY, kind TEXT, name TEXT, rate_ind REAL, rate_other REAL, rate_no_pan REAL,
    single_limit REAL DEFAULT 0, annual_limit REAL DEFAULT 0, excess_only INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS tds_entries(id INTEGER PRIMARY KEY, voucher_id INTEGER, kind TEXT, section TEXT, party_id INTEGER,
    employee_id INTEGER, base REAL, taxable REAL, rate REAL, amount REAL, challan_id INTEGER);
CREATE TABLE IF NOT EXISTS challans(id INTEGER PRIMARY KEY, kind TEXT, section TEXT, period TEXT, date TEXT, bsr TEXT, serial TEXT,
    tax REAL, interest REAL, voucher_id INTEGER);
CREATE TABLE IF NOT EXISTS godowns(id INTEGER PRIMARY KEY, name TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS batches(id INTEGER PRIMARY KEY, item_id INTEGER, name TEXT, expiry TEXT, UNIQUE(item_id, name));
CREATE TABLE IF NOT EXISTS boms(item_id INTEGER PRIMARY KEY, output_qty REAL);
CREATE TABLE IF NOT EXISTS bom_lines(id INTEGER PRIMARY KEY, item_id INTEGER, component_id INTEGER, qty REAL);
CREATE TABLE IF NOT EXISTS order_lines(id INTEGER PRIMARY KEY, voucher_id INTEGER, item_id INTEGER, qty REAL, rate REAL,
    discount REAL DEFAULT 0, due_date TEXT);
CREATE TABLE IF NOT EXISTS price_lists(id INTEGER PRIMARY KEY, name TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS prices(id INTEGER PRIMARY KEY, list_id INTEGER, item_id INTEGER, valid_from TEXT, rate REAL,
    discount REAL DEFAULT 0, UNIQUE(list_id, item_id, valid_from));
CREATE INDEX IF NOT EXISTS entries_voucher ON entries(voucher_id);
CREATE INDEX IF NOT EXISTS entries_ledger ON entries(ledger_id);
CREATE INDEX IF NOT EXISTS cost_allocs_entry ON cost_allocs(entry_id);
CREATE INDEX IF NOT EXISTS bill_allocs_entry ON bill_allocs(entry_id);
CREATE INDEX IF NOT EXISTS gst_lines_voucher ON gst_lines(voucher_id);
CREATE INDEX IF NOT EXISTS tds_entries_voucher ON tds_entries(voucher_id);
CREATE INDEX IF NOT EXISTS stock_moves_item ON stock_moves(item_id);
CREATE INDEX IF NOT EXISTS order_lines_voucher ON order_lines(voucher_id);
"""

# Columns added after the first release; init() adds any that an older file is missing.
COLUMNS = {
    "stock_moves": {"voucher_id": "INTEGER", "godown_id": "INTEGER", "batch_id": "INTEGER", "discount": "REAL DEFAULT 0",
                    "order_line_id": "INTEGER"},
    "vouchers": {"series_id": "INTEGER", "ref": "TEXT", "pdc": "INTEGER DEFAULT 0", "party_id": "INTEGER", "source_id": "INTEGER"},
    "entries": {"currency": "TEXT", "fc_amount": "REAL", "rate": "REAL", "instrument": "TEXT", "bank_date": "TEXT"},
    "ledgers": {"billwise": "INTEGER DEFAULT 0", "credit_days": "INTEGER DEFAULT 0", "currency": "TEXT", "opening_fc": "REAL DEFAULT 0",
                "gstin": "TEXT", "state": "TEXT", "gst_type": "TEXT", "pan": "TEXT", "deductee": "TEXT", "hsn": "TEXT",
                "gst_rate": "REAL", "tax_section": "TEXT", "address": "TEXT", "city": "TEXT", "pin": "TEXT",
                "price_list_id": "INTEGER"},
    "stock_items": {"hsn": "TEXT", "gst_rate": "REAL", "uqc": "TEXT", "costing": "TEXT DEFAULT 'avg'", "batches": "INTEGER DEFAULT 0",
                    "reorder_level": "REAL DEFAULT 0", "reorder_qty": "REAL DEFAULT 0"},
    "employees": {"pan": "TEXT"},
}

# Income-tax Act 1961 sections as amended to FY 2025-26. Rates and limits are editable on the TDS/TCS page.
# code, kind, name, rate for individuals/HUF, rate for others, rate without PAN, single limit, annual limit, tax only the excess
TAX_SECTIONS = [
    ("192", "TDS", "Salary", 0, 0, 20, 0, 0, 0),
    ("194A", "TDS", "Interest other than on securities", 10, 10, 20, 0, 10000, 0),
    ("194C", "TDS", "Payments to contractors", 1, 2, 20, 30000, 100000, 0),
    ("194H", "TDS", "Commission or brokerage", 2, 2, 20, 0, 20000, 0),
    ("194I(a)", "TDS", "Rent of plant and machinery", 2, 2, 20, 50000, 0, 0),
    ("194I(b)", "TDS", "Rent of land, building or furniture", 10, 10, 20, 50000, 0, 0),
    ("194J(a)", "TDS", "Fees for technical services", 2, 2, 20, 0, 50000, 0),
    ("194J(b)", "TDS", "Fees for professional services", 10, 10, 20, 0, 50000, 0),
    ("194Q", "TDS", "Purchase of goods", 0.1, 0.1, 5, 0, 5000000, 1),
    ("206C(1)", "TCS", "Sale of scrap", 1, 1, 5, 0, 0, 0),
    ("206C(1F)", "TCS", "Sale of a motor vehicle above 10 lakh", 1, 1, 5, 1000000, 0, 0),
]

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
    conn.executemany("INSERT OR IGNORE INTO tax_sections VALUES(?,?,?,?,?,?,?,?,?)", TAX_SECTIONS)
    conn.execute("INSERT OR IGNORE INTO godowns(name) VALUES(?)", (MAIN_GODOWN,))
    conn.execute("UPDATE stock_moves SET godown_id=(SELECT MIN(id) FROM godowns) WHERE godown_id IS NULL")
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


def backup():
    """The whole database as the bytes of a SQLite file."""
    return conn.serialize()


def ensure_ledger(name, grp):
    conn.execute("INSERT OR IGNORE INTO ledgers(name,grp) VALUES(?,?)", (name, grp))
    conn.commit()
    return q("SELECT id FROM ledgers WHERE name=?", name)[0][0]


def lock_date():
    return setting("lock_date")


def check_open(date):
    lock = lock_date()
    if lock and date <= lock:
        raise ValueError(f"Books are locked up to {lock}")


def setting(key, default=None):
    r = q("SELECT value FROM settings WHERE key=?", key)
    return r[0][0] if r else default


def set_setting(key, value):
    if value is None:
        run("DELETE FROM settings WHERE key=?", key)
    else:
        run("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", key, value)
