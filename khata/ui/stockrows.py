from nicegui import ui

from .. import inventory as inv
from ..db import q
from ..inventory import Move


def new_row(**values):
    return {"item": None, "godown": None, "batch": "", "expiry": "", "qty": None, "rate": None, "discount": None,
            "order_line": None, **values}


def lookups():
    """({item name: (id, tracks batches)}, {godown name: id}) with the main godown first."""
    return ({n: (i, b) for i, n, b in q("SELECT id,name,batches FROM stock_items ORDER BY name")},
            {n: g for g, n in inv.godowns()})


def from_moves(moves):
    items, godowns = lookups()
    item_names = {v[0]: k for k, v in items.items()}
    godown_names = {v: k for k, v in godowns.items()}
    return [new_row(item=item_names[m.item], godown=godown_names.get(m.godown), batch=m.batch or "", qty=abs(m.qty), rate=m.rate,
                    discount=m.discount or None, order_line=m.order_line) for m in moves]


def to_moves(rows, sign):
    """Moves for filled-in rows; `sign` is 1 for stock coming in and -1 for going out."""
    items, godowns = lookups()
    return [Move(items[r["item"]][0], sign * r["qty"], r["rate"] or 0, godowns.get(r["godown"]), r["batch"] or None,
                 r["expiry"] or None, r["discount"] or 0, r["order_line"]) for r in rows if r["item"] and r["qty"]]


def value(rows):
    return round(sum((r["qty"] or 0) * (r["rate"] or 0) * (1 - (r["discount"] or 0) / 100) for r in rows), 2)


def stock_rows(rows, inward, price=None, on_change=None, vid=None):
    """Editable stock rows. `inward()` says whether stock comes in, which asks for a new batch's name and expiry,
    or goes out, which offers the batches in stock. `price(item_id)` may return a (rate, discount) to fill in."""
    items, godowns = lookups()
    main = next(iter(godowns))

    def changed():
        if on_change:
            on_change()

    def item_changed(row, name):
        row.update(item=name, batch="", expiry="")
        found = price(items[name][0]) if price and name else None
        if found:
            row["rate"], row["discount"] = found
        render.refresh()
        changed()

    @ui.refreshable
    def render():
        for row in rows:
            row["godown"] = row["godown"] or main
            info = items.get(row["item"])
            with ui.row().classes("items-center gap-3"):
                ui.select(list(items), label="Item", with_input=True, value=row["item"],
                          on_change=lambda e, r=row: item_changed(r, e.value)).props("outlined dense").classes("w-56")
                if len(godowns) > 1:
                    ui.select(list(godowns), label="Godown", value=row["godown"],
                              on_change=lambda e, r=row: (r.update(godown=e.value, batch=""), render.refresh())) \
                        .props("outlined dense").classes("w-40")
                if info and info[1]:
                    if inward():
                        ui.input("Batch").bind_value(row, "batch").props("outlined dense").classes("w-32")
                        ui.input("Expiry").bind_value(row, "expiry").props("type=date outlined dense").classes("w-40")
                    else:
                        opts = {"": "Earliest expiry first"}
                        for name, expiry, qty in inv.batch_options(info[0], godowns[row["godown"]], vid):
                            opts[name] = f"{name} · {'expires ' + expiry if expiry else 'no expiry'} · {qty:g} left"
                        opts.setdefault(row["batch"], row["batch"])
                        ui.select(opts, label="Batch").bind_value(row, "batch").props("outlined dense").classes("w-64")
                ui.number("Quantity", min=0, value=row["qty"], on_change=changed).bind_value(row, "qty") \
                    .props("outlined dense").classes("w-28")
                ui.number("Rate", min=0, value=row["rate"], on_change=changed).bind_value(row, "rate").props("outlined dense").classes("w-28")
                ui.number("Disc %", min=0, max=100, value=row["discount"], on_change=changed).bind_value(row, "discount") \
                    .props("outlined dense").classes("w-24")
                ui.button(icon="close", on_click=lambda r=row: (rows.remove(r), render.refresh(), changed())).props("flat round dense")
        ui.button("Add item", icon="add", on_click=lambda: (rows.append(new_row()), render.refresh())).props("flat no-caps")

    render()
    return render
