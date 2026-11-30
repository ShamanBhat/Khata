from nicegui import ui

from . import appearance, theme
from .router import REGISTRY, navigate, state
from . import pages  # noqa: F401  (registers screens)


def build():
    theme.apply()
    with ui.left_drawer(fixed=True, bordered=False).props("width=250").classes("k-side p-5"):
        with ui.column().classes("w-full no-wrap justify-between gap-0").style("min-height:calc(100vh - 40px)"):
            with ui.column().classes("w-full gap-0"):
                with ui.row().classes("items-center gap-3 pb-8 pl-1"):
                    with ui.element("div").classes("k-logo"):
                        ui.icon("auto_stories").classes("text-2xl")
                    ui.label("Khata").classes("text-2xl font-extrabold")
                nav = state()["nav"] = {}
                for name, (icon, _) in REGISTRY.items():
                    nav[name] = ui.button(name, icon=icon, color=None, on_click=lambda n=name: navigate(n)) \
                        .props("flat no-caps align=left").classes("k-nav w-full mb-1")
            footer = ui.button("Appearance", icon="palette", color=None).props("flat no-caps align=left") \
                .classes("k-nav w-full")
    footer.on_click(appearance.build())
    state()["main"] = ui.column().classes("k-page w-full max-w-6xl mx-auto p-8 gap-6")
    navigate("Overview")
