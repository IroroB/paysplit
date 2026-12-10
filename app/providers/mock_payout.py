"""Mock payout provider — used in tests and local development."""
from typing import Any

from app.core.enums import TransactionStatus
from app.core.exceptions import ProviderError
from app.providers.base_payout import (
    BankAccountLookupResult,
    BasePayoutProvider,
    TransferResult,
)

MOCK_FAIL_ACCOUNT = "0000000000"


class MockPayoutProvider(BasePayoutProvider):

    async def lookup_account(
        self,
        account_number: str,
        bank_code: str,
    ) -> BankAccountLookupResult:
        if account_number == MOCK_FAIL_ACCOUNT:
            raise ProviderError("Account not found in mock registry.")
        return BankAccountLookupResult(
            account_number=account_number,
            account_name="MOCK ACCOUNT NAME",
            bank_code=bank_code,
            provider_reference=account_number,
        )

    async def list_banks(self) -> list[dict[str, Any]]:
        return [
            {"name": "Access Bank", "code": "044"},
            {"name": "GTBank", "code": "058"},
            {"name": "First Bank of Nigeria", "code": "011"},
            {"name": "Zenith Bank", "code": "057"},
            {"name": "UBA", "code": "033"},
            {"name": "Wema Bank", "code": "035"},
        ]

    async def create_transfer_recipient(
        self,
        account_name: str,
        account_number: str,
        bank_code: str,
    ) -> str:
        return f"mock-recipient-{account_number}-{bank_code}"

    async def initiate_transfer(
        self,
        idempotency_key: str,
        amount_kobo: int,
        recipient_code: str,
        narration: str,
        metadata: dict[str, Any] | None = None,
    ) -> TransferResult:
        return TransferResult(
            provider_reference=f"mock-transfer-{idempotency_key}",
            status=TransactionStatus.SUCCESSFUL,
            raw_response={"mock": True, "reference": idempotency_key},
        )

    async def handle_webhook(
        self,
        payload: dict[str, Any],
        signature: str,
    ) -> dict[str, Any] | None:
        data = payload.get("data", {})
        return {
            "reference": data.get("reference"),
            "transfer_code": data.get("transfer_code"),
            "status": TransactionStatus.SUCCESSFUL,
            "failure_reason": None,
            "raw": payload,
        }

    def normalise_status(self, provider_status: str) -> TransactionStatus:
        mapping = {
            "success": TransactionStatus.SUCCESSFUL,
            "failed": TransactionStatus.FAILED,
            "pending": TransactionStatus.PENDING,
            "reversed": TransactionStatus.REVERSED,
        }
        return mapping.get(provider_status.lower(), TransactionStatus.PENDING)
