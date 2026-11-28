from nicegui import ui

from ..components import header, voucher_list
from ..router import page


@page("Day book", "menu_book")
def daybook():
    header("Day book", "Every voucher, newest first")
    with ui.card().classes("k-card w-full"):
        voucher_list()
