"""Mock virtual account provider — used in tests and local development."""
import uuid
from typing import Any

from app.providers.base_virtual_account import (
    BaseVirtualAccountProvider,
    IncomingPaymentEvent,
    VirtualAccountDetails,
)


class MockVirtualAccountProvider(BaseVirtualAccountProvider):

    async def create_virtual_account(
        self,
        user_id: str,
        email: str,
        first_name: str,
        last_name: str,
        phone: str,
        bvn: str | None = None,
    ) -> VirtualAccountDetails:
        # Deterministic account number derived from user_id for reproducible tests
        seed = user_id.replace("-", "")[:10]
        account_number = "".join(str(int(c, 16) % 10) for c in seed).ljust(10, "0")[:10]
        return VirtualAccountDetails(
            account_number=account_number,
            account_name=f"{first_name.upper()} {last_name.upper()}",
            bank_name="Wema Bank",
            bank_code="035",
            provider_reference=f"mock-dva-{user_id}",
            raw_response={"mock": True, "user_id": user_id},
        )

    async def handle_webhook(
        self,
        payload: dict[str, Any],
        signature: str,
    ) -> IncomingPaymentEvent | None:
        if payload.get("event") != "charge.success":
            return None
        data = payload.get("data", {})
        return IncomingPaymentEvent(
            provider_reference=data.get("reference", str(uuid.uuid4())),
            amount_kobo=int(data.get("amount", 0)),
            currency=data.get("currency", "NGN"),
            sender_name=data.get("sender_name"),
            sender_account=None,
            narration=data.get("narration"),
            settled_at=data.get("paid_at", ""),
            raw_response=payload,
        )
