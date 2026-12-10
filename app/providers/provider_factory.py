"""
Provider factory.

The core engine and all business modules never import a concrete provider adapter.
They call these factory functions, which return the correct adapter for the
current APP_ENV or USE_MOCK_PROVIDERS flag.
"""
from app.config import get_settings
from app.providers.base_kyc import BaseKYCProvider
from app.providers.base_payout import BasePayoutProvider
from app.providers.base_virtual_account import BaseVirtualAccountProvider


def _use_mocks() -> bool:
    settings = get_settings()
    return settings.is_testing or settings.use_mock_providers


def get_kyc_provider() -> BaseKYCProvider:
    if _use_mocks():
        from app.providers.mock_kyc import MockKYCProvider
        return MockKYCProvider()
    from app.providers.dojah_kyc import DojahKYCProvider
    return DojahKYCProvider()


def get_virtual_account_provider() -> BaseVirtualAccountProvider:
    if _use_mocks():
        from app.providers.mock_virtual_account import MockVirtualAccountProvider
        return MockVirtualAccountProvider()
    from app.providers.paystack_virtual_account import PaystackVirtualAccountProvider
    return PaystackVirtualAccountProvider()


def get_payout_provider() -> BasePayoutProvider:
    if _use_mocks():
        from app.providers.mock_payout import MockPayoutProvider
        return MockPayoutProvider()
    from app.providers.paystack_payout import PaystackPayoutProvider
    return PaystackPayoutProvider()
