from nicegui import app

REGISTRY = {}


def state():
    """Per-browser-tab UI state, so concurrent clients don't share widgets."""
    return app.storage.client


def page(name, icon):
    def deco(fn):
        REGISTRY[name] = (icon, fn)
        return fn
    return deco


def navigate(name, **kwargs):
    s = state()
    s["current"], s["args"] = name, kwargs
    s["main"].clear()
    with s["main"]:
        REGISTRY[name][1](**kwargs)
    for n, btn in s["nav"].items():
        btn.classes(add="k-active") if n == name else btn.classes(remove="k-active")
