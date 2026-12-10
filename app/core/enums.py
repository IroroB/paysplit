from enum import Enum


class UserStatus(str, Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    CLOSED = "closed"


class KYCStatus(str, Enum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    PENDING_REVIEW = "pending_review"
    ACTION_REQUIRED = "action_required"
    APPROVED = "approved"
    REJECTED = "rejected"
    REVERIFICATION_REQUIRED = "reverification_required"


class KYCIdentifierType(str, Enum):
    NIN = "nin"
    BVN = "bvn"


class LivenessStatus(str, Enum):
    NOT_STARTED = "not_started"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class VirtualAccountStatus(str, Enum):
    PENDING = "pending"
    ACTIVE = "active"
    FAILED = "failed"
    SUSPENDED = "suspended"


class WalletCategory(str, Enum):
    SAVINGS = "savings"
    EMERGENCY = "emergency"
    RENT = "rent"
    BILLS = "bills"
    EDUCATION = "education"
    TRAVEL = "travel"
    INVESTMENT = "investment"
    OTHER = "other"


class BeneficiaryCategory(str, Enum):
    FAMILY = "family"
    PERSONAL = "personal"
    RENT = "rent"
    UTILITIES = "utilities"
    EDUCATION = "education"
    BILLS = "bills"
    OTHER = "other"


class AllocationMethod(str, Enum):
    FIXED = "fixed"
    PERCENTAGE = "percentage"


class SplitRuleStatus(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"


class DestinationType(str, Enum):
    WALLET = "wallet"
    BENEFICIARY = "beneficiary"


class SplitExecutionStatus(str, Enum):
    PENDING = "pending"
    SUCCESSFUL = "successful"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"


class SplitRuleExecutionStatus(str, Enum):
    PENDING = "pending"
    SUCCESSFUL = "successful"
    SKIPPED_INSUFFICIENT_FUNDS = "skipped_insufficient_funds"
    FAILED = "failed"


class TransactionType(str, Enum):
    SALARY_CREDIT = "salary_credit"
    WALLET_ALLOCATION = "wallet_allocation"
    BENEFICIARY_TRANSFER = "beneficiary_transfer"
    WALLET_TO_SALARY = "wallet_to_salary"
    FEE = "fee"
    REFUND = "refund"
    REVERSAL = "reversal"


class TransactionStatus(str, Enum):
    PENDING = "pending"
    SUCCESSFUL = "successful"
    FAILED = "failed"
    RETRYING = "retrying"
    REVERSED = "reversed"


class LedgerEntryType(str, Enum):
    DEBIT = "debit"
    CREDIT = "credit"


class AccountType(str, Enum):
    SALARY = "salary"
    WALLET = "wallet"
    EXTERNAL = "external"
    FEE = "fee"
    SUSPENSE = "suspense"


class Currency(str, Enum):
    NGN = "NGN"
    USD = "USD"
    GBP = "GBP"
    EUR = "EUR"


class AdminRole(str, Enum):
    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"


class NotificationEvent(str, Enum):
    WELCOME = "welcome"
    EMAIL_VERIFICATION = "email_verification"
    KYC_APPROVED = "kyc_approved"
    KYC_REJECTED = "kyc_rejected"
    SALARY_RECEIVED = "salary_received"
    SPLIT_EXECUTED = "split_executed"
    TRANSFER_FAILED = "transfer_failed"
    SPLIT_SUMMARY = "split_summary"
    NEW_LOGIN = "new_login"
    PASSWORD_RESET = "password_reset"
