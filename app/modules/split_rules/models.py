import uuid
from datetime import UTC, datetime

from sqlalchemy import BigInteger, DateTime, Enum, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import AllocationMethod, DestinationType, SplitRuleStatus
from app.database import Base


class SplitRule(Base):
    __tablename__ = "split_rules"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)

    destination_type: Mapped[DestinationType] = mapped_column(
        Enum(DestinationType), nullable=False
    )
    destination_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), nullable=False, index=True
    )

    allocation_method: Mapped[AllocationMethod] = mapped_column(
        Enum(AllocationMethod), nullable=False
    )
    # FIXED: amount in kobo
    # PERCENTAGE: basis points (e.g. 10.5% → 1050)
    # Stored as integer — no floating-point money anywhere in the system
    allocation_value: Mapped[int] = mapped_column(BigInteger, nullable=False)

    # 1 = highest priority, 10 = lowest
    priority: Mapped[int] = mapped_column(Integer, nullable=False)

    status: Mapped[SplitRuleStatus] = mapped_column(
        Enum(SplitRuleStatus), default=SplitRuleStatus.DRAFT, nullable=False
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

    user: Mapped["User"] = relationship("User", back_populates="split_rules")
    rule_executions: Mapped[list["SplitRuleExecution"]] = relationship(
        "SplitRuleExecution", back_populates="split_rule", lazy="select"
    )

    @property
    def allocation_percentage(self) -> float:
        """Return the percentage as a float (e.g. 1050 bp → 10.5%)."""
        if self.allocation_method != AllocationMethod.PERCENTAGE:
            raise ValueError("allocation_percentage is only valid for PERCENTAGE rules.")
        return self.allocation_value / 100

    def __repr__(self) -> str:
        return f"<SplitRule id={self.id} name={self.name} priority={self.priority}>"


from app.modules.users.models import User  # noqa: E402
from app.modules.split_engine.models import SplitRuleExecution  # noqa: E402
