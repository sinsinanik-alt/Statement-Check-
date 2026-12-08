import csv
import io
from decimal import Decimal

from app.models import ExportPreset, RowOrder, StatementResult, TransactionRow

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: str) -> str:
    """Neutralize spreadsheet formula injection on text cells."""
    if not value:
        return ""
    stripped = value.lstrip()
    if value.startswith(_FORMULA_PREFIXES) or stripped.startswith(_FORMULA_PREFIXES):
        return f"'{value}"
    return value


def _signed_amount(row: TransactionRow) -> Decimal:
    return row.credit - row.debit


def export_csv(result: StatementResult, preset: ExportPreset = ExportPreset.STANDARD) -> str:
    """Serialize validated statement rows into a sanitized CSV string."""
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")

    rows = (
        list(reversed(result.rows))
        if result.order == RowOrder.DESCENDING
        else list(result.rows)
    )

    if preset == ExportPreset.QUICKBOOKS:
        writer.writerow(["Date", "Description", "Amount"])
        for row in rows:
            writer.writerow([
                sanitize_csv_cell(row.date),
                sanitize_csv_cell(row.description),
                f"{_signed_amount(row):.2f}",
            ])
    elif preset == ExportPreset.XERO:
        writer.writerow(["Date", "Amount", "Payee", "Description"])
        for row in rows:
            desc = sanitize_csv_cell(row.description)
            writer.writerow([
                sanitize_csv_cell(row.date),
                f"{_signed_amount(row):.2f}",
                desc,
                desc,
            ])
    else:
        writer.writerow(["Date", "Description", "Debit", "Credit", "Balance", "Status"])
        for row in rows:
            status = f"MISMATCH: {row.mismatch_reason}" if row.mismatch else "OK"
            writer.writerow([
                sanitize_csv_cell(row.date),
                sanitize_csv_cell(row.description),
                f"{row.debit:.2f}" if row.debit else "",
                f"{row.credit:.2f}" if row.credit else "",
                f"{row.balance:.2f}" if row.balance is not None else "",
                sanitize_csv_cell(status),
            ])

    return output.getvalue()
