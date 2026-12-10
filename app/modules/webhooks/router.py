"""
Webhook router — single entry point for all inbound provider events.

Responsibilities:
  1. Validate the provider signature immediately.
  2. Identify the event type.
  3. Delegate to the correct service.
  4. Always return 200 quickly — prevents provider retries on slow processing.

No business logic lives here.
"""
import structlog
from fastapi import APIRouter, Header, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.core.exceptions import ProviderError
from app.database import get_db
from app.providers.provider_factory import get_payout_provider, get_virtual_account_provider

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


@router.post("/paystack", status_code=status.HTTP_200_OK)
async def paystack_webhook(
    request: Request,
    x_paystack_signature: str = Header(default="", alias="x-paystack-signature"),
):
    """
    Handles all Paystack webhook events:
      - charge.success (dedicated_nuban) → salary credit + auto split
      - transfer.success / transfer.failed / transfer.reversed → update transaction status
    """
    payload = await request.json()
    event = payload.get("event", "")

    # Get a DB session manually (can't use Depends inside a background handler)
    async for db in get_db():
        try:
            if event == "charge.success":
                await _handle_paystack_charge(db, payload, x_paystack_signature)
            elif event.startswith("transfer."):
                await _handle_paystack_transfer(db, payload, x_paystack_signature)
            else:
                logger.info("Unhandled Paystack event", event=event)
        except ProviderError as exc:
            logger.error("Paystack webhook rejected", error=str(exc))
            # Return 200 regardless — a 4xx would cause Paystack to retry indefinitely
        except Exception as exc:
            logger.error("Paystack webhook processing error", error=str(exc))

    return JSONResponse({"status": "ok"})


@router.post("/dojah", status_code=status.HTTP_200_OK)
async def dojah_webhook(
    request: Request,
    x_dojah_signature: str = Header(default="", alias="x-dojah-signature"),
):
    """
    Handles Dojah KYC webhook events — identity and liveness completion.
    """
    payload = await request.json()

    async for db in get_db():
        try:
            from app.modules.users.service import handle_kyc_webhook
            from app.providers.provider_factory import get_kyc_provider
            kyc_provider = get_kyc_provider()
            va_provider = get_virtual_account_provider()
            await handle_kyc_webhook(db, payload, x_dojah_signature, kyc_provider, va_provider)
            await db.commit()
        except ProviderError as exc:
            logger.error("Dojah webhook rejected", error=str(exc))
        except Exception as exc:
            logger.error("Dojah webhook processing error", error=str(exc))

    return JSONResponse({"status": "ok"})


async def _handle_paystack_charge(db, payload: dict, signature: str) -> None:
    va_provider = get_virtual_account_provider()
    event = await va_provider.handle_webhook(payload, signature)

    if event is None:
        logger.info("Paystack charge.success: not a DVA event, skipping")
        return

    # Find which user owns this virtual account
    from app.modules.users.models import VirtualAccount
    result = await db.execute(
        select(VirtualAccount).where(
            VirtualAccount.account_number == payload.get("data", {})
            .get("authorization", {}).get("receiver_bank_account_number", "")
        )
    )
    va = result.scalar_one_or_none()

    if va is None:
        # Try matching by customer email
        customer_email = payload.get("data", {}).get("customer", {}).get("email", "")
        if customer_email:
            from app.modules.users.models import User
            user_result = await db.execute(
                select(User).where(User.email == customer_email)
            )
            user = user_result.scalar_one_or_none()
            if user:
                va_result = await db.execute(
                    select(VirtualAccount).where(VirtualAccount.user_id == user.id)
                )
                va = va_result.scalar_one_or_none()

    if va is None:
        logger.warning("Paystack charge: could not match to a user", ref=event.provider_reference)
        return

    from app.modules.split_engine.service import handle_salary_webhook
    await handle_salary_webhook(
        db=db,
        provider_reference=event.provider_reference,
        amount_kobo=event.amount_kobo,
        user_id=va.user_id,
        settled_at=event.settled_at,
        narration=event.narration,
    )
    await db.commit()
    logger.info("Paystack charge processed", ref=event.provider_reference, user_id=va.user_id)


async def _handle_paystack_transfer(db, payload: dict, signature: str) -> None:
    payout_provider = get_payout_provider()
    event = await payout_provider.handle_webhook(payload, signature)

    if event is None:
        return

    reference = event.get("reference")
    new_status = event.get("status")
    failure_reason = event.get("failure_reason")

    if not reference:
        return

    from app.modules.transactions.models import Transaction
    from app.modules.ledger.service import update_transaction_status

    result = await db.execute(
        select(Transaction).where(Transaction.idempotency_key == reference)
    )
    txn = result.scalar_one_or_none()

    if txn is None:
        # Try provider reference
        result2 = await db.execute(
            select(Transaction).where(Transaction.provider_reference == reference)
        )
        txn = result2.scalar_one_or_none()

    if txn is None:
        logger.warning("Transfer webhook: no matching transaction", reference=reference)
        return

    await update_transaction_status(
        db=db,
        transaction_id=txn.id,
        new_status=new_status,
        failure_reason=failure_reason,
        provider_reference=event.get("transfer_code"),
    )

    # Send failure notification if needed
    if new_status.value == "failed":
        try:
            from app.modules.users.models import User
            from app.modules.beneficiaries.models import Beneficiary
            from app.modules.notifications.service import send_transfer_failed_email

            user_result = await db.execute(select(User).where(User.id == txn.user_id))
            user = user_result.scalar_one_or_none()
            if user and txn.destination_id:
                ben_result = await db.execute(
                    select(Beneficiary).where(Beneficiary.id == txn.destination_id)
                )
                ben = ben_result.scalar_one_or_none()
                if ben:
                    await send_transfer_failed_email(
                        user.email, user.first_name,
                        ben.name, txn.amount_kobo,
                        failure_reason or "Transfer could not be completed.",
                    )
        except Exception as exc:
            logger.warning("Failed transfer notification error", error=str(exc))

    await db.commit()
    logger.info("Transfer webhook processed", reference=reference, status=new_status)
