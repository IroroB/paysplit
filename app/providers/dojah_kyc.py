import hashlib
import hmac
import json
from typing import Any

import httpx

from app.config import get_settings
from app.core.enums import KYCStatus
from app.core.exceptions import ProviderError
from app.providers.base_kyc import BaseKYCProvider, KYCVerificationResult

settings = get_settings()

_STATUS_MAP: dict[str, KYCStatus] = {
    "success": KYCStatus.APPROVED,
    "failed": KYCStatus.REJECTED,
    "pending": KYCStatus.PENDING_REVIEW,
    "not_found": KYCStatus.REJECTED,
    "in_review": KYCStatus.PENDING_REVIEW,
    "action_required": KYCStatus.ACTION_REQUIRED,
}


class DojahKYCProvider(BaseKYCProvider):
    """
    Dojah adapter for Nigeria KYC.
    Sandbox: https://sandbox.dojah.io
    Docs:    https://docs.dojah.io
    """

    def __init__(self) -> None:
        self._base_url = settings.dojah_base_url.rstrip("/")
        self._headers = {
            "AppId": settings.dojah_app_id,
            "Authorization": settings.dojah_api_key,
            "Content-Type": "application/json",
        }

    async def verify_nin(self, nin: str, user_id: str) -> KYCVerificationResult:
        url = f"{self._base_url}/api/v1/kyc/nin"
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.post(url, json={"nin": nin}, headers=self._headers)
            except httpx.RequestError as exc:
                raise ProviderError(f"Dojah NIN request failed: {exc}") from exc

        data = resp.json()
        if resp.status_code not in (200, 201):
            raise ProviderError(
                f"Dojah NIN returned {resp.status_code}: {data.get('error', 'unknown error')}"
            )

        entity = data.get("entity", {})
        raw_status = str(entity.get("status", "failed")).lower()
        status = self.normalise_status(raw_status)

        return KYCVerificationResult(
            provider_reference=entity.get("nin", nin),
            status=status,
            raw_response=data,
            failure_reason=data.get("error") if status == KYCStatus.REJECTED else None,
        )

    async def verify_bvn(self, bvn: str, user_id: str) -> KYCVerificationResult:
        url = f"{self._base_url}/api/v1/kyc/bvn"
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.post(url, json={"bvn": bvn}, headers=self._headers)
            except httpx.RequestError as exc:
                raise ProviderError(f"Dojah BVN request failed: {exc}") from exc

        data = resp.json()
        if resp.status_code not in (200, 201):
            raise ProviderError(
                f"Dojah BVN returned {resp.status_code}: {data.get('error', 'unknown error')}"
            )

        entity = data.get("entity", {})
        raw_status = str(entity.get("status", "failed")).lower()
        status = self.normalise_status(raw_status)

        return KYCVerificationResult(
            provider_reference=entity.get("bvn", bvn),
            status=status,
            raw_response=data,
            failure_reason=data.get("error") if status == KYCStatus.REJECTED else None,
        )

    async def initiate_liveness(self, user_id: str, redirect_url: str) -> dict[str, Any]:
        url = f"{self._base_url}/api/v1/kyc/liveness"
        payload = {"user_id": user_id, "redirect_url": redirect_url}
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.post(url, json=payload, headers=self._headers)
            except httpx.RequestError as exc:
                raise ProviderError(f"Dojah liveness initiation failed: {exc}") from exc

        data = resp.json()
        if resp.status_code not in (200, 201):
            raise ProviderError(
                f"Dojah liveness returned {resp.status_code}: {data.get('error', 'unknown error')}"
            )
        return data

    async def handle_webhook(
        self, payload: dict[str, Any], signature: str
    ) -> dict[str, Any]:
        """Validate HMAC-SHA512 signature then normalise the payload."""
        raw_body = json.dumps(payload, separators=(",", ":")).encode()
        expected = hmac.new(
            settings.dojah_webhook_secret.encode(), raw_body, hashlib.sha512
        ).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise ProviderError("Dojah webhook signature validation failed.")

        event_type = payload.get("type", "")
        data = payload.get("data", {})
        raw_status = str(data.get("status", "failed")).lower()

        return {
            "event_type": event_type,
            "reference": data.get("reference_id", ""),
            "status": self.normalise_status(raw_status),
            "raw": payload,
        }

    def normalise_status(self, provider_status: str) -> KYCStatus:
        return _STATUS_MAP.get(provider_status.lower(), KYCStatus.PENDING_REVIEW)
