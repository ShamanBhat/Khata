# Khata Architecture

Khata is a single-process Python app. NiceGUI serves the UI, and a local SQLite file stores the data. For how to use the app, see the [user guide](USER_GUIDE.md).

## Layers

```mermaid
flowchart TD
    app[khata/app.py] --> shell[ui/shell.py]
    shell --> router[ui/router.py]
    router --> pages[ui/pages/*]
    pages --> components[ui/components.py]
    pages --> accounting[accounting.py]
    pages --> inventory[inventory.py]
    pages --> salary[salary.py]
    salary --> accounting
    accounting --> inventory
    accounting --> db[db.py]
    inventory --> db
    salary --> db
```

The domain modules (`accounting`, `inventory`, `salary`) do not import anything from `ui/`, so they can be tested without NiceGUI.

## Layout

```
khata/__main__.py        python -m khata
khata/app.py             page setup and server start
khata/db.py              schema, seed data, query helpers
khata/accounting.py      balances, vouchers, P&L logic
khata/inventory.py       stock position and valuation
khata/salary.py          salary calculation and postings
khata/ui/theme.py        fonts, colors, CSS
khata/ui/router.py       page registry and navigation
khata/ui/components.py   shared widgets
khata/ui/shell.py        sidebar and layout
khata/ui/pages/          one file per screen
tests/                   unit tests for the domain modules
docs/                    this documentation
```

The outer `Khata` folder is the project root. The inner `khata` folder is the importable Python package.

## Data model

```mermaid
erDiagram
    ledgers ||--o{ entries : has
    vouchers ||--|{ entries : contains
    vouchers ||--o{ stock_moves : moves
    stock_items ||--o{ stock_moves : tracks
    payroll_runs }o--|| vouchers : posted_by
    payroll_runs }o--o| vouchers : paid_by
```

| Table | Purpose |
|---|---|
| `ledgers` | name, group (`grp`) and signed `opening` balance |
| `vouchers` | date, type, per-type number and narration |
| `entries` | one line of a voucher: ledger and signed `amount` |
| `stock_items` | name, unit, opening quantity and rate |
| `stock_moves` | signed quantity and rate; `voucher_id` is set when it comes from a voucher |
| `employees` | salary components, PF flag and TDS % |
| `payroll_runs` | one row per month, with links to the posting and payment vouchers |

**Sign convention:** debit is positive and credit is negative, everywhere. A ledger's closing balance is its opening balance plus the sum of its entries.

**Groups:** `db.GROUPS` maps each of the 16 account groups to a nature: A (asset), L (liability), I (income) or E (expense). Reports are built from this mapping.

## Domain modules

### accounting.py
- `balances()` returns `(id, name, group, closing)` for every ledger.
- `profit_loss()` returns income, expense and profit. It adds opening stock as an expense and closing stock as income.
- `post_voucher()` is the only write path for transactions. It:
  - checks that debits equal credits;
  - checks that the date is valid;
  - applies the voucher-type rules (Contra uses only cash and bank, Payment and Receipt need a cash or bank ledger);
  - assigns the number as the highest existing number of that type plus 1;
  - writes the voucher, entries and stock moves in one transaction, with rollback on error.
- `ensure_ledger()` creates a ledger on demand and returns its id.

### inventory.py
- `position(item)` returns `(quantity, weighted average rate)`.
- `valuation()` returns `(opening value, closing value)` across all items.

### salary.py
- `compute()` returns gross, PF, TDS and net for one employee.
- `post_run(month)` posts a Journal: debit Salary Expense, credit Salary Payable, PF Payable and TDS Payable. One run is allowed per month.
- `pay_run()` posts a Payment: debit Salary Payable, credit the chosen cash or bank ledger.

### Balance sheet identity
The reports rely on this identity:

$$\text{assets} + \text{closing stock} = \text{liabilities} + \text{profit} + \text{opening stock} + \text{opening difference}$$

The opening difference is the sum of all ledger balances, which is zero when opening balances are consistent.

## UI

- **Router** (`ui/router.py`): `@page(name, icon)` adds a screen function to `REGISTRY`. `navigate(name)` clears the main column, renders the screen and highlights the nav button. Navigation happens inside one page and does not change the URL.
- **Shell** (`ui/shell.py`): builds the sidebar from `REGISTRY`, creates the main column and opens Overview.
- **State**: the sidebar buttons and main column are stored in `app.storage.client`, so each browser tab has its own.
- **Components** (`ui/components.py`): `header`, `stat`, `table`, `voucher_list` and `delete_voucher`.
- **Theme** (`ui/theme.py`): `palette(bg, accent)` derives every color from a background and an accent (split-complement and triad hues, a contrast-checked accent, light or dark mode from background luminance). The result is written as CSS variables on `body`, so a theme change applies live. The choice is saved in `app.storage.general`.
- **Appearance** (`ui/appearance.py`): dialog with preset themes and custom background and accent pickers, opened from the sidebar.

## Configuration

| Setting | Default | Effect |
|---|---|---|
| `KHATA_DB` | `khata.db` in the project root | Path of the SQLite file. Use `:memory:` for tests. |

## Testing

```
python -m unittest discover -s tests -t .
```

Tests set `KHATA_DB=:memory:` and cover voucher validation and numbering, the balance sheet identity, and salary posting. They do not need NiceGUI.

## Adding a screen

1. Create a file in `khata/ui/pages/`.
2. Decorate a function with `@page("Name", "material_icon")`.
3. Import the module in `khata/ui/pages/__init__.py`.

The sidebar picks it up automatically.

## Known limitations

- Single user and single company, with one shared SQLite connection.
- Voucher types are only partly enforced. Journal, Sales and Purchase have no ledger rules.
- Only the employee's PF share is modelled, with no employer contribution.
- Stock movements entered on the Stock page have no accounting entry.
