import uuid
from datetime import UTC, datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Enum, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import WalletCategory
from app.database import Base


class Wallet(Base):
    __tablename__ = "wallets"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[WalletCategory] = mapped_column(Enum(WalletCategory), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # NULL means no savings target is set
    target_amount_kobo: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    # Read-optimised cache; the ledger is authoritative for balances.
    # Updated by the ledger service on every allocation and movement.
    cached_balance_kobo: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )

    user: Mapped["User"] = relationship("User", back_populates="wallets")

    def __repr__(self) -> str:
        return f"<Wallet id={self.id} name={self.name}>"


from app.modules.users.models import User  # noqa: E402
