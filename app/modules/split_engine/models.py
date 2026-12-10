import uuid
from datetime import UTC, datetime

from sqlalchemy import BigInteger, DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import SplitExecutionStatus, SplitRuleExecutionStatus
from app.database import Base


class SplitExecution(Base):
    """
    One record per salary payment per pay cycle.
    The unique constraint on salary_transaction_id is the database-level
    guarantee that the same salary payment can never trigger two executions.
    """
    __tablename__ = "split_executions"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    # The salary Transaction that triggered this execution
    salary_transaction_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("transactions.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,  # Database-level duplicate execution prevention
    )
    # "automatic" | "manual" | "admin_test"
    trigger: Mapped[str] = mapped_column(String(20), nullable=False, default="automatic")

    # Snapshot amounts — all in kobo
    salary_amount_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_allocated_kobo: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    total_transferred_kobo: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    remaining_kobo: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)

    status: Mapped[SplitExecutionStatus] = mapped_column(
        Enum(SplitExecutionStatus), default=SplitExecutionStatus.PENDING, nullable=False
    )
    executed_at: Mapped[datetime | None] = mapped_column(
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

    user: Mapped["User"] = relationship("User", back_populates="split_executions")
    salary_transaction: Mapped["Transaction"] = relationship(
        "Transaction", foreign_keys=[salary_transaction_id], lazy="select"
    )
    rule_executions: Mapped[list["SplitRuleExecution"]] = relationship(
        "SplitRuleExecution", back_populates="split_execution", lazy="select"
    )

    def __repr__(self) -> str:
        return f"<SplitExecution id={self.id} status={self.status}>"


class SplitRuleExecution(Base):
    """One row per rule evaluated within a SplitExecution."""
    __tablename__ = "split_rule_executions"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    split_execution_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("split_executions.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    split_rule_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("split_rules.id", ondelete="RESTRICT"),
        nullable=False,
    )
    transaction_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("transactions.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Snapshot of rule at execution time — preserved even if the rule is later edited
    rule_name: Mapped[str] = mapped_column(String(150), nullable=False)
    destination_type: Mapped[str] = mapped_column(String(20), nullable=False)
    destination_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    destination_name: Mapped[str] = mapped_column(String(255), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    allocation_method: Mapped[str] = mapped_column(String(20), nullable=False)
    allocation_value: Mapped[int] = mapped_column(BigInteger, nullable=False)

    # Amounts in kobo
    requested_amount_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actual_amount_kobo: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    available_at_execution_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)

    status: Mapped[SplitRuleExecutionStatus] = mapped_column(
        Enum(SplitRuleExecutionStatus), nullable=False
    )
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )

    split_execution: Mapped["SplitExecution"] = relationship(
        "SplitExecution", back_populates="rule_executions"
    )
    split_rule: Mapped["SplitRule"] = relationship(
        "SplitRule", back_populates="rule_executions"
    )
    transaction: Mapped["Transaction | None"] = relationship(
        "Transaction", foreign_keys=[transaction_id], lazy="select"
    )


from app.modules.users.models import User  # noqa: E402
from app.modules.transactions.models import Transaction  # noqa: E402
from app.modules.split_rules.models import SplitRule  # noqa: E402
