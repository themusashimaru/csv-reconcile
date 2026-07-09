"""Tests for csv-reconcile. Stdlib only: python -m unittest"""

from __future__ import annotations

import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from reconcile import Reconciliation, load_netted, main, parse_amount, reconcile


class ParseAmountTests(unittest.TestCase):
    def test_plain(self) -> None:
        self.assertEqual(parse_amount("125.50"), Decimal("125.50"))

    def test_currency_symbol_and_thousands(self) -> None:
        self.assertEqual(parse_amount("$1,234.56"), Decimal("1234.56"))

    def test_negative(self) -> None:
        self.assertEqual(parse_amount("-42.00"), Decimal("-42.00"))

    def test_accounting_negative(self) -> None:
        self.assertEqual(parse_amount("(500.00)"), Decimal("-500.00"))

    def test_no_float_drift(self) -> None:
        # The reason money is Decimal: 0.1+0.2 style drift must not exist.
        self.assertEqual(
            parse_amount("0.1") + parse_amount("0.2"), Decimal("0.3")
        )


class ReconcileTests(unittest.TestCase):
    def test_perfect_match(self) -> None:
        r = reconcile({"t1": Decimal("10")}, {"t1": Decimal("10")})
        self.assertTrue(r.clean)
        self.assertEqual(r.matched, ["t1"])

    def test_amount_mismatch(self) -> None:
        r = reconcile({"t1": Decimal("10")}, {"t1": Decimal("12")})
        self.assertFalse(r.clean)
        self.assertEqual(r.amount_mismatches, [("t1", Decimal("10"), Decimal("12"))])

    def test_missing_both_directions(self) -> None:
        r = reconcile({"a": Decimal("1")}, {"b": Decimal("1")})
        self.assertEqual(r.missing_in_right, ["a"])
        self.assertEqual(r.missing_in_left, ["b"])


class NettingTests(unittest.TestCase):
    def _csv(self, content: str) -> Path:
        f = tempfile.NamedTemporaryFile(
            "w", suffix=".csv", delete=False, encoding="utf-8"
        )
        f.write(content)
        f.close()
        return Path(f.name)

    def test_sale_and_return_net(self) -> None:
        # A sale and its refund under one id must net, mirroring how the
        # money moved. Sold-then-returned reconciles to zero, not to two rows.
        path = self._csv("txn,amount\nT1,500.00\nT1,-500.00\nT2,75.00\n")
        totals = load_netted(path, "txn", "amount")
        self.assertEqual(totals, {"T1": Decimal("0.00"), "T2": Decimal("75.00")})

    def test_excel_bom_and_blank_keys(self) -> None:
        path = self._csv("﻿txn,amount\nT1,10.00\n,99.00\n")
        totals = load_netted(path, "txn", "amount")
        self.assertEqual(totals, {"T1": Decimal("10.00")})

    def test_missing_column_is_a_clear_error(self) -> None:
        path = self._csv("id,amt\nT1,10\n")
        with self.assertRaises(SystemExit):
            load_netted(path, "txn", "amt")


class EndToEndTests(unittest.TestCase):
    def _csv(self, content: str) -> Path:
        f = tempfile.NamedTemporaryFile(
            "w", suffix=".csv", delete=False, encoding="utf-8"
        )
        f.write(content)
        f.close()
        return Path(f.name)

    def test_exit_codes(self) -> None:
        left = self._csv("txn,amount\nT1,10.00\n")
        right_same = self._csv("txn,amount\nT1,10.00\n")
        right_diff = self._csv("txn,amount\nT1,11.00\n")
        self.assertEqual(
            main([str(left), str(right_same), "--key", "txn", "--amount", "amount"]), 0
        )
        self.assertEqual(
            main([str(left), str(right_diff), "--key", "txn", "--amount", "amount"]), 1
        )


if __name__ == "__main__":
    unittest.main()
