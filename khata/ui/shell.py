import datetime as dt

from nicegui import ui

from .. import gst
from . import appearance, components, theme
from .components import icon_button, primary
from .router import REGISTRY, SECTIONS, SHORTCUTS, navigate, reload, state
from . import pages  # noqa: F401  (registers screens)


def jump_dialog():
    """A searchable list of every screen and common task. Returns an `open` callable."""
    targets = {**{name: (name, {}) for name in REGISTRY}, **SHORTCUTS}

    def go(e):
        if not e.value:
            return
        name, args = targets[e.value]
        dlg.close()
        pick.value = None
        navigate(name, **args)

    with ui.dialog().props("position=top") as dlg, ui.card().classes("k-card w-[36rem] max-w-full gap-2 mt-16"):
        ui.label("Jump to").classes("k-label")
        pick = ui.select(list(targets), label="Screen or task", with_input=True, on_change=go).props("autofocus").classes("w-full")
        ui.label("Type to filter, then press Enter. Open this from anywhere with / or Ctrl+K.").classes("k-muted text-sm")
    return dlg.open


def build():
    components.setup()
    theme.apply()
    s = state()
    open_appearance = appearance.build()
    open_jump = jump_dialog()

    with ui.left_drawer(fixed=True, bordered=False).props("width=252 breakpoint=1024").classes("k-side p-4") as drawer:
        with ui.column().classes("w-full no-wrap gap-0").style("min-height:calc(100vh - 32px)"):
            with ui.row().classes("items-center gap-3 pb-3 pl-1 no-wrap"):
                with ui.element("div").classes("k-logo"):
                    ui.icon("auto_stories").classes("text-2xl")
                with ui.column().classes("gap-0 min-w-0"):
                    ui.label("Khata").classes("text-2xl font-extrabold leading-none")
                    ui.label(gst.company()["name"] or "Double-entry books").classes("k-muted text-xs ellipsis")
            nav = s["nav"] = {}
            for section in SECTIONS:
                screens = [sc for sc in REGISTRY.values() if sc.section == section]
                if screens and section != "Home":
                    ui.label(section).classes("k-nav-section")
                for sc in screens:
                    nav[sc.name] = ui.button(sc.name, icon=sc.icon, color=None, on_click=lambda n=sc.name: navigate(n)) \
                        .props("flat no-caps align=left").classes("k-nav w-full")
            ui.space()
            ui.button("Appearance", icon="palette", color=None, on_click=open_appearance) \
                .props("flat no-caps align=left").classes("k-nav w-full mt-4")

    with ui.column().classes("w-full max-w-6xl mx-auto px-4 md:px-8 pb-12 gap-0"):
        with ui.row().classes("k-top w-full items-center gap-3 no-wrap py-3 sticky top-0 z-10"):
            icon_button("menu", drawer.toggle, "Menu").classes("lt-md")
            s["crumb"] = ui.label().classes("k-crumb")
            ui.space()
            with ui.row().classes("k-search items-center gap-2 no-wrap gt-xs").on("click", open_jump):
                ui.icon("search")
                ui.label("Jump to…").classes("grow")
                ui.label("/").classes("k-kbd")
            ui.label(dt.date.today().strftime("%a, %d %b %Y")).classes("k-chip k-pill k-still gt-sm")
            icon_button("contrast", lambda: (theme.toggle_mode(), reload()), "Light or dark")
            primary("New voucher", "add", lambda: navigate("Vouchers")).classes("gt-xs")
        s["main"] = ui.column().classes("k-page w-full pt-2")

    def keys(e):
        if e.action.keydown and not e.action.repeat and (e.key == "/" or (e.key == "k" and (e.modifiers.ctrl or e.modifiers.meta))):
            open_jump()

    ui.keyboard(on_key=keys)
    navigate("Overview")
