import datetime as dt

from nicegui import ui

from ..accounting import money
from ..db import q, conn
from .router import navigate


def header(title, subtitle=""):
    with ui.row().classes("w-full items-end justify-between"):
        with ui.column().classes("gap-0"):
            ui.label(title).classes("text-4xl font-extrabold k-title")
            if subtitle:
                ui.label(subtitle).classes("k-muted")
        ui.label(dt.date.today().strftime("%d %b %Y")).classes("k-chip k-pill")


def stat(title, value, icon, tone):
    """tone: 'pos', 'neg' or 'acc'."""
    with ui.card().classes("k-card k-stat gap-3 min-w-[220px] grow"):
        with ui.element("div").classes(f"k-icon k-tone-{tone}"):
            ui.icon(icon).classes("text-xl")
        ui.label(title).classes("k-muted text-sm")
        ui.label(money(value)).classes("text-2xl font-bold num")


def table(columns, rows):
    cols = [{"name": c, "label": c, "field": c, "align": "left" if i == 0 else "right"} for i, c in enumerate(columns)]
    rows = [{**r, "_k": i} for i, r in enumerate(rows)]
    ui.table(columns=cols, rows=rows, row_key="_k", pagination=0).props("flat").classes("k-table w-full")


def delete_voucher(vid):
    # A payroll posting voucher takes its payment voucher with it, so Salary Payable stays consistent.
    vids = [vid] + [r[0] for r in q("SELECT paid_voucher_id FROM payroll_runs WHERE voucher_id=? AND paid_voucher_id IS NOT NULL", vid)]
    for v in vids:
        conn.execute("DELETE FROM entries WHERE voucher_id=?", (v,))
        conn.execute("DELETE FROM stock_moves WHERE voucher_id=?", (v,))
        conn.execute("DELETE FROM payroll_runs WHERE voucher_id=?", (v,))
        conn.execute("UPDATE payroll_runs SET paid_voucher_id=NULL WHERE paid_voucher_id=?", (v,))
        conn.execute("DELETE FROM vouchers WHERE id=?", (v,))
    conn.commit()
    ui.notify("Voucher deleted")
    navigate("Day book")


def voucher_list(limit=300, deletable=True):
    rows = q("""SELECT v.id,v.date,v.type,v.number,v.narration,
                (SELECT SUM(amount) FROM entries WHERE voucher_id=v.id AND amount>0)
                FROM vouchers v ORDER BY v.date DESC, v.id DESC LIMIT ?""", limit)
    if not rows:
        ui.label("Nothing here yet. Record your first voucher to see it listed.").classes("k-muted")
    for vid, date, typ, num, narr, total in rows:
        with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
            ui.label(date).classes("w-24 k-muted num")
            ui.label(f"{typ} #{num}").classes(f"k-chip k-{typ}")
            ui.label(narr or "").classes("grow")
            ui.label(money(total or 0)).classes("w-32 text-right font-semibold num")
            if deletable:
                ui.button(icon="delete_outline", on_click=lambda v=vid: delete_voucher(v)).props("flat round dense color=negative")
