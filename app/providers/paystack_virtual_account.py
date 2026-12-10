import hashlib
import hmac
import json
from typing import Any

import httpx

from app.config import get_settings
from app.core.exceptions import ProviderError
from app.providers.base_virtual_account import (
    BaseVirtualAccountProvider,
    IncomingPaymentEvent,
    VirtualAccountDetails,
)

settings = get_settings()


class PaystackVirtualAccountProvider(BaseVirtualAccountProvider):
    """
    Paystack Dedicated Virtual Accounts (DVA) adapter.
    Docs: https://paystack.com/docs/payments/dedicated-virtual-accounts/
    All amounts from Paystack are already in kobo.
    """

    def __init__(self) -> None:
        self._base_url = settings.paystack_base_url.rstrip("/")
        self._headers = {
            "Authorization": f"Bearer {settings.paystack_secret_key}",
            "Content-Type": "application/json",
        }

    async def create_virtual_account(
        self,
        user_id: str,
        email: str,
        first_name: str,
        last_name: str,
        phone: str,
        bvn: str | None = None,
    ) -> VirtualAccountDetails:
        async with httpx.AsyncClient(timeout=30) as client:
            # Step 1: Create Paystack customer
            customer_resp = await client.post(
                f"{self._base_url}/customer",
                json={
                    "email": email,
                    "first_name": first_name,
                    "last_name": last_name,
                    "phone": phone,
                    "metadata": {"paysplit_user_id": user_id},
                },
                headers=self._headers,
            )
            customer_data = customer_resp.json()
            if not customer_data.get("status"):
                raise ProviderError(
                    f"Paystack customer creation failed: {customer_data.get('message', 'unknown')}"
                )
            customer_code = customer_data["data"]["customer_code"]

            # Step 2: Assign a dedicated virtual account
            dva_resp = await client.post(
                f"{self._base_url}/dedicated_account",
                json={
                    "customer": customer_code,
                    "preferred_bank": "wema-bank",
                },
                headers=self._headers,
            )
            dva_data = dva_resp.json()

        if not dva_data.get("status"):
            raise ProviderError(
                f"Paystack DVA creation failed: {dva_data.get('message', 'unknown')}"
            )

        account = dva_data["data"]
        return VirtualAccountDetails(
            account_number=account["account_number"],
            account_name=account["account_name"],
            bank_name=account["bank"]["name"],
            bank_code=str(account["bank"]["id"]),
            provider_reference=str(account["id"]),
            raw_response=dva_data,
        )

    async def handle_webhook(
        self,
        payload: dict[str, Any],
        signature: str,
    ) -> IncomingPaymentEvent | None:
        """
        Validate HMAC-SHA512 signature and return an IncomingPaymentEvent
        for charge.success events on a dedicated_nuban channel.
        """
        raw_body = json.dumps(payload, separators=(",", ":")).encode()
        expected = hmac.new(
            settings.paystack_webhook_secret.encode(), raw_body, hashlib.sha512
        ).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise ProviderError("Paystack webhook signature validation failed.")

        if payload.get("event") != "charge.success":
            return None

        data = payload.get("data", {})
        if data.get("channel") != "dedicated_nuban":
            return None

        return IncomingPaymentEvent(
            provider_reference=data.get("reference", ""),
            amount_kobo=int(data.get("amount", 0)),
            currency=data.get("currency", "NGN"),
            sender_name=data.get("authorization", {}).get("sender_name"),
            sender_account=data.get("authorization", {}).get("sender_bank_account_number"),
            narration=data.get("message"),
            settled_at=data.get("paid_at", ""),
            raw_response=payload,
        )
