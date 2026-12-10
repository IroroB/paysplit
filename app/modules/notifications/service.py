"""
Transactional email notification service using Resend.

All sends are fire-and-forget — errors are logged, never raised.
If RESEND_API_KEY is empty the service logs a warning and returns without
sending, so local development works without an email provider.
"""
import structlog
import httpx

from app.config import get_settings

logger = structlog.get_logger(__name__)
settings = get_settings()


def _kobo_to_naira(amount_kobo: int) -> str:
    return f"₦{amount_kobo / 100:,.2f}"


async def _send(to: str, subject: str, html: str) -> None:
    if not settings.resend_api_key:
        logger.warning("RESEND_API_KEY not set — email not sent", to=to, subject=subject)
        return

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {settings.resend_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "from": f"{settings.email_from_name} <{settings.email_from}>",
                    "to": [to],
                    "subject": subject,
                    "html": html,
                },
            )
        if resp.status_code not in (200, 201):
            logger.warning("Email send failed", to=to, status=resp.status_code, body=resp.text)
        else:
            logger.info("Email sent", to=to, subject=subject)
    except Exception as exc:
        logger.warning("Email send exception", to=to, subject=subject, error=str(exc))


def _base_template(title: str, body: str) -> str:
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="UTF-8">
      <style>
        body {{ font-family: Arial, sans-serif; background: #f4f4f4; margin: 0; padding: 0; }}
        .container {{ max-width: 580px; margin: 40px auto; background: #ffffff;
                      border-radius: 8px; overflow: hidden; }}
        .header {{ background: #1a1a2e; color: white; padding: 24px 32px; }}
        .header h1 {{ margin: 0; font-size: 22px; }}
        .body {{ padding: 32px; color: #333333; line-height: 1.6; }}
        .body h2 {{ color: #1a1a2e; }}
        .btn {{ display: inline-block; padding: 12px 24px; background: #e94560;
                color: white; text-decoration: none; border-radius: 4px; margin: 16px 0; }}
        .footer {{ background: #f4f4f4; padding: 16px 32px; font-size: 12px; color: #888; }}
        table {{ width: 100%; border-collapse: collapse; margin: 16px 0; }}
        td, th {{ padding: 10px; border: 1px solid #e0e0e0; text-align: left; }}
        th {{ background: #f0f0f0; }}
      </style>
    </head>
    <body>
      <div class="container">
        <div class="header"><h1>PaySplit</h1></div>
        <div class="body">
          <h2>{title}</h2>
          {body}
        </div>
        <div class="footer">
          &copy; PaySplit. This is an automated message — please do not reply.
        </div>
      </div>
    </body>
    </html>
    """


async def send_welcome_email(email: str, first_name: str) -> None:
    body = f"""
    <p>Hi {first_name},</p>
    <p>Welcome to PaySplit! Your account has been created.</p>
    <p>PaySplit automatically distributes your salary to your wallets and
    beneficiaries based on rules you set. Get started by verifying your email
    and completing identity verification.</p>
    <p>If you did not create this account, please ignore this email.</p>
    """
    await _send(email, "Welcome to PaySplit", _base_template("Welcome to PaySplit!", body))


async def send_verification_email(
    email: str, first_name: str, verification_link: str
) -> None:
    body = f"""
    <p>Hi {first_name},</p>
    <p>Please verify your email address to activate your PaySplit account.</p>
    <a href="{verification_link}" class="btn">Verify Email Address</a>
    <p>This link expires in 24 hours. If you did not create a PaySplit account,
    you can safely ignore this email.</p>
    <p>Or copy this link into your browser:<br>
    <small>{verification_link}</small></p>
    """
    await _send(
        email,
        "Verify your PaySplit email address",
        _base_template("Verify your email", body),
    )


async def send_kyc_approved_email(email: str, first_name: str) -> None:
    body = f"""
    <p>Hi {first_name},</p>
    <p>Your identity verification has been <strong>approved</strong>.</p>
    <p>You now have full access to PaySplit's financial features, including your
    dedicated salary account, split rules and automatic salary distribution.</p>
    """
    await _send(
        email,
        "Identity verification approved — PaySplit",
        _base_template("Verification Approved ✓", body),
    )


async def send_kyc_rejected_email(
    email: str, first_name: str, reason: str
) -> None:
    body = f"""
    <p>Hi {first_name},</p>
    <p>Unfortunately, your identity verification was <strong>not approved</strong>.</p>
    <p><strong>Reason:</strong> {reason}</p>
    <p>Please log in to PaySplit and re-attempt verification. If you believe
    this is an error, please contact support.</p>
    """
    await _send(
        email,
        "Identity verification unsuccessful — PaySplit",
        _base_template("Verification Unsuccessful", body),
    )


async def send_salary_received_email(
    email: str, first_name: str, amount_kobo: int, currency: str = "NGN"
) -> None:
    body = f"""
    <p>Hi {first_name},</p>
    <p>Your salary of <strong>{_kobo_to_naira(amount_kobo)}</strong> has been
    received into your PaySplit salary account.</p>
    <p>Your active split rules are being processed. You will receive a split
    summary shortly.</p>
    """
    await _send(
        email,
        f"Salary received: {_kobo_to_naira(amount_kobo)} — PaySplit",
        _base_template("Salary Received", body),
    )


async def send_split_executed_email(
    email: str, first_name: str, summary: dict
) -> None:
    status = summary.get("status", "unknown").replace("_", " ").title()
    salary = _kobo_to_naira(summary.get("salary_amount_kobo", 0))
    allocated = _kobo_to_naira(summary.get("total_allocated_kobo", 0))
    transferred = _kobo_to_naira(summary.get("total_transferred_kobo", 0))
    remaining = _kobo_to_naira(summary.get("remaining_kobo", 0))

    body = f"""
    <p>Hi {first_name},</p>
    <p>Your salary split has been executed with status: <strong>{status}</strong>.</p>
    <table>
      <tr><th>Salary Amount</th><td>{salary}</td></tr>
      <tr><th>Allocated to Wallets</th><td>{allocated}</td></tr>
      <tr><th>Transferred to Beneficiaries</th><td>{transferred}</td></tr>
      <tr><th>Remaining in Salary Account</th><td>{remaining}</td></tr>
    </table>
    <p>Log in to PaySplit to view the full breakdown.</p>
    """
    await _send(
        email,
        f"Salary split {status} — PaySplit",
        _base_template("Split Executed", body),
    )


async def send_transfer_failed_email(
    email: str, first_name: str, beneficiary_name: str,
    amount_kobo: int, reason: str
) -> None:
    body = f"""
    <p>Hi {first_name},</p>
    <p>A transfer to <strong>{beneficiary_name}</strong> of
    <strong>{_kobo_to_naira(amount_kobo)}</strong> could not be completed.</p>
    <p><strong>Reason:</strong> {reason}</p>
    <p>Please log in to PaySplit to review this transfer and take action if required.</p>
    """
    await _send(
        email,
        f"Transfer failed: {beneficiary_name} — PaySplit",
        _base_template("Transfer Failed", body),
    )


async def send_password_reset_email(
    email: str, first_name: str, reset_link: str
) -> None:
    body = f"""
    <p>Hi {first_name},</p>
    <p>A password reset was requested for your PaySplit account.</p>
    <a href="{reset_link}" class="btn">Reset Password</a>
    <p>This link expires in 1 hour. If you did not request a password reset,
    please ignore this email — your password will not change.</p>
    <p>Or copy this link:<br><small>{reset_link}</small></p>
    """
    await _send(
        email,
        "Reset your PaySplit password",
        _base_template("Password Reset", body),
    )


async def send_monthly_summary_email(
    email: str, first_name: str, summary: dict
) -> None:
    month = summary.get("month", "")
    total_received = _kobo_to_naira(summary.get("total_received_kobo", 0))
    total_allocated = _kobo_to_naira(summary.get("total_allocated_kobo", 0))
    total_transferred = _kobo_to_naira(summary.get("total_transferred_kobo", 0))

    body = f"""
    <p>Hi {first_name},</p>
    <p>Here is your PaySplit summary for <strong>{month}</strong>.</p>
    <table>
      <tr><th>Salary Received</th><td>{total_received}</td></tr>
      <tr><th>Allocated to Wallets</th><td>{total_allocated}</td></tr>
      <tr><th>Transferred to Beneficiaries</th><td>{total_transferred}</td></tr>
    </table>
    <p>Log in to PaySplit to review your full statement.</p>
    """
    await _send(
        email,
        f"Your PaySplit summary for {month}",
        _base_template(f"Monthly Summary — {month}", body),
    )
