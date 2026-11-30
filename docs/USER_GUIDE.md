# Khata User Guide

## Getting started

```
pip install -e .
python -m khata
```

Open http://localhost:8080. Your data is saved in `khata.db` in the project folder. Set the `KHATA_DB` environment variable to use a different file.

A new book starts with six ledgers: Cash, Bank, Sales, Purchases, Rent and Capital.

## Core ideas

- **Ledger**: an account, such as Cash or a customer. Each belongs to a group (for example Sundry Debtors) that decides whether it is an asset, liability, income or expense.
- **Voucher**: one transaction. It has lines, each either **Dr** (debit) or **Cr** (credit), and total debits must equal total credits.
- **Balance display**: a balance shows as `Dr` or `Cr`. Assets and expenses normally sit on Dr, while liabilities and income sit on Cr.

## Screens

### Overview
A summary of cash and bank balance, amount to receive (debtors), amount to pay (creditors) and profit so far. It also has a monthly cash chart and the latest vouchers.

### Vouchers
Record a transaction, or edit one from the Day book.

1. Pick a **Type** and **Date**. If the type has more than one number series, pick a **Series**.
2. Add lines. Choose Dr or Cr, a ledger and an amount.
3. Add a narration (optional) and press **Save voucher**.

The running **Debit** and **Credit** totals show any difference before you save.

| Type | Use it for | Rule |
|---|---|---|
| Payment | Money going out | Needs a cash or bank ledger |
| Receipt | Money coming in | Needs a cash or bank ledger |
| Contra | Moving money between cash and bank | Only cash and bank ledgers |
| Journal | Adjustments | None |
| Sales | Selling goods | Optional stock items |
| Purchase | Buying goods | Optional stock items |

For **Sales** and **Purchase**, you can link stock items with a quantity and rate. **Fill amounts from items** sets the line amounts to the total. A voucher is rejected if it would leave any item below zero.

Example, receiving 500 for a sale in cash: Dr Cash 500, Cr Sales 500, type Receipt.

Extra options appear on a line depending on its ledger:

- **Cheque / ref no.** for bank ledgers, shown later in bank reconciliation.
- **Currency** and **Rate** once you add a foreign currency in Settings. Enter the amount in that currency; the voucher balances in your base currency. A foreign currency ledger fills in its own currency.
- **Bills** for bill-by-bill ledgers (customers and suppliers by default). Choose **New ref** to raise a bill (the reference defaults to the voucher number and the due date to the ledger's credit days), or **Against** to settle an open bill. Leave an amount blank to use the rest of the line; anything not allocated is on account.
- **Cost centres** for income and expense ledgers once you create cost centres. The split must add up to the line.

**Post-dated** (Payment, Receipt and Contra with a future date) records a cheque that should not count yet. It stays out of balances and reports until its date, then counts automatically.

**GST** (Sales and Purchase, once your GSTIN is in Settings):

1. Add the party line and the sales or purchase line, and any stock items.
2. Press **Calculate GST**. It fills the GST lines from the stock items' HSN and rate, or from the sales or purchase ledger's HSN/SAC and rate, adds IGST or CGST and SGST, and sets the party's amount. Inter-state supplies get IGST: sales when the place of supply is another state, purchases when the supplier is in another state.
3. Check the place of supply and the GST lines. For purchases, enter the supplier's invoice number and date, and turn on **Reverse charge** when you pay the tax instead of the supplier. Press Calculate GST again after any change.

Turn off **Record GST** for a sale or purchase without GST. GST invoice numbers use the voucher number without symbols (`#7` becomes `7`), so a series such as `INV-` is a good idea.

**TDS / TCS** appears when a line's ledger has a TDS or TCS section. Press **Calculate TDS/TCS** to work out the deduction for the party (a debtor or creditor on the voucher), add the TDS Payable or TCS Payable line and adjust the party's amount. Amounts below the limits record no deduction now but count towards the year's total.

### Day book
Every voucher, newest first, with post-dated ones marked. The pencil icon opens a voucher for editing; it keeps its number unless you move it to another type or series. The bin icon deletes a voucher and its stock movements. Deleting a payroll posting also deletes its salary payment. Payroll vouchers cannot be edited; delete the run and post it again.

### Ledgers
Create a ledger by giving a name, group and opening balance (Dr or Cr). Optionally choose a foreign **Currency** (the opening balance is then in that currency), turn **Bill-by-bill** on or off, and set **Credit days** for due dates. Open **GST, TDS and address** to add a party's GSTIN, state, PAN, deductee type and address, or an income or expense ledger's HSN/SAC, GST rate and TDS/TCS section. Click any ledger to see its statement with a running balance, and **Edit details** to change them later. A foreign currency ledger also shows its balance in that currency and can be **Revalued** at a new rate, which posts the difference to Exchange Gain/Loss.

### Outstanding
Receivables and payables for bill-by-bill ledgers as at a date, aged by days past due: not due, 1-30, 31-60, 61-90 and over 90. Anything not matched to a bill, including opening balances, shows as on account. Click a party to see its open bills.

### Banking
- **Reconcile**: pick a bank ledger and a date. Enter the date each cheque or transfer appeared on your bank statement. The cards show the balance as per books, the amount not yet in the bank and the balance as per bank. Turn on **Show cleared entries** to change dates already entered.
- **Post-dated cheques**: cheques waiting for their date. **Clear now** brings one into the books today, the pencil edits it and the bin cancels it.

### Stock
- **Add item**: name, unit, opening quantity and rate, plus HSN, GST rate and GST unit. Click an item in the summary to change its HSN and GST details.
- **Record movement**: manual In or Out entry. Out cannot exceed the stock on hand.
- **Stock summary**: quantity, average cost and value per item, plus quantity sold, sales value, cost of sales and margin. The average is weighted across opening stock and all inward movements.

Movements recorded here do not create accounting entries, but they do change closing stock and therefore cost of goods sold. Use a Sales or Purchase voucher when money is involved.

### Payroll
1. **Add employee** with basic, HRA, allowances, TDS %, PAN and whether PF applies.
2. Review the monthly pay list: gross, PF, TDS and net.
3. Choose a month and press **Post payroll**. This books the salary expense and liabilities.
4. Press **Pay** in the history list and pick the cash or bank ledger to record the payment.

Each month can be posted once. PF is 12% of basic salary, and TDS is a percentage of gross. Salary TDS is recorded under section 192 on the TDS/TCS page.

### Cost centres
Create cost centres such as departments or projects, then split income and expense lines across them on the Vouchers page. The summary shows income, expense and net per centre for an optional date range; click one for its ledgers. Under **Budgets**, create a budget for a period and add targets per ledger, for all centres or one. Each line shows actual against budget and whether the variance is favourable.

### GST
Pick a **Month** (the previous month by default).

- **Returns**: output tax, input tax credit and net GST payable; GSTR-1 by section (B2B, B2C large, B2C others, nil rated, HSN summary, documents issued) and GSTR-3B tables 3.1, 3.2, 4 and 5. **Download** saves each as JSON in the GSTN layout to check in the GST offline tool and upload.
- **E-invoices and e-way bills**: the month's GST sales invoices with their IRN and e-way bill status. Download e-invoice JSON (registered buyers) to upload on the IRP, and e-way bill JSON (goods) once transport details are saved. Record the IRN, acknowledgement and e-way bill number from the portal with the edit icon. An invoice with an IRN cannot be edited or deleted; cancel it on the portal and clear the IRN first.
- **Input tax credit**: import GSTR-2B (JSON from the portal, or CSV) and compare it with your purchases. Each invoice is Matched, Mismatch (amounts differ), Probable (same supplier and amounts, different number), Only in books or Only in GSTR-2B.

### TDS/TCS
Choose **TDS** or **TCS** at the top.

- **Deductions**: every deduction in a date range with PAN, section, rate and challan. **Download CSV** to prepare returns.
- **Challans**: deductions waiting to be paid, by section and month, with the due date. **Pay** records the BSR code, challan serial number and interest (suggested when late), and posts the payment from a bank ledger. Deleting a challan makes its deductions unpaid again.
- **Sections**: rates for individuals/HUF, others and no PAN, and the per-payment and yearly limits. The defaults follow the Income-tax Act, 1961 for FY 2025-26; from 1 April 2026 the Income-tax Act, 2025 renumbers sections, so review them.

### Reports
Choose an optional **From** and **To** date. Trial balance and balance sheet are as at the To date; profit and loss covers the range.

- **Trial balance**: every ledger balance, with equal Dr and Cr totals.
- **Profit & loss**: sales and direct incomes, cost of goods sold (opening stock plus purchases less closing stock), direct expenses, gross profit, then indirect incomes and expenses down to net profit or loss.
- **Balance sheet**: assets against liabilities. A "Difference in opening balances" row appears if your opening balances do not net to zero.

### Settings
- **Business and GST**: legal and trade name, GSTIN (the state comes from it), address, PIN, TAN and whether e-invoicing applies to you.
- **Period lock**: no voucher dated on or before the lock date can be added, edited or deleted. Unlock to make changes.
- **Voucher number series**: every type starts with a Default series (`#1`, `#2`, ...). Add series with a prefix, suffix, digits and first number, such as `INV-0001`. A series with vouchers cannot be deleted.
- **Currencies**: set the base currency code and add foreign currencies with a rate in base currency per unit.

## Tips

- Fix a mistake by editing the voucher from the Day book.
- Lock a period once its books are final, for example after filing returns.
- Back up your data by copying `khata.db`.
- For how the app works internally, see the [architecture](ARCHITECTURE.md).
