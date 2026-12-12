"""Security controls shared by the application factory and routes."""

import hashlib
import hmac
from datetime import datetime, timezone

from flask import current_app, request
from sqlalchemy.exc import IntegrityError

from database import db
from models import RateLimitWindow, SecurityEvent


def request_fingerprint(scope):
    """Return a keyed fingerprint for an address without storing the address."""
    remote_addr = request.remote_addr or "unknown"
    secret = current_app.config["SECRET_KEY"].encode("utf-8")
    return hmac.new(secret, f"{scope}:{remote_addr}".encode("utf-8"), hashlib.sha256).hexdigest()


def _window_start(window_seconds):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    timestamp = int(now.timestamp())
    return datetime.fromtimestamp(timestamp - (timestamp % window_seconds), timezone.utc).replace(tzinfo=None)


def consume_rate_limit(scope, maximum, window_seconds):
    """Consume one database-backed rate-limit token.

    Returns ``(allowed, retry_after_seconds)``. Row locking is used by
    PostgreSQL; the unique constraint plus a retry handles first-write races.
    """
    if maximum < 1 or window_seconds < 1:
        raise RuntimeError("Rate-limit settings must be positive integers.")

    fingerprint = request_fingerprint(f"rate-limit:{scope}")
    started_at = _window_start(window_seconds)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    retry_after = max(1, window_seconds - int((now - started_at).total_seconds()))

    for attempt in range(2):
        try:
            row = (
                RateLimitWindow.query.filter_by(
                    scope=scope,
                    subject_fingerprint=fingerprint,
                    window_started_at=started_at,
                )
                .with_for_update()
                .first()
            )
            if row is None:
                row = RateLimitWindow(
                    scope=scope,
                    subject_fingerprint=fingerprint,
                    window_started_at=started_at,
                    request_count=0,
                )
                db.session.add(row)

            if row.request_count >= maximum:
                db.session.commit()
                return False, retry_after

            row.request_count += 1
            db.session.commit()
            return True, retry_after
        except IntegrityError:
            db.session.rollback()
            if attempt:
                raise

    raise RuntimeError("Unable to consume rate-limit token.")


def record_security_event(event_type, outcome, actor_user_id=None):
    """Persist a non-secret audit record without breaking the user flow."""
    try:
        db.session.add(
            SecurityEvent(
                event_type=event_type,
                outcome=outcome,
                actor_user_id=actor_user_id,
                source_fingerprint=request_fingerprint("security-event"),
                request_path=(request.path or "")[:255],
            )
        )
        db.session.commit()
    except Exception:  # Audit availability must not deny a legitimate request.
        db.session.rollback()
        current_app.logger.exception("Unable to persist security audit event")
