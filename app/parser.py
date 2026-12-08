import io
import re
from decimal import Decimal
from typing import Optional

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.models import StatementResult, TransactionRow
from app.validator import parse_amount, validate_statement


class StatementParseError(ValueError):
    """Raised when a PDF cannot be parsed (encrypted, scanned, or malformed)."""


_DATE_RE = re.compile(
    r"^(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|"
    r"\d{1,2}\s+[A-Za-z]{3}\s+\d{2,4}|[A-Za-z]{3}\s+\d{1,2},?\s+\d{2,4})$"
)
_LINE_DATE_PREFIX_RE = re.compile(
    r"^(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|"
    r"\d{1,2}\s+[A-Za-z]{3}\s+\d{2,4}|[A-Za-z]{3}\s+\d{1,2},?\s+\d{2,4})\s+(.+)$"
)
_OPENING_RE = re.compile(r"(?:opening|beginning|previous)\s+balance[:\s]+([($€£₹,\d.\-+]+)", re.IGNORECASE)
_CLOSING_RE = re.compile(r"(?:closing|ending|new)\s+balance[:\s]+([($€£₹,\d.\-+]+)", re.IGNORECASE)
_SKIP_DESC_RE = re.compile(
    r"^(?:balance\s+(?:brought|carried)\s+forward|page\s+\d+|subtotal|total)$",
    re.IGNORECASE,
)
_AMOUNT_TOKEN_RE = re.compile(
    r"[($€£₹\-+]?[\d,]+\.\d{2}[)]?(?:\s*(?:DR|CR))?",
    re.IGNORECASE,
)


def _is_header_line(line: str) -> bool:
    low = line.lower()
    return "date" in low and (
        "balance" in low or "debit" in low or "credit" in low or "amount" in low
    )


def _split_layout_columns(line: str) -> list[str]:
    return [part.strip() for part in re.split(r"\s{2,}|\|", line.strip()) if part.strip()]


def _is_debit_col(col: str) -> bool:
    return any(k in col for k in ("debit", "withdraw", "paid out")) or bool(re.search(r"\bdr\b", col))


def _is_credit_col(col: str) -> bool:
    return any(k in col for k in ("credit", "deposit", "paid in")) or bool(re.search(r"\bcr\b", col))


def _map_columns(header: list[str]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for idx, raw in enumerate(header):
        col = raw.strip().lower()
        if not col:
            continue
        if "date" in col and "date" not in mapping:
            mapping["date"] = idx
        elif any(k in col for k in ("description", "particular", "detail", "narration", "memo")) and "description" not in mapping:
            mapping["description"] = idx
        elif _is_debit_col(col) and "debit" not in mapping:
            mapping["debit"] = idx
        elif _is_credit_col(col) and "credit" not in mapping:
            mapping["credit"] = idx
        elif "amount" in col and "amount" not in mapping:
            mapping["amount"] = idx
        elif "balance" in col and "balance" not in mapping:
            mapping["balance"] = idx
    return mapping


def _map_header_spans(raw_line: str) -> dict[str, float]:
    """Return horizontal character center positions for debit/credit header columns."""
    spans: dict[str, float] = {}
    for m in re.finditer(r"[^\s|]+(?:\s[^\s|]+)*", raw_line):
        col = m.group(0).strip().lower()
        center = (m.start() + m.end()) / 2.0
        if "date" in col or any(k in col for k in ("description", "particular", "detail", "narration", "memo")):
            continue
        if _is_debit_col(col) and "debit" not in spans:
            spans["debit"] = center
        elif _is_credit_col(col) and "credit" not in spans:
            spans["credit"] = center
    return spans


def _parse_amount_columns(
    rest: str,
    raw_line: str,
    header_map: dict[str, int],
    header_spans: dict[str, float],
    full_cells: list[str],
) -> tuple[str, Decimal, Decimal, Optional[Decimal]] | None:
    """Extract (description, debit, credit, balance) from a transaction line."""
    # If header has both debit and credit and cell count matches, use positional columns
    if (
        "debit" in header_map
        and "credit" in header_map
        and "balance" in header_map
        and len(full_cells) == len(header_map)
    ):
        desc = full_cells[header_map["description"]] if "description" in header_map else ""
        d_val = parse_amount(full_cells[header_map["debit"]])
        c_val = parse_amount(full_cells[header_map["credit"]])
        b_val = parse_amount(full_cells[header_map["balance"]])
        return (
            desc,
            abs(d_val) if d_val is not None else Decimal("0.00"),
            abs(c_val) if c_val is not None else Decimal("0.00"),
            b_val,
        )

    amounts = list(_AMOUNT_TOKEN_RE.finditer(rest))
    if len(amounts) < 2:
        return None

    bal_val = parse_amount(amounts[-1].group(0))
    if len(amounts) >= 3 and "debit" in header_map and "credit" in header_map:
        d_val = parse_amount(amounts[-3].group(0))
        c_val = parse_amount(amounts[-2].group(0))
        desc = rest[: amounts[-3].start()].strip()
        return (
            desc,
            abs(d_val) if d_val is not None else Decimal("0.00"),
            abs(c_val) if c_val is not None else Decimal("0.00"),
            bal_val,
        )

    amt_match = amounts[-2]
    amt_val = parse_amount(amt_match.group(0))
    desc = rest[: amt_match.start()].strip()

    debit_val = Decimal("0.00")
    credit_val = Decimal("0.00")
    if amt_val is not None:
        if amt_val < 0:
            debit_val = abs(amt_val)
        elif "debit" in header_spans and "credit" in header_spans:
            raw_amounts = list(_AMOUNT_TOKEN_RE.finditer(raw_line))
            if len(raw_amounts) >= 2:
                raw_amt = raw_amounts[-2]
                amt_center = (raw_amt.start() + raw_amt.end()) / 2.0
                if abs(amt_center - header_spans["debit"]) <= abs(amt_center - header_spans["credit"]):
                    debit_val = amt_val
                else:
                    credit_val = amt_val
            else:
                credit_val = amt_val
        else:
            credit_val = amt_val

    return desc, debit_val, credit_val, bal_val


def parse_statement_pdf(pdf_bytes: bytes) -> StatementResult:
    """Parse a digital bank statement PDF and validate its running balances."""
    if not pdf_bytes:
        raise StatementParseError("Uploaded file is empty.")

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
    except PdfReadError as exc:
        raise StatementParseError(f"Could not read PDF file: {exc}") from exc
    except Exception as exc:
        raise StatementParseError(f"Could not read PDF file: {exc}") from exc

    if reader.is_encrypted:
        raise StatementParseError(
            "Password-protected PDF detected. Please unlock the PDF before uploading."
        )

    if not reader.pages:
        raise StatementParseError("PDF contains no pages.")

    page_texts: list[str] = []
    for page in reader.pages:
        try:
            text = page.extract_text(extraction_mode="layout") or ""
        except Exception:
            text = page.extract_text() or ""
        page_texts.append(text)

    total_chars = sum(len(t.strip()) for t in page_texts)
    if total_chars < 10:
        raise StatementParseError(
            "Scanned or image-only PDF detected. Only digital PDFs with selectable text are supported in v1."
        )

    rows: list[TransactionRow] = []
    opening_balance: Optional[Decimal] = None
    closing_balance: Optional[Decimal] = None
    header_map: dict[str, int] = {}
    header_spans: dict[str, float] = {}

    for page_num, text in enumerate(page_texts, start=1):
        if opening_balance is None:
            m_open = _OPENING_RE.search(text)
            if m_open:
                opening_balance = parse_amount(m_open.group(1))
        m_close = _CLOSING_RE.search(text)
        if m_close:
            closing_balance = parse_amount(m_close.group(1))

        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue

            if _is_header_line(line):
                detected = _map_columns(_split_layout_columns(line))
                if detected:
                    header_map = detected
                    header_spans = _map_header_spans(raw_line)
                continue

            m_date = _LINE_DATE_PREFIX_RE.match(line)
            if m_date:
                date_val = m_date.group(1).strip()
                rest = m_date.group(2).strip()
                cells = _split_layout_columns(line)
                parsed = _parse_amount_columns(rest, raw_line, header_map, header_spans, cells)
                if parsed is not None:
                    desc_val, debit_val, credit_val, bal_val = parsed
                    if _SKIP_DESC_RE.match(desc_val):
                        continue
                    rows.append(
                        TransactionRow(
                            row_index=len(rows),
                            date=date_val,
                            description=desc_val,
                            debit=debit_val,
                            credit=credit_val,
                            balance=bal_val,
                            page=page_num,
                        )
                    )
                    continue

            # Multi-line description continuation (same page only)
            if (
                rows
                and rows[-1].page == page_num
                and not _DATE_RE.match(line)
                and not _AMOUNT_TOKEN_RE.search(line)
                and not _SKIP_DESC_RE.match(line)
                and not _OPENING_RE.search(line)
                and not _CLOSING_RE.search(line)
            ):
                rows[-1].description = f"{rows[-1].description} {line}".strip()

    return validate_statement(
        rows,
        opening_balance=opening_balance,
        closing_balance=closing_balance,
    )
