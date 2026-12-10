from datetime import datetime

from pydantic import BaseModel

from app.core.enums import Currency, TransactionStatus, TransactionType


class TransactionResponse(BaseModel):
    id: str
    reference: str
    transaction_type: TransactionType
    amount_kobo: int
    currency: Currency
    description: str | None
    narration: str | None
    source_id: str | None
    source_type: str | None
    destination_id: str | None
    destination_type: str | None
    status: TransactionStatus
    failure_reason: str | None
    provider_reference: str | None
    settled_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class LedgerEntryResponse(BaseModel):
    id: str
    account_id: str
    account_type: str
    entry_type: str
    amount_kobo: int
    currency: str
    created_at: datetime

    model_config = {"from_attributes": True}


class TransactionDetailResponse(TransactionResponse):
    retry_count: int
    last_retried_at: datetime | None
    ledger_entries: list[LedgerEntryResponse] = []


class StatementRequest(BaseModel):
    start_date: datetime
    end_date: datetime
    format: str = "pdf"  # "pdf" | "csv"
