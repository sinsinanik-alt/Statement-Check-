from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Optional


class RowOrder(str, Enum):
    ASCENDING = "ascending"   # Oldest first
    DESCENDING = "descending" # Newest first
    UNKNOWN = "unknown"


class ExportPreset(str, Enum):
    STANDARD = "standard"
    QUICKBOOKS = "quickbooks"
    XERO = "xero"


@dataclass
class TransactionRow:
    """Single parsed transaction line from a bank statement."""

    row_index: int
    date: str
    description: str
    debit: Decimal = Decimal("0.00")
    credit: Decimal = Decimal("0.00")
    balance: Optional[Decimal] = None
    page: int = 1
    mismatch: bool = False
    mismatch_delta: Optional[Decimal] = None
    mismatch_reason: str = ""


@dataclass
class StatementResult:
    """Parsed and validated statement output."""

    rows: list[TransactionRow] = field(default_factory=list)
    order: RowOrder = RowOrder.UNKNOWN
    opening_balance: Optional[Decimal] = None
    closing_balance: Optional[Decimal] = None
    mismatch_count: int = 0
    warnings: list[str] = field(default_factory=list)
