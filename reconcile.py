#!/usr/bin/env python3
"""csv-reconcile: match transactions between two CSV sources and flag what doesn't line up.

Built for the daily reality of operations work: a POS export on one side, a
ledger or processor report on the other, and the question "do these agree,
and if not, exactly where?"

    python reconcile.py pos.csv ledger.csv --key transaction_id --amount amount

Design decisions that matter:
  * Money is Decimal, never float. 0.1 + 0.2 != 0.3 is how reconciliation
    reports grow phantom pennies.
  * Amounts are NETTED per key before comparing: a sale and its refund under
    the same transaction id reconcile to their true net, matching how the
    money actually moved.
  * Output is machine-readable (CSV to stdout) and the exit code reflects the
    result (0 = reconciled, 1 = discrepancies), so it drops into cron or CI.
"""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path


@dataclass
class Reconciliation:
    """Result of comparing two netted transaction sets."""

    matched: list[str] = field(default_factory=list)
    missing_in_left: list[str] = field(default_factory=list)   # in right only
    missing_in_right: list[str] = field(default_factory=list)  # in left only
    amount_mismatches: list[tuple[str, Decimal, Decimal]] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return not (self.missing_in_left or self.missing_in_right or self.amount_mismatches)


def parse_amount(raw: str) -> Decimal:
    """Parse a money string defensively: currency symbols, thousands commas,
    and accounting-style (1,234.56) negatives all appear in real exports."""
    cleaned = raw.strip().replace(",", "").replace("$", "")
    negative = cleaned.startswith("(") and cleaned.endswith(")")
    if negative:
        cleaned = cleaned[1:-1]
    if not cleaned:
        raise InvalidOperation(f"empty amount: {raw!r}")
    value = Decimal(cleaned)
    return -value if negative else value


def load_netted(path: Path, key_col: str, amount_col: str) -> dict[str, Decimal]:
    """Read a CSV and return {key: netted amount}.

    Multiple rows per key are summed: a $500 sale and a -$500 return under
    one transaction id net to zero, which is the truth reconciliation cares
    about.
    """
    totals: dict[str, Decimal] = {}
    with path.open(newline="", encoding="utf-8-sig") as fh:  # -sig: Excel BOMs
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise SystemExit(f"{path}: empty file, no header row")
        for col in (key_col, amount_col):
            if col not in reader.fieldnames:
                raise SystemExit(
                    f"{path}: no column {col!r}. Found: {', '.join(reader.fieldnames)}"
                )
        for line_no, row in enumerate(reader, start=2):
            key = (row[key_col] or "").strip()
            if not key:
                continue  # blank keys can't be matched; skip, don't crash
            try:
                amount = parse_amount(row[amount_col] or "")
            except InvalidOperation:
                raise SystemExit(
                    f"{path}:{line_no}: unparseable amount {row[amount_col]!r} for key {key!r}"
                )
            totals[key] = totals.get(key, Decimal("0")) + amount
    return totals


def reconcile(left: dict[str, Decimal], right: dict[str, Decimal]) -> Reconciliation:
    result = Reconciliation()
    for key in sorted(left.keys() | right.keys()):
        in_left, in_right = key in left, key in right
        if in_left and not in_right:
            result.missing_in_right.append(key)
        elif in_right and not in_left:
            result.missing_in_left.append(key)
        elif left[key] != right[key]:
            result.amount_mismatches.append((key, left[key], right[key]))
        else:
            result.matched.append(key)
    return result


def write_report(result: Reconciliation, left_name: str, right_name: str) -> None:
    writer = csv.writer(sys.stdout)
    writer.writerow(["status", "key", f"{left_name}_amount", f"{right_name}_amount"])
    for key, l_amt, r_amt in result.amount_mismatches:
        writer.writerow(["AMOUNT_MISMATCH", key, l_amt, r_amt])
    for key in result.missing_in_right:
        writer.writerow([f"ONLY_IN_{left_name.upper()}", key, "", ""])
    for key in result.missing_in_left:
        writer.writerow([f"ONLY_IN_{right_name.upper()}", key, "", ""])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("left", type=Path, help="first CSV (e.g. POS export)")
    parser.add_argument("right", type=Path, help="second CSV (e.g. ledger/processor report)")
    parser.add_argument("--key", required=True, help="column that identifies a transaction")
    parser.add_argument("--amount", required=True, help="money column to compare")
    args = parser.parse_args(argv)

    left = load_netted(args.left, args.key, args.amount)
    right = load_netted(args.right, args.key, args.amount)
    result = reconcile(left, right)

    write_report(result, args.left.stem, args.right.stem)
    print(
        f"# {len(result.matched)} matched, "
        f"{len(result.amount_mismatches)} amount mismatches, "
        f"{len(result.missing_in_right)} only in {args.left.stem}, "
        f"{len(result.missing_in_left)} only in {args.right.stem}",
        file=sys.stderr,
    )
    return 0 if result.clean else 1


if __name__ == "__main__":
    raise SystemExit(main())
