# Khata

Double-entry accounting with a modern UI. Python, NiceGUI, SQLite.

```
pip install -r requirements.txt
python main.py        # http://localhost:8080
```

```
main.py                  entry point
khata/db.py              schema, seed data, query helpers
khata/accounting.py      balances, formatting, P&L logic
khata/ui/theme.py        fonts, colors, CSS
khata/ui/router.py       page registry and navigation
khata/ui/components.py   shared widgets
khata/ui/shell.py        sidebar and layout
khata/ui/pages/          one file per screen
```
Add a screen: create a file in `pages/`, decorate with `@page(name, icon)`, import it in `pages/__init__.py`.
