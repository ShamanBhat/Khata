# Khata

Khata is a double-entry accounting app for small businesses, in the style of Tally. It runs in your browser and keeps all data in a local file on your computer.

Built with Python, NiceGUI and SQLite.

## What you can do

- **Record transactions**: payments, receipts, contras, journals, sales and purchases. Every entry must balance. Edit vouchers later, number them in your own series, and lock closed periods.
- **Keep your books**: ledgers in Tally's groups (including foreign currency ledgers), bill-by-bill outstandings with ageing, cost centres with budgets, and payroll with PF and TDS.
- **Bank**: reconcile against your bank statement and track post-dated cheques.
- **Track stock**: godowns, batches and expiry dates, FIFO, LIFO or average valuation, manufacturing from bills of materials, reorder alerts and price lists.
- **Sell and buy to order**: sales and purchase orders, delivery notes, and invoicing against them.
- **Handle Indian GST and TDS/TCS**: GST on sales and purchases with HSN codes, GSTR-1 and GSTR-3B JSON, e-invoice and e-way bill JSON, GSTR-2B matching, and TDS/TCS by section with limits, challans and interest.
- **See reports**: trial balance, group summary, profit and loss, balance sheet, cash flow, fund flow and ratios for any period, with drill-down to vouchers, Excel and PDF export, and an interactive dashboard.
- **Make it yours**: eight themes, or your own background and accent with matching colours worked out for you, light and dark, and a compact layout.

## Start

```bash
pip install -e .
python -m khata
```

Then open <http://localhost:8080>.

## Learn more

- [User guide](docs/USER_GUIDE.md): finding your way around and using each screen.
- [Architecture](docs/ARCHITECTURE.md): how the code, data and screens fit together, and how to extend and test it.
