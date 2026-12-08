import csv
import io
import unittest
from decimal import Decimal

from app.exporter import export_csv, sanitize_csv_cell
from app.models import ExportPreset, RowOrder, TransactionRow
from app.validator import parse_amount, validate_statement


class TestValidatorAndExporter(unittest.TestCase):
    def test_parse_amount_variants(self) -> None:
        self.assertEqual(parse_amount("$1,234.56"), Decimal("1234.56"))
        self.assertEqual(parse_amount("(500.25)"), Decimal("-500.25"))
        self.assertEqual(parse_amount("250.00 DR"), Decimal("-250.00"))
        self.assertEqual(parse_amount("₹10,000.00 CR"), Decimal("10000.00"))
        self.assertIsNone(parse_amount("-"))
        self.assertIsNone(parse_amount(""))
        self.assertIsNone(parse_amount("not-a-number"))
        self.assertIsNone(parse_amount("nan"))
        self.assertIsNone(parse_amount("inf"))
        self.assertIsNone(parse_amount("-Infinity"))
        self.assertEqual(parse_amount("-100.00 DR"), Decimal("-100.00"))
        self.assertEqual(parse_amount("(-100.00)"), Decimal("-100.00"))

    def test_ascending_clean_statement(self) -> None:
        rows = [
            TransactionRow(0, "2026-01-01", "Opening deposit", credit=Decimal("1000.00"), balance=Decimal("1000.00")),
            TransactionRow(1, "2026-01-02", "Coffee shop", debit=Decimal("12.50"), balance=Decimal("987.50")),
            TransactionRow(2, "2026-01-03", "Client payout", credit=Decimal("500.00"), balance=Decimal("1487.50")),
        ]
        result = validate_statement(
            rows,
            opening_balance=Decimal("0.00"),
            closing_balance=Decimal("1487.50"),
        )
        self.assertEqual(result.order, RowOrder.ASCENDING)
        self.assertEqual(result.mismatch_count, 0)
        self.assertEqual(result.warnings, [])

    def test_descending_statement_auto_detected(self) -> None:
        # Newest-first order
        rows = [
            TransactionRow(0, "2026-01-03", "Client payout", credit=Decimal("500.00"), balance=Decimal("1487.50")),
            TransactionRow(1, "2026-01-02", "Coffee shop", debit=Decimal("12.50"), balance=Decimal("987.50")),
            TransactionRow(2, "2026-01-01", "Opening deposit", credit=Decimal("1000.00"), balance=Decimal("1000.00")),
        ]
        result = validate_statement(rows, opening_balance=Decimal("0.00"))
        self.assertEqual(result.order, RowOrder.DESCENDING)
        self.assertEqual(result.mismatch_count, 0)

    def test_mismatch_detected_and_cleared_after_inline_fix(self) -> None:
        rows = [
            TransactionRow(0, "2026-01-01", "Start", credit=Decimal("100.00"), balance=Decimal("100.00")),
            TransactionRow(1, "2026-01-02", "Misread digit", debit=Decimal("18.00"), balance=Decimal("87.00")),
            TransactionRow(2, "2026-01-03", "Next row", debit=Decimal("7.00"), balance=Decimal("80.00")),
        ]
        result = validate_statement(rows)
        self.assertEqual(result.mismatch_count, 1)
        self.assertTrue(rows[1].mismatch)
        self.assertEqual(rows[1].mismatch_delta, Decimal("5.00"))
        self.assertFalse(rows[2].mismatch)

        # Simulate inline edit fixing 18.00 -> 13.00
        rows[1].debit = Decimal("13.00")
        fixed = validate_statement(rows)
        self.assertEqual(fixed.mismatch_count, 0)
        self.assertFalse(rows[1].mismatch)

    def test_missing_balance_does_not_cascade_to_next_row(self) -> None:
        rows = [
            TransactionRow(0, "2026-01-01", "Row 1", credit=Decimal("100.00"), balance=Decimal("100.00")),
            TransactionRow(1, "2026-01-02", "Row 2", debit=Decimal("10.00"), balance=None),
            TransactionRow(2, "2026-01-03", "Row 3", debit=Decimal("5.00"), balance=Decimal("85.00")),
        ]
        result = validate_statement(rows, closing_balance=Decimal("85.00"))
        self.assertEqual(result.mismatch_count, 1)
        self.assertTrue(rows[1].mismatch)
        self.assertFalse(rows[2].mismatch)

    def test_empty_rows_with_mismatched_opening_closing(self) -> None:
        result = validate_statement(
            [],
            opening_balance=Decimal("100.00"),
            closing_balance=Decimal("250.00"),
        )
        self.assertEqual(result.mismatch_count, 1)
        self.assertEqual(len(result.warnings), 2)

    def test_closing_balance_preserves_existing_row_delta(self) -> None:
        rows = [
            TransactionRow(0, "2026-01-01", "Start", credit=Decimal("100.00"), balance=Decimal("100.00")),
            TransactionRow(1, "2026-01-02", "Bad row", debit=Decimal("10.00"), balance=Decimal("85.00")),
        ]
        result = validate_statement(rows, closing_balance=Decimal("90.00"))
        self.assertEqual(result.mismatch_count, 1)
        self.assertEqual(rows[1].mismatch_delta, Decimal("-5.00"))
        self.assertIn("does not match closing balance", rows[1].mismatch_reason)

    def test_csv_formula_injection_sanitized(self) -> None:
        self.assertEqual(sanitize_csv_cell("=CMD()"), "'=CMD()")
        self.assertEqual(sanitize_csv_cell("  +1+1"), "'  +1+1")
        self.assertEqual(sanitize_csv_cell("-SUM(A1:A2)"), "'-SUM(A1:A2)")
        self.assertEqual(sanitize_csv_cell("@malicious"), "'@malicious")
        self.assertEqual(sanitize_csv_cell("Normal Coffee Shop"), "Normal Coffee Shop")

    def test_export_presets(self) -> None:
        rows = [
            TransactionRow(0, "2026-01-02", "=BAD_FORMULA", debit=Decimal("12.50"), balance=Decimal("87.50")),
            TransactionRow(1, "2026-01-01", "Deposit", credit=Decimal("100.00"), balance=Decimal("100.00")),
        ]
        result = validate_statement(rows, order=RowOrder.DESCENDING)

        qb_csv = export_csv(result, ExportPreset.QUICKBOOKS)
        qb_rows = list(csv.reader(io.StringIO(qb_csv)))
        self.assertEqual(qb_rows[0], ["Date", "Description", "Amount"])
        # Chronological order: Deposit first, then =BAD_FORMULA
        self.assertEqual(qb_rows[1], ["2026-01-01", "Deposit", "100.00"])
        self.assertEqual(qb_rows[2], ["2026-01-02", "'=BAD_FORMULA", "-12.50"])

        xero_csv = export_csv(result, ExportPreset.XERO)
        xero_rows = list(csv.reader(io.StringIO(xero_csv)))
        self.assertEqual(xero_rows[0], ["Date", "Amount", "Payee", "Description"])
        self.assertEqual(xero_rows[1], ["2026-01-01", "100.00", "Deposit", "Deposit"])


if __name__ == "__main__":
    unittest.main()
