"""Customer data export and account deletion (right of access / right to erasure).

Deletion anonymises the person, not the business records: paid orders, refunds and tax data are kept
because accounting law requires it (they no longer contain the person's name or email). Everything that
only exists to serve the person — login, 2FA, newsletter, reviews' text, support messages, email copies — is
removed or blanked.
"""
from __future__ import annotations

import secrets

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from ..models import (
    STAFF_ROLES, AuditLog, DownloadEvent, EmailMessage, Entitlement, NewsletterSubscriber, Order, PasswordResetToken, Product,
    Review, Subscription, SupportTicket, User, utcnow,
)
from ..security import hash_password
from ..serializers import order_out, user_out
from .payments import ACCESS_STATUSES


class PrivacyError(Exception):
    pass


def export(db: Session, user: User) -> dict:
    titles = {p.id: p.title for p in db.scalars(select(Product))}
    sub = db.scalar(select(NewsletterSubscriber).where(func.lower(NewsletterSubscriber.email) == user.email.lower()))
    return {
        "exported_at": utcnow().isoformat(),
        "profile": {**user_out(user), "marketing_opt_in": user.marketing_opt_in},
        "orders": [order_out(o) for o in db.scalars(select(Order).where(Order.customer_id == user.id).order_by(Order.created_at))],
        "library": [{"product": titles.get(e.product_id), "license_type": e.license_type, "granted_at": e.granted_at.isoformat(),
                     "revoked_at": e.revoked_at.isoformat() if e.revoked_at else None}
                    for e in db.scalars(select(Entitlement).where(Entitlement.customer_id == user.id))],
        "subscriptions": [{"product": titles.get(s.product_id), "status": s.status, "interval": s.interval,
                           "amount_cents": s.amount_cents, "currency": s.currency, "created_at": s.created_at.isoformat()}
                          for s in db.scalars(select(Subscription).where(Subscription.customer_id == user.id))],
        "downloads": [{"file_id": d.file_id, "at": d.created_at.isoformat(), "ip": d.ip}
                      for d in db.scalars(select(DownloadEvent).where(DownloadEvent.customer_id == user.id))],
        "reviews": [{"product": titles.get(r.product_id), "rating": r.rating, "title": r.title, "body": r.body}
                    for r in db.scalars(select(Review).where(Review.customer_id == user.id))],
        "support_requests": [{"kind": t.kind, "subject": t.subject, "body": t.body, "status": t.status,
                              "created_at": t.created_at.isoformat()}
                             for t in db.scalars(select(SupportTicket).where(SupportTicket.customer_id == user.id))],
        "newsletter": ({"confirmed": sub.confirmed, "unsubscribed_at": sub.unsubscribed_at.isoformat() if sub.unsubscribed_at else None}
                       if sub else None),
        "emails_sent_to_you": [{"kind": m.kind, "subject": m.subject, "status": m.status, "at": m.created_at.isoformat()}
                               for m in db.scalars(select(EmailMessage).where(func.lower(EmailMessage.to_email) == user.email.lower()))],
        "kept_after_deletion": "Paid orders and refunds are kept for tax and accounting records, without your name or email.",
    }


def delete_account(db: Session, user: User) -> None:
    if user.role in STAFF_ROLES:
        raise PrivacyError("Staff accounts are deactivated by an administrator, not deleted here")
    live = db.scalar(select(Subscription).where(Subscription.customer_id == user.id,
                                                Subscription.status.in_(ACCESS_STATUSES),
                                                Subscription.cancel_at_period_end.is_(False)))
    if live:
        raise PrivacyError("Cancel your active subscription first (Account → Subscriptions), then delete your account")
    old_email = user.email.lower()
    now = utcnow()
    db.execute(update(EmailMessage).where(func.lower(EmailMessage.to_email) == old_email)
               .values(to_email=f"deleted-user-{user.id}", body_text="[removed at the customer's request]"))
    for s in db.scalars(select(NewsletterSubscriber).where(func.lower(NewsletterSubscriber.email) == old_email)):
        db.delete(s)
    db.execute(update(SupportTicket).where(SupportTicket.customer_id == user.id)
               .values(body="[removed at the customer's request]"))
    db.execute(update(Review).where(Review.customer_id == user.id).values(title="", body=""))
    db.execute(update(DownloadEvent).where(DownloadEvent.customer_id == user.id).values(ip=None))
    # the audit trail keeps what happened, but no longer who by email
    db.execute(update(AuditLog).where(AuditLog.actor_id == user.id).values(actor_email=None))
    db.execute(text("UPDATE audit_logs SET data = CAST('{\"email\": \"[deleted]\"}' AS json) "
                    "WHERE action = 'auth.login_failed' AND lower(CAST(data AS jsonb)->>'email') = :e"), {"e": old_email})
    for t in db.scalars(select(PasswordResetToken).where(PasswordResetToken.user_id == user.id)):
        db.delete(t)
    user.email = f"deleted-{user.id}-{secrets.token_hex(4)}@deleted.invalid"
    user.full_name = ""
    user.country = None
    user.password_hash = hash_password(secrets.token_urlsafe(32))
    user.is_active = False
    user.marketing_opt_in = False
    user.mfa_enabled, user.mfa_secret_enc, user.mfa_recovery_hashes = False, None, []
    user.tokens_valid_after = now
    user.deleted_at = now
