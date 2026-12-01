import calendar
import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field

from . import bills
from .accounting import balances, ledger_map, ledgers, profit_loss, trading
from .common import drcr, money, today
from .db import CASH_BANK, GROUPS, q
from .inventory import costing, valuation

CURRENT_ASSETS = ("Sundry Debtors", "Current Assets")
CURRENT_LIABILITIES = ("Sundry Creditors", "Current Liabilities", "Duties & Taxes")
FIXED = ("Fixed Assets",)
LONG_TERM = ("Capital Account", "Loans (Liability)")
EXPENSES = ("Direct Expenses", "Indirect Expenses")


@dataclass
class Row:
    cells: list
    style: str = "item"  # head, group, item, sub or total
    drill: tuple | None = None  # what clicking the row opens: ("group", names), ("ledger", id), ("voucher", id), ...
    level: int = 0


@dataclass
class Report:
    """A titled table. `kinds` say how each column shows numbers: money, drcr (balance with Dr/Cr), qty or text."""
    title: str
    subtitle: str
    columns: list
    kinds: list = None
    rows: list = field(default_factory=list)
    note: str = ""
    grow: int = 0  # the column that takes the spare width on screen
    widths: list = None  # PDF column widths in points; None columns share the rest

    def __post_init__(self):
        self.kinds = self.kinds or ["text"] + ["money"] * (len(self.columns) - 1)

    def add(self, *cells, style="item", drill=None, level=0):
        self.rows.append(Row(list(cells), style, drill, level))


def fmt(value, kind="money"):
    if value is None or value == "":
        return ""
    if isinstance(value, str):
        return value
    if kind == "drcr":
        return drcr(value)
    if kind == "qty":
        return f"{value:g}"
    return money(value)


# ---------------------------------------------------------------- periods

def _date(d):
    return dt.date.fromisoformat(d).strftime("%d %b %Y")


def period_label(since, upto):
    if since and upto:
        return f"{_date(since)} to {_date(upto)}"
    if since:
        return f"From {_date(since)}"
    return f"Up to {_date(upto)}" if upto else "All dates"


def as_at(upto):
    return f"As at {_date(upto)}" if upto else "As at the latest entry"


def day_before(date):
    return (dt.date.fromisoformat(date) - dt.timedelta(days=1)).isoformat()


def _month_end(d):
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def periods(day=None):
    """{name: (from, to)} for common reporting periods; financial years run April to March."""
    d = day or dt.date.today()
    month = d.replace(day=1)
    last_month = (month - dt.timedelta(days=1)).replace(day=1)
    quarter = d.replace(month=3 * ((d.month - 1) // 3) + 1, day=1)
    last_quarter_end = quarter - dt.timedelta(days=1)
    last_quarter = last_quarter_end.replace(month=3 * ((last_quarter_end.month - 1) // 3) + 1, day=1)
    fy = d.year if d.month >= 4 else d.year - 1
    spans = {
        "This month": (month, _month_end(month)),
        "Last month": (last_month, _month_end(last_month)),
        "This quarter": (quarter, _month_end(quarter.replace(month=quarter.month + 2))),
        "Last quarter": (last_quarter, last_quarter_end),
        "This financial year": (dt.date(fy, 4, 1), dt.date(fy + 1, 3, 31)),
        "Last financial year": (dt.date(fy - 1, 4, 1), dt.date(fy, 3, 31)),
        "Year to date": (dt.date(fy, 4, 1), d),
    }
    return {**{k: (a.isoformat(), b.isoformat()) for k, (a, b) in spans.items()}, "All dates": (None, None)}


# ---------------------------------------------------------------- building blocks

def opening_balances(since):
    """{ledger id: balance} at the start of the period, debit positive."""
    if not since:
        return dict(q("SELECT id,opening FROM ledgers"))
    return {r[0]: r[3] for r in balances(day_before(since))}


def movements(since, upto):
    """{ledger id: (debits, credits)} posted in the period."""
    return {lid: (dr, cr) for lid, dr, cr in q(
        """SELECT ledger_id,SUM(CASE WHEN amount>0 THEN amount ELSE 0 END),SUM(CASE WHEN amount<0 THEN -amount ELSE 0 END)
           FROM posted WHERE (?1 IS NULL OR date>=?1) AND (?2 IS NULL OR date<=?2) GROUP BY ledger_id""", since, upto)}


def _group_moves(since, upto):
    """{group: net movement in the period}, debit positive."""
    groups = dict(q("SELECT id,grp FROM ledgers"))
    out = defaultdict(float)
    for lid, (dr, cr) in movements(since, upto).items():
        out[groups[lid]] += dr - cr
    return out


def _stock(since, upto):
    """(stock at the start of the period, stock at the end)."""
    start = valuation(day_before(since))[1] if since else valuation()[0]
    return start, valuation(upto)[1]


def _profit(since, upto):
    """Profit from the period's entries alone: income less expenses, plus the rise in stock."""
    moves = _group_moves(since, upto)
    start, end = _stock(since, upto)
    return round(-sum(v for g, v in moves.items() if GROUPS[g] in ("I", "E")) + end - start, 2)


# ---------------------------------------------------------------- statements

def trial_balance(upto=None):
    b = balances(upto)
    rep = Report("Trial balance", as_at(upto), ["Particulars", "Debit", "Credit"])
    for grp in GROUPS:
        rows = [x for x in b if x[2] == grp and round(x[3], 2)]
        if not rows:
            continue
        net = round(sum(x[3] for x in rows), 2)
        rep.add(grp, net if net > 0 else None, -net if net < 0 else None, style="group", drill=("group", (grp,)))
        for lid, name, _, amt in rows:
            rep.add(name, round(amt, 2) if amt > 0 else None, round(-amt, 2) if amt < 0 else None, level=1, drill=("ledger", lid))
    rep.add("Total", round(sum(x[3] for x in b if x[3] > 0), 2), round(-sum(x[3] for x in b if x[3] < 0), 2), style="total")
    return rep


def group_summary(since=None, upto=None, groups=None):
    """Opening, debits, credits and closing for the period: one row per group, or per ledger within `groups`."""
    opening, moves = opening_balances(since), movements(since, upto)
    title = f"Group summary: {', '.join(groups)}" if groups else "Group summary"
    rep = Report(title, period_label(since, upto), ["Particulars", "Opening", "Debit", "Credit", "Closing"],
                 ["text", "drcr", "money", "money", "drcr"])
    totals = {}
    for lid, name, grp in q("SELECT id,name,grp FROM ledgers ORDER BY name"):
        if groups and grp not in groups:
            continue
        o, (dr, cr) = opening.get(lid, 0) or 0, moves.get(lid, (0, 0))
        if not (round(o, 2) or dr or cr):
            continue
        key = (name, ("ledger", lid)) if groups else (grp, ("group", (grp,)))
        t = totals.setdefault(key, [0.0, 0.0, 0.0])
        t[0], t[1], t[2] = t[0] + o, t[1] + dr, t[2] + cr
    keys = list(totals) if groups else sorted(totals, key=lambda k: list(GROUPS).index(k[0]))
    for label, drill in keys:
        o, dr, cr = totals[(label, drill)]
        rep.add(label, round(o, 2), round(dr, 2) or None, round(cr, 2) or None, round(o + dr - cr, 2), drill=drill)
    o, dr, cr = (sum(t[i] for t in totals.values()) for i in range(3))
    rep.add("Total", round(o, 2), round(dr, 2), round(cr, 2), round(o + dr - cr, 2), style="total")
    return rep


def profit_and_loss(since=None, upto=None):
    t, ids = trading(since, upto), ledger_map()
    rep = Report("Profit and loss", period_label(since, upto), ["Particulars", "Amount"])

    def section(title, grp, items, prefix=""):
        if items:
            rep.add(title, round(sum(v for _, v in items), 2), style="group", drill=("group", (grp,)))
            for name, value in items:
                rep.add(f"{prefix}{name}", value, level=1, drill=("ledger", ids[name]))

    section("Sales", "Sales Accounts", t["sales"])
    section("Direct incomes", "Direct Incomes", t["direct_incomes"])
    rep.add("Cost of goods sold", None, style="head")
    rep.add("Opening stock", t["opening_stock"], level=1, drill=("stock", day_before(since) if since else "opening"))
    for name, value in t["purchases"]:
        rep.add(f"Add: {name}", value, level=1, drill=("ledger", ids[name]))
    rep.add("Less: closing stock", -t["closing_stock"], level=1, drill=("stock", upto))
    rep.add("Cost of goods sold", t["cogs"], style="sub")
    section("Direct expenses", "Direct Expenses", t["direct_expenses"])
    rep.add("Gross profit" if t["gross"] >= 0 else "Gross loss", abs(t["gross"]), style="sub")
    section("Indirect incomes", "Indirect Incomes", t["indirect_incomes"])
    section("Indirect expenses", "Indirect Expenses", t["indirect_expenses"])
    rep.add("Net profit" if t["net"] >= 0 else "Net loss", abs(t["net"]), style="total")
    return rep


def balance_sheet(upto=None):
    b = balances(upto)
    profit = round(profit_loss(b, upto)[2], 2)
    opening, closing = valuation(upto)
    rep = Report("Balance sheet", as_at(upto), ["Particulars", "Amount"])

    def side(nature, sign):
        total = 0.0
        for grp in (g for g, n in GROUPS.items() if n == nature):
            rows = [x for x in b if x[2] == grp and round(x[3], 2)]
            if rows:
                value = round(sign * sum(x[3] for x in rows), 2)
                total += value
                rep.add(grp, value, style="group", drill=("group", (grp,)))
                for lid, name, _, amt in rows:
                    rep.add(name, round(sign * amt, 2), level=1, drill=("ledger", lid))
        return total

    rep.add("Liabilities", None, style="head")
    total = side("L", -1) + profit + opening
    rep.add("Profit and loss account", profit, style="group", drill=("report", "pnl"))
    if opening:
        rep.add("Opening stock", opening, style="group", drill=("stock", "opening"))
    diff = round(sum(x[3] for x in b), 2)
    if diff:
        rep.add("Difference in opening balances", diff, style="group")
    rep.add("Total liabilities", round(total + diff, 2), style="total")
    rep.add("Assets", None, style="head")
    total = side("A", 1)
    if closing:
        rep.add("Closing stock", closing, style="group", drill=("stock", upto))
    rep.add("Total assets", round(total + closing, 2), style="total")
    return rep


def cash_flow(since=None, upto=None):
    """Cash flow statement by the indirect method: profit adjusted for stock and working capital, then investing
    and financing. The result always equals the change in cash and bank."""
    moves, profit = _group_moves(since, upto), _profit(since, upto)
    start, end = _stock(since, upto)
    rep = Report("Cash flow statement", period_label(since, upto), ["Particulars", "Amount"], note="Indirect method")

    def lines(groups, asset_label, liability_label):
        total = 0.0
        for grp in groups:
            value = round(-moves.get(grp, 0), 2)
            if value:
                rep.add((asset_label if GROUPS[grp] == "A" else liability_label).format(grp), value, level=1, drill=("group", (grp,)))
                total += value
        return total

    rep.add("Operating activities", None, style="head")
    rep.add("Net profit for the period", profit, level=1, drill=("report", "pnl"))
    if round(end - start, 2):
        rep.add("(Increase)/decrease in stock", round(start - end, 2), level=1, drill=("stock", upto))
    operating = profit + start - end + lines(CURRENT_ASSETS + CURRENT_LIABILITIES, "(Increase)/decrease in {}", "Increase/(decrease) in {}")
    rep.add("Net cash from operating activities", round(operating, 2), style="sub")
    rep.add("Investing activities", None, style="head")
    investing = lines(FIXED, "Purchase/sale of {}", "{}")
    rep.add("Net cash from investing activities", round(investing, 2), style="sub")
    rep.add("Financing activities", None, style="head")
    financing = lines(LONG_TERM, "{}", "Increase/(decrease) in {}")
    rep.add("Net cash from financing activities", round(financing, 2), style="sub")
    net = round(operating + investing + financing, 2)
    opening = round(sum(v for lid, v in opening_balances(since).items() if lid in _ledgers_in(CASH_BANK)), 2)
    rep.add("Net increase/(decrease) in cash and bank", net, style="sub")
    rep.add("Cash and bank at the start", opening, drill=("group", CASH_BANK))
    rep.add("Cash and bank at the end", round(opening + net, 2), style="total", drill=("group", CASH_BANK))
    return rep


def _ledgers_in(groups):
    return {lid for lid, _ in ledgers(*groups)}


def fund_flow(since=None, upto=None):
    """Fund flow statement (sources and applications of working capital) and the schedule of changes in working
    capital. Working capital is cash, bank, debtors, other current assets and stock, less current liabilities."""
    moves, profit = _group_moves(since, upto), _profit(since, upto)
    flow = Report("Fund flow statement", period_label(since, upto), ["Particulars", "Amount"])
    sources, uses = [], []
    (sources if profit >= 0 else uses).append(("Funds from operations" if profit >= 0 else "Funds lost in operations", abs(profit),
                                               ("report", "pnl")))
    for grp in LONG_TERM:
        value = round(-moves.get(grp, 0), 2)
        if value:
            (sources if value > 0 else uses).append((f"{'Increase' if value > 0 else 'Decrease'} in {grp}", abs(value), ("group", (grp,))))
    fixed = round(moves.get("Fixed Assets", 0), 2)
    if fixed:
        (uses if fixed > 0 else sources).append(("Purchase of fixed assets" if fixed > 0 else "Sale of fixed assets", abs(fixed),
                                                ("group", FIXED)))
    change = round(sum(s[1] for s in sources) - sum(u[1] for u in uses), 2)
    (uses if change >= 0 else sources).append((f"Net {'increase' if change >= 0 else 'decrease'} in working capital", abs(change),
                                               ("report", "working capital")))
    for title, items in (("Sources of funds", sources), ("Applications of funds", uses)):
        flow.add(title, None, style="head")
        for label, value, drill in items:
            flow.add(label, value, level=1, drill=drill)
        flow.add(f"Total {title.split()[0].lower()}", round(sum(v for _, v, _ in items), 2), style="total")
    return [flow, working_capital(since, upto)]


def working_capital(since=None, upto=None):
    opening, moves = opening_balances(since), movements(since, upto)
    stock_start, stock_end = _stock(since, upto)
    rep = Report("Schedule of changes in working capital", period_label(since, upto),
                 ["Particulars", "Opening", "Closing", "Increase", "Decrease"])
    net = 0.0
    for title, groups, sign in (("Current assets", CASH_BANK + CURRENT_ASSETS, 1), ("Current liabilities", CURRENT_LIABILITIES, -1)):
        rep.add(title, None, None, None, None, style="head")
        rows = [(grp, sign * sum(opening.get(l, 0) or 0 for l in _ledgers_in((grp,))),
                 sign * sum(moves.get(l, (0, 0))[0] - moves.get(l, (0, 0))[1] for l in _ledgers_in((grp,)))) for grp in groups]
        if sign > 0:
            rows.append(("Stock", stock_start, stock_end - stock_start))
        for grp, start, change in rows:
            if not (round(start, 2) or round(change, 2)):
                continue
            effect = change * sign
            net += effect
            rep.add(grp, round(start, 2), round(start + change, 2), round(effect, 2) if effect > 0 else None,
                    round(-effect, 2) if effect < 0 else None, level=1, drill=None if grp == "Stock" else ("group", (grp,)))
    rep.add("Net increase in working capital" if net >= 0 else "Net decrease in working capital", None, None,
            round(net, 2) if net >= 0 else None, round(-net, 2) if net < 0 else None, style="total")
    return rep


def ratios(since=None, upto=None):
    """Liquidity, leverage, profitability and efficiency ratios, with the figures they come from."""
    b, t = balances(upto), trading(since, upto)

    def group(*groups):
        return sum(x[3] for x in b if x[2] in groups)

    stock_start, stock = _stock(since, upto)
    cash, debtors = group(*CASH_BANK), group("Sundry Debtors")
    current_assets = group(*CASH_BANK, *CURRENT_ASSETS) + stock
    current_liabilities = -group(*CURRENT_LIABILITIES)
    creditors, debt = -group("Sundry Creditors"), -group("Loans (Liability)")
    equity = -group("Capital Account") + profit_loss(b, upto)[2]
    sales, purchases = sum(v for _, v in t["sales"]), sum(v for _, v in t["purchases"])
    first = since or q("SELECT MIN(date) FROM vouchers")[0][0] or today()
    last = upto or today()
    days = max((dt.date.fromisoformat(last) - dt.date.fromisoformat(first)).days + 1, 1)

    def ratio(a, b_, unit):
        if not b_:
            return "n/a"
        v = a / b_
        return {"x": f"{v:.2f} : 1", "%": f"{v * 100:.1f}%", "days": f"{v * days:.0f} days", "times": f"{v:.2f} times"}[unit]

    rep = Report("Ratio analysis", period_label(since, upto), ["Ratio", "Value", "Basis"], ["text", "text", "text"], grow=2,
                 widths=[170, 90, None])
    rep.add("Liquidity", None, None, style="head")
    rep.add("Current ratio", ratio(current_assets, current_liabilities, "x"), "Current assets / current liabilities", level=1)
    rep.add("Quick ratio", ratio(current_assets - stock, current_liabilities, "x"), "Current assets less stock / current liabilities", level=1)
    rep.add("Cash ratio", ratio(cash, current_liabilities, "x"), "Cash and bank / current liabilities", level=1)
    rep.add("Leverage", None, None, style="head")
    rep.add("Debt to equity", ratio(debt, equity, "x"), "Loans / capital and retained profit", level=1)
    rep.add("Profitability", None, None, style="head")
    rep.add("Gross profit margin", ratio(t["gross"], sales, "%"), "Gross profit / sales", level=1)
    rep.add("Net profit margin", ratio(t["net"], sales, "%"), "Net profit / sales", level=1)
    rep.add("Return on capital employed", ratio(t["net"], equity + debt, "%"), "Net profit / (capital, retained profit and loans)", level=1)
    rep.add("Efficiency", None, None, style="head")
    rep.add("Stock turnover", ratio(t["cogs"], (stock_start + stock) / 2, "times"), "Cost of goods sold / average stock", level=1)
    rep.add("Debtor days", ratio(debtors, sales, "days"), f"Debtors / sales x {days} days", level=1)
    rep.add("Creditor days", ratio(creditors, purchases, "days"), f"Creditors / purchases x {days} days", level=1)
    rep.add("Key figures", None, None, style="head")
    for label, value in (("Sales", sales), ("Purchases", purchases), ("Gross profit", t["gross"]), ("Net profit", t["net"]),
                         ("Working capital", current_assets - current_liabilities), ("Cash and bank", cash),
                         ("Debtors", debtors), ("Creditors", creditors), ("Closing stock", stock)):
        rep.add(label, round(value, 2), "", level=1)
    return rep


# ---------------------------------------------------------------- drill-down

def ledger_vouchers(ledger_id, since=None, upto=None):
    """A ledger's entries with a running balance; foreign currency ledgers get a column in their own currency."""
    name, cur, opening_fc = q("SELECT name,currency,opening_fc FROM ledgers WHERE id=?", ledger_id)[0]
    balance = opening_balances(since).get(ledger_id, 0) or 0
    columns, kinds = ["Date", "Voucher", "Particulars", "Debit", "Credit", "Balance"], ["text", "text", "text", "money", "money", "drcr"]
    fc = None
    if cur:
        fc = (opening_fc or 0) + q("SELECT COALESCE(SUM(fc_amount),0) FROM posted WHERE ledger_id=? AND currency=? AND date<?",
                                   ledger_id, cur, since or "")[0][0]
        columns, kinds = columns + [cur], kinds + ["drcr"]
    rep = Report(name, period_label(since, upto), columns, kinds, grow=2,
                 widths=[56, 76, None, 66, 66, 80, 76] if cur else [58, 84, None, 72, 72, 84])
    rep.add("", "", "Opening balance", None, None, round(balance, 2), *([round(fc, 2)] if cur else []), style="sub")
    debit = credit = 0.0
    for vid, date, voucher, amount, others, line_cur, fc_amount in q(
            """SELECT p.voucher_id,p.date,v.type||' '||v.ref,p.amount,
                      (SELECT GROUP_CONCAT(l.name, ', ') FROM entries o JOIN ledgers l ON l.id=o.ledger_id
                       WHERE o.voucher_id=p.voucher_id AND o.ledger_id<>p.ledger_id),p.currency,p.fc_amount
               FROM posted p JOIN vouchers v ON v.id=p.voucher_id
               WHERE p.ledger_id=?1 AND (?2 IS NULL OR p.date>=?2) AND (?3 IS NULL OR p.date<=?3) ORDER BY p.date,p.id""",
            ledger_id, since, upto):
        balance += amount
        debit += max(amount, 0)
        credit += max(-amount, 0)
        extra = []
        if cur:
            moved = fc_amount if line_cur == cur and fc_amount is not None else None
            fc += moved or 0
            extra = [moved]
        rep.add(date, voucher, others or "", amount if amount > 0 else None, -amount if amount < 0 else None, round(balance, 2),
                *extra, drill=("voucher", vid))
    rep.add("", "", "Closing balance", round(debit, 2), round(credit, 2), round(balance, 2), *([round(fc, 2)] if cur else []),
            style="total")
    return rep


def voucher_detail(vid):
    date, vtype, ref, narration = q("SELECT date,type,ref,narration FROM vouchers WHERE id=?", vid)[0]
    out = []
    lines = q("""SELECT l.id,l.name,e.amount FROM entries e JOIN ledgers l ON l.id=e.ledger_id WHERE e.voucher_id=? ORDER BY e.id""", vid)
    if lines:
        rep = Report(f"{vtype} {ref}", f"{_date(date)}{' · ' + narration if narration else ''}", ["Ledger", "Debit", "Credit"])
        for lid, name, amount in lines:
            rep.add(name, amount if amount > 0 else None, -amount if amount < 0 else None, drill=("ledger", lid))
        rep.add("Total", round(sum(a for *_, a in lines if a > 0), 2), round(-sum(a for *_, a in lines if a < 0), 2), style="total")
        out.append(rep)
    moves = q("""SELECT s.name,g.name,b.name,m.qty,m.rate*(1-COALESCE(m.discount,0)/100.0) FROM stock_moves m
                 JOIN stock_items s ON s.id=m.item_id LEFT JOIN godowns g ON g.id=m.godown_id LEFT JOIN batches b ON b.id=m.batch_id
                 WHERE m.voucher_id=? ORDER BY m.id""", vid)
    if moves:
        rep = Report(f"Stock in {vtype} {ref}", _date(date), ["Item", "Godown", "Batch", "Quantity", "Rate"],
                     ["text", "text", "text", "qty", "money"])
        for item, godown, batch, qty, rate in moves:
            rep.add(item, godown or "", batch or "", qty, rate)
        out.append(rep)
    return out or [Report(f"{vtype} {ref}", _date(date), ["Particulars"], note="This voucher has no lines")]


def stock_values(when):
    """Item quantities and values: `when` is 'opening' for opening stock, a date, or None for the latest."""
    if when == "opening":
        rep = Report("Opening stock", "Opening balances of stock items", ["Item", "Quantity", "Value"], ["text", "qty", "money"])
        for name, qty, rate in q("SELECT name,opening_qty,opening_rate FROM stock_items WHERE opening_qty<>0 ORDER BY name"):
            rep.add(name, qty, round(qty * rate, 2))
    else:
        totals = costing(when)[0]
        rep = Report("Stock", as_at(when), ["Item", "Quantity", "Value"], ["text", "qty", "money"])
        for iid, name in q("SELECT id,name FROM stock_items ORDER BY name"):
            qty, value = totals[iid]
            if qty or value:
                rep.add(name, qty, value)
    rep.add("Total", None, round(sum(r.cells[2] for r in rep.rows), 2), style="total")
    return rep


def drill(target, since=None, upto=None):
    """The reports behind a clickable row."""
    kind, arg = target
    if kind == "group":
        return [group_summary(since, upto, tuple(arg))]
    if kind == "ledger":
        return [ledger_vouchers(arg, since, upto)]
    if kind == "voucher":
        return voucher_detail(arg)
    if kind == "stock":
        return [stock_values(arg)]
    if arg == "pnl":
        return [profit_and_loss(since, upto)]
    return [working_capital(since, upto)]


def all_reports(since=None, upto=None):
    return [trial_balance(upto), group_summary(since, upto), profit_and_loss(since, upto), balance_sheet(upto),
            cash_flow(since, upto), *fund_flow(since, upto), ratios(since, upto)]


# ---------------------------------------------------------------- dashboard figures

def months(since, upto):
    first = since or q("SELECT MIN(date) FROM vouchers")[0][0]
    last = upto or today()
    if not first or first > last:
        return []
    d, end, out = dt.date.fromisoformat(first).replace(day=1), dt.date.fromisoformat(last), []
    while d <= end:
        out.append(d.strftime("%Y-%m"))
        d = (d + dt.timedelta(days=32)).replace(day=1)
    return out[-24:]


def monthly(since=None, upto=None):
    """[(month, sales, purchases, expenses, cash and bank at month end)] for up to the last 24 months."""
    ms = months(since, upto)
    if not ms:
        return []
    start = max(since or "", f"{ms[0]}-01")
    by = defaultdict(float)
    for month, grp, amount in q("""SELECT substr(p.date,1,7),l.grp,SUM(p.amount) FROM posted p JOIN ledgers l ON l.id=p.ledger_id
                                   WHERE p.date>=?1 AND (?2 IS NULL OR p.date<=?2) GROUP BY 1,2""", start, upto):
        by[(month, grp)] = amount
    cash = sum(x[3] for x in balances(day_before(start)) if x[2] in CASH_BANK)
    out = []
    for m in ms:
        cash += sum(by[(m, g)] for g in CASH_BANK)
        out.append((m, round(-by[(m, "Sales Accounts")], 2), round(by[(m, "Purchase Accounts")], 2),
                    round(sum(by[(m, g)] for g in EXPENSES), 2), round(cash, 2)))
    return out


def key_figures(since=None, upto=None):
    t = trading(since, upto)
    return {"sales": round(sum(v for _, v in t["sales"]), 2), "gross": t["gross"], "net": t["net"],
            "cash": round(sum(x[3] for x in balances(upto) if x[2] in CASH_BANK), 2)}


def expense_breakdown(since=None, upto=None, top=7):
    """[(ledger id or None, name, amount)] for the biggest expenses in the period, the rest as Others."""
    rows = sorted(((x[0], x[1], round(x[3], 2)) for x in balances(upto, since) if x[2] in EXPENSES and x[3] > 0), key=lambda r: -r[2])
    if len(rows) > top + 1:
        rows = rows[:top] + [(None, "Others", round(sum(r[2] for r in rows[top:]), 2))]
    return rows


def top_customers(since=None, upto=None, n=5):
    """[(ledger id, name, amount invoiced)] for the customers with the most sales in the period."""
    return q("""SELECT l.id,l.name,ROUND(SUM(p.amount),2) FROM posted p JOIN ledgers l ON l.id=p.ledger_id
                JOIN vouchers v ON v.id=p.voucher_id
                WHERE l.grp='Sundry Debtors' AND v.type='Sales' AND p.amount>0
                      AND (?1 IS NULL OR p.date>=?1) AND (?2 IS NULL OR p.date<=?2)
                GROUP BY l.id ORDER BY 3 DESC LIMIT ?3""", since, upto, n)


def receivable_ageing(upto=None):
    """[(bucket, amount)] of what customers owe, by days past due, with unallocated amounts as On account."""
    rows = bills.ageing("Sundry Debtors", upto)
    totals = [round(sum(r[2][i] for r in rows), 2) for i in range(len(bills.BUCKETS))]
    return list(zip(bills.BUCKETS, totals)) + [("On account", round(sum(r[3] for r in rows), 2))]
