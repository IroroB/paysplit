"""
Provider factory.

The core engine and all business modules never import a concrete provider adapter.
They call these factory functions, which return the correct adapter based on
configuration. KYC and payout providers can be switched independently.
"""
from app.config import get_settings
from app.providers.base_kyc import BaseKYCProvider
from app.providers.base_payout import BasePayoutProvider
from app.providers.base_virtual_account import BaseVirtualAccountProvider


def _use_mock_kyc() -> bool:
    settings = get_settings()
    # Use mock KYC if testing, mock flag is set, or no real keys configured
    return (
        settings.is_testing
        or settings.use_mock_providers
        or not settings.dojah_api_key
        or settings.dojah_api_key == "mock"
    )


def _use_mock_payments() -> bool:
    settings = get_settings()
    # Use mock payments if testing, mock flag is set, or no real keys configured
    return (
        settings.is_testing
        or settings.use_mock_providers
        or not settings.paystack_secret_key
        or settings.paystack_secret_key == "mock"
    )


def get_kyc_provider() -> BaseKYCProvider:
    if _use_mock_kyc():
        from app.providers.mock_kyc import MockKYCProvider
        return MockKYCProvider()
    from app.providers.dojah_kyc import DojahKYCProvider
    return DojahKYCProvider()


def get_virtual_account_provider() -> BaseVirtualAccountProvider:
    if _use_mock_payments():
        from app.providers.mock_virtual_account import MockVirtualAccountProvider
        return MockVirtualAccountProvider()
    from app.providers.paystack_virtual_account import PaystackVirtualAccountProvider
    return PaystackVirtualAccountProvider()


def get_payout_provider() -> BasePayoutProvider:
    if _use_mock_payments():
        from app.providers.mock_payout import MockPayoutProvider
        return MockPayoutProvider()
    from app.providers.paystack_payout import PaystackPayoutProvider
    return PaystackPayoutProvider()
