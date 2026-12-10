from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass
class VirtualAccountDetails:
    account_number: str
    account_name: str
    bank_name: str
    bank_code: str
    provider_reference: str
    raw_response: dict[str, Any]


@dataclass
class IncomingPaymentEvent:
    provider_reference: str
    amount_kobo: int          # Always integer minor units — no floats
    currency: str
    sender_name: str | None
    sender_account: str | None
    narration: str | None
    settled_at: str           # ISO 8601 string
    raw_response: dict[str, Any]


class BaseVirtualAccountProvider(ABC):
    """
    Abstract virtual account provider port.
    Paystack Dedicated Virtual Accounts is the concrete adapter for Nigeria.
    """

    @abstractmethod
    async def create_virtual_account(
        self,
        user_id: str,
        email: str,
        first_name: str,
        last_name: str,
        phone: str,
        bvn: str | None = None,
    ) -> VirtualAccountDetails:
        """Provision a dedicated virtual collection account for a user."""
        ...

    @abstractmethod
    async def handle_webhook(
        self,
        payload: dict[str, Any],
        signature: str,
    ) -> IncomingPaymentEvent | None:
        """
        Validate the webhook signature and return an IncomingPaymentEvent
        when a salary credit is confirmed, or None for unhandled event types.
        Raises ProviderError if the signature is invalid.
        """
        ...
