import hashlib
import hmac
import json
from typing import Any

import httpx

from app.config import get_settings
from app.core.enums import TransactionStatus
from app.core.exceptions import ProviderError
from app.providers.base_payout import (
    BankAccountLookupResult,
    BasePayoutProvider,
    TransferResult,
)

settings = get_settings()

_TRANSFER_STATUS_MAP: dict[str, TransactionStatus] = {
    "success": TransactionStatus.SUCCESSFUL,
    "failed": TransactionStatus.FAILED,
    "pending": TransactionStatus.PENDING,
    "reversed": TransactionStatus.REVERSED,
    "queued": TransactionStatus.PENDING,
    "otp": TransactionStatus.PENDING,
}


class PaystackPayoutProvider(BasePayoutProvider):
    """
    Paystack Transfers adapter for external Beneficiary payouts.
    Docs: https://paystack.com/docs/transfers/
    All amounts are in kobo (integer minor units).
    """

    def __init__(self) -> None:
        self._base_url = settings.paystack_base_url.rstrip("/")
        self._headers = {
            "Authorization": f"Bearer {settings.paystack_secret_key}",
            "Content-Type": "application/json",
        }

    async def lookup_account(
        self,
        account_number: str,
        bank_code: str,
    ) -> BankAccountLookupResult:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{self._base_url}/bank/resolve",
                params={"account_number": account_number, "bank_code": bank_code},
                headers=self._headers,
            )
        data = resp.json()
        if not data.get("status"):
            raise ProviderError(
                f"Account lookup failed: {data.get('message', 'unknown')}"
            )
        return BankAccountLookupResult(
            account_number=account_number,
            account_name=data["data"]["account_name"],
            bank_code=bank_code,
            provider_reference=str(data["data"].get("account_number", account_number)),
        )

    async def list_banks(self) -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{self._base_url}/bank",
                params={"country": "nigeria", "per_page": 100, "use_cursor": "false"},
                headers=self._headers,
            )
        data = resp.json()
        if not data.get("status"):
            raise ProviderError("Failed to fetch bank list from Paystack.")
        return data.get("data", [])

    async def create_transfer_recipient(
        self,
        account_name: str,
        account_number: str,
        bank_code: str,
    ) -> str:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{self._base_url}/transferrecipient",
                json={
                    "type": "nuban",
                    "name": account_name,
                    "account_number": account_number,
                    "bank_code": bank_code,
                    "currency": "NGN",
                },
                headers=self._headers,
            )
        data = resp.json()
        if not data.get("status"):
            raise ProviderError(
                f"Transfer recipient creation failed: {data.get('message', 'unknown')}"
            )
        return data["data"]["recipient_code"]

    async def initiate_transfer(
        self,
        idempotency_key: str,
        amount_kobo: int,
        recipient_code: str,
        narration: str,
        metadata: dict[str, Any] | None = None,
    ) -> TransferResult:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{self._base_url}/transfer",
                json={
                    "source": "balance",
                    "amount": amount_kobo,
                    "recipient": recipient_code,
                    "reason": narration,
                    "reference": idempotency_key,
                    "metadata": metadata or {},
                },
                headers=self._headers,
            )
        data = resp.json()
        if not data.get("status"):
            raise ProviderError(
                f"Transfer initiation failed: {data.get('message', 'unknown')}"
            )
        raw_status = str(data["data"].get("status", "failed")).lower()
        return TransferResult(
            provider_reference=data["data"].get("transfer_code", idempotency_key),
            status=self.normalise_status(raw_status),
            raw_response=data,
            failure_reason=data.get("message") if raw_status == "failed" else None,
        )

    async def handle_webhook(
        self,
        payload: dict[str, Any],
        signature: str,
    ) -> dict[str, Any] | None:
        raw_body = json.dumps(payload, separators=(",", ":")).encode()
        expected = hmac.new(
            settings.paystack_webhook_secret.encode(), raw_body, hashlib.sha512
        ).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise ProviderError("Paystack webhook signature validation failed.")

        event = payload.get("event", "")
        if not event.startswith("transfer."):
            return None

        data = payload.get("data", {})
        raw_status = str(data.get("status", "failed")).lower()

        return {
            "reference": data.get("reference"),
            "transfer_code": data.get("transfer_code"),
            "status": self.normalise_status(raw_status),
            "failure_reason": data.get("gateway_response"),
            "raw": payload,
        }

    def normalise_status(self, provider_status: str) -> TransactionStatus:
        return _TRANSFER_STATUS_MAP.get(provider_status.lower(), TransactionStatus.PENDING)
