import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import KYCIdentifierType, KYCStatus, UserStatus, VirtualAccountStatus
from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False, index=True
    )
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    country_code: Mapped[str | None] = mapped_column(String(3), nullable=True)
    phone_number: Mapped[str | None] = mapped_column(String(30), nullable=True)
    expected_salary_day: Mapped[int | None] = mapped_column(Integer, nullable=True)

    status: Mapped[UserStatus] = mapped_column(
        Enum(UserStatus), default=UserStatus.ACTIVE, nullable=False
    )
    kyc_status: Mapped[KYCStatus] = mapped_column(
        Enum(KYCStatus), default=KYCStatus.NOT_STARTED, nullable=False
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

    # Relationships
    kyc_record: Mapped["KYCRecord | None"] = relationship(
        "KYCRecord", back_populates="user", uselist=False, lazy="select"
    )
    virtual_account: Mapped["VirtualAccount | None"] = relationship(
        "VirtualAccount", back_populates="user", uselist=False, lazy="select"
    )
    wallets: Mapped[list["Wallet"]] = relationship(
        "Wallet", back_populates="user", lazy="select"
    )
    beneficiaries: Mapped[list["Beneficiary"]] = relationship(
        "Beneficiary", back_populates="user", lazy="select"
    )
    split_rules: Mapped[list["SplitRule"]] = relationship(
        "SplitRule", back_populates="user", lazy="select"
    )
    split_executions: Mapped[list["SplitExecution"]] = relationship(
        "SplitExecution", back_populates="user", lazy="select"
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        "AuditLog", back_populates="user", lazy="select"
    )

    def __repr__(self) -> str:
        return f"<User id={self.id} email={self.email}>"


class KYCRecord(Base):
    __tablename__ = "kyc_records"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True, nullable=False,
    )
    identifier_type: Mapped[KYCIdentifierType | None] = mapped_column(
        Enum(KYCIdentifierType), nullable=True
    )
    identifier_value: Mapped[str | None] = mapped_column(String(50), nullable=True)
    provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    provider_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)

    identity_status: Mapped[KYCStatus] = mapped_column(
        Enum(KYCStatus), default=KYCStatus.NOT_STARTED, nullable=False
    )
    liveness_status: Mapped[str] = mapped_column(
        String(50), default="not_started", nullable=False
    )
    liveness_provider_reference: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_provider_response: Mapped[str | None] = mapped_column(Text, nullable=True)

    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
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

    user: Mapped["User"] = relationship("User", back_populates="kyc_record")


class VirtualAccount(Base):
    __tablename__ = "virtual_accounts"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True, nullable=False,
    )
    account_number: Mapped[str] = mapped_column(String(20), nullable=False)
    account_name: Mapped[str] = mapped_column(String(255), nullable=False)
    bank_name: Mapped[str] = mapped_column(String(255), nullable=False)
    bank_code: Mapped[str] = mapped_column(String(20), nullable=False)
    provider_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[VirtualAccountStatus] = mapped_column(
        Enum(VirtualAccountStatus), default=VirtualAccountStatus.PENDING, nullable=False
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

    user: Mapped["User"] = relationship("User", back_populates="virtual_account")


# Deferred imports to avoid circular dependencies at model load time
from app.modules.wallets.models import Wallet  # noqa: E402
from app.modules.beneficiaries.models import Beneficiary  # noqa: E402
from app.modules.split_rules.models import SplitRule  # noqa: E402
from app.modules.split_engine.models import SplitExecution  # noqa: E402
from app.modules.admin.models import AuditLog  # noqa: E402
