"""
config.py

Central configuration for the MovieStream application.

Two configs are provided:
    - DevelopmentConfig: SQLite, debug on, used for local development.
    - ProductionConfig:  PostgreSQL, debug off, used for deployment.

The active config is selected via the FLASK_ENV environment variable.
Secrets (SECRET_KEY, DATABASE_URL) are read from environment variables
so they are never hard-coded into source control.
"""

import os
from datetime import timedelta

# Absolute path to the project root, used to build the SQLite file path.
BASE_DIR = os.path.abspath(os.path.dirname(__file__))

MINIMUM_SECRET_KEY_LENGTH = 32
DEMO_ADMIN_EMAIL = "admin@moviestream.com"
DEMO_ADMIN_PASSWORD = "admin123"


class BaseConfig:
    """Settings shared by every environment."""

    ENV_NAME = "development"
    # Flask-WTF / session security
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")
    WTF_CSRF_ENABLED = True
    # Tokens stay valid for the whole session instead of expiring after
    # an hour, so a long-open page's JS (favorites, ratings) keeps working.
    WTF_CSRF_TIME_LIMIT = None

    # SQLAlchemy
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # File uploads. Movie/trailer files live OUTSIDE static/ on purpose:
    # anything under static/ is served by Flask with zero
    # authentication, which would make every video publicly reachable
    # at a guessable URL regardless of login. Posters stay in static/
    # since a thumbnail image isn't sensitive; the actual video files
    # are only ever served through the login-gated /watch/... routes
    # in blueprints/movies/routes.py (see stream_video/stream_trailer/
    # download_movie).
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_UPLOAD_SIZE_GB", 20)) * 1024 * 1024 * 1024
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
    POSTER_FOLDER = os.path.join(BASE_DIR, "static", "posters")
    MEDIA_ROOT = os.path.join(BASE_DIR, "media")
    MOVIE_FOLDER = os.path.join(MEDIA_ROOT, "movies")
    # Legacy location used by releases before protected media storage was
    # introduced. It is only read by the explicit migration CLI command.
    LEGACY_MOVIE_FOLDER = os.path.join(BASE_DIR, "static", "movies")
    AVATAR_FOLDER = os.path.join(BASE_DIR, "static", "avatars")
    ALLOWED_VIDEO_EXTENSIONS = {"mp4", "webm", "mov", "mkv"}
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    # Session / login
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    # Authentication tokens are stored hashed in the database and deliberately
    # short-lived. SMTP is mandatory for production; console delivery exists
    # only so a local developer can exercise the complete flow.
    AUTH_TOKEN_TTL_SECONDS = int(os.environ.get("AUTH_TOKEN_TTL_SECONDS", 3600))
    AUTH_EMAIL_BACKEND = os.environ.get("AUTH_EMAIL_BACKEND", "console").lower()
    AUTH_EMAIL_FROM = os.environ.get("AUTH_EMAIL_FROM")
    AUTH_SMTP_HOST = os.environ.get("AUTH_SMTP_HOST")
    AUTH_SMTP_PORT = int(os.environ.get("AUTH_SMTP_PORT", 587))
    AUTH_SMTP_USERNAME = os.environ.get("AUTH_SMTP_USERNAME")
    AUTH_SMTP_PASSWORD = os.environ.get("AUTH_SMTP_PASSWORD")
    AUTH_SMTP_STARTTLS = os.environ.get("AUTH_SMTP_STARTTLS", "true").lower() == "true"
    AUTH_SMTP_TIMEOUT_SECONDS = int(os.environ.get("AUTH_SMTP_TIMEOUT_SECONDS", 10))
    PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL")

    # Abuse protection. Limits are persisted in the application database so
    # separately running web workers enforce the same window. The defaults
    # deliberately allow normal use while making password spraying and
    # expensive upload retries impractical.
    AUTH_RATE_LIMIT_MAX_ATTEMPTS = int(os.environ.get("AUTH_RATE_LIMIT_MAX_ATTEMPTS", 5))
    AUTH_RATE_LIMIT_WINDOW_SECONDS = int(os.environ.get("AUTH_RATE_LIMIT_WINDOW_SECONDS", 15 * 60))
    UPLOAD_RATE_LIMIT_MAX_ATTEMPTS = int(os.environ.get("UPLOAD_RATE_LIMIT_MAX_ATTEMPTS", 5))
    UPLOAD_RATE_LIMIT_WINDOW_SECONDS = int(os.environ.get("UPLOAD_RATE_LIMIT_WINDOW_SECONDS", 60 * 60))
    # These are used only by the explicit initialize-instance --with-admin
    # command. Application startup never creates an administrator.
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", DEMO_ADMIN_EMAIL)
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")


class DevelopmentConfig(BaseConfig):
    """Local development: SQLite, verbose errors."""

    DEBUG = True
    PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "http://127.0.0.1:5000")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DEV_DATABASE_URL",
        f"sqlite:///{os.path.join(BASE_DIR, 'instance', 'moviestream.db')}",
    )


class ProductionConfig(BaseConfig):
    """Production: PostgreSQL, secure cookies, debug off."""

    DEBUG = False
    ENV_NAME = "production"
    # Production has no safe fallbacks. create_app() validates all of these
    # before extensions or request handlers are initialized.
    SECRET_KEY = os.environ.get("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL")
    SESSION_COOKIE_SECURE = True
    PREFERRED_URL_SCHEME = "https"
    # Number of reverse proxies directly in front of the app. Keep at zero for
    # direct HTTPS; set it explicitly for a trusted proxy deployment.
    TRUSTED_PROXY_COUNT = os.environ.get("TRUSTED_PROXY_COUNT", "0")
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")
    AUTH_EMAIL_BACKEND = os.environ.get("AUTH_EMAIL_BACKEND", "smtp").lower()


# Maps the FLASK_ENV value to the config class that should be loaded.
config_by_name = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
}


def get_config():
    """Return the config class matching FLASK_ENV (defaults to development)."""
    env = os.environ.get("FLASK_ENV", "development").lower()
    try:
        return config_by_name[env]
    except KeyError as error:
        raise RuntimeError(
            "FLASK_ENV must be either 'development' or 'production'."
        ) from error


def validate_production_config(config):
    """Fail closed when a deployment has incomplete or unsafe settings."""
    errors = []
    secret_key = config.get("SECRET_KEY")
    database_url = config.get("SQLALCHEMY_DATABASE_URI")
    admin_email = (config.get("ADMIN_EMAIL") or "").strip().lower()
    admin_password = config.get("ADMIN_PASSWORD") or ""

    if not isinstance(secret_key, str) or len(secret_key) < MINIMUM_SECRET_KEY_LENGTH:
        errors.append(f"SECRET_KEY must be at least {MINIMUM_SECRET_KEY_LENGTH} characters.")
    if secret_key == "dev-secret-key-change-me":
        errors.append("SECRET_KEY must not use the development default.")

    if not isinstance(database_url, str) or not database_url.strip():
        errors.append("DATABASE_URL must be set in production.")
    elif not database_url.startswith(("postgresql://", "postgresql+", "postgres://")):
        errors.append("DATABASE_URL must use a PostgreSQL connection URL in production.")
    elif "user:password@" in database_url:
        errors.append("DATABASE_URL must not use the sample credentials.")

    if config.get("SESSION_COOKIE_SECURE") is not True:
        errors.append("SESSION_COOKIE_SECURE must be enabled in production.")
    if config.get("PREFERRED_URL_SCHEME") != "https":
        errors.append("PREFERRED_URL_SCHEME must be 'https' in production.")

    if config.get("AUTH_EMAIL_BACKEND") != "smtp":
        errors.append("AUTH_EMAIL_BACKEND must be 'smtp' in production.")
    if not config.get("AUTH_EMAIL_FROM"):
        errors.append("AUTH_EMAIL_FROM must be set in production.")
    if not config.get("AUTH_SMTP_HOST"):
        errors.append("AUTH_SMTP_HOST must be set in production.")
    if not config.get("PUBLIC_BASE_URL", "").startswith("https://"):
        errors.append("PUBLIC_BASE_URL must be an https URL in production.")

    try:
        trusted_proxy_count = int(config.get("TRUSTED_PROXY_COUNT", 0))
        if trusted_proxy_count < 0:
            raise ValueError
    except (TypeError, ValueError):
        errors.append("TRUSTED_PROXY_COUNT must be a non-negative integer.")

    if not admin_email or admin_email == DEMO_ADMIN_EMAIL:
        errors.append("ADMIN_EMAIL must be an explicit, non-demo email in production.")
    if not admin_password or admin_password == DEMO_ADMIN_PASSWORD:
        errors.append("ADMIN_PASSWORD must be an explicit, non-demo password in production.")

    if errors:
        raise RuntimeError("Invalid production configuration: " + " ".join(errors))
