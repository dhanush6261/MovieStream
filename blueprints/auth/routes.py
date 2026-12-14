"""
routes.py (auth blueprint)

- GET/POST /register
- GET/POST /login
- POST     /logout
- GET      /profile
- GET/POST /profile/edit
- GET/POST /profile/change-password
- GET/POST /forgot-password
- GET/POST /reset-password/<token>
- GET/POST /verify-email/<token>
"""

from urllib.parse import urlparse

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from blueprints.auth import auth_bp
from blueprints.auth.services import (
    AccountDisabledError,
    EMAIL_VERIFICATION,
    EmailVerificationError,
    PASSWORD_RESET,
    PasswordChangeError,
    RegistrationError,
    authenticate_user,
    change_user_password,
    get_user_favorite_movies,
    get_pending_email_change,
    get_valid_auth_token,
    issue_auth_token,
    register_user,
    reset_password_with_token,
    send_auth_email,
    update_profile,
    verify_email_token,
    build_auth_link,
)
from forms import (
    ChangePasswordForm,
    ConfirmActionForm,
    LoginForm,
    PasswordResetForm,
    PasswordResetRequestForm,
    ProfileForm,
    RegistrationForm,
)
from models import User
from security import record_security_event


def is_safe_next_url(url):
    """
    Only allow redirects to a path on this site. "//evil.com" and
    "/\\evil.com" both start with "/" but browsers treat them as
    links to another host, so they're rejected explicitly.
    """
    if not url or not url.startswith("/") or url.startswith("//") or "\\" in url:
        return False
    parsed = urlparse(url)
    return not parsed.scheme and not parsed.netloc


def send_verification_message(user, target_email=None):
    raw_token = issue_auth_token(user, EMAIL_VERIFICATION, target_email=target_email)
    link = build_auth_link("auth.verify_email", raw_token)
    delivered = send_auth_email(
        target_email or user.email,
        "Verify your MovieStream email address",
        f"Verify your MovieStream email address by opening this link:\n\n{link}\n\n"
        "This link expires in one hour and can be used once.",
    )
    record_security_event(
        "auth.email_verification.delivery",
        "succeeded" if delivered else "failed",
        user.id,
    )
    return delivered


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.home"))

    form = RegistrationForm()
    if form.validate_on_submit():
        try:
            user = register_user(form.username.data, form.email.data, form.password.data)
        except RegistrationError as exc:
            record_security_event("auth.registration", "failed")
            flash(str(exc), "error")
            return render_template("auth/register.html", form=form)

        login_user(user)
        record_security_event("auth.registration", "succeeded", user.id)
        if send_verification_message(user):
            flash("Welcome to MovieStream. Check your email to verify your address.", "success")
        else:
            flash("Welcome to MovieStream. We could not send a verification email yet.", "error")
        return redirect(url_for("main.home", sync_favorites=1))

    return render_template("auth/register.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.home"))

    form = LoginForm()
    if form.validate_on_submit():
        try:
            user = authenticate_user(form.email.data, form.password.data)
        except AccountDisabledError:
            record_security_event("auth.login", "disabled")
            flash("This account has been disabled. Contact an administrator.", "error")
            return render_template("auth/login.html", form=form)

        if user is None:
            record_security_event("auth.login", "failed")
            flash("Incorrect email or password.", "error")
            return render_template("auth/login.html", form=form)

        login_user(user, remember=form.remember_me.data)
        record_security_event("auth.login", "succeeded", user.id)
        flash(f"Welcome back, {user.username}!", "success")

        next_url = request.args.get("next")
        if is_safe_next_url(next_url):
            return redirect(next_url)
        return redirect(url_for("main.home", sync_favorites=1))

    return render_template("auth/login.html", form=form)


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def request_password_reset():
    if current_user.is_authenticated:
        return redirect(url_for("main.home"))

    form = PasswordResetRequestForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.lower()).first()
        if user is not None and user.is_active:
            raw_token = issue_auth_token(user, PASSWORD_RESET)
            link = build_auth_link("auth.reset_password", raw_token)
            delivered = send_auth_email(
                user.email,
                "Reset your MovieStream password",
                f"Reset your MovieStream password by opening this link:\n\n{link}\n\n"
                "This link expires in one hour and can be used once.",
            )
            record_security_event(
                "auth.password_reset.delivery",
                "succeeded" if delivered else "failed",
                user.id,
            )
        record_security_event("auth.password_reset.request", "accepted")
        # This response is intentionally identical for unknown/disabled users.
        flash("If an active account uses that email address, a reset link has been sent.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/forgot_password.html", form=form)


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    if current_user.is_authenticated:
        return redirect(url_for("main.home"))
    form = PasswordResetForm()
    if not get_valid_auth_token(token, PASSWORD_RESET):
        flash("This password-reset link is invalid or has expired.", "error")
        return redirect(url_for("auth.request_password_reset"))
    if form.validate_on_submit():
        user = reset_password_with_token(token, form.password.data)
        if user is None:
            flash("This password-reset link is invalid or has expired.", "error")
            return redirect(url_for("auth.request_password_reset"))
        record_security_event("auth.password_reset.completed", "succeeded", user.id)
        flash("Your password was reset. Please log in with your new password.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/reset_password.html", form=form)


@auth_bp.route("/verify-email/<token>", methods=["GET", "POST"])
def verify_email(token):
    form = ConfirmActionForm()
    if not get_valid_auth_token(token, EMAIL_VERIFICATION):
        flash("This verification link is invalid or has expired.", "error")
        return redirect(url_for("auth.login"))
    if form.validate_on_submit():
        try:
            user = verify_email_token(token)
        except EmailVerificationError as exc:
            flash(str(exc), "error")
            return redirect(url_for("auth.edit_profile") if current_user.is_authenticated else url_for("auth.login"))
        if user is None:
            flash("This verification link is invalid or has expired.", "error")
            return redirect(url_for("auth.login"))
        record_security_event("auth.email_verification.completed", "succeeded", user.id)
        flash("Your email address has been verified.", "success")
        return redirect(url_for("auth.profile") if current_user.is_authenticated else url_for("auth.login"))
    return render_template("auth/verify_email.html", form=form)


@auth_bp.route("/profile/resend-verification", methods=["POST"])
@login_required
def resend_verification():
    pending_email = get_pending_email_change(current_user)
    if pending_email:
        delivered = send_verification_message(current_user, target_email=pending_email)
        flash(
            "A new verification link has been sent to your pending email address."
            if delivered
            else "We could not send a verification email yet.",
            "success" if delivered else "error",
        )
    elif current_user.email_verified:
        flash("Your email address is already verified.", "info")
    elif send_verification_message(current_user):
        flash("A new verification link has been sent.", "success")
    else:
        flash("We could not send a verification email yet.", "error")
    return redirect(url_for("auth.profile"))


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    record_security_event("auth.logout", "succeeded", current_user.id)
    logout_user()
    flash("You've been logged out.", "success")
    return redirect(url_for("main.home"))


@auth_bp.route("/profile")
@login_required
def profile():
    favorites = get_user_favorite_movies(current_user)
    return render_template(
        "auth/profile.html",
        favorites=favorites,
        pending_email=get_pending_email_change(current_user),
    )


@auth_bp.route("/profile/edit", methods=["GET", "POST"])
@login_required
def edit_profile():
    form = ProfileForm(obj=current_user)
    if form.validate_on_submit():
        try:
            user, email_changed, pending_email = update_profile(current_user, form)
        except RegistrationError as exc:
            flash(str(exc), "error")
            return render_template("auth/edit_profile.html", form=form)

        if email_changed:
            send_verification_message(user, target_email=pending_email)
            flash("Profile updated. Verify your new email address using the link we sent.", "success")
        else:
            flash("Profile updated.", "success")
        return redirect(url_for("auth.profile"))

    return render_template("auth/edit_profile.html", form=form)


@auth_bp.route("/profile/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    form = ChangePasswordForm()

    if form.validate_on_submit():
        try:
            user = change_user_password(
                current_user._get_current_object(),
                form.current_password.data,
                form.new_password.data,
            )
        except PasswordChangeError as exc:
            flash(str(exc), "error")
            return render_template(
                "auth/change_password.html",
                form=form,
            )

        # change_user_password incremented session_version to invalidate all
        # sessions; sign this browser back in with the new version.
        login_user(user)
        record_security_event("auth.password_change", "succeeded", user.id)
        flash("Your password has been changed. Other sessions were signed out.", "success")
        return redirect(url_for("auth.profile"))

    return render_template("auth/change_password.html", form=form)
