from nicegui import ui

from khata import db
from khata.ui.shell import build


@ui.page("/")
def index():
    build()


if __name__ in {"__main__", "__mp_main__"}:
    db.init()
    ui.run(title="Khata", reload=False)
