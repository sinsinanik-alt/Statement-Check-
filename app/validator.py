from decimal import Decimal, InvalidOperation
from typing import Optional

from app.models import RowOrder, StatementResult, TransactionRow


def parse_amount(raw: Optional[str | int | float | Decimal]) -> Optional[Decimal]:
    """Parse a currency string into Decimal, returning None if empty or invalid."""
    if raw is None:
        return None
    if isinstance(raw, Decimal):
        return raw if raw.is_finite() else None
    text = str(raw).strip()
    if not text or text in {"-", "—", "N/A"}:
        return None

    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()

    for token in ("$", "€", "£", "₹", ",", " "):
        text = text.replace(token, "")

    if text.upper().endswith("DR"):
        negative = True
        text = text[:-2].strip()
    elif text.upper().endswith("CR"):
        text = text[:-2].strip()

    try:
        value = Decimal(text)
    except InvalidOperation:
        return None

    if not value.is_finite():
        return None

    return -abs(value) if negative else value


def detect_row_order(rows: list[TransactionRow]) -> RowOrder:
    """Infer chronological order (ascending vs descending) from balance transitions."""
    if len(rows) < 2:
        return RowOrder.ASCENDING

    asc_hits = 0
    desc_hits = 0
    for idx in range(1, len(rows)):
        prev_row = rows[idx - 1]
        curr_row = rows[idx]
        if prev_row.balance is None or curr_row.balance is None:
            continue

        # Ascending: prev_row happened before curr_row
        if prev_row.balance + curr_row.credit - curr_row.debit == curr_row.balance:
            asc_hits += 1

        # Descending: curr_row happened before prev_row
        if curr_row.balance + prev_row.credit - prev_row.debit == prev_row.balance:
            desc_hits += 1

    if desc_hits > asc_hits:
        return RowOrder.DESCENDING
    return RowOrder.ASCENDING


def validate_statement(
    rows: list[TransactionRow],
    opening_balance: Optional[Decimal] = None,
    closing_balance: Optional[Decimal] = None,
    order: Optional[RowOrder] = None,
) -> StatementResult:
    """Validate running balances across all rows and flag any math mismatches."""
    detected_order = order if order and order != RowOrder.UNKNOWN else detect_row_order(rows)
    warnings: list[str] = []

    for row in rows:
        row.mismatch = False
        row.mismatch_delta = None
        row.mismatch_reason = ""

    if not rows:
        empty_warnings = ["No transactions found."]
        empty_mismatches = 0
        if (
            opening_balance is not None
            and closing_balance is not None
            and opening_balance != closing_balance
        ):
            empty_mismatches = 1
            empty_warnings.append(
                f"Opening balance {opening_balance:.2f} does not match closing balance {closing_balance:.2f} with zero transactions."
            )
        return StatementResult(
            rows=rows,
            order=detected_order,
            opening_balance=opening_balance,
            closing_balance=closing_balance,
            mismatch_count=empty_mismatches,
            warnings=empty_warnings,
        )

    chronological = list(rows) if detected_order == RowOrder.ASCENDING else list(reversed(rows))

    prev_balance: Optional[Decimal] = opening_balance
    for pos, row in enumerate(chronological):
        if row.balance is None:
            row.mismatch = True
            row.mismatch_reason = "Missing row balance; cannot verify running math."
            if prev_balance is not None:
                prev_balance = prev_balance + row.credit - row.debit
            continue

        if prev_balance is not None:
            expected = prev_balance + row.credit - row.debit
            if expected != row.balance:
                delta = row.balance - expected
                row.mismatch = True
                row.mismatch_delta = delta
                label = "opening balance" if (pos == 0 and opening_balance is not None) else "previous row"
                row.mismatch_reason = (
                    f"Expected balance {expected:.2f} from {label} ({prev_balance:.2f}), "
                    f"got {row.balance:.2f} (delta {delta:+.2f})."
                )

        prev_balance = row.balance

    if closing_balance is not None:
        last_row = chronological[-1]
        if last_row.balance is None:
            msg = (
                f"Final row balance is missing; cannot verify closing balance {closing_balance:.2f}."
            )
            last_row.mismatch = True
            last_row.mismatch_reason = f"{last_row.mismatch_reason} {msg}".strip()
            warnings.append(msg)
        elif last_row.balance != closing_balance:
            delta = closing_balance - last_row.balance
            last_row.mismatch = True
            if last_row.mismatch_delta is None:
                last_row.mismatch_delta = delta
            msg = f"Final row balance {last_row.balance:.2f} does not match closing balance {closing_balance:.2f}."
            last_row.mismatch_reason = f"{last_row.mismatch_reason} {msg}".strip()
            warnings.append(msg)

    mismatch_count = sum(1 for r in rows if r.mismatch)
    return StatementResult(
        rows=rows,
        order=detected_order,
        opening_balance=opening_balance,
        closing_balance=closing_balance,
        mismatch_count=mismatch_count,
        warnings=warnings,
    )
