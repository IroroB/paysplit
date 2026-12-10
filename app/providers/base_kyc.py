from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from app.core.enums import KYCStatus


@dataclass
class KYCVerificationResult:
    provider_reference: str
    status: KYCStatus
    raw_response: dict[str, Any]
    failure_reason: str | None = None


class BaseKYCProvider(ABC):
    """
    Abstract KYC provider port.

    Dojah (Nigeria) and any international provider implement this interface.
    The split engine, ledger, and all business modules never import a
    concrete adapter — they depend only on this contract.
    """

    @abstractmethod
    async def verify_nin(self, nin: str, user_id: str) -> KYCVerificationResult:
        """Verify a Nigerian NIN."""
        ...

    @abstractmethod
    async def verify_bvn(self, bvn: str, user_id: str) -> KYCVerificationResult:
        """Verify a Nigerian BVN."""
        ...

    @abstractmethod
    async def initiate_liveness(self, user_id: str, redirect_url: str) -> dict[str, Any]:
        """
        Start a liveness / selfie session.
        Returns provider-specific session data the frontend uses to launch
        the verification widget (e.g. a session_id and widget_url).
        """
        ...

    @abstractmethod
    async def handle_webhook(
        self, payload: dict[str, Any], signature: str
    ) -> dict[str, Any]:
        """
        Validate the webhook signature and return a normalised dict with at
        least: event_type, reference, status (KYCStatus).
        Raises ProviderError if the signature is invalid.
        """
        ...

    @abstractmethod
    def normalise_status(self, provider_status: str) -> KYCStatus:
        """Map a provider-specific status string to the internal KYCStatus."""
        ...
