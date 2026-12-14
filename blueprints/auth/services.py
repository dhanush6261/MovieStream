"""
services.py (auth blueprint)

Registration, authentication, and profile-update logic, kept separate
from routes.py per the coding standards.
"""

import hashlib
import os
import secrets
import smtplib
from datetime import datetime, timedelta
from email.message import EmailMessage

from flask import current_app, url_for

from database import db
from media import save_upload
from models import AuthToken, Favorite, Movie, User


class RegistrationError(Exception):
    """Raised when a username or email is already taken."""


class AccountDisabledError(Exception):
    """Raised when correct credentials are given for a deactivated account."""


class PasswordChangeError(Exception):
    """Raised when a password change request cannot be completed."""


class EmailVerificationError(Exception):
    """Raised when a verified email-address change can no longer be applied."""


EMAIL_VERIFICATION = "email_verification"
PASSWORD_RESET = "password_reset"


def register_user(username, email, password):
    if User.query.filter_by(username=username).first() is not None:
        raise RegistrationError("That username is already taken.")
    if User.query.filter_by(email=email.lower()).first() is not None:
        raise RegistrationError("An account with that email already exists.")

    user = User(username=username, email=email.lower(), email_verified=False)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user


def authenticate_user(email, password):
    """
    Return the User if the email/password match. Returns None for a
    wrong email/password (so the login route shows a generic error and
    doesn't leak which part was wrong). Raises AccountDisabledError
    for otherwise-correct credentials on a deactivated account, so the
    user gets an accurate message instead of "incorrect password".
    """
    user = User.query.filter_by(email=email.lower()).first()
    if user is None or not user.check_password(password):
        return None
    if not user.is_active:
        raise AccountDisabledError()
    return user


def change_user_password(user, current_password, new_password):
    """
    Change the authenticated user's password after verifying the
    current password.
    """
    if not user.check_password(current_password):
        raise PasswordChangeError("Current password is incorrect.")

    if current_password == new_password:
        raise PasswordChangeError(
            "New password must be different from your current password."
        )

    user.set_password(new_password)
    user.session_version += 1
    db.session.commit()
    return user


def _hash_token(raw_token):
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def issue_auth_token(user, purpose, target_email=None):
    """Create an expiring one-time token and return its raw value once.

    Generating a new link invalidates the older outstanding link for the same
    user/purpose. The caller must deliver the raw token immediately and never
    persist or log it.
    """
    if purpose not in {EMAIL_VERIFICATION, PASSWORD_RESET}:
        raise ValueError("Unsupported authentication token purpose.")

    now = datetime.utcnow()
    AuthToken.query.filter_by(user_id=user.id, purpose=purpose, used_at=None).update(
        {AuthToken.used_at: now}, synchronize_session=False
    )
    raw_token = secrets.token_urlsafe(32)
    token = AuthToken(
        user_id=user.id,
        purpose=purpose,
        token_hash=_hash_token(raw_token),
        expires_at=now + timedelta(seconds=current_app.config["AUTH_TOKEN_TTL_SECONDS"]),
        target_email=target_email.lower() if target_email else None,
    )
    db.session.add(token)
    db.session.commit()
    return raw_token


def get_valid_auth_token(raw_token, purpose):
    """Return a currently usable token, never distinguishing invalid reasons."""
    if not raw_token or purpose not in {EMAIL_VERIFICATION, PASSWORD_RESET}:
        return None
    token = AuthToken.query.filter_by(token_hash=_hash_token(raw_token), purpose=purpose).first()
    if token is None or token.used_at is not None or token.expires_at <= datetime.utcnow():
        return None
    return token


def _consume_auth_token(raw_token, purpose):
    """Lock and return an active token so concurrent requests cannot reuse it."""
    if not raw_token or purpose not in {EMAIL_VERIFICATION, PASSWORD_RESET}:
        return None
    token = (
        AuthToken.query.filter_by(token_hash=_hash_token(raw_token), purpose=purpose)
        .with_for_update()
        .first()
    )
    if token is None or token.used_at is not None or token.expires_at <= datetime.utcnow():
        return None
    return token


def verify_email_token(raw_token):
    token = _consume_auth_token(raw_token, EMAIL_VERIFICATION)
    if token is None:
        return None
    if token.target_email:
        existing_user = User.query.filter(
            User.email == token.target_email,
            User.id != token.user_id,
        ).first()
        if existing_user is not None:
            raise EmailVerificationError("That email address is already in use.")
        token.user.email = token.target_email
    token.used_at = datetime.utcnow()
    token.user.email_verified = True
    db.session.commit()
    return token.user


def reset_password_with_token(raw_token, new_password):
    token = _consume_auth_token(raw_token, PASSWORD_RESET)
    if token is None:
        return None
    token.used_at = datetime.utcnow()
    token.user.set_password(new_password)
    token.user.session_version += 1
    db.session.commit()
    return token.user


def get_pending_email_change(user):
    """Return a still-valid pending replacement address, if one exists."""
    token = (
        AuthToken.query.filter_by(user_id=user.id, purpose=EMAIL_VERIFICATION, used_at=None)
        .filter(AuthToken.target_email.isnot(None), AuthToken.expires_at > datetime.utcnow())
        .order_by(AuthToken.created_at.desc())
        .first()
    )
    return token.target_email if token else None


def build_auth_link(endpoint, raw_token):
    """Build a public link from configured origin, never request Host input."""
    path = url_for(endpoint, token=raw_token)
    base_url = current_app.config.get("PUBLIC_BASE_URL")
    if base_url:
        return f"{base_url.rstrip('/')}{path}"
    return path


def send_auth_email(recipient, subject, body):
    """Deliver auth mail through SMTP, with development-only console output."""
    backend = current_app.config["AUTH_EMAIL_BACKEND"]
    if backend == "console":
        current_app.logger.info("Development authentication email for %s: %s", recipient, body)
        return True
    if backend != "smtp":
        current_app.logger.error("Unsupported authentication email backend configured.")
        return False

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = current_app.config["AUTH_EMAIL_FROM"]
    message["To"] = recipient
    message.set_content(body)
    try:
        with smtplib.SMTP(
            current_app.config["AUTH_SMTP_HOST"],
            current_app.config["AUTH_SMTP_PORT"],
            timeout=current_app.config["AUTH_SMTP_TIMEOUT_SECONDS"],
        ) as server:
            if current_app.config["AUTH_SMTP_STARTTLS"]:
                server.starttls()
            username = current_app.config.get("AUTH_SMTP_USERNAME")
            if username:
                server.login(username, current_app.config["AUTH_SMTP_PASSWORD"] or "")
            server.send_message(message)
    except (OSError, smtplib.SMTPException):
        current_app.logger.exception("Authentication email delivery failed.")
        return False
    return True


def update_profile(user, form):
    """
    Apply a validated ProfileForm to `user`.

    Handles:
    - username uniqueness and deferred email-address confirmation
    - bio update
    - avatar upload
    - avatar removal
    - cleanup of the previous avatar file

    If a new avatar is uploaded, it takes priority over
    the remove-avatar checkbox.
    """
    new_username = form.username.data
    new_email = form.email.data.lower()

    existing_username = User.query.filter_by(username=new_username).first()
    if existing_username is not None and existing_username.id != user.id:
        raise RegistrationError("That username is already taken.")

    existing_email = User.query.filter_by(email=new_email).first()
    if existing_email is not None and existing_email.id != user.id:
        raise RegistrationError("An account with that email already exists.")

    email_changed = user.email != new_email
    user.username = new_username
    user.bio = form.bio.data

    avatar_folder = current_app.config["AVATAR_FOLDER"]
    old_path = user.avatar_path
    new_abs = None

    # 1. New avatar uploaded (takes priority over the remove checkbox).
    if form.avatar.data and getattr(form.avatar.data, "filename", ""):
        user.avatar_path, new_abs = save_upload(form.avatar.data, avatar_folder)
    # 2. User requested avatar removal.
    elif form.remove_avatar.data and old_path:
        user.avatar_path = None

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        if new_abs and os.path.exists(new_abs):
            os.remove(new_abs)
        raise

    # Only delete the previous file once the DB no longer points at it.
    if old_path and user.avatar_path != old_path:
        old_abs = os.path.join(avatar_folder, old_path)
        if os.path.exists(old_abs):
            os.remove(old_abs)
    return user, email_changed, new_email if email_changed else None

def get_user_favorite_movies(user, limit=24):
    """Movies the user has favorited, most recently added first."""
    return (
        Movie.query.join(Favorite, Favorite.movie_id == Movie.id)
        .filter(Favorite.user_id == user.id)
        .order_by(Favorite.created_at.desc())
        .limit(limit)
        .all()
    )
