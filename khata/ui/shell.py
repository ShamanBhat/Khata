from nicegui import ui

from . import theme
from .router import REGISTRY, navigate, state
from . import pages  # noqa: F401  (registers screens)


def build():
    theme.apply()
    with ui.left_drawer(fixed=True, bordered=False).props("width=250").classes("k-side p-5"):
        with ui.row().classes("items-center gap-3 pb-6"):
            ui.icon("auto_stories").classes("text-3xl text-teal-300")
            ui.label("Khata").classes("text-2xl font-extrabold")
        nav = state()["nav"] = {}
        for name, (icon, _) in REGISTRY.items():
            nav[name] = ui.button(name, icon=icon, on_click=lambda n=name: navigate(n)) \
                .props("flat no-caps align=left").classes("k-nav w-full mb-1")
    state()["main"] = ui.column().classes("w-full max-w-6xl mx-auto p-8 gap-6")
    navigate("Overview")
