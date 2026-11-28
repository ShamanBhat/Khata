from nicegui import ui

from . import db
from .ui.shell import build


@ui.page("/")
def index():
    build()


def main():
    db.init()
    ui.run(title="Khata", reload=False)
