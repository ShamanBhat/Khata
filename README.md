# Khata

Khata is a simple double-entry accounting app for small businesses, in the style of Tally. It runs in your browser and keeps all data in a local file on your computer.

Built with Python, NiceGUI and SQLite.

## What you can do

- **Record transactions** as payments, receipts, contras, journals, sales and purchases. Every entry must balance. Edit vouchers later, number them in your own series, and lock closed periods.
- **Manage ledgers** for cash, bank, customers, suppliers, income and expenses, and see each ledger's statement. Ledgers can be in foreign currencies.
- **Track bills and outstandings** bill by bill for customers and suppliers, with ageing by due date.
- **Bank** with reconciliation against your statement and post-dated cheques.
- **Track stock** across godowns, with batches and expiry dates, FIFO, LIFO or average valuation, cost of goods sold and margin, reorder alerts and price lists with discounts.
- **Manufacture** items from bills of materials, and handle **sales and purchase orders** and **delivery notes**.
- **Analyse by cost centre** and compare actuals with budgets.
- **Handle Indian GST and TDS/TCS**: GST on sales and purchases with HSN codes, GSTR-1 and GSTR-3B JSON, e-invoice and e-way bill JSON, GSTR-2B input tax credit matching, and TDS/TCS by section with limits, challans and interest.
- **Run payroll** by calculating monthly salaries with PF and TDS, posting them to the books and recording payment.
- **See reports**: trial balance, group summary, profit and loss, balance sheet, cash flow and fund flow statements and ratio analysis for any period. Click any figure to see the ledgers and vouchers behind it, export to Excel or PDF, and explore an interactive dashboard.

## Learn more

- [User guide](docs/USER_GUIDE.md): installing, running and using each screen.
- [Architecture](docs/ARCHITECTURE.md): how the code, data and screens fit together, and how to extend and test it.