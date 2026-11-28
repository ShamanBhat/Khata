~"""Khata - double-entry accounting in the spirit of Tally.

Run:  pip install nicegui
      python khata.py          (opens http://localhost:8080)
Data is stored in khata.db (SQLite) next to this file.
"""
import sqlite3
import datetime as dt
from nicegui import ui

# ---------------------------------------------------------------- database
db = sqlite3.connect("khata.db", check_same_thread=False)
db.executescript("""
CREATE TABLE IF NOT EXISTS ledgers(id INTEGER PRIMARY KEY, name TEXT UNIQUE, grp TEXT, opening REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS vouchers(id INTEGER PRIMARY KEY, date TEXT, type TEXT, number INTEGER, narration TEXT);
CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY, voucher_id INTEGER, ledger_id INTEGER, amount REAL);
CREATE TABLE IF NOT EXISTS stock_items(id INTEGER PRIMARY KEY, name TEXT UNIQUE, unit TEXT, opening_qty REAL, opening_rate REAL);
CREATE TABLE IF NOT EXISTS stock_moves(id INTEGER PRIMARY KEY, item_id INTEGER, date TEXT, qty REAL, rate REAL);
""")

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

if not db.execute("SELECT 1 FROM ledgers").fetchone():
    db.executemany("INSERT INTO ledgers(name,grp) VALUES(?,?)", [
        ("Cash", "Cash-in-Hand"), ("Bank", "Bank Accounts"), ("Sales", "Sales Accounts"),
        ("Purchases", "Purchase Accounts"), ("Rent", "Indirect Expenses"), ("Capital", "Capital Account")])
    db.commit()


def q(sql, *args):
    return db.execute(sql, args).fetchall()


def money(x):
    return f"{x:,.2f}"


def drcr(x):
    return f"{abs(x):,.2f} {'Dr' if x >= 0 else 'Cr'}"


def ledger_map():
    return {r[1]: r[0] for r in q("SELECT id,name FROM ledgers ORDER BY name")}


def balances():
    """[(id, name, group, closing)] - debit positive, credit negative."""
    return q("""SELECT l.id,l.name,l.grp,l.opening+COALESCE(SUM(e.amount),0)
                FROM ledgers l LEFT JOIN entries e ON e.ledger_id=l.id GROUP BY l.id ORDER BY l.name""")


def table(columns, rows):
    cols = [{"name": c, "label": c, "field": c, "align": "left" if i == 0 else "right"}
            for i, c in enumerate(columns)]
    rows = [{**r, "_k": i} for i, r in enumerate(rows)]
    ui.table(columns=cols, rows=rows, row_key="_k", pagination=0).props("flat dense").classes("w-full")


# ---------------------------------------------------------------- pages
def dashboard():
    b = balances()
    by = lambda *g: sum(x[3] for x in b if x[2] in g)
    income = -sum(x[3] for x in b if GROUPS[x[2]] == "I")
    expense = sum(x[3] for x in b if GROUPS[x[2]] == "E")
    ui.label("Overview").classes("text-2xl font-semibold")
    with ui.row().classes("gap-4 flex-wrap"):
        for title, val in [("Cash and bank", by("Cash-in-Hand", "Bank Accounts")),
                           ("To receive", by("Sundry Debtors")),
                           ("To pay", -by("Sundry Creditors")),
                           ("Profit so far", income - expense)]:
            with ui.card().classes("w-56 shadow-none border"):
                ui.label(title).classes("text-sm text-gray-500")
                ui.label(money(val)).classes("text-2xl font-semibold num")
    ui.label("Latest vouchers").classes("text-lg font-medium mt-6")
    voucher_list(limit=8, deletable=False)


def voucher_list(limit=300, deletable=True):
    rows = q("""SELECT v.id,v.date,v.type,v.number,v.narration,
                (SELECT SUM(amount) FROM entries WHERE voucher_id=v.id AND amount>0)
                FROM vouchers v ORDER BY v.date DESC, v.id DESC LIMIT ?""", limit)
    if not rows:
        ui.label("No vouchers yet. Record your first one from Vouchers.").classes("text-gray-500")
    for vid, date, typ, num, narr, total in rows:
        with ui.row().classes("w-full items-center border-b py-2 no-wrap"):
            ui.label(date).classes("w-24 num")
            ui.label(f"{typ} #{num}").classes("w-32 font-medium")
            ui.label(narr or "").classes("grow text-gray-600")
            ui.label(money(total or 0)).classes("w-32 text-right num")
            if deletable:
                ui.button(icon="delete", on_click=lambda v=vid: delete_voucher(v)).props("flat dense color=negative")


def delete_voucher(vid):
    db.execute("DELETE FROM entries WHERE voucher_id=?", (vid,))
    db.execute("DELETE FROM vouchers WHERE id=?", (vid,))
    db.commit()
    ui.notify("Voucher deleted")
    show("Day book")


def vouchers():
    names = list(ledger_map())
    lines = [{"side": "Dr", "ledger": None, "amount": None}, {"side": "Cr", "ledger": None, "amount": None}]
    ui.label("New voucher").classes("text-2xl font-semibold")
    with ui.row().classes("items-end gap-4"):
        vtype = ui.select(VOUCHER_TYPES, value="Payment", label="Type").classes("w-40")
        date = ui.input("Date", value=dt.date.today().isoformat()).props("type=date").classes("w-44")

    @ui.refreshable
    def line_ui():
        for ln in lines:
            with ui.row().classes("items-center gap-3"):
                ui.toggle(["Dr", "Cr"]).bind_value(ln, "side")
                ui.select(names, label="Ledger", with_input=True).bind_value(ln, "ledger").classes("w-72")
                ui.number("Amount", format="%.2f", min=0).bind_value(ln, "amount").classes("w-40")
                ui.button(icon="close", on_click=lambda l=ln: (lines.remove(l), line_ui.refresh())).props("flat dense")

    line_ui()
    ui.button("Add line", icon="add", on_click=lambda: (lines.append({"side": "Dr", "ledger": None, "amount": None}), line_ui.refresh())).props("flat")
    narration = ui.input("Narration").classes("w-full max-w-2xl")

    def save():
        used = [l for l in lines if l["ledger"] and l["amount"]]
        dr = round(sum(l["amount"] for l in used if l["side"] == "Dr"), 2)
        cr = round(sum(l["amount"] for l in used if l["side"] == "Cr"), 2)
        if len(used) < 2:
            return ui.notify("Add at least two lines with a ledger and amount", type="negative")
        if dr != cr:
            return ui.notify(f"Debit {money(dr)} and credit {money(cr)} must match", type="negative")
        lm = ledger_map()
        num = q("SELECT COUNT(*)+1 FROM vouchers WHERE type=?", vtype.value)[0][0]
        cur = db.execute("INSERT INTO vouchers(date,type,number,narration) VALUES(?,?,?,?)",
                         (date.value, vtype.value, num, narration.value))
        for l in used:
            amt = l["amount"] if l["side"] == "Dr" else -l["amount"]
            db.execute("INSERT INTO entries(voucher_id,ledger_id,amount) VALUES(?,?,?)", (cur.lastrowid, lm[l["ledger"]], amt))
        db.commit()
        ui.notify(f"{vtype.value} #{num} saved", type="positive")
        show("Vouchers")

    ui.button("Save voucher", icon="check", on_click=save).classes("mt-4")


def ledgers():
    ui.label("Ledgers").classes("text-2xl font-semibold")
    with ui.row().classes("items-end gap-3 flex-wrap"):
        name = ui.input("Name").classes("w-56")
        grp = ui.select(list(GROUPS), label="Group", value="Sundry Debtors").classes("w-56")
        opening = ui.number("Opening balance", value=0, format="%.2f").classes("w-40")
        side = ui.toggle(["Dr", "Cr"], value="Dr")

        def add():
            if not name.value.strip():
                return ui.notify("Enter a ledger name", type="negative")
            try:
                amt = (opening.value or 0) * (1 if side.value == "Dr" else -1)
                db.execute("INSERT INTO ledgers(name,grp,opening) VALUES(?,?,?)", (name.value.strip(), grp.value, amt))
                db.commit()
            except sqlite3.IntegrityError:
                return ui.notify("A ledger with that name already exists", type="negative")
            show("Ledgers")

        ui.button("Create ledger", icon="add", on_click=add)
    for lid, nm, g, bal in balances():
        with ui.row().classes("w-full items-center border-b py-1 no-wrap"):
            ui.button(nm, on_click=lambda i=lid: ledger_statement(i)).props("flat no-caps").classes("w-56 justify-start")
            ui.label(g).classes("grow text-gray-500")
            ui.label(drcr(bal)).classes("w-40 text-right num")


def ledger_statement(lid):
    name, opening = q("SELECT name,opening FROM ledgers WHERE id=?", lid)[0]
    rows = q("""SELECT v.date,v.type||' #'||v.number,e.amount FROM entries e JOIN vouchers v ON v.id=e.voucher_id
                WHERE e.ledger_id=? ORDER BY v.date,v.id""", lid)
    run, out = opening, [{"Date": "", "Particulars": "Opening balance", "Debit": "", "Credit": "", "Balance": drcr(opening)}]
    for d, p, a in rows:
        run += a
        out.append({"Date": d, "Particulars": p, "Debit": money(a) if a > 0 else "",
                    "Credit": money(-a) if a < 0 else "", "Balance": drcr(run)})
    with ui.dialog() as dlg, ui.card().classes("w-[44rem] max-w-full"):
        ui.label(name).classes("text-xl font-semibold")
        table(["Date", "Particulars", "Debit", "Credit", "Balance"], out)
        ui.button("Close", on_click=dlg.close).props("flat")
    dlg.open()


def stock():
    ui.label("Stock").classes("text-2xl font-semibold")
    with ui.row().classes("items-end gap-3 flex-wrap"):
        n = ui.input("Item").classes("w-48")
        u = ui.input("Unit", value="pcs").classes("w-24")
        oq = ui.number("Opening qty", value=0).classes("w-32")
        orate = ui.number("Opening rate", value=0).classes("w-32")

        def add_item():
            try:
                db.execute("INSERT INTO stock_items(name,unit,opening_qty,opening_rate) VALUES(?,?,?,?)",
                           (n.value.strip(), u.value, oq.value or 0, orate.value or 0))
                db.commit()
            except sqlite3.IntegrityError:
                return ui.notify("Enter a unique item name", type="negative")
            show("Stock")

        ui.button("Add item", icon="add", on_click=add_item)
    items = {r[1]: r[0] for r in q("SELECT id,name FROM stock_items")}
    if items:
        ui.label("Record movement").classes("text-lg font-medium mt-4")
        with ui.row().classes("items-end gap-3 flex-wrap"):
            it = ui.select(list(items), label="Item").classes("w-48")
            direction = ui.toggle(["In", "Out"], value="In")
            qty = ui.number("Quantity", min=0).classes("w-32")
            rate = ui.number("Rate", min=0).classes("w-32")

            def move():
                if not it.value or not qty.value:
                    return ui.notify("Choose an item and quantity", type="negative")
                db.execute("INSERT INTO stock_moves(item_id,date,qty,rate) VALUES(?,?,?,?)",
                           (items[it.value], dt.date.today().isoformat(),
                            qty.value if direction.value == "In" else -qty.value, rate.value or 0))
                db.commit()
                show("Stock")

            ui.button("Save", icon="check", on_click=move)
    rows = []
    for iid, nm, unit, oq_, or_ in q("SELECT * FROM stock_items"):
        ins = q("SELECT COALESCE(SUM(qty),0),COALESCE(SUM(qty*rate),0) FROM stock_moves WHERE item_id=? AND qty>0", iid)[0]
        outs = q("SELECT COALESCE(SUM(-qty),0) FROM stock_moves WHERE item_id=? AND qty<0", iid)[0][0]
        in_qty, in_val = ins[0] + oq_, ins[1] + oq_ * or_
        avg = in_val / in_qty if in_qty else 0
        left = in_qty - outs
        rows.append({"Item": nm, "Quantity": f"{left:g} {unit}", "Avg rate": money(avg), "Value": money(left * avg)})
    ui.label("Stock summary").classes("text-lg font-medium mt-6")
    table(["Item", "Quantity", "Avg rate", "Value"], rows)


def reports():
    b = balances()
    ui.label("Reports").classes("text-2xl font-semibold")
    with ui.tabs() as tabs:
        t1, t2, t3 = ui.tab("Trial balance"), ui.tab("Profit & loss"), ui.tab("Balance sheet")
    inc = [(x[1], -x[3]) for x in b if GROUPS[x[2]] == "I"]
    exp = [(x[1], x[3]) for x in b if GROUPS[x[2]] == "E"]
    profit = sum(v for _, v in inc) - sum(v for _, v in exp)
    with ui.tab_panels(tabs, value=t1).classes("w-full"):
        with ui.tab_panel(t1):
            rows = [{"Ledger": x[1], "Debit": money(x[3]) if x[3] > 0 else "", "Credit": money(-x[3]) if x[3] < 0 else ""} for x in b if x[3]]
            td, tc = sum(x[3] for x in b if x[3] > 0), -sum(x[3] for x in b if x[3] < 0)
            rows.append({"Ledger": "Total", "Debit": money(td), "Credit": money(tc)})
            table(["Ledger", "Debit", "Credit"], rows)
        with ui.tab_panel(t2):
            rows = [{"Particulars": n, "Expenses": money(v), "Income": ""} for n, v in exp]
            rows += [{"Particulars": n, "Expenses": "", "Income": money(v)} for n, v in inc]
            rows.append({"Particulars": "Net profit" if profit >= 0 else "Net loss", "Expenses": "", "Income": money(profit)})
            table(["Particulars", "Expenses", "Income"], rows)
        with ui.tab_panel(t3):
            assets = [(x[1], x[3]) for x in b if GROUPS[x[2]] == "A"]
            liab = [(x[1], -x[3]) for x in b if GROUPS[x[2]] == "L"] + [("Profit & loss", profit)]
            rows = [{"Liabilities": n, "Amount": money(v), "Assets": "", "Value": ""} for n, v in liab]
            rows += [{"Liabilities": "", "Amount": "", "Assets": n, "Value": money(v)} for n, v in assets]
            rows.append({"Liabilities": "Total", "Amount": money(sum(v for _, v in liab)),
                         "Assets": "Total", "Value": money(sum(v for _, v in assets))})
            table(["Liabilities", "Amount", "Assets", "Value"], rows)


PAGES = {"Overview": ("space_dashboard", dashboard), "Vouchers": ("edit_note", vouchers),
         "Day book": ("menu_book", lambda: (ui.label("Day book").classes("text-2xl font-semibold"), voucher_list())),
         "Ledgers": ("account_balance", ledgers), "Stock": ("inventory_2", stock), "Reports": ("assessment", reports)}


def show(name):
    main.clear()
    with main:
        PAGES[name][1]()


# ---------------------------------------------------------------- shell
@ui.page("/")
def index():
    global main
    ui.add_head_html("""<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&display=swap" rel="stylesheet">
    <style>body{font-family:'IBM Plex Sans',sans-serif;background:#f4f6f8;color:#18222d}
    .num{font-variant-numeric:tabular-nums}</style>""")
    ui.colors(primary="#0f766e", negative="#b42318")
    with ui.left_drawer(fixed=True).classes("bg-white border-r p-3"):
        ui.label("Khata").classes("text-xl font-semibold px-2 pb-3")
        for n, (icon, _) in PAGES.items():
            ui.button(n, icon=icon, on_click=lambda n=n: show(n)).props("flat no-caps align=left").classes("w-full")
    main = ui.column().classes("w-full max-w-5xl mx-auto p-6 gap-3")
    show("Overview")


ui.run(title="Khata", reload=False)
