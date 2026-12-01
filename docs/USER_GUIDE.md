# Khata User Guide

## Getting started

```bash
pip install -e .
python -m khata
```

Open <http://localhost:8080>. Your data is saved in `khata.db` in the project folder. Set the `KHATA_DB` environment variable to use a different file.

A new book starts with six ledgers: Cash, Bank, Sales, Purchases, Rent and Capital. Add your business details in **Settings** first if you use GST or TDS.

## Finding your way

The sidebar groups the screens:

| Section | Screens |
|---|---|
| Home | Overview |
| Transactions | Vouchers, Day book, Orders, Banking |
| Books | Ledgers, Outstanding, Stock, Cost centres, Payroll |
| Tax | GST, TDS/TCS |
| Insights | Reports |
| Setup | Settings |

The bar at the top shows where you are and has:

- **Jump to** (or press `/` or `Ctrl+K` anywhere): type to find any screen or task, such as "New receipt", "New sales order", "Reconcile bank" or "Pay TDS/TCS", and press Enter.
- **New voucher**.
- The light and dark switch, which keeps your accent colour.

Every screen works the same way:

- The title has the screen's main actions on its right, such as **New ledger** or **Export**.
- Lists and statements are clickable where a row has an arrow. A voucher opens with its lines and stock, and **Edit** or **Delete** buttons; deleting always asks first.
- New records open in a dialog. Errors show in red at the bottom of the screen and nothing is saved until they are fixed.
- **Export** menus download what you see as an Excel workbook or a PDF.
- Date ranges use the same **Period** picker everywhere: this or last month, quarter or financial year (April to March), year to date, all dates, or your own **From** and **To**.

## Core ideas

- **Ledger**: an account, such as Cash or a customer. Each belongs to a group (for example Sundry Debtors) that decides whether it is an asset, liability, income or expense.
- **Voucher**: one transaction. It has lines, each either **Dr** (debit) or **Cr** (credit), and total debits must equal total credits.
- **Balance display**: a balance shows as `Dr` or `Cr`. Assets and expenses normally sit on Dr, while liabilities and income sit on Cr.

## Home

### Overview

- **Cash and bank** across all cash and bank ledgers; click it for the detail.
- **To receive**, **To pay**, **Profit this year** and **Stock value**, each opening the screen behind it.
- **Quick actions** for the most common tasks.
- **Needs attention** gathers what is waiting across the books: overdue customers and suppliers, TDS/TCS to pay (red once past the due date), post-dated cheques due this week, unpaid salaries, items at their reorder level, batches expiring within 30 days, delivery notes not invoiced, open orders, and invoices that need an IRN. Click one to go there.
- **This financial year**: monthly sales, expenses and cash.
- **Latest vouchers**.

## Transactions

### Vouchers

Record a transaction, or edit one from the Day book.

1. Pick the **type** at the top, then the **Date**. If the type has more than one number series, pick a **Series**. Add a **Narration** if you like.
2. Under **Lines**, choose Dr or Cr, a ledger and an amount for each line.
3. Press **Save voucher** in the bar at the bottom, which shows the Debit and Credit totals and any difference.

After saving, a fresh voucher of the same type opens, ready for the next one.

| Type | Use it for | Rule |
|---|---|---|
| Payment | Money going out | Needs a cash or bank ledger |
| Receipt | Money coming in | Needs a cash or bank ledger |
| Contra | Moving money between cash and bank | Only cash and bank ledgers |
| Journal | Adjustments | None |
| Sales | Selling goods | Optional stock items |
| Purchase | Buying goods | Optional stock items |

Example, receiving 500 for a sale in cash: type Receipt, Dr Cash 500, Cr Sales 500.

Extra options appear on a line depending on its ledger:

- **Cheque / ref no.** for bank ledgers, shown later in bank reconciliation.
- **Currency** and **Rate** once you add a foreign currency in Settings. Enter the amount in that currency; the voucher balances in your base currency. A foreign currency ledger fills in its own currency.
- **Bills** for bill-by-bill ledgers (customers and suppliers by default). Choose **New ref** to raise a bill (the reference defaults to the voucher number and the due date to the ledger's credit days), or **Against** to settle an open bill. Leave an amount blank to use the rest of the line; anything not allocated is on account.
- **Cost centres** for income and expense ledgers once you create cost centres. The split must add up to the line.

**Post-dated** (Payment, Receipt and Contra with a future date) records a cheque that should not count yet. It stays out of balances and reports until its date, then counts automatically.

**Stock items** (Sales and Purchase): link items with a quantity, rate and discount %. With more than one godown, pick where the stock goes or comes from. For a batch-tracked item, a purchase asks for the batch and expiry, and a sale lets you pick a batch or take the earliest expiry first; expired batches can't be sold. On a sale, the rate and discount fill in from the customer's price list. **Fill amounts from items** sets the line amounts to the total after discounts. A voucher is rejected if it would leave any item below zero in a godown or batch.

**GST** (Sales and Purchase, once your GSTIN is in Settings):

1. Add the party line and the sales or purchase line, and any stock items.
2. Press **Calculate GST**. It fills the GST lines from the stock items' HSN and rate, or from the sales or purchase ledger's HSN/SAC and rate, adds IGST or CGST and SGST, and sets the party's amount. Inter-state supplies get IGST: sales when the place of supply is another state, purchases when the supplier is in another state.
3. Check the place of supply and the GST lines. For purchases, enter the supplier's invoice number and date, and turn on **Reverse charge** when you pay the tax instead of the supplier. Press Calculate GST again after any change.

Turn off **Record GST** for a sale or purchase without GST. GST invoice numbers use the voucher number without symbols (`#7` becomes `7`), so a series such as `INV-` is a good idea.

**TDS / TCS** appears when a line's ledger has a TDS or TCS section. Press **Calculate TDS/TCS** to work out the deduction for the party (a debtor or creditor on the voucher), add the TDS Payable or TCS Payable line and adjust the party's amount. Amounts below the limits record no deduction now but count towards the year's total.

Invoices raised from an order or delivery note (on the Orders screen) open here already filled in. An invoice for a delivery note carries no stock items, because the stock already went out.

### Day book

Every voucher, newest first, with post-dated ones marked. Filter by **Period**, **Type** or **Search** (reference, narration or any ledger on the voucher), and export the list. Click a voucher to see its lines and stock, then:

- **Edit** opens it on the Vouchers screen (orders and delivery notes open on Orders). It keeps its number unless you move it to another type or series.
- **Delete** removes it and its stock movements, after asking. Deleting a payroll posting also deletes its salary payment.

Stock journals and manufacturing vouchers have no Edit: delete them and enter them again. Payroll vouchers can't be edited; delete the run and post it again.

### Orders

Press **New** for a sales order, purchase order or delivery note.

- **Sales orders**: what customers have ordered, with rates and discounts from their price list. **Deliver** makes a delivery note for what is still pending, and **Invoice** opens a sales voucher for it.
- **Purchase orders**: what you have ordered. **Receive** opens a purchase voucher for what is still pending.
- **Delivery notes**: stock sent to customers before billing. **Invoice** opens a sales voucher for the delivery note; it can be billed once.

Each order shows Open, Part done or Complete. You can't deliver more than is pending, remove or shrink a line below what was delivered, or delete an order with deliveries.

### Banking

- **Reconcile**: pick a bank ledger and a date. Enter the date each cheque or transfer appeared on your bank statement. The cards show the balance as per books, the amount not yet in the bank and the balance as per bank. Turn on **Show cleared entries** to change dates already entered.
- **Post-dated cheques**: cheques waiting for their date. **Clear now** brings one into the books today; you can also view, edit or cancel it.

## Books

### Ledgers

Ledgers are listed under their groups with their balances. **Search** by name or GSTIN, or show only assets, liabilities, income or expenses.

**New ledger** asks for a name, group and opening balance (Dr or Cr). Optionally choose a foreign **Currency** (the opening balance is then in that currency), turn **Bill-by-bill** on or off, and set **Credit days** for due dates. Open **GST, TDS and address** to add a party's GSTIN, state, PAN, deductee type, address and price list, or an income or expense ledger's HSN/SAC, GST rate and TDS/TCS section.

Click a ledger for its statement with a running balance; click an entry to open its voucher. **Edit details** changes the ledger. A foreign currency ledger shows its amounts in that currency too, and can be **Revalued** at a new rate, which posts the difference to Exchange Gain/Loss.

### Outstanding

Receivables and payables for bill-by-bill ledgers as at a date, aged by days past due: not due, 1-30, 31-60, 61-90 and over 90. Anything not matched to a bill, including opening balances, shows as on account. Click a party for its open bills and ledger statement.

### Stock

**New item** asks for the unit, opening stock (kept in the main godown), HSN, GST rate and unit, **Valuation** (weighted average, FIFO or LIFO), **Track batches and expiry**, **Reorder level** and **Minimum order**. Turn on batch tracking before the item has any stock.

- **Items**: quantity on hand, average cost, value, sales, cost of sales and margin per item. Click an item to change its settings. **Count adjustment** records found, damaged or counted stock in a godown without a voucher.
- **Godowns**: add godowns, **Move stock** between them (a Stock Journal voucher), and see stock by godown.
- **Batches**: stock per batch and godown with its expiry, marked expired or expiring within 30 days.
- **Manufacturing**: set a **Bill of materials** (how much of each component makes a quantity of the item), then **Make** a quantity in a godown. Components are used earliest expiry first, and the made item is valued at what its components cost.
- **Reorder**: items at or below their reorder level, with what is on order and a suggested quantity (topping up to the level, at least the minimum order). **Purchase order** starts one.
- **Price lists**: create lists and set each item's rate and discount from a date. Give a customer a list under the ledger's details.

Weighted average is a running average updated with each receipt. Changing an item's valuation method revalues its whole history. Count adjustments don't create accounting entries, but they do change closing stock and therefore cost of goods sold. Use a Sales or Purchase voucher when money is involved.

### Cost centres

**New cost centre** adds a department, branch or project; then split income and expense lines across centres on the Vouchers screen. The summary shows income, expense and net per centre for a period; click one for its ledgers.

Under **Budgets**, **New budget** sets a period; add targets per ledger, for all centres or one. Each line shows actual against budget, coloured green when income meets its target or spending stays within it.

### Payroll

1. **New employee** with basic, HRA, allowances, TDS %, PAN and whether PF applies.
2. Review the monthly pay list: gross, PF, TDS and net.
3. Choose a month and press **Post payroll**. This books the salary expense and liabilities.
4. Press **Pay** in the history and pick the cash or bank ledger to record the payment.

Each month can be posted once. PF is 12% of basic salary, and TDS is a percentage of gross. Salary TDS is recorded under section 192 on the TDS/TCS screen, so an employee with TDS on record can't be removed.

## Tax

### GST

Pick a **Month** next to the title (the previous month by default).

- **Returns**: output tax, input tax credit and net GST payable; GSTR-1 by section (B2B, B2C large, B2C others, nil rated, HSN summary, documents issued) and GSTR-3B tables 3.1, 3.2, 4 and 5. **GSTR-1 JSON** and **GSTR-3B JSON** save the GSTN layout to check in the GST offline tool and upload; **Export summary** gives the tables as Excel or PDF.
- **E-invoices and e-way bills**: the month's GST sales invoices with their IRN and e-way bill status. Download e-invoice JSON (registered buyers) to upload on the IRP, and e-way bill JSON (goods) once transport details are saved. Record transport, the IRN, acknowledgement and e-way bill number from the portal with the edit icon. An invoice with an IRN can't be edited or deleted; cancel it on the portal and clear the IRN first.
- **Input tax credit**: import GSTR-2B (JSON from the portal, or CSV) and compare it with your purchases. Each invoice is Matched, Mismatch (amounts differ), Probable (same supplier and amounts, different number), Only in books or Only in GSTR-2B.

### TDS/TCS

Choose **TDS** or **TCS** next to the title.

- **Deductions**: every deduction in a period with PAN, section, rate and challan. **Register CSV** prepares returns; **Export** gives Excel or PDF.
- **Challans**: deductions waiting to be paid, by section and month, with the due date. **Pay** records the BSR code, challan serial number and interest (suggested when late), and posts the payment from a bank ledger. Deleting a challan makes its deductions unpaid again.
- **Sections**: rates for individuals/HUF, others and no PAN, and the per-payment and yearly limits. The defaults follow the Income-tax Act, 1961 for FY 2025-26; from 1 April 2026 the Income-tax Act, 2025 renumbers sections, so review them.

## Insights

### Reports

Choose a **Period**; the screen opens on this financial year. Trial balance and balance sheet are as at the To date; the other reports cover the range.

- **Dashboard**: sales, gross and net profit, and cash and bank, then charts of monthly sales, purchases and expenses, cash and bank at each month end, the biggest expenses, top customers and what customers owe by days past due. Click a card, bar, point or slice to see what makes it up; the ageing chart opens Outstanding.
- **Trial balance**: every ledger balance under its group, with equal Dr and Cr totals.
- **Group summary**: opening balance, debits, credits and closing balance of each group for the period.
- **Profit & loss**: sales and direct incomes, cost of goods sold (opening stock plus purchases less closing stock), direct expenses, gross profit, then indirect incomes and expenses down to net profit or loss.
- **Balance sheet**: liabilities, profit and assets by group. A "Difference in opening balances" row appears if your opening balances don't net to zero.
- **Cash flow**: by the indirect method. Net profit is adjusted for the change in stock, debtors, creditors and other current items (operating), then fixed assets (investing), and capital and loans (financing). The net change always equals the change in cash and bank.
- **Fund flow**: sources of funds (profit, new capital and loans, sale of fixed assets) against applications (losses, repayments, purchase of fixed assets), with the schedule of changes in working capital. Working capital is cash, bank, debtors, other current assets and stock, less creditors, duties and other current liabilities.
- **Ratios**: current, quick and cash ratios, debt to equity, gross and net margin, return on capital employed, stock turnover, and debtor and creditor days, each with how it is worked out and the figures used.

Rows with an arrow open what they are made of: a group opens its ledgers, a ledger its vouchers with a running balance, and a voucher its lines and stock. **Export** downloads this report or all reports for the period as an Excel workbook (one sheet per report) or a PDF.

## Setup

### Settings

- **Business and GST**: legal and trade name, GSTIN (the state comes from it), address, PIN, TAN and whether e-invoicing applies to you. The legal name also heads exported PDFs.
- **Period lock**: no voucher dated on or before the lock date can be added, edited or deleted. Unlock to make changes.
- **Voucher number series**: every type starts with a Default series (`#1`, `#2`, ...). Add series with a prefix, suffix, digits and first number, such as `INV-0001`. A series with vouchers can't be deleted.
- **Currencies**: set the base currency code and add foreign currencies with a rate in base currency per unit.
- **Data**: where the data file is, and **Download a backup** of it. To restore, stop Khata and replace the file with a backup.

### Appearance

Open **Appearance** at the bottom of the sidebar.

- Pick one of eight themes: Daylight, Sand, Ocean and Rose are light; Midnight, Forest, Graphite and Plum are dark.
- Or set your own **Background** and **Accent**. Every other colour is worked out from these two: the text and surfaces from the background, and the accent is adjusted until it is readable against it.
- **Colour harmony** chooses the partner colours used in gradients and charts: split complementary, analogous, triadic or complementary.
- **Light** and **Dark** switch the background while keeping your accent; switching back restores the theme you came from.
- **Compact** tightens spacing to fit more on the screen.

Your choice is saved and applies to every browser that opens Khata.

## Tips

- Fix a mistake by opening the voucher from the Day book and pressing Edit.
- Lock a period once its books are final, for example after filing returns.
- Download a backup from Settings regularly, or copy `khata.db` while Khata is stopped.
- For how the app works internally, see the [architecture](ARCHITECTURE.md).
