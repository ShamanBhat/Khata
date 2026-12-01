# Khata Architecture

Khata is a single-process Python app. NiceGUI serves the UI, and a local SQLite file stores the data. For how to use the app, see the [user guide](USER_GUIDE.md).

## Layers

```mermaid
flowchart TD
    app[app.py] --> shell[ui/shell.py]
    shell --> router[ui/router.py]
    shell --> pages[ui/pages/*]
    pages --> widgets[ui/components.py, ui/reportview.py, ui/stockrows.py]
    widgets --> theme[ui/theme.py]
    pages --> domain
    widgets --> domain
    subgraph domain[domain modules]
        reports[reports.py] --> accounting
        export[export.py] --> reports
        payroll[payroll.py] --> accounting
        banking[banking.py] --> db
        bills[bills.py] --> accounting
        costcentres[costcentres.py] --> db
        tds[tds.py] --> accounting
        production[production.py] --> accounting
        orders[orders.py] --> accounting
        accounting[accounting.py] --> gst
        accounting --> inventory
        inventory[inventory.py] --> gst
        gst[gst.py] --> db
        accounting --> db[db.py]
        inventory --> db
    end
    domain --> common[common.py]
```

Two rules keep the code cohesive:

- **The UI never runs SQL.** Screens call domain functions for every read and write. All queries live in the domain modules, so they can be tested without NiceGUI.
- **Domain modules never import `ui/`.** `common.py` and `db.py` depend on nothing else in the package; `gst` and `inventory` import only `common` and `db` (and `inventory` imports `gst`) because `accounting` uses both to validate vouchers.

## Layout

```text
khata/__main__.py        python -m khata
khata/app.py             page setup and server start
khata/common.py          today(), iso() date checks, money() and drcr() formatting
khata/db.py              schema, migrations, seed data, constants, query, settings and backup helpers
khata/accounting.py      ledgers and balances, vouchers, series, period lock, currencies, day book queries
khata/bills.py           open bills and outstanding ageing
khata/banking.py         bank reconciliation and post-dated cheques
khata/costcentres.py     cost centres and budgets
khata/payroll.py         employees, salary calculation, payroll runs and payment
khata/inventory.py       items, godowns, batches, stock checks, FIFO/LIFO/average valuation, reorder, price lists
khata/production.py      bills of materials, manufacturing and godown transfers
khata/orders.py          sales and purchase orders, delivery notes and what is still pending
khata/gst.py             GSTIN checks, GST on vouchers, GSTR-1/3B, e-invoice and e-way bill JSON, GSTR-2B matching
khata/tds.py             TDS/TCS sections, deduction limits, register, challans and interest
khata/reports.py         the Report model, financial statements, ratios, drill-down and dashboard figures
khata/export.py          Excel and PDF files for reports, standard library only
khata/ui/router.py       screen registry with sidebar sections, shortcuts, navigation
khata/ui/theme.py        colour maths, presets, harmonies, density, the stylesheet
khata/ui/appearance.py   the Appearance dialog
khata/ui/shell.py        sidebar, top bar, Jump to and keyboard shortcuts
khata/ui/components.py   shared widgets: headers, cards, dialogs, buttons, tabs, empty states, period picker, voucher rows
khata/ui/reportview.py   Report rendering with drill-down, voucher detail, Excel and PDF export menus
khata/ui/stockrows.py    editable stock item rows for vouchers, orders and delivery notes
khata/ui/pages/          one file per screen, named after it
tests/                   unit tests for the domain modules
docs/                    this documentation
```

The outer `Khata` folder is the project root. The inner `khata` folder is the importable Python package. Screens and domain modules share names where they match (`pages/gst.py` shows `gst.py`, `pages/payroll.py` shows `payroll.py`); pages import domain modules with relative imports (`from ... import gst`), so the names don't clash.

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
    vouchers ||--o| gst_docs : "GST details"
    vouchers ||--o{ gst_lines : "HSN lines"
    vouchers ||--o| einvoices : "IRN and transport"
    vouchers ||--o{ tds_entries : deducts
    challans ||--o{ tds_entries : pays
    godowns ||--o{ stock_moves : holds
    batches ||--o{ stock_moves : carries
    vouchers ||--o{ order_lines : orders
    order_lines ||--o{ stock_moves : fulfils
    boms ||--|{ bom_lines : uses
    price_lists ||--o{ prices : lists
```

| Table | Purpose |
|---|---|
| `ledgers` | name, group (`grp`), signed `opening` balance, `billwise` flag, `credit_days`, optional foreign `currency` with `opening_fc`; GST and TDS details (`gstin`, `state`, `gst_type`, `pan`, `deductee`, `hsn`, `gst_rate`, `tax_section`), `address`, `city`, `pin` and `price_list_id` |
| `vouchers` | date, type, `series_id`, number within the series, rendered `ref`, narration, `pdc` (post-dated) flag, `party_id` (orders and delivery notes) and `source_id` (the delivery note a sales invoice bills) |
| `entries` | one line of a voucher: ledger and signed base `amount`; optional `currency`, `fc_amount` and `rate`; cheque `instrument` and reconciled `bank_date` |
| `series` | voucher number series per type: prefix, suffix, digits and first number |
| `bill_allocs` | part of an entry allocated to a bill: `new` creates the bill, `agst` settles it; signed `amount`, `due_date` for new bills |
| `cost_centres` / `cost_allocs` | cost centres and the signed split of income and expense entries across them |
| `budgets` / `budget_lines` | budget period, and a target per ledger, optionally per cost centre |
| `currencies` | foreign currencies and their default rate in base currency |
| `gst_docs` | per GST voucher: party, party GSTIN snapshot, place of supply (`pos`), `inter` (IGST) flag, reverse charge, supplier invoice number and date |
| `gst_lines` | per GST voucher: HSN/SAC, description, GST unit (`uqc`), quantity, taxable value, rate and IGST/CGST/SGST |
| `einvoices` | IRN, acknowledgement, e-way bill number and transport details of a sales invoice |
| `gstr2b` | GSTR-2B invoices imported from the portal, by month |
| `tax_sections` | TDS/TCS sections: rates for individuals/HUF, others and no PAN; per-payment and yearly limits; whether only the excess is taxed |
| `tds_entries` | each deduction: voucher, section, party or employee, base, taxable amount, rate, amount and the paying `challan_id` |
| `challans` | TDS/TCS payments: section, month, BSR code, serial, tax, interest and the payment voucher |
| `settings` | key-value store: `lock_date`, `base_currency`, business details (`co_*`) |
| `stock_items` | name, unit, opening quantity and rate (in the main godown), HSN, GST rate and unit, valuation method (`costing`: `avg`, `fifo` or `lifo`), `batches` flag, `reorder_level` and `reorder_qty` |
| `stock_moves` | signed quantity, rate and `discount`; `godown_id`, `batch_id`, `voucher_id` and the `order_line_id` it fulfils |
| `godowns` | storage locations; the first one is the main godown |
| `batches` | batch name and expiry per item |
| `boms` / `bom_lines` | bill of materials: the quantity it makes and the quantity of each component |
| `order_lines` | item, quantity, rate, discount and due date of a sales or purchase order |
| `price_lists` / `prices` | price lists, and an item's rate and discount on a list from a date |
| `employees` | salary components, PF flag, TDS % and PAN |
| `payroll_runs` | one row per month, with links to the posting and payment vouchers |

**Sign convention:** debit is positive and credit is negative, everywhere. Allocations carry the same sign as their entry. A ledger's closing balance is its opening balance plus the sum of its posted entries.

**Posted entries:** the `posted` view is `entries` plus the voucher date, without post-dated vouchers whose date is still in the future. Every balance and report reads from `posted`, so a post-dated cheque counts automatically once its date arrives.

**Migrations:** `db.init()` adds any missing columns listed in `db.COLUMNS`, gives every voucher type a `Default` series with prefix `#`, and fills `series_id` and `ref` on older vouchers. Ledgers in Sundry Debtors and Sundry Creditors get bill-by-bill tracking when the column is first added.

**Voucher types:** `db.ACCOUNTING_TYPES` (Payment, Receipt, Contra, Journal, Sales, Purchase) carry balanced ledger lines. `db.STOCK_TYPES` (Stock Journal for transfers, Manufacturing, Delivery Note) only move stock. `db.ORDER_TYPES` (Sales Order, Purchase Order) only have order lines. All of them share numbering, the period lock, the Day book and deletion.

**Groups:** `db.GROUPS` maps each of the 16 account groups to a nature: A (asset), L (liability), I (income) or E (expense). `db.CASH_BANK` and `db.PARTY_GROUPS` name the groups that rules and reports single out.

## Domain modules

### accounting.py

- Ledgers and balances: `ledger_map()`, `ledgers(*groups)`, `ledger_lookup()` (the fields voucher entry needs), `ledger_overview()` (balances with currency and GSTIN), `balances(upto, since)`, `group_total()`, `profit_loss(b, upto)` and `trading(since, upto)` (sales, purchases, direct and indirect items, opening and closing stock, cost of goods sold, gross and net profit).
- `create_ledger()`, `update_ledger()` and `ledger_details()` with GST, TDS and address validation.
- `post_voucher(date, type, narration, lines, stock, voucher_id, series_id, pdc, gst_info, taxes, party, source, order_lines)` is the only write path for transactions. Lines are `Line` objects or `(ledger_id, amount)` tuples; stock is `inventory.Move` objects or `(item_id, qty, rate)` tuples. It:
  - converts foreign currency lines to base (`fc * rate`) and checks that debits equal credits;
  - checks the date, the voucher-type rules (Contra uses only cash and bank, Payment and Receipt need a cash or bank ledger) and the post-dated rules (Payment, Receipt or Contra, future date);
  - refuses dates on or before the lock date, for both the old and new date when editing;
  - checks cost centre splits and bills;
  - checks the stock moves with `inventory.check_moves()`, the party of orders and delivery notes, that a delivery note is billed only once and without stock on the invoice, and that delivered order lines keep their item and at least the delivered quantity;
  - with `gst_info`, checks the GST details with `gst.check()` and that the GST ledger lines equal the tax worked out from the HSN lines;
  - with `taxes` (`Deduction` objects), checks that the credits to TDS Payable and TCS Payable equal the deductions;
  - numbers the voucher in its series, or keeps the number when editing within the same series;
  - when editing, replaces the lines in place and keeps bank dates on lines whose ledger and amount are unchanged;
  - writes everything in one transaction, with rollback on error.
- `delete_voucher()` applies the same lock and stock checks. Payroll and challan vouchers can be deleted but not edited. Vouchers with an IRN, or with deductions already paid by a challan, can be neither edited nor deleted; nor can a billed delivery note. Orders with deliveries can be edited but not deleted.
- `load_voucher()` returns everything needed to edit a voucher; `voucher_info()` its date, type, ref, label and party; `daybook(since, upto, type, text)` lists vouchers with a filter.
- Series (`series_for()`, `add_series()`, `delete_series()`), the period lock (`set_lock_date()`, with `lock_date()` and `check_open()` from `db`) and currencies (`save_currency()`, `fc_balance()`, `revalue()`).

### inventory.py, production.py and orders.py

- `check_moves(stock, voucher_id, type, date)` fills in the main godown, looks up batches, and splits stock going out of a batch-tracked item without a batch across batches, earliest expiry first (skipping expired batches for sales and delivery notes). It checks the type rules, that no item, godown and batch would go below zero, and that order lines are not over-fulfilled.
- `costing(upto)` values every item by its method, taking moves in date order: FIFO issues the oldest layers first, LIFO the newest, and weighted average uses the running average. Transfers are skipped, and a manufactured item takes the cost of the components used in the same voucher. `position()`, `valuation()` and `summary()` build on it.
- `items()`, `item()`, `levels()`, `batch_stock()`, `expiring()`, `godown_stock()`, `reorder()`, price lists with `price_for(party, item, date)`, and `manual_move()` for count adjustments.
- `production`: `save_bom()`, `requirements()` and `manufacture()` post a Manufacturing voucher; `transfer()` posts a Stock Journal between two godowns.
- `orders`: `parties()`, `post_order()`, `post_delivery()`, `order_lines()`, `orders()` and `deliveries()` with what is delivered, received, pending and billed.

### banking.py, bills.py, costcentres.py and payroll.py

- `banking`: `summary(bank, upto)` gives the balance as per books, the amount not yet in the bank and the balance as per bank; `statement()` and `reconcile()`; `pending_pdcs()` and `clear_pdc()`.
- `bills`: `open_bills()` groups allocations by ledger and ref; `ageing(group, upto)` buckets pending bills by days past due (not due, 1-30, 31-60, 61-90, over 90), with the rest on account; `party_bills()`.
- `costcentres`: `summary()` and `breakdown()` per cost centre; budgets with `budget_report()`, whose variance is favourable when income meets the target or expenses stay within it.
- `payroll`: `employees()`, `add_employee()` and `delete_employee()` (refused once the employee has salary TDS); `compute()`; `post_run(month)` posts a Journal (Salary Expense against Salary, PF and TDS Payable, with section 192 deductions); `pay_run()` posts the Payment; `runs()`.

### gst.py and tds.py

- Business details are settings keys `co_*`, read by `gst.company()`. `gstin_ok()` checks the format, state code and check character.
- A supply is inter-state (IGST) when the supplier's state differs from the place of supply. `expected_lines()` works out IGST, or CGST and SGST halves, per line, and the amounts on the Output and Input ledgers. Reverse charge purchases credit Output and debit Input.
- `gstr1(month)` and `gstr3b(month)` build the GSTN JSON; `einvoice_json()` builds the IRP INV-01 schema and `ewaybill_json()` the e-way bill bulk JSON; `import_2b()` and `reconcile()` match GSTR-2B against purchases.
- `tds.suggest(section, party, base, date)` returns a `Deduction`, with the rate by PAN and deductee type and the per-payment and yearly limits. `pending()`, `due_date()`, `interest()`, `pay_challan()`, `delete_challan()`, `register()` and `register_csv()`.

### reports.py and export.py

- A `Report` is a title, subtitle, column names, column `kinds` (`text`, `money`, `drcr` or `qty`) and `Row`s. Each row has cells, a `style` (`head`, `group`, `item`, `sub` or `total`), an indent `level` and an optional `drill` target. `grow` names the column that takes spare width on screen and `widths` sets PDF column widths. Every table in the app that can be exported is a `Report`, so it looks the same on screen, in Excel and in PDF.
- Statements: `trial_balance()`, `group_summary()`, `profit_and_loss()`, `balance_sheet()`, `cash_flow()` (indirect method), `fund_flow()` (with `working_capital()`) and `ratios()`.
- `drill(target)` returns the reports behind a row: `("group", names)`, `("ledger", id)`, `("voucher", id)`, `("stock", date)` or `("report", name)`. Screens may use their own targets, such as Outstanding's `("bills", id, name)`, and handle them themselves.
- `periods()` gives the preset periods; `monthly()`, `key_figures()`, `expense_breakdown()`, `top_customers()` and `receivable_ageing()` feed the dashboard and Overview.
- `export.xlsx(reports)` writes an Office Open XML workbook with `zipfile`; `export.pdf(reports, heading)` writes A4 PDF pages with the built-in Helvetica fonts, repeated column headings and page numbers.

### Balance sheet identity

The reports rely on this identity:

$$\text{assets} + \text{closing stock} = \text{liabilities} + \text{profit} + \text{opening stock} + \text{opening difference}$$

The opening difference is the sum of all ledger balances, which is zero when opening balances are consistent.

## UI

- **Router** (`ui/router.py`): `@page(name, icon, section, blurb)` adds a `Screen` to `REGISTRY`. `SECTIONS` orders the sidebar; screens appear in the order `pages/__init__.py` imports them. `navigate(name, **kwargs)` clears the main column and renders the screen with those arguments (for example `navigate("Vouchers", vid=3)` to edit, or `navigate("Orders", tab="Purchase orders", new=True)`), highlights its nav button and updates the breadcrumb. `reload()` redraws the current screen. `SHORTCUTS` maps task names to screens and arguments for Jump to and the Overview's quick actions.
- **Shell** (`ui/shell.py`): the sidebar grouped by section, the sticky top bar (breadcrumb, Jump to, date, light and dark switch, New voucher) and the `/` and `Ctrl+K` keys. The sidebar becomes a drawer on narrow screens.
- **Components** (`ui/components.py`): `header()` returns a row for the page's actions and takes its subtitle from the screen's blurb; `card()` yields a row for the card's actions; `dialog()` and `footer()`; `confirm()`; `primary()`, `secondary()` and `icon_button()`; `attempt()` runs a domain call, shows a `ValueError` in red and otherwise reports success and redraws; `tabbed()` and `tab_bar()`; `stat()`, `empty()`, `colhead()`, `avatar()`; `period_picker()`; `voucher_rows()`; `download()`. `setup()` makes every form field outlined and dense.
- **Report view** (`ui/reportview.py`): `render(report, on_drill)` draws a `Report` as statement rows, clickable where they drill; `drill_dialog()` opens what is behind a row, down to a single voucher with Edit and Delete; `export_menu()` and `save()` download Excel or PDF.
- **State**: the sidebar buttons, breadcrumb and main column are stored in `app.storage.client`, so each browser tab has its own. The theme is in `app.storage.general`.
- **Theme** (`ui/theme.py`): `palette(bg, accent, harmony)` derives every colour from a background and an accent: light or dark from the background's luminance, an accent adjusted until it has 3:1 contrast against the background, partner colours at the harmony's hue offsets, surfaces, text, borders and tone colours by mixing. `counterpart()` gives the opposite-lightness background in the accent's hue for the light and dark switch, and `series_colors()` the chart colours. The result, with the density's spacing, is written as CSS variables on `body`, so changes apply live. Rules that must beat Quasar's `!important` styles sit in `@layer overrides`.

## Configuration

| Setting | Default | Effect |
|---|---|---|
| `KHATA_DB` | `khata.db` in the project root | Path of the SQLite file. Use `:memory:` for tests. |

## Testing

```bash
python -m unittest discover -s tests -t .
```

Tests set `KHATA_DB=:memory:` and cover voucher validation, editing, series and the period lock, post-dated vouchers, bank reconciliation, bills and ageing, cost centres and budgets, currencies, cost of goods sold, the balance sheet identity, payroll and employees, the day book and other queries, backups, GSTIN checks, GST on vouchers, GSTR-1 and GSTR-3B, e-invoice and e-way bill JSON, GSTR-2B matching, TDS/TCS limits and challans, godown transfers, batches and expiry, FIFO/LIFO/average valuation, manufacturing, orders and delivery notes, reorder suggestions, price lists, every report and drill-down, and the Excel and PDF files. They do not need NiceGUI.

## Adding a screen

1. Create a file in `khata/ui/pages/` named after the screen.
2. Decorate a function with `@page("Name", "material_icon", "Section", "One-line description")`.
3. Import the module in `khata/ui/pages/__init__.py` where it should appear in its section.
4. Build it from `components`: `header()`, `card()`, `tabbed()`, `dialog()` and `attempt()`, and put any queries in a domain module.

The sidebar, breadcrumb and Jump to pick it up automatically.

## Known limitations

- Single user and single company, with one shared SQLite connection.
- Voucher types are only partly enforced. Journal, Sales and Purchase have no ledger rules.
- Only the employee's PF share is modelled, with no employer contribution.
- Stock count adjustments have no accounting entry, but they do change closing stock and so cost of goods sold.
- Changing an item's valuation method revalues all of its history. Stock is valued per item, not per godown or batch, and stock levels are checked as at the end of all entries, not on each date.
- Batch-tracked items can't have opening stock in the item itself, and batch tracking can only be turned on before an item has stock.
- Manufacturing has no extra costs such as labour, and stock journals and manufacturing vouchers are deleted and entered again rather than edited.
- There are no receipt notes or rejection notes; purchase orders are received by purchase vouchers.
- Bills and cost centre splits are in base currency. Foreign currency is tracked per ledger, not per bill.
- Cost centres and currencies can't be deleted from the UI, and cost centres can't be renamed.
- GST is recorded on Sales and Purchase vouchers only. There are no credit or debit notes, exports, SEZ supplies, cess or composition returns, and ITC reversals and ineligible ITC are reported as zero.
- The app writes the JSON files but does not talk to the GST, IRP or e-way bill portals. File layouts follow the published schemas and should be checked with the official offline tools.
- TDS/TCS section defaults follow the Income-tax Act, 1961 as amended for FY 2025-26 and are editable. The Income-tax Act, 2025 renumbers sections from 1 April 2026. Lower deduction certificates, quarterly returns and Form 16/16A are not covered; salary TDS uses the employee's TDS %.
- Cash flow and fund flow classify ledgers by group: Fixed Assets is investing, Capital Account and Loans are financing, and everything else is operating. There is no comparison of two periods side by side.
- PDF exports use the built-in Helvetica font, so characters outside Latin-1 (such as ₹ or Devanagari) print as `?`.
