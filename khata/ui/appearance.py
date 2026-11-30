from nicegui import ui

from . import theme
from .router import navigate, state


def build():
    """Create the appearance dialog once per client and return an `open` callable."""
    box = {}

    def choose(name):
        bg, accent = theme.PRESETS[name]
        theme.set_theme(name, bg, accent)
        box["bg"].value, box["accent"].value = bg, accent
        refresh()

    def custom(_=None):
        bg, accent = box["bg"].value, box["accent"].value
        t = theme.stored()
        if not (theme.is_hex(bg) and theme.is_hex(accent)) or (bg, accent) == (t["bg"], t["accent"]):
            return
        theme.set_theme("Custom", bg, accent)
        refresh()

    @ui.refreshable
    def swatches():
        picked = theme.stored()["name"]
        with ui.row().classes("gap-3 w-full"):
            for name, (bg, accent) in theme.PRESETS.items():
                ink = theme.palette(bg, accent)["text"]
                with ui.element("div").classes("k-swatch" + (" k-on" if name == picked else "")) \
                        .style(f"background:{bg};color:{ink}").on("click", lambda n=name: choose(n)):
                    ui.element("div").classes("k-dot").style(f"background:{accent}")
                    ui.label(name).classes("font-bold text-sm mt-2")

    @ui.refreshable
    def preview():
        p = theme.current()
        with ui.row().classes("gap-5 items-center"):
            for label, key in (("Accent", "accent"), ("Complement", "accent2"), ("Triad", "accent3"),
                               ("Surface", "surface"), ("Text", "text")):
                with ui.column().classes("items-center gap-1"):
                    ui.element("div").classes("k-dot").style(f"background:{p[key]};width:30px;height:30px;border:1px solid {p['border']}")
                    ui.label(label).classes("k-muted text-xs")

    def refresh():
        swatches.refresh()
        preview.refresh()

    with ui.dialog() as dlg, ui.card().classes("k-card w-[34rem] max-w-full gap-4"):
        ui.label("Appearance").classes("text-2xl font-extrabold")
        ui.label("Pick a theme, or choose your own background and accent. All other colors are derived from these two.").classes("k-muted")
        swatches()
        ui.separator()
        ui.label("Custom colors").classes("font-bold")
        t = theme.stored()
        with ui.row().classes("gap-4 items-end"):
            box["bg"] = ui.color_input("Background", value=t["bg"], on_change=custom).props("outlined dense").classes("w-44")
            box["accent"] = ui.color_input("Accent", value=t["accent"], on_change=custom).props("outlined dense").classes("w-44")
        ui.label("Derived palette").classes("font-bold")
        preview()
        with ui.row().classes("w-full justify-between"):
            ui.button("Reset", icon="restart_alt", on_click=lambda: choose(theme.DEFAULT)).props("flat no-caps")
            ui.button("Done", on_click=dlg.close).props("unelevated no-caps rounded")
    # Charts take their colors at render time, so redraw the current screen once the dialog closes.
    dlg.on("hide", lambda: navigate(state()["current"], **state()["args"]))

    def open_():
        t = theme.stored()
        box["bg"].value, box["accent"].value = t["bg"], t["accent"]
        refresh()
        dlg.open()

    return open_
