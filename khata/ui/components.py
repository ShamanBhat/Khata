import datetime as dt

from nicegui import ui

from .. import accounting as acc
from ..accounting import money
from ..db import q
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
    return ui.table(columns=cols, rows=rows, row_key="_k", pagination=0).props("flat").classes("k-table w-full")


def delete_voucher(vid):
    try:
        acc.delete_voucher(vid)
    except ValueError as e:
        return ui.notify(str(e), type="negative")
    ui.notify("Voucher deleted")
    navigate("Day book")


def voucher_list(limit=300, deletable=True):
    rows = q("""SELECT v.id,v.date,v.type,v.ref,v.narration,v.pdc AND v.date>date('now','localtime'),
                (SELECT SUM(amount) FROM entries WHERE voucher_id=v.id AND amount>0)
                FROM vouchers v ORDER BY v.date DESC, v.id DESC LIMIT ?""", limit)
    if not rows:
        ui.label("Nothing here yet. Record your first voucher to see it listed.").classes("k-muted")
    for vid, date, typ, ref, narr, pending, total in rows:
        with ui.row().classes("k-row w-full items-center no-wrap gap-4"):
            ui.label(date).classes("w-24 k-muted num")
            ui.label(f"{typ} {ref}").classes(f"k-chip k-{typ}")
            if pending:
                ui.label("Post-dated").classes("k-chip k-tone-acc")
            ui.label(narr or "").classes("grow")
            ui.label(money(total or 0)).classes("w-32 text-right font-semibold num")
            if deletable:
                ui.button(icon="edit", on_click=lambda v=vid: navigate("Vouchers", vid=v)).props("flat round dense")
                ui.button(icon="delete_outline", on_click=lambda v=vid: delete_voucher(v)).props("flat round dense color=negative")
