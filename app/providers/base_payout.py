from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from app.core.enums import TransactionStatus


@dataclass
class TransferResult:
    provider_reference: str
    status: TransactionStatus
    raw_response: dict[str, Any]
    failure_reason: str | None = None


@dataclass
class BankAccountLookupResult:
    account_number: str
    account_name: str
    bank_code: str
    provider_reference: str


class BasePayoutProvider(ABC):
    """
    Abstract payout / transfer provider port.
    Paystack Transfers is the concrete Nigeria adapter.
    All amounts are in integer kobo (minor units) — no floats.
    """

    @abstractmethod
    async def lookup_account(
        self,
        account_number: str,
        bank_code: str,
    ) -> BankAccountLookupResult:
        """Resolve an account number to a verified account name."""
        ...

    @abstractmethod
    async def list_banks(self) -> list[dict[str, Any]]:
        """Return supported banks with name and code."""
        ...

    @abstractmethod
    async def create_transfer_recipient(
        self,
        account_name: str,
        account_number: str,
        bank_code: str,
    ) -> str:
        """
        Register a beneficiary with the provider.
        Returns a recipient_code that is stored on the Beneficiary record
        and reused on every subsequent transfer — not recreated each time.
        """
        ...

    @abstractmethod
    async def initiate_transfer(
        self,
        idempotency_key: str,
        amount_kobo: int,
        recipient_code: str,
        narration: str,
        metadata: dict[str, Any] | None = None,
    ) -> TransferResult:
        """
        Initiate an external transfer.
        idempotency_key is used as the provider reference — the provider must
        return the same result on a duplicate request rather than creating a
        second transfer.
        """
        ...

    @abstractmethod
    async def handle_webhook(
        self,
        payload: dict[str, Any],
        signature: str,
    ) -> dict[str, Any] | None:
        """
        Validate and normalise a transfer webhook event.
        Returns a dict with at least: reference, status, failure_reason.
        Returns None for unhandled event types.
        """
        ...

    @abstractmethod
    def normalise_status(self, provider_status: str) -> TransactionStatus:
        """Map a provider-specific transfer status to internal TransactionStatus."""
        ...
