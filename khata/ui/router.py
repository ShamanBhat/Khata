from dataclasses import dataclass
from typing import Callable

from nicegui import app

# Sidebar sections, in order. Screens appear in the order their modules register them.
SECTIONS = ("Home", "Transactions", "Books", "Tax", "Insights", "Setup")


@dataclass
class Screen:
    name: str
    icon: str
    section: str
    blurb: str
    render: Callable


REGISTRY = {}

# Things to do, by label: the screen that does it and its arguments. Used by Jump to and the Overview.
SHORTCUTS = {
    "New receipt": ("Vouchers", {"vtype": "Receipt"}),
    "New payment": ("Vouchers", {"vtype": "Payment"}),
    "New sales invoice": ("Vouchers", {"vtype": "Sales"}),
    "New purchase bill": ("Vouchers", {"vtype": "Purchase"}),
    "New journal": ("Vouchers", {"vtype": "Journal"}),
    "New contra": ("Vouchers", {"vtype": "Contra"}),
    "New sales order": ("Orders", {"tab": "Sales orders", "new": True}),
    "New purchase order": ("Orders", {"tab": "Purchase orders", "new": True}),
    "New delivery note": ("Orders", {"tab": "Delivery notes", "new": True}),
    "New ledger": ("Ledgers", {"new": True}),
    "New stock item": ("Stock", {"new": True}),
    "Reconcile bank": ("Banking", {}),
    "Post-dated cheques": ("Banking", {"tab": "Post-dated cheques"}),
    "Run payroll": ("Payroll", {}),
    "GST returns": ("GST", {}),
    "Pay TDS/TCS": ("TDS/TCS", {"tab": "Challans"}),
    "Financial statements": ("Reports", {"tab": "Profit & loss"}),
}


def state():
    """Per-browser-tab UI state, so concurrent clients don't share widgets."""
    return app.storage.client


def page(name, icon, section, blurb):
    def deco(fn):
        REGISTRY[name] = Screen(name, icon, section, blurb, fn)
        return fn
    return deco


def navigate(name, **kwargs):
    s = state()
    s["current"], s["args"] = name, kwargs
    s["main"].clear()
    with s["main"]:
        REGISTRY[name].render(**kwargs)
    for n, btn in s["nav"].items():
        btn.classes(add="k-active") if n == name else btn.classes(remove="k-active")
    if "crumb" in s:
        s["crumb"].set_text(f"{REGISTRY[name].section} / {name}")


def reload():
    """Draw the current screen again with the same arguments."""
    navigate(state()["current"], **state()["args"])
