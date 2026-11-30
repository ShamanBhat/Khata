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
    pages --> gst[gst.py]
    pages --> tds[tds.py]
    pages --> production[production.py]
    pages --> orders[orders.py]
    pages --> reports[reports.py]
    pages --> export[export.py]
    export --> reports
    reports --> accounting
    reports --> inventory
    reports --> bills
    salary --> accounting
    banking --> accounting
    bills --> accounting
    costing --> accounting
    tds --> accounting
    production --> accounting
    orders --> accounting
    accounting --> gst
    accounting --> inventory
    inventory --> gst
    gst --> db
    accounting --> db[db.py]
    inventory --> db
    salary --> db
```

The domain modules (`accounting`, `inventory`, `salary`, `banking`, `bills`, `costing`, `gst`, `tds`, `production`, `orders`, `reports`, `export`) do not import anything from `ui/`, so they can be tested without NiceGUI. `gst` and `inventory` import only `db` (and `inventory` imports `gst`), because `accounting` uses them to validate vouchers.

## Layout

```
khata/__main__.py        python -m khata
khata/app.py             page setup and server start
khata/db.py              schema, migrations, seed data, query and settings helpers
khata/accounting.py      vouchers, balances, trading and P&L, series, period lock, currencies
khata/inventory.py       items, godowns, batches, stock checks, FIFO/LIFO/average valuation, reorder, price lists
khata/production.py      bills of materials, manufacturing and godown transfers
khata/orders.py          sales and purchase orders, delivery notes and what is still pending
khata/salary.py          salary calculation and postings
khata/banking.py         bank reconciliation and post-dated cheques
khata/bills.py           open bills and outstanding ageing
khata/costing.py         cost centres and budgets
khata/gst.py             GSTIN checks, GST on vouchers, GSTR-1/3B, e-invoice and e-way bill JSON, GSTR-2B matching
khata/tds.py             TDS/TCS sections, deduction limits, register, challans and interest
khata/reports.py         statements, cash and fund flow, ratios, drill-down, periods and dashboard figures
khata/export.py          Excel (.xlsx) and PDF files for reports, using the standard library only
khata/ui/theme.py        fonts, colors, CSS
khata/ui/router.py       page registry and navigation
khata/ui/components.py   shared widgets
khata/ui/stockrows.py    editable stock item rows (item, godown, batch, quantity, rate, discount)
khata/ui/stock_tabs.py   the Godowns, Batches, Manufacturing, Reorder and Price lists tabs of the Stock page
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
| `settings` | key-value store: `lock_date`, `base_currency` |
| `stock_items` | name, unit, opening quantity and rate (in the main godown), HSN, GST rate and unit, valuation method (`costing`: `avg`, `fifo` or `lifo`), `batches` flag, `reorder_level` and `reorder_qty` |
| `stock_moves` | signed quantity, rate and `discount`; `godown_id`, `batch_id`, `voucher_id` and the `order_line_id` it fulfils |
| `godowns` | storage locations; the first one is the main godown |
| `batches` | batch name and expiry per item |
| `boms` / `bom_lines` | bill of materials: the quantity it makes and the quantity of each component |
| `order_lines` | item, quantity, rate, discount and due date of a sales or purchase order |
| `price_lists` / `prices` | price lists, and an item's rate and discount on a list from a date |
| `employees` | salary components, PF flag and TDS % |
| `payroll_runs` | one row per month, with links to the posting and payment vouchers |

**Sign convention:** debit is positive and credit is negative, everywhere. Allocations carry the same sign as their entry. A ledger's closing balance is its opening balance plus the sum of its posted entries.

**Posted entries:** the `posted` view is `entries` plus the voucher date, without post-dated vouchers whose date is still in the future. Every balance and report reads from `posted`, so a post-dated cheque counts automatically once its date arrives.

**Migrations:** `db.init()` adds any missing columns listed in `db.COLUMNS`, gives every voucher type a `Default` series with prefix `#`, and fills `series_id` and `ref` on older vouchers. Ledgers in Sundry Debtors and Sundry Creditors get bill-by-bill tracking when the column is first added.

**Voucher types:** `db.ACCOUNTING_TYPES` (Payment, Receipt, Contra, Journal, Sales, Purchase) carry balanced ledger lines. `db.STOCK_TYPES` (Stock Journal for transfers, Manufacturing, Delivery Note) only move stock. `db.ORDER_TYPES` (Sales Order, Purchase Order) only have order lines. All of them share numbering, the period lock, the Day book and deletion.

**Groups:** `db.GROUPS` maps each of the 16 account groups to a nature: A (asset), L (liability), I (income) or E (expense). Reports are built from this mapping.

## Domain modules

### accounting.py
- `balances(upto, since)` returns `(id, name, group, amount)` for every ledger: closing balance as at `upto`, or only the movement from `since`.
- `profit_loss(b, upto)` returns income, expense and profit. It adds opening stock as an expense and closing stock as income.
- `trading(since, upto)` returns the trading and P&L account for a period: sales, purchases, direct and indirect items, opening and closing stock, cost of goods sold (opening + purchases - closing), gross profit and net profit.
- `post_voucher(date, type, narration, lines, stock, voucher_id, series_id, pdc, gst_info, taxes, party, source, order_lines)` is the only write path for transactions. Lines are `Line` objects or `(ledger_id, amount)` tuples; stock is `inventory.Move` objects or `(item_id, qty, rate)` tuples. It:
  - converts foreign currency lines to base (`fc * rate`) and checks that debits equal credits;
  - checks the date, the voucher-type rules (Contra uses only cash and bank, Payment and Receipt need a cash or bank ledger) and the post-dated rules (Payment, Receipt or Contra, future date);
  - refuses dates on or before the lock date, for both the old and new date when editing;
  - checks cost centre splits (income and expense ledgers only, adding up to the line) and bills (bill-by-bill ledgers only, unique new refs, existing refs to settle, not more than the line);
  - checks the stock moves with `inventory.check_moves()`, the party of orders and delivery notes, that a delivery note is billed only once and without stock on the invoice, and that order lines already delivered keep their item and at least the delivered quantity;
  - with `gst_info`, checks the GST details with `gst.check()` and that the voucher's lines on the six GST ledgers equal the tax worked out from the HSN lines;
  - with `taxes` (`Deduction` objects), checks that the credits to TDS Payable and TCS Payable equal the deductions;
  - numbers the voucher in its series (highest number plus 1, at least the series' first number), or keeps the number when editing within the same series;
  - when editing, replaces the lines in place and keeps bank dates on lines whose ledger and amount are unchanged;
  - writes everything in one transaction, with rollback on error.
- `delete_voucher()` applies the same lock and stock checks. Payroll and challan vouchers can be deleted but not edited. Vouchers with an IRN, or with deductions already paid by a challan, can be neither edited nor deleted; nor can a billed delivery note. Orders with deliveries can be edited but not deleted.
- `load_voucher()` returns a voucher's fields, `Line` objects, stock `Move`s, GST details, deductions, party, source and order lines for editing.
- `create_ledger()`, `update_ledger()`, `ledger_details()`, `ensure_ledger()`; series helpers `series_for()`, `add_series()`, `delete_series()`; lock helpers `lock_date()`, `set_lock_date()`, `check_open()`.
- Currencies: `save_currency()`, `fc_balance()` and `revalue()`, which posts the exchange difference on a foreign ledger to Exchange Gain/Loss.

### inventory.py
- `check_moves(stock, voucher_id, type, date)` fills in the main godown, looks up batches, and splits stock going out of a batch-tracked item without a batch across batches, earliest expiry first (skipping expired batches for sales and delivery notes). It checks the type rules (sales and delivery notes take stock out, purchases bring it in, a transfer nets to zero per item and batch, manufacturing makes one item from others), that no item, godown and batch would go below zero, and that order lines are not over-fulfilled.
- `costing(upto)` values every item by its method, taking moves in date order: FIFO issues the oldest layers first, LIFO the newest, and weighted average uses the running average. Transfers are skipped, and a manufactured item takes the cost of the components used in the same voucher. `position()`, `valuation()` and `summary()` (cost of sales on sales and delivery notes) build on it.
- `levels()` gives quantity per item, godown and batch; `batch_stock()` and `expiring()` list batches with stock and their expiry; `godown_stock()`; `reorder()` lists items at or below their reorder level with what is on order and a suggested quantity.
- Price lists: `set_price()` from a date, and `price_for(party, item, date)` from the party's list.
- `manual_move()` records a stock count adjustment without a voucher.

### production.py and orders.py
- `save_bom()`, `requirements()` and `manufacture()` post a Manufacturing voucher; `transfer()` posts a Stock Journal between two godowns.
- `post_order()` saves orders; `post_delivery()` saves delivery notes. `order_lines()`, `orders()` and `deliveries()` report what is delivered, received, pending and billed.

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
- `post_run(month)` posts a Journal: debit Salary Expense, credit Salary Payable, PF Payable and TDS Payable. One run is allowed per month. Salary TDS is recorded under section 192 per employee.
- `pay_run()` posts a Payment: debit Salary Payable, credit the chosen cash or bank ledger.

### gst.py
- Business details (legal name, GSTIN, state, address, TAN, e-invoicing) are settings keys `co_*`, read by `company()`.
- `gstin_ok()` checks the format, state code and check character. Ledger PANs default to characters 3 to 12 of the GSTIN.
- A supply is inter-state (IGST) when the supplier's state differs from the place of supply: your state for sales, the party's state for purchases. `expected_lines()` works out IGST, or CGST and SGST halves, per line, and the amounts on Output and Input IGST/CGST/SGST. Reverse charge purchases credit the Output ledgers and debit the Input ledgers.
- Sales invoice numbers for GST are the voucher reference without characters other than letters, digits, `-` and `/`, and must be unique.
- `gstr1(month)` and `gstr3b(month)` build the GSTN JSON. GSTR-1 has B2B, B2CL (inter-state B2C above 1 lakh), B2CS, nil rated, HSN summary split into B2B and B2C, and documents issued. GSTR-3B has tables 3.1, 3.2, 4 and 5 from the books.
- `einvoice_json()` builds the IRP INV-01 version 1.1 schema for B2B invoices; `ewaybill_json()` builds the e-way bill portal's bulk JSON. The IRN, acknowledgement and e-way bill number are recorded back with `record_irn()` and `record_ewb()`.
- `import_2b()` loads GSTR-2B JSON or CSV. `reconcile()` matches purchases on supplier GSTIN and invoice number (ignoring symbols and leading zeros), within 1 rupee on taxable value and tax.

### tds.py
- `suggest(section, party, base, date)` returns a `Deduction`. The rate depends on PAN and deductee type. Tax applies when the payment is above the per-payment limit or the year's total is above the yearly limit; crossing the yearly limit also taxes earlier untaxed amounts, unless the section taxes only the excess. Amounts round to the rupee.
- `pending()`, `due_date()` (7th of the next month, 30 April for March) and `interest()` (TDS 1.5%, TCS 1% per month or part from deduction to payment, when late).
- `pay_challan()` posts a Payment (TDS/TCS Payable and any interest against a bank) and links the month's deductions; `delete_challan()` reverses it.
- `register()` and `register_csv()` list deductions with PAN and challan details.

### reports.py
- A `Report` is a title, subtitle, column names, column `kinds` (`text`, `money`, `drcr` or `qty`) and `Row`s. Each row has cells, a `style` (`head`, `group`, `item`, `sub` or `total`), an indent `level` and an optional `drill` target. The UI, the Excel export and the PDF export all render this one model, so a new report needs no UI or export code.
- Statements: `trial_balance(upto)`, `group_summary(since, upto, groups)`, `profit_and_loss()`, `balance_sheet(upto)`, `cash_flow()`, `fund_flow()` (the statement and `working_capital()`) and `ratios()`. `all_reports()` returns them all for one period.
- Cash flow uses the indirect method. Because every voucher balances, the movement in cash and bank equals minus the movement in every other ledger, and profit equals minus the movement in income and expense ledgers plus the change in stock. So profit adjusted for stock, current assets and liabilities, fixed assets, capital and loans always equals the change in cash. Fund flow uses the same identity with working capital (cash, bank, debtors, current assets and stock less creditors, duties and current liabilities) in place of cash.
- Drill targets are `("group", names)`, `("ledger", id)`, `("voucher", id)`, `("stock", date or "opening")` and `("report", "pnl" or "working capital")`. `drill(target, since, upto)` returns the reports behind one: a group summary of ledgers, `ledger_vouchers()` with a running balance, `voucher_detail()` with lines and stock, `stock_values()` or a statement.
- `periods(today)` gives the preset ranges; financial years run April to March.
- Dashboard figures: `key_figures()`, `monthly()` (sales, purchases, expenses and month-end cash for up to 24 months), `expense_breakdown()`, `top_customers()` and `receivable_ageing()`.

### export.py
- `xlsx(reports)` writes a minimal Office Open XML workbook with `zipfile`: one sheet per report (names cut to 31 characters and made unique), inline strings, bold headings and totals, and number formats `#,##0.00` and `Dr`/`Cr` for balances. Numbers stay numbers, so the sheets can be summed and filtered.
- `pdf(reports, heading)` writes a PDF 1.4 by hand on A4 with the built-in Helvetica fonts. Helvetica's character widths are used to right-align amounts and to cut long text. Each report starts on a new page, column headings repeat on continuation pages, and every page has the business name and page number. Text is Latin-1, so other characters print as `?`.

### Balance sheet identity
The reports rely on this identity:

$$\text{assets} + \text{closing stock} = \text{liabilities} + \text{profit} + \text{opening stock} + \text{opening difference}$$

The opening difference is the sum of all ledger balances, which is zero when opening balances are consistent.

## UI

- **Router** (`ui/router.py`): `@page(name, icon)` adds a screen function to `REGISTRY`. `navigate(name, **kwargs)` clears the main column, renders the screen with those arguments (for example `navigate("Vouchers", vid=3)` to edit) and highlights the nav button. Navigation happens inside one page and does not change the URL.
- **Shell** (`ui/shell.py`): builds the sidebar from `REGISTRY`, creates the main column and opens Overview.
- **State**: the sidebar buttons and main column are stored in `app.storage.client`, so each browser tab has its own.
- **Components** (`ui/components.py`): `header`, `stat`, `table`, `download`, `voucher_list` and `delete_voucher`.
- **Reports page** (`ui/pages/reports.py`): `render_report()` draws any `Report` as statement rows and makes rows with a drill target clickable. `drill_dialog()` opens the target's reports in a dialog, which can open further dialogs. Only the selected tab is built, and it is rebuilt when the tab or period changes. Dashboard charts use `ui.echart` with `on_point_click`, coloured by `theme.series_colors()`, which steps round the hue wheel from the accent by the golden angle.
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

Tests set `KHATA_DB=:memory:` and cover voucher validation, editing, series and the period lock, post-dated vouchers, bank reconciliation, bills and ageing, cost centres and budgets, currencies, cost of goods sold, the balance sheet identity, salary posting, GSTIN checks, GST on vouchers, GSTR-1 and GSTR-3B, e-invoice and e-way bill JSON, GSTR-2B matching, TDS/TCS limits and challans, godown transfers, batches and expiry, FIFO/LIFO/average valuation, manufacturing, orders and delivery notes, reorder suggestions and price lists, and reports: cash flow and fund flow tie-outs, ratios, group summaries, drill-down, period presets, dashboard figures and the structure of the Excel and PDF files. They do not need NiceGUI.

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
- Cost of goods sold in the trading account is opening stock plus purchases less closing stock, with closing stock valued by each item's method. Changing an item's method revalues all of its history.
- Stock is valued per item, not per godown or batch. Stock levels are checked as at the end of all entries, not on each date.
- Batch-tracked items can't have opening stock in the item itself, and batch tracking can only be turned on before an item has stock.
- Manufacturing has no extra costs such as labour, and stock journals and manufacturing vouchers are deleted and entered again rather than edited.
- There are no receipt notes or rejection notes; purchase orders are received by purchase vouchers.
- Bills and cost centre splits are in base currency. Foreign currency is tracked per ledger, not per bill.
- Opening balances of bill-by-bill ledgers are treated as on account in ageing.
- Currencies and cost centres cannot yet be edited or deleted from the UI.
- GST is recorded on Sales and Purchase vouchers only. There are no credit or debit notes, exports, SEZ supplies, cess or composition returns, and ITC reversals and ineligible ITC are reported as zero.
- The app writes the JSON files but does not talk to the GST, IRP or e-way bill portals. File layouts follow the published schemas and should be checked with the official offline tools.
- TDS/TCS section defaults follow the Income-tax Act, 1961 as amended for FY 2025-26 and are editable. The Income-tax Act, 2025 renumbers sections from 1 April 2026. Lower deduction certificates, quarterly returns (24Q/26Q/27EQ) and Form 16/16A are not covered; salary TDS uses the employee's TDS %.
- Cash flow and fund flow classify by group: Fixed Assets is investing, Capital Account and Loans (Liability) are financing, and everything else is operating. Ratios use closing balances, not averages, except stock turnover. Reports compare one period; there is no side-by-side comparison of periods.
