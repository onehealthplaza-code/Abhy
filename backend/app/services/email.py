"""Transactional and marketing email.

Every message is written to the `email_messages` outbox with its real outcome:
- `sent` when the SMTP server accepted it,
- `failed` with the error when it did not,
- `not_configured` when SMTP_HOST is unset (nothing is sent; the CEO sees it in Governance → Email).
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import smtplib
from email.message import EmailMessage as MimeMessage
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import EmailMessage, Order, utcnow

log = logging.getLogger("nexora.email")


def _smtp_send(to: str, subject: str, body: str, headers: dict | None = None) -> None:
    s = get_settings()
    msg = MimeMessage()
    msg["From"] = s.email_from
    msg["To"] = to
    msg["Subject"] = subject
    for k, v in (headers or {}).items():
        msg[k] = v
    msg.set_content(body)
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
        if s.smtp_starttls:
            smtp.starttls()
        if s.smtp_user:
            smtp.login(s.smtp_user, s.smtp_password or "")
        smtp.send_message(msg)


def send_email(db: Session, to: str, kind: str, subject: str, body: str, related_type: str | None = None,
               related_id=None, headers: dict | None = None) -> EmailMessage:
    """Send (or record as unsendable) one email. Commits the outbox row itself."""
    m = EmailMessage(to_email=to, kind=kind, subject=subject, body_text=body, related_type=related_type,
                     related_id=str(related_id) if related_id is not None else None, status="not_configured")
    if get_settings().email_configured:
        try:
            _smtp_send(to, subject, body, headers)
            m.status, m.sent_at = "sent", utcnow()
        except Exception as exc:  # network/auth errors are recorded, never hidden
            m.status, m.error = "failed", f"{exc.__class__.__name__}: {exc}"[:2000]
            log.warning("Email to %s failed: %s", to, m.error)
    db.add(m)
    db.commit()
    return m


# ---------------------------------------------------------------- unsubscribe links (stateless, signed)
def unsubscribe_sig(email: str) -> str:
    return hmac.new(get_settings().secret_key.encode(), f"unsub:{email.lower()}".encode(), hashlib.sha256).hexdigest()[:32]


def unsubscribe_url(email: str) -> str:
    return f"{get_settings().public_base_url}/newsletter/unsubscribe?{urlencode({'email': email, 'sig': unsubscribe_sig(email)})}"


def _money(cents: int, cur: str) -> str:
    return f"{cur} {cents / 100:,.2f}"


# ---------------------------------------------------------------- templates
def order_receipt(db: Session, order: Order) -> EmailMessage:
    base = get_settings().public_base_url
    lines = "\n".join(f"  - {i.title}: {_money(i.unit_price_cents * i.quantity, order.currency)}" for i in order.items)
    tax = f"\nTax: {_money(order.tax_cents, order.currency)}" if order.tax_cents else ""
    body = (
        f"Thank you for your purchase.\n\nOrder {order.number}\n{lines}\n\nTotal: {_money(order.total_cents, order.currency)}{tax}\n\n"
        f"Your files are ready in your library: {base}/account\n\n"
        "Need help or a refund? Reply from your account's Support page.\n\nNEXORA AI"
    )
    return send_email(db, order.customer.email, "receipt", f"Your NEXORA AI order {order.number}", body, "order", order.id)


def password_reset(db: Session, to: str, token: str, minutes: int) -> EmailMessage:
    link = f"{get_settings().public_base_url}/account/reset?{urlencode({'token': token})}"
    body = (f"Someone asked to reset the password for this NEXORA AI account.\n\nReset it here (valid {minutes} minutes, single use):\n{link}\n\n"
            "If this wasn't you, ignore this email; your password stays the same.")
    return send_email(db, to, "password_reset", "Reset your NEXORA AI password", body, "user")


def newsletter_confirm(db: Session, to: str, token: str) -> EmailMessage:
    link = f"{get_settings().public_base_url}/newsletter/confirm?{urlencode({'token': token})}"
    body = f"Please confirm you want monthly emails about new NEXORA AI products:\n{link}\n\nIf you didn't sign up, ignore this email."
    return send_email(db, to, "newsletter_confirm", "Confirm your NEXORA AI subscription", body, "newsletter")


def cart_recovery(db: Session, order: Order) -> EmailMessage:
    base = get_settings().public_base_url
    items = "\n".join(f"  - {i.title}" for i in order.items)
    body = (f"You started a checkout but didn't finish:\n{items}\n\nNothing was charged. You can pick up where you left off: {base}/cart\n\n"
            f"Don't want these reminders? Unsubscribe: {unsubscribe_url(order.customer.email)}")
    return send_email(db, order.customer.email, "cart_recovery", "You left something in your cart", body, "order", order.id,
                      headers={"List-Unsubscribe": f"<{unsubscribe_url(order.customer.email)}>"})
