from nicegui import ui

from . import theme
from .components import primary, secondary
from .router import reload


def build():
    """Create the appearance dialog once per client and return an `open` callable."""
    box = {}

    def apply(**changes):
        theme.set_theme(**changes)
        sync()

    def choose(name):
        bg, accent = theme.PRESETS[name]
        apply(name=name, bg=bg, accent=accent)

    def custom():
        bg, accent = box["bg"].value, box["accent"].value
        t = theme.stored()
        if theme.is_hex(bg) and theme.is_hex(accent) and (bg, accent) != (t["bg"], t["accent"]):
            apply(name="Custom", bg=bg, accent=accent)

    def mode(e):
        if (e.value == "Dark") != theme.is_dark(theme.stored()["bg"]):
            theme.toggle_mode()
            sync()

    def sync():
        """Bring the inputs in line with the saved theme and redraw the swatches and preview."""
        t = theme.stored()
        box["busy"] = True
        box["bg"].value, box["accent"].value = t["bg"], t["accent"]
        box["mode"].value = "Dark" if theme.is_dark(t["bg"]) else "Light"
        box["harmony"].value, box["density"].value = t["harmony"], t["density"]
        box["busy"] = False
        swatches.refresh()
        preview.refresh()

    def guarded(fn):
        """Ignore change events caused by sync() itself."""
        def handler(e):
            if not box.get("busy"):
                fn(e)
        return handler

    def reset():
        bg, accent = theme.PRESETS[theme.DEFAULT]
        apply(name=theme.DEFAULT, bg=bg, accent=accent, harmony=theme.DEFAULT_HARMONY, density="Comfortable")

    @ui.refreshable
    def swatches():
        picked = theme.stored()["name"]
        with ui.row().classes("gap-3 w-full"):
            for name, (bg, accent) in theme.PRESETS.items():
                ink = theme.palette(bg, accent)["text"]
                with ui.element("div").classes("k-swatch" + (" k-on" if name == picked else "")) \
                        .style(f"background:{bg};color:{ink}").on("click", lambda n=name: choose(n)):
                    with ui.row().classes("gap-1"):
                        ui.element("div").classes("k-dot").style(f"background:{accent}")
                        ui.element("div").classes("k-dot").style(f"background:{theme.palette(bg, accent)['accent2']}")
                    ui.label(name).classes("font-bold text-sm mt-2")

    @ui.refreshable
    def preview():
        p = theme.current()
        with ui.element("div").classes("k-preview w-full"):
            with ui.row().classes("items-center gap-3 no-wrap"):
                with ui.element("div").classes("k-icon k-tone-acc"):
                    ui.icon("auto_stories")
                with ui.column().classes("gap-0 grow"):
                    ui.label("Sales this month").classes("k-muted text-sm")
                    ui.label("1,24,500.00").classes("text-xl font-bold num")
                ui.label("Receipt #12").classes(theme.chip("Receipt"))
                ui.label("Overdue").classes("k-chip k-tone-neg")
                primary("Save", "check")
            with ui.row().classes("gap-1 pt-3 no-wrap"):
                for color in theme.series_colors(p, 8):
                    ui.element("div").classes("grow").style(f"height:8px;border-radius:99px;background:{color}")

    with ui.dialog() as dlg, ui.card().classes("k-card k-dialog w-[40rem] max-w-full gap-4"):
        with ui.row().classes("w-full items-start no-wrap"):
            with ui.column().classes("gap-0 grow"):
                ui.label("Appearance").classes("text-2xl font-extrabold")
                ui.label("Pick a theme or your own background and accent. Every other colour is worked out from these two.") \
                    .classes("k-muted")
            ui.button(icon="close", on_click=dlg.close).props("flat round dense")
        swatches()
        with ui.row().classes("items-end gap-4 w-full"):
            box["mode"] = ui.toggle(["Light", "Dark"], value="Light", on_change=guarded(mode)).props("no-caps")
            box["bg"] = ui.color_input("Background", value="#ffffff", on_change=guarded(lambda e: custom())).classes("w-40")
            box["accent"] = ui.color_input("Accent", value="#000000", on_change=guarded(lambda e: custom())).classes("w-40")
        with ui.row().classes("items-end gap-4 w-full"):
            box["harmony"] = ui.select(list(theme.HARMONIES), value=theme.DEFAULT_HARMONY, label="Colour harmony",
                                       on_change=guarded(lambda e: apply(harmony=e.value))).classes("w-56")
            box["density"] = ui.toggle(list(theme.DENSITIES), value="Comfortable",
                                       on_change=guarded(lambda e: apply(density=e.value))).props("no-caps")
        ui.label("Preview").classes("k-label")
        preview()
        with ui.row().classes("w-full justify-between"):
            secondary("Reset", "restart_alt", reset)
            primary("Done", on_click=dlg.close)
    # Charts take their colours when drawn, so redraw the screen once the dialog closes.
    dlg.on("hide", reload)

    def open_():
        sync()
        dlg.open()

    return open_
