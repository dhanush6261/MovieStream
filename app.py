"""
app.py

Application factory and entry point for MovieStream.

Run locally with:
    python app.py

Or via Flask's own CLI:
    flask --app app run --debug
"""

import os
import secrets

from flask import Flask, g, jsonify, make_response, render_template, request
from flask_bcrypt import Bcrypt
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

from config import get_config, validate_production_config
from database import db, init_db

# Created at module level (not inside create_app) so other modules can
# do `from app import bcrypt` / `from app import login_manager` without
# needing an app instance passed around. Bound to the actual Flask app
# via .init_app() inside create_app().
bcrypt = Bcrypt()
login_manager = LoginManager()
csrf = CSRFProtect()


def create_app(config_object=None):
    """
    Application factory.

    Building the app inside a function (instead of at module import
    time) means tests, migrations, and multiple instances can each
    get their own configured app without side effects leaking
    between them.
    """
    app = Flask(__name__)
    selected_config = config_object or get_config()
    app.config.from_object(selected_config)

    if app.config.get("ENV_NAME") == "production":
        validate_production_config(app.config)
        trusted_proxy_count = int(app.config["TRUSTED_PROXY_COUNT"])
        if trusted_proxy_count:
            # Honor forwarding headers only from the exact number of trusted
            # proxies configured by the deployer. This prevents clients from
            # spoofing HTTPS or host information directly.
            app.wsgi_app = ProxyFix(
                app.wsgi_app,
                x_for=trusted_proxy_count,
                x_proto=trusted_proxy_count,
                x_host=trusted_proxy_count,
            )
    elif not app.config.get("SECRET_KEY"):
        raise RuntimeError("SECRET_KEY is not set. Set it in the environment or .env.")

    # --- Extensions -----------------------------------------------------
    # App-wide CSRF protection: every POST/PUT/PATCH/DELETE (forms and the
    # JSON API) needs a token. api.js sends it as X-CSRFToken from the
    # <meta name="csrf-token"> tag in base.html.
    csrf.init_app(app)
    db.init_app(app)
    Migrate(app, db)
    bcrypt.init_app(app)

    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to continue."
    login_manager.login_message_category = "info"
    login_manager.session_protection = "strong"

    @login_manager.user_loader
    def load_user(user_id):
        from models import User

        try:
            user_pk, session_version = user_id.split(":", 1)
            user = db.session.get(User, int(user_pk))
        except (AttributeError, ValueError):
            return None
        if user is None or str(user.session_version) != session_version:
            return None
        return user

    @login_manager.unauthorized_handler
    def unauthorized():
        # API requests want a JSON 401 they can handle in JS, not a
        # redirect to an HTML login page.
        from flask import jsonify, redirect, request, url_for

        if request.path.startswith("/api/"):
            return jsonify({"error": "Login required."}), 401
        return redirect(url_for("auth.login", next=request.path))

    # --- Blueprints -------------------------------------------------------
    from blueprints.main import main_bp
    from blueprints.movies import movies_bp
    from blueprints.api import api_bp
    from blueprints.auth import auth_bp
    from blueprints.admin import admin_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(movies_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)

    # --- Error handlers ---------------------------------------------------
    register_error_handlers(app)

    # --- Template context ---------------------------------------------------
    register_context_processors(app)

    # --- CLI commands -------------------------------------------------------
    register_cli_commands(app)

    @app.before_request
    def enforce_security_controls():
        # A per-response nonce lets the one synchronous theme script remain
        # inline without weakening script-src for every injected script.
        g.csp_nonce = secrets.token_urlsafe(16)

        limits = {
            ("auth.login", "POST"): ("authentication", "AUTH"),
            ("auth.register", "POST"): ("registration", "AUTH"),
            ("auth.request_password_reset", "POST"): ("password-reset", "AUTH"),
            ("auth.resend_verification", "POST"): ("verification-resend", "AUTH"),
            ("movies.upload", "POST"): ("movie-upload", "UPLOAD"),
            ("api.upload_movie", "POST"): ("api-movie-upload", "UPLOAD"),
        }
        limit = limits.get((request.endpoint, request.method))
        if limit is None:
            return None

        scope, prefix = limit
        from security import consume_rate_limit, record_security_event

        allowed, retry_after = consume_rate_limit(
            scope,
            app.config[f"{prefix}_RATE_LIMIT_MAX_ATTEMPTS"],
            app.config[f"{prefix}_RATE_LIMIT_WINDOW_SECONDS"],
        )
        if allowed:
            return None

        record_security_event("rate_limit.blocked", "blocked")
        if request.path.startswith("/api/"):
            response = jsonify({"error": "Too many requests. Please try again later."})
        else:
            response = make_response(render_template("errors/429.html", retry_after=retry_after))
        response.status_code = 429
        response.headers["Retry-After"] = str(retry_after)
        return response

    @app.after_request
    def set_security_headers(response):
        nonce = getattr(g, "csp_nonce", "")
        response.headers.setdefault(
            "Content-Security-Policy",
            "; ".join(
                (
                    "default-src 'self'",
                    f"script-src 'self' 'nonce-{nonce}'",
                    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
                    "font-src 'self' https://fonts.gstatic.com",
                    "img-src 'self' data:",
                    "media-src 'self'",
                    "connect-src 'self'",
                    "object-src 'none'",
                    "base-uri 'self'",
                    "form-action 'self'",
                    "frame-ancestors 'self'",
                )
            ),
        )
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        # Reset/verification secrets are path components. Avoid sending those
        # URLs in Referer headers to page assets, analytics, or linked sites.
        if request.endpoint in {"auth.reset_password", "auth.verify_email"}:
            response.headers["Referrer-Policy"] = "no-referrer"
        else:
            response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), geolocation=(), microphone=(), payment=(), usb=()"
        )
        if app.config.get("ENV_NAME") == "production" and request.is_secure:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    return app


def register_error_handlers(app):
    """Custom dark-themed error pages instead of Flask's default plain text."""

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def too_large(error):
        max_gb = app.config["MAX_CONTENT_LENGTH"] / (1024 ** 3)
        return render_template("errors/413.html", max_gb=max_gb), 413

    @app.errorhandler(429)
    def too_many_requests(error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Too many requests. Please try again later."}), 429
        return render_template("errors/429.html", retry_after=None), 429

    @app.errorhandler(500)
    def server_error(error):
        return render_template("errors/500.html"), 500


def register_cli_commands(app):
    """Custom `flask` CLI commands for local admin/dev tasks."""
    import click

    @app.cli.command("create-admin")
    @click.argument("email")
    def create_admin(email):
        """Promote an existing user (by email) to admin. Usage: flask --app app create-admin someone@example.com"""
        from models import User

        user = User.query.filter_by(email=email.lower()).first()
        if user is None:
            click.echo(f"No user found with email '{email}'.")
            return
        user.is_admin = True
        db.session.commit()
        click.echo(f"'{user.username}' ({user.email}) is now an admin.")

    @app.cli.command("initialize-instance")
    @click.option(
        "--with-demo-data",
        is_flag=True,
        help="Seed the local demo catalog after applying migrations.",
    )
    @click.option(
        "--with-admin",
        is_flag=True,
        help="Seed the configured development admin after applying migrations.",
    )
    def initialize_instance(with_demo_data, with_admin):
        """Apply migrations and optionally seed a local development instance."""
        from database import seed_admin_user, seed_db

        if app.config.get("ENV_NAME") == "production" and with_demo_data:
            raise click.UsageError("Demo data cannot be seeded in production.")

        # The SQLite development database lives under instance/.  Creating the
        # directory is harmless for PostgreSQL and keeps a first local setup
        # explicit instead of hiding schema work in application startup.
        os.makedirs(app.instance_path, exist_ok=True)
        init_db(app)

        if with_demo_data:
            seed_db(app)
        if with_admin:
            seed_admin_user(app)

        click.echo("Database migrations applied successfully.")
        if with_demo_data:
            click.echo("Demo catalog seeded.")
        if with_admin:
            click.echo("Default admin seed attempted.")

    @app.cli.command("migrate-legacy-media")
    @click.option(
        "--dry-run",
        is_flag=True,
        help="Report the protected-media migration without changing files or database rows.",
    )
    def migrate_legacy_media_command(dry_run):
        """Move legacy static movie/trailer files into protected media storage."""
        from media import migrate_legacy_media

        summary = migrate_legacy_media(app, dry_run=dry_run)
        if summary["conflicts"]:
            raise click.ClickException(
                "Migration stopped: destination contains different file(s): "
                + ", ".join(summary["conflicts"])
            )

        mode = "Dry run" if dry_run else "Migration"
        click.echo(
            f"{mode} complete: moved={summary['moved']}, "
            f"duplicates_removed={summary['duplicates_removed']}, "
            f"path_updates={summary['path_updates']}, skipped={summary['skipped']}."
        )


def register_context_processors(app):
    """Makes shared template globals available on every page without
    every single route having to pass them in explicitly."""

    @app.context_processor
    def inject_logout_form():
        from forms import LogoutForm

        # A tiny CSRF-only form so the navbar's logout button can POST
        # safely from any page, not just pages whose route happens to
        # build a LogoutForm itself.
        #
        # Guarded: if the current request is itself an oversized
        # multipart upload that already triggered a 413, constructing
        # any FlaskForm here touches request.files, which re-reads the
        # (already-too-large) body and re-raises the same error while
        # we're trying to render the error page. Falling back to None
        # lets 413.html (and any other error page) still render; the
        # navbar template skips the logout form in that case.
        try:
            return {"logout_form": LogoutForm()}
        except Exception:
            return {"logout_form": None}

    @app.context_processor
    def inject_csp_nonce():
        return {"csp_nonce": getattr(g, "csp_nonce", "")}


# Module-level app instance so `flask --app app run` and WSGI servers
# (gunicorn app:app) can find it directly.
app = create_app()


if __name__ == "__main__":
    app.run(debug=app.config.get("DEBUG", True))
