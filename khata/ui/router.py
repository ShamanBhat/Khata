REGISTRY = {}
state = {"main": None, "nav": {}}


def page(name, icon):
    def deco(fn):
        REGISTRY[name] = (icon, fn)
        return fn
    return deco


def navigate(name):
    state["main"].clear()
    with state["main"]:
        REGISTRY[name][1]()
    for n, btn in state["nav"].items():
        btn.classes(add="k-active") if n == name else btn.classes(remove="k-active")
