# csv-reconcile

![CI](https://github.com/themusashimaru/csv-reconcile/actions/workflows/ci.yml/badge.svg)

Match transactions between two CSV sources and get a precise report of what doesn't line up. Zero dependencies, Python 3.10+.

Built from the daily reality of retail operations: a POS export on one side, a ledger or payment-processor report on the other, and the question that actually matters at close: **do these agree, and if not, exactly where?**

## Usage

```bash
python reconcile.py pos_export.csv processor_report.csv --key transaction_id --amount amount
```

Output is CSV on stdout (pipe it anywhere), a summary on stderr, and an exit code you can build on: `0` when fully reconciled, `1` when there are discrepancies, so it drops straight into cron or CI.

```
status,key,pos_export_amount,processor_report_amount
AMOUNT_MISMATCH,TXN-1042,150.00,105.00
ONLY_IN_POS_EXPORT,TXN-1077,,
# 214 matched, 1 amount mismatches, 1 only in pos_export, 0 only in processor_report
```

## Design decisions (the part that matters)

- **Money is `Decimal`, never float.** `0.1 + 0.2 != 0.3` in floats is how reconciliation reports grow phantom pennies that waste hours.
- **Amounts are netted per key before comparing.** A $500 sale and its $500 return under the same transaction id reconcile to zero, because that's how the money actually moved. Row-by-row matching calls that two discrepancies; netting calls it the truth.
- **Real-world exports are hostile.** Excel BOMs, `$1,234.56`, accounting-style `(500.00)` negatives, and blank key rows are all handled, because they all appear in real files.
- **Errors are precise.** A bad amount tells you the file, line, and value. A missing column lists what columns exist. Reconciliation tools are used at the end of long days; they shouldn't add mysteries.

## Tests

```bash
python -m unittest
```

Covers amount parsing (including float-drift protection), netting semantics, both directions of missing transactions, and CLI exit codes. CI runs the suite on every push.

## License

MIT
