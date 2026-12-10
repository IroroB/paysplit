import uuid
from datetime import UTC, datetime

from sqlalchemy import BigInteger, DateTime, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import Currency, TransactionStatus, TransactionType
from app.database import Base


class Transaction(Base):
    """
    Metadata record for every financial movement.
    Balances are DERIVED from LedgerEntry rows — this table is event metadata only.
    The unique constraint on idempotency_key prevents duplicate records from
    duplicate provider webhook deliveries.
    """
    __tablename__ = "transactions"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    reference: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, index=True
    )
    transaction_type: Mapped[TransactionType] = mapped_column(
        Enum(TransactionType), nullable=False, index=True
    )
    amount_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[Currency] = mapped_column(
        Enum(Currency), default=Currency.NGN, nullable=False
    )
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    narration: Mapped[str | None] = mapped_column(String(255), nullable=True)

    source_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    destination_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    destination_type: Mapped[str | None] = mapped_column(String(50), nullable=True)

    status: Mapped[TransactionStatus] = mapped_column(
        Enum(TransactionStatus), default=TransactionStatus.PENDING,
        nullable=False, index=True,
    )
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    provider_reference: Mapped[str | None] = mapped_column(
        String(255), nullable=True, index=True
    )
    # Unique per transfer instruction — Paystack honours this to prevent double-transfers
    idempotency_key: Mapped[str | None] = mapped_column(
        String(255), unique=True, nullable=True
    )

    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_retried_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    settled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )

    ledger_entries: Mapped[list["LedgerEntry"]] = relationship(
        "LedgerEntry", back_populates="transaction", lazy="select"
    )

    def __repr__(self) -> str:
        return f"<Transaction ref={self.reference} type={self.transaction_type} status={self.status}>"


class LedgerEntry(Base):
    """
    Double-entry ledger row. Every Transaction produces exactly one DEBIT and
    one CREDIT entry. Entries are immutable — reversals create new offsetting
    entries rather than modifying existing ones.
    """
    __tablename__ = "ledger_entries"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    transaction_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("transactions.id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )
    # Format: "salary:{user_id}" | "wallet:{wallet_id}" | "external:{beneficiary_id}"
    account_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    account_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entry_type: Mapped[str] = mapped_column(String(10), nullable=False)  # "debit" | "credit"
    amount_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="NGN", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )

    transaction: Mapped["Transaction"] = relationship(
        "Transaction", back_populates="ledger_entries"
    )

    def __repr__(self) -> str:
        return (
            f"<LedgerEntry {self.entry_type} {self.amount_kobo}kobo "
            f"account={self.account_id}>"
        )
