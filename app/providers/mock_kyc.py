"""Mock KYC provider — used in tests and local development."""
from typing import Any

from app.core.enums import KYCStatus
from app.providers.base_kyc import BaseKYCProvider, KYCVerificationResult

# Well-known test values
MOCK_VALID_NIN = "12345678901"
MOCK_VALID_BVN = "12345678901"
MOCK_REJECT_NIN = "00000000000"
MOCK_REJECT_BVN = "00000000000"
MOCK_PENDING_NIN = "11111111111"


class MockKYCProvider(BaseKYCProvider):

    async def verify_nin(self, nin: str, user_id: str) -> KYCVerificationResult:
        if nin == MOCK_REJECT_NIN:
            return KYCVerificationResult(
                provider_reference=nin,
                status=KYCStatus.REJECTED,
                raw_response={"status": "failed", "nin": nin},
                failure_reason="NIN not found in mock registry.",
            )
        if nin == MOCK_PENDING_NIN:
            return KYCVerificationResult(
                provider_reference=nin,
                status=KYCStatus.PENDING_REVIEW,
                raw_response={"status": "pending", "nin": nin},
            )
        return KYCVerificationResult(
            provider_reference=nin,
            status=KYCStatus.APPROVED,
            raw_response={"status": "success", "nin": nin},
        )

    async def verify_bvn(self, bvn: str, user_id: str) -> KYCVerificationResult:
        if bvn == MOCK_REJECT_BVN:
            return KYCVerificationResult(
                provider_reference=bvn,
                status=KYCStatus.REJECTED,
                raw_response={"status": "failed", "bvn": bvn},
                failure_reason="BVN not found in mock registry.",
            )
        return KYCVerificationResult(
            provider_reference=bvn,
            status=KYCStatus.APPROVED,
            raw_response={"status": "success", "bvn": bvn},
        )

    async def initiate_liveness(self, user_id: str, redirect_url: str) -> dict[str, Any]:
        return {
            "session_id": f"mock-liveness-{user_id}",
            "widget_url": f"https://mock-liveness.test/session/{user_id}",
        }

    async def handle_webhook(
        self, payload: dict[str, Any], signature: str
    ) -> dict[str, Any]:
        return {
            "event_type": payload.get("type", "kyc.completed"),
            "reference": payload.get("data", {}).get("reference_id", "mock-ref"),
            "status": KYCStatus.APPROVED,
            "raw": payload,
        }

    def normalise_status(self, provider_status: str) -> KYCStatus:
        mapping = {
            "success": KYCStatus.APPROVED,
            "failed": KYCStatus.REJECTED,
            "pending": KYCStatus.PENDING_REVIEW,
        }
        return mapping.get(provider_status.lower(), KYCStatus.PENDING_REVIEW)
