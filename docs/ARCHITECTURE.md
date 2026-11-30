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
    pages --> banking[banking.py]
    pages --> bills[bills.py]
    pages --> costing[costing.py]
    salary --> accounting
    banking --> accounting
    bills --> accounting
    costing --> accounting
    accounting --> inventory
    accounting --> db[db.py]
    inventory --> db
    salary --> db
```

The domain modules (`accounting`, `inventory`, `salary`, `banking`, `bills`, `costing`) do not import anything from `ui/`, so they can be tested without NiceGUI.

## Layout

```
khata/__main__.py        python -m khata
khata/app.py             page setup and server start
khata/db.py              schema, migrations, seed data, query and settings helpers
khata/accounting.py      vouchers, balances, trading and P&L, series, period lock, currencies
khata/inventory.py       stock position, valuation and cost of sales
khata/salary.py          salary calculation and postings
khata/banking.py         bank reconciliation and post-dated cheques
khata/bills.py           open bills and outstanding ageing
khata/costing.py         cost centres and budgets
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
    series ||--o{ vouchers : numbers
    entries ||--o{ bill_allocs : settles
    entries ||--o{ cost_allocs : splits
    cost_centres ||--o{ cost_allocs : receives
    budgets ||--|{ budget_lines : contains
```

| Table | Purpose |
|---|---|
| `ledgers` | name, group (`grp`), signed `opening` balance, `billwise` flag, `credit_days`, optional foreign `currency` with `opening_fc` |
| `vouchers` | date, type, `series_id`, number within the series, rendered `ref`, narration and `pdc` (post-dated) flag |
| `entries` | one line of a voucher: ledger and signed base `amount`; optional `currency`, `fc_amount` and `rate`; cheque `instrument` and reconciled `bank_date` |
| `series` | voucher number series per type: prefix, suffix, digits and first number |
| `bill_allocs` | part of an entry allocated to a bill: `new` creates the bill, `agst` settles it; signed `amount`, `due_date` for new bills |
| `cost_centres` / `cost_allocs` | cost centres and the signed split of income and expense entries across them |
| `budgets` / `budget_lines` | budget period, and a target per ledger, optionally per cost centre |
| `currencies` | foreign currencies and their default rate in base currency |
| `settings` | key-value store: `lock_date`, `base_currency` |
| `stock_items` | name, unit, opening quantity and rate |
| `stock_moves` | signed quantity and rate; `voucher_id` is set when it comes from a voucher |
| `employees` | salary components, PF flag and TDS % |
| `payroll_runs` | one row per month, with links to the posting and payment vouchers |

**Sign convention:** debit is positive and credit is negative, everywhere. Allocations carry the same sign as their entry. A ledger's closing balance is its opening balance plus the sum of its posted entries.

**Posted entries:** the `posted` view is `entries` plus the voucher date, without post-dated vouchers whose date is still in the future. Every balance and report reads from `posted`, so a post-dated cheque counts automatically once its date arrives.

**Migrations:** `db.init()` adds any missing columns listed in `db.COLUMNS`, gives every voucher type a `Default` series with prefix `#`, and fills `series_id` and `ref` on older vouchers. Ledgers in Sundry Debtors and Sundry Creditors get bill-by-bill tracking when the column is first added.

**Groups:** `db.GROUPS` maps each of the 16 account groups to a nature: A (asset), L (liability), I (income) or E (expense). Reports are built from this mapping.

## Domain modules

### accounting.py
- `balances(upto, since)` returns `(id, name, group, amount)` for every ledger: closing balance as at `upto`, or only the movement from `since`.
- `profit_loss(b, upto)` returns income, expense and profit. It adds opening stock as an expense and closing stock as income.
- `trading(since, upto)` returns the trading and P&L account for a period: sales, purchases, direct and indirect items, opening and closing stock, cost of goods sold (opening + purchases - closing), gross profit and net profit.
- `post_voucher(date, type, narration, lines, stock, voucher_id, series_id, pdc)` is the only write path for transactions. Lines are `Line` objects or `(ledger_id, amount)` tuples. It:
  - converts foreign currency lines to base (`fc * rate`) and checks that debits equal credits;
  - checks the date, the voucher-type rules (Contra uses only cash and bank, Payment and Receipt need a cash or bank ledger) and the post-dated rules (Payment, Receipt or Contra, future date);
  - refuses dates on or before the lock date, for both the old and new date when editing;
  - checks cost centre splits (income and expense ledgers only, adding up to the line) and bills (bill-by-bill ledgers only, unique new refs, existing refs to settle, not more than the line);
  - checks that no stock item would go below zero;
  - numbers the voucher in its series (highest number plus 1, at least the series' first number), or keeps the number when editing within the same series;
  - when editing, replaces the lines in place and keeps bank dates on lines whose ledger and amount are unchanged;
  - writes everything in one transaction, with rollback on error.
- `delete_voucher()` applies the same lock and stock checks. Payroll vouchers can be deleted but not edited.
- `load_voucher()` returns a voucher's fields, `Line` objects and stock moves for editing.
- `create_ledger()`, `ensure_ledger()`; series helpers `series_for()`, `add_series()`, `delete_series()`; lock helpers `lock_date()`, `set_lock_date()`, `check_open()`.
- Currencies: `save_currency()`, `fc_balance()` and `revalue()`, which posts the exchange difference on a foreign ledger to Exchange Gain/Loss.

### inventory.py
- `position(item, upto, exclude_voucher)` returns `(quantity, weighted average rate)`.
- `valuation(upto)` returns `(opening value, closing value)` across all items.
- `summary()` adds sold quantity, sales value and cost of sales (sold quantity at average cost) per item.

### banking.py
- `summary(bank, upto)` returns the balance as per books, the amount not yet in the bank and the balance as per bank.
- `statement()` lists entries not cleared by `upto`; `reconcile()` sets or clears an entry's bank date.
- `pending_pdcs()` and `clear_pdc()` list post-dated vouchers and bring one into the books today.

### bills.py
- `open_bills()` groups allocations by ledger and ref, with the bill date, due date and pending amount.
- `ageing(group, upto)` buckets pending bills by days past due (not due, 1-30, 31-60, 61-90, over 90). The part of a balance not matched to a bill is shown as on account.

### costing.py
- `summary()` and `breakdown()` give income, expense and net per cost centre for a period.
- `budget_report()` compares each budget line with actuals in the budget period. Variance is favourable when income meets the target or expenses stay within it.

### salary.py
- `compute()` returns gross, PF, TDS and net for one employee.
- `post_run(month)` posts a Journal: debit Salary Expense, credit Salary Payable, PF Payable and TDS Payable. One run is allowed per month.
- `pay_run()` posts a Payment: debit Salary Payable, credit the chosen cash or bank ledger.

### Balance sheet identity
The reports rely on this identity:

$$\text{assets} + \text{closing stock} = \text{liabilities} + \text{profit} + \text{opening stock} + \text{opening difference}$$

The opening difference is the sum of all ledger balances, which is zero when opening balances are consistent.

## UI

- **Router** (`ui/router.py`): `@page(name, icon)` adds a screen function to `REGISTRY`. `navigate(name, **kwargs)` clears the main column, renders the screen with those arguments (for example `navigate("Vouchers", vid=3)` to edit) and highlights the nav button. Navigation happens inside one page and does not change the URL.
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

Tests set `KHATA_DB=:memory:` and cover voucher validation, editing, series and the period lock, post-dated vouchers, bank reconciliation, bills and ageing, cost centres and budgets, currencies, cost of goods sold, the balance sheet identity and salary posting. They do not need NiceGUI.

## Adding a screen

1. Create a file in `khata/ui/pages/`.
2. Decorate a function with `@page("Name", "material_icon")`.
3. Import the module in `khata/ui/pages/__init__.py`.

The sidebar picks it up automatically.

## Known limitations

- Single user and single company, with one shared SQLite connection.
- Voucher types are only partly enforced. Journal, Sales and Purchase have no ledger rules.
- Only the employee's PF share is modelled, with no employer contribution.
- Stock movements entered on the Stock page have no accounting entry, but they do change closing stock and so cost of goods sold.
- Cost of goods sold uses the periodic method with a weighted average cost per item.
- Bills and cost centre splits are in base currency. Foreign currency is tracked per ledger, not per bill.
- Opening balances of bill-by-bill ledgers are treated as on account in ageing.
- Ledgers, stock items, currencies and cost centres cannot yet be edited or deleted from the UI.
