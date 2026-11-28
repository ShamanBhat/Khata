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
Record a transaction.

1. Pick a **Type** and **Date**.
2. Add lines. Choose Dr or Cr, a ledger and an amount.
3. Add a narration (optional) and press **Save voucher**.

| Type | Use it for | Rule |
|---|---|---|
| Payment | Money going out | Needs a cash or bank ledger |
| Receipt | Money coming in | Needs a cash or bank ledger |
| Contra | Moving money between cash and bank | Only cash and bank ledgers |
| Journal | Adjustments | None |
| Sales | Selling goods | Optional stock items |
| Purchase | Buying goods | Optional stock items |

For **Sales** and **Purchase**, you can link stock items with a quantity and rate. **Fill amounts from items** sets the line amounts to the total. A sale is rejected if it exceeds the stock on hand.

Example, receiving 500 for a sale in cash: Dr Cash 500, Cr Sales 500, type Receipt.

### Day book
Every voucher, newest first. The bin icon deletes a voucher and its stock movements. Deleting a payroll posting also deletes its salary payment.

### Ledgers
Create a ledger by giving a name, group and opening balance (Dr or Cr). Click any ledger to see its statement with a running balance.

### Stock
- **Add item**: name, unit, opening quantity and rate.
- **Record movement**: manual In or Out entry. Out cannot exceed the stock on hand.
- **Stock summary**: quantity, average rate and value per item. The average is weighted across opening stock and all inward movements.

Movements recorded here do not create accounting entries. Use a Sales or Purchase voucher when money is involved.

### Payroll
1. **Add employee** with basic, HRA, allowances, TDS % and whether PF applies.
2. Review the monthly pay list: gross, PF, TDS and net.
3. Choose a month and press **Post payroll**. This books the salary expense and liabilities.
4. Press **Pay** in the history list and pick the cash or bank ledger to record the payment.

Each month can be posted once. PF is 12% of basic salary, and TDS is a percentage of gross.

### Reports
- **Trial balance**: every ledger balance, with equal Dr and Cr totals.
- **Profit & loss**: income and expenses, including opening and closing stock, ending in net profit or loss.
- **Balance sheet**: assets against liabilities. A "Difference in opening balances" row appears if your opening balances do not net to zero.

## Tips

- Fix a mistake by deleting the voucher and entering it again.
- Back up your data by copying `khata.db`.
- For how the app works internally, see the [architecture](ARCHITECTURE.md).
