"""Reports on screen: statement rows that drill down, and Excel and PDF export."""
import re

from nicegui import ui

from .. import accounting as acc, export, gst, reports as rpt
from .components import EDITORS, delete_voucher, dialog, download, secondary
from .router import navigate


def save(reports, name, kind):
    """Download reports as an Excel workbook or a PDF."""
    filename = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower() or "report"
    if kind == "xlsx":
        download(export.xlsx(reports), f"{filename}.xlsx")
    else:
        download(export.pdf(reports, gst.company()["name"] or "Khata"), f"{filename}.pdf")


def export_menu(make, name, label="Export"):
    """An Export button whose menu builds the reports only when chosen."""
    with secondary(label, "download"):
        with ui.menu():
            ui.menu_item("Excel workbook", on_click=lambda: save(make(), name, "xlsx"))
            ui.menu_item("PDF", on_click=lambda: save(make(), name, "pdf"))


def _cells(rep, values, drillable=False):
    for i, (value, kind) in enumerate(zip(values, rep.kinds)):
        label = ui.label(rpt.fmt(value, kind))
        if i == rep.grow:
            label.classes("grow min-w-0 ellipsis")
        elif rep.widths and rep.widths[i]:
            label.classes("shrink-0").style(f"width:{rep.widths[i] * 1.25:.0f}px")
        else:
            label.classes("w-36 shrink-0" if kind != "text" else "w-28 shrink-0")
        if kind != "text":
            label.classes("text-right num")
    if drillable:
        ui.icon("chevron_right").classes("k-go w-5 shrink-0")
    else:
        ui.element("div").classes("w-5 shrink-0")


def render(rep, on_drill=None, titled=True):
    """A report as statement rows; rows with a drill target are clickable when `on_drill` is given."""
    with ui.column().classes("w-full gap-0"):
        if titled:
            ui.label(rep.title).classes("text-xl font-bold")
            ui.label(rep.subtitle).classes("k-muted text-sm mb-2")
        if len(rep.columns) > 2:
            with ui.row().classes("k-stmt k-stmt-cols w-full items-center no-wrap gap-3"):
                _cells(rep, rep.columns)
        for row in rep.rows:
            line = ui.row().classes(f"k-stmt k-stmt-{row.style} w-full items-center no-wrap gap-3") \
                .style(f"padding-left:{14 + 24 * row.level}px")
            drillable = bool(on_drill and row.drill)
            if drillable:
                line.classes("k-drill").on("click", lambda t=row.drill: on_drill(t))
            with line:
                _cells(rep, row.cells, drillable)
        if rep.note:
            ui.label(rep.note).classes("k-muted text-sm mt-2")


def drill_dialog(target, since=None, upto=None):
    """What makes up a figure; rows inside drill further, down to single vouchers that can be edited or deleted."""
    reps = rpt.drill(target, since, upto)
    with dialog(reps[0].title, reps[0].subtitle, "64rem") as dlg:
        with dlg.actions:
            if target[0] == "voucher":
                vid, vtype = target[1], acc.voucher_info(target[1])["type"]
                if vtype in EDITORS:
                    secondary("Edit", "edit", lambda: navigate(EDITORS[vtype], vid=vid))
                secondary("Delete", "delete_outline", lambda: delete_voucher(vid)).props("color=negative")
            export_menu(lambda: reps, reps[0].title)
        for i, rep in enumerate(reps):
            render(rep, lambda t: drill_dialog(t, since, upto), titled=i > 0)


def open_voucher(vid):
    drill_dialog(("voucher", vid))
