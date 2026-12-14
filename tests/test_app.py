"""
Regression tests for the security and data-integrity fixes.

Run from the project root:
    python -m unittest discover tests
"""

import io
import os
import re
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

from sqlalchemy.exc import IntegrityError
from sqlalchemy import inspect
from werkzeug.datastructures import FileStorage

from app import create_app
from config import BaseConfig, ProductionConfig
from database import db, init_db
from models import AuthToken, Favorite, Genre, Language, Movie, SecurityEvent, User


def make_config(tmp, **overrides):
    class TestConfig(BaseConfig):
        TESTING = True
        SECRET_KEY = "test-secret"
        SQLALCHEMY_DATABASE_URI = "sqlite://"
        WTF_CSRF_ENABLED = False
        BCRYPT_LOG_ROUNDS = 4
        AUTH_EMAIL_BACKEND = "console"
        PUBLIC_BASE_URL = "http://localhost"
        AUTH_RATE_LIMIT_MAX_ATTEMPTS = 100
        AUTH_RATE_LIMIT_WINDOW_SECONDS = 3600
        UPLOAD_RATE_LIMIT_MAX_ATTEMPTS = 100
        UPLOAD_RATE_LIMIT_WINDOW_SECONDS = 3600
        MEDIA_ROOT = tmp
        MOVIE_FOLDER = os.path.join(tmp, "movies")
        LEGACY_MOVIE_FOLDER = os.path.join(tmp, "legacy-movies")
        POSTER_FOLDER = os.path.join(tmp, "posters")
        AVATAR_FOLDER = os.path.join(tmp, "avatars")

    for key, value in overrides.items():
        setattr(TestConfig, key, value)
    return TestConfig


class AppTestCase(unittest.TestCase):
    config_overrides = {}

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.app = create_app(make_config(self.tmp, **self.config_overrides))
        self.movie_folder = self.app.config["MOVIE_FOLDER"]
        os.makedirs(self.movie_folder)
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

        self.genre = Genre(name="Drama")
        self.language = Language(name="English")
        db.session.add_all([self.genre, self.language])
        for name, is_admin in (("admin", True), ("user", False)):
            user = User(username=name, email=f"{name}@example.com", is_admin=is_admin)
            user.set_password("password123")
            db.session.add(user)

        self.write_file("movie.mp4", b"main video")
        self.write_file("movie-trailer-1a2b3c4d.mp4", b"trailer video")
        self.movie = Movie(
            title="Test Movie",
            description="desc",
            release_year=2024,
            runtime_minutes=90,
            video_path="movie.mp4",
            trailer_path="movie-trailer-1a2b3c4d.mp4",
            file_hash="a" * 64,
            genre=self.genre,
            language=self.language,
        )
        db.session.add(self.movie)
        db.session.commit()
        self.movie_id = self.movie.id
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_file(self, name, data):
        path = os.path.join(self.app.config["MOVIE_FOLDER"], name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def write_legacy_file(self, name, data):
        path = os.path.join(self.app.config["LEGACY_MOVIE_FOLDER"], name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def login(self, name, next_url=None):
        url = "/login" + (f"?next={next_url}" if next_url else "")
        return self.client.post(
            url, data={"email": f"{name}@example.com", "password": "password123"}
        )


class ApiAuthorizationTests(AppTestCase):
    def write_requests(self):
        return [
            lambda: self.client.patch(f"/api/movies/{self.movie_id}", json={"title": "pwned"}),
            lambda: self.client.delete(f"/api/movies/{self.movie_id}"),
            lambda: self.client.post("/api/movies/scan"),
        ]

    def test_anonymous_cannot_modify_movies(self):
        for send in self.write_requests():
            self.assertEqual(send().status_code, 401)
        self.assertEqual(db.session.get(Movie, self.movie_id).title, "Test Movie")

    def test_non_admin_cannot_modify_movies(self):
        self.login("user")
        for send in self.write_requests():
            self.assertEqual(send().status_code, 403)
        self.assertEqual(db.session.get(Movie, self.movie_id).title, "Test Movie")

    def test_admin_can_patch_movie(self):
        self.login("admin")
        response = self.client.patch(f"/api/movies/{self.movie_id}", json={"title": "New"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["title"], "New")


class ApiInputValidationTests(AppTestCase):
    def test_invalid_pagination_and_search_limits_use_safe_defaults(self):
        movies = self.client.get("/api/movies?page=invalid&per_page=invalid")
        search = self.client.get("/api/movies/search?limit=invalid")

        self.assertEqual(movies.status_code, 200)
        self.assertEqual(movies.get_json()["page"], 1)
        self.assertEqual(movies.get_json()["per_page"], 24)
        self.assertEqual(search.status_code, 200)

    def test_patch_rejects_non_boolean_without_mutating_movie(self):
        self.login("admin")
        response = self.client.patch(
            f"/api/movies/{self.movie_id}",
            json={"title": "Should not persist", "is_featured": "false"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(db.session.get(Movie, self.movie_id).title, "Test Movie")
        self.assertFalse(db.session.get(Movie, self.movie_id).is_featured)

    def test_patch_rejects_invalid_numeric_metadata_without_mutating_movie(self):
        self.login("admin")
        response = self.client.patch(
            f"/api/movies/{self.movie_id}",
            json={"title": "Should not persist", "rating": float("nan")},
        )

        self.assertEqual(response.status_code, 400)
        movie = db.session.get(Movie, self.movie_id)
        self.assertEqual(movie.title, "Test Movie")
        self.assertEqual(movie.rating, 0.0)

    def test_watch_history_requires_finite_numbers_and_boolean_completion(self):
        self.login("user")
        invalid_completion = self.client.post(
            f"/api/movies/{self.movie_id}/watch-history",
            json={"progress_seconds": 89, "duration_seconds": 90, "completed": "false"},
        )
        non_finite = self.client.post(
            f"/api/movies/{self.movie_id}/watch-history",
            json={"progress_seconds": float("inf"), "duration_seconds": 90, "completed": False},
        )
        valid_near_end = self.client.post(
            f"/api/movies/{self.movie_id}/watch-history",
            json={"progress_seconds": 89, "duration_seconds": 90, "completed": False},
        )

        self.assertEqual(invalid_completion.status_code, 400)
        self.assertEqual(non_finite.status_code, 400)
        self.assertEqual(valid_near_end.status_code, 200)
        self.assertFalse(valid_near_end.get_json()["completed"])

    def test_favorite_endpoints_reject_invalid_identifiers(self):
        self.login("user")
        invalid_favorite = self.client.post("/api/favorites", json={"movie_id": "nope"})
        invalid_sync = self.client.post(
            "/api/favorites/sync", json={"movie_ids": [self.movie_id, False]}
        )

        self.assertEqual(invalid_favorite.status_code, 400)
        self.assertEqual(invalid_sync.status_code, 400)
        self.assertEqual(Favorite.query.count(), 0)


class LoginRedirectTests(AppTestCase):
    def test_rejects_external_next_urls(self):
        for evil in ("//evil.com", "/\\evil.com", "https://evil.com"):
            self.client = self.app.test_client()
            response = self.login("user", next_url=evil)
            self.assertEqual(response.status_code, 302)
            self.assertNotIn("evil.com", response.headers["Location"], evil)

    def test_allows_local_next_url(self):
        response = self.login("user", next_url=f"/movie/{self.movie_id}")
        self.assertEqual(response.headers["Location"], f"/movie/{self.movie_id}")


class ConfigTests(unittest.TestCase):
    @staticmethod
    def production_config(**overrides):
        class TestProductionConfig(ProductionConfig):
            SECRET_KEY = "a" * 32
            SQLALCHEMY_DATABASE_URI = "postgresql://moviestream:password@db.example/moviestream"
            ADMIN_EMAIL = "operations@example.com"
            ADMIN_PASSWORD = "use-a-real-secret-here"
            TRUSTED_PROXY_COUNT = "1"
            AUTH_EMAIL_FROM = "security@moviestream.example"
            AUTH_SMTP_HOST = "smtp.example"
            PUBLIC_BASE_URL = "https://moviestream.example"

        for key, value in overrides.items():
            setattr(TestProductionConfig, key, value)
        return TestProductionConfig

    def test_production_requires_secret_key(self):
        with self.assertRaisesRegex(RuntimeError, "SECRET_KEY"):
            create_app(self.production_config(SECRET_KEY=None))

    def test_production_rejects_unsafe_database_and_admin_defaults(self):
        with self.assertRaisesRegex(RuntimeError, "DATABASE_URL"):
            create_app(self.production_config(SQLALCHEMY_DATABASE_URI="sqlite://"))

        with self.assertRaisesRegex(RuntimeError, "sample credentials"):
            create_app(
                self.production_config(
                    SQLALCHEMY_DATABASE_URI="postgresql://user:password@localhost/moviestream"
                )
            )

        with self.assertRaisesRegex(RuntimeError, "ADMIN_EMAIL"):
            create_app(self.production_config(ADMIN_EMAIL="admin@moviestream.com"))

        with self.assertRaisesRegex(RuntimeError, "ADMIN_PASSWORD"):
            create_app(self.production_config(ADMIN_PASSWORD="admin123"))

    def test_production_rejects_invalid_proxy_configuration(self):
        with self.assertRaisesRegex(RuntimeError, "TRUSTED_PROXY_COUNT"):
            create_app(self.production_config(TRUSTED_PROXY_COUNT="one"))

    def test_production_requires_real_auth_email_delivery_configuration(self):
        with self.assertRaisesRegex(RuntimeError, "AUTH_EMAIL_BACKEND"):
            create_app(self.production_config(AUTH_EMAIL_BACKEND="console"))
        with self.assertRaisesRegex(RuntimeError, "AUTH_SMTP_HOST"):
            create_app(self.production_config(AUTH_SMTP_HOST=None))
        with self.assertRaisesRegex(RuntimeError, "PUBLIC_BASE_URL"):
            create_app(self.production_config(PUBLIC_BASE_URL="http://moviestream.example"))

    def test_valid_production_configuration_uses_trusted_proxy_middleware(self):
        from werkzeug.middleware.proxy_fix import ProxyFix

        # These are configuration tests, not PostgreSQL connectivity tests.
        # The production driver is installed in deployable environments from
        # requirements.txt; bypass engine creation here to verify startup
        # validation without requiring a local PostgreSQL driver/server.
        with mock.patch("app.db.init_app"):
            app = create_app(self.production_config())

        self.assertTrue(app.config["SESSION_COOKIE_SECURE"])
        self.assertEqual(app.config["PREFERRED_URL_SCHEME"], "https")
        self.assertIsInstance(app.wsgi_app, ProxyFix)

    def test_production_initialize_command_rejects_demo_catalog(self):
        with mock.patch("app.db.init_app"):
            app = create_app(self.production_config(TRUSTED_PROXY_COUNT="0"))

        result = app.test_cli_runner().invoke(
            args=["initialize-instance", "--with-demo-data"]
        )

        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("Demo data cannot be seeded in production", result.output)


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        database_path = os.path.join(self.tmp, "migrated.db")
        self.app = create_app(
            make_config(
                self.tmp,
                SQLALCHEMY_DATABASE_URI=f"sqlite:///{database_path}",
            )
        )

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_initial_migration_creates_the_current_schema(self):
        init_db(self.app)

        with self.app.app_context():
            tables = set(inspect(db.engine).get_table_names())

        self.assertTrue(
            {
                "alembic_version",
                "favorites",
                "genres",
                "languages",
                "movies",
                "ratings",
                "rate_limit_windows",
                "security_events",
                "auth_tokens",
                "users",
                "watch_history",
            }.issubset(tables)
        )

    def test_initialize_instance_command_is_idempotent(self):
        runner = self.app.test_cli_runner()

        first = runner.invoke(args=["initialize-instance"])
        second = runner.invoke(args=["initialize-instance"])

        self.assertEqual(first.exit_code, 0, first.output)
        self.assertEqual(second.exit_code, 0, second.output)
        self.assertIn("Database migrations applied successfully.", first.output)


class SecurityHardeningTests(AppTestCase):
    def test_security_headers_include_a_nonce_based_csp(self):
        response = self.client.get("/")

        csp = response.headers["Content-Security-Policy"]
        self.assertIn("default-src 'self'", csp)
        self.assertIn("script-src 'self' 'nonce-", csp)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", csp)
        nonce = re.search(r"script-src 'self' 'nonce-([^']+)'", csp).group(1)
        self.assertIn(f'<script nonce="{nonce}">', response.get_data(as_text=True))
        self.assertEqual(response.headers["Referrer-Policy"], "strict-origin-when-cross-origin")
        self.assertIn("camera=()", response.headers["Permissions-Policy"])

    def test_hsts_is_only_emitted_for_secure_production_requests(self):
        with mock.patch("app.validate_production_config"):
            app = create_app(make_config(self.tmp, ENV_NAME="production", TRUSTED_PROXY_COUNT="0"))

        client = app.test_client()
        insecure = client.get("/not-found")
        secure = client.get("/not-found", base_url="https://moviestream.example")
        self.assertNotIn("Strict-Transport-Security", insecure.headers)
        self.assertEqual(
            secure.headers["Strict-Transport-Security"], "max-age=31536000; includeSubDomains"
        )

    def test_failed_login_is_audited_without_storing_the_address(self):
        response = self.client.post(
            "/login", data={"email": "admin@example.com", "password": "wrong-password"}
        )
        self.assertEqual(response.status_code, 200)

        event = SecurityEvent.query.filter_by(event_type="auth.login", outcome="failed").one()
        self.assertEqual(event.request_path, "/login")
        self.assertIsNone(event.actor_user_id)
        self.assertEqual(len(event.source_fingerprint), 64)
        self.assertNotEqual(event.source_fingerprint, "127.0.0.1")


class AuthenticationLifecycleTests(AppTestCase):
    def test_new_registration_starts_unverified_and_stores_only_token_hash(self):
        response = self.client.post(
            "/register",
            data={
                "username": "newmember",
                "email": "newmember@example.com",
                "password": "password123",
                "confirm_password": "password123",
            },
        )

        self.assertEqual(response.status_code, 302)
        user = User.query.filter_by(email="newmember@example.com").one()
        token = AuthToken.query.filter_by(user_id=user.id, purpose="email_verification").one()
        self.assertFalse(user.email_verified)
        self.assertEqual(len(token.token_hash), 64)
        self.assertNotIn(token.token_hash, response.get_data(as_text=True))

    def test_email_verification_token_is_one_time_and_referrer_safe(self):
        from blueprints.auth.services import issue_auth_token

        user = User.query.filter_by(username="user").one()
        user.email_verified = False
        db.session.commit()
        raw_token = issue_auth_token(user, "email_verification")

        page = self.client.get(f"/verify-email/{raw_token}")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.headers["Referrer-Policy"], "no-referrer")
        verified = self.client.post(f"/verify-email/{raw_token}")
        self.assertEqual(verified.status_code, 302)
        self.assertTrue(db.session.get(User, user.id).email_verified)
        self.assertEqual(self.client.get(f"/verify-email/{raw_token}").status_code, 302)

    def test_email_change_only_applies_after_the_new_address_is_verified(self):
        from blueprints.auth.services import issue_auth_token, verify_email_token

        user = User.query.filter_by(username="user").one()
        old_email = user.email
        raw_token = issue_auth_token(user, "email_verification", "replacement@example.com")

        self.assertEqual(db.session.get(User, user.id).email, old_email)
        verified_user = verify_email_token(raw_token)
        self.assertEqual(verified_user.email, "replacement@example.com")
        self.assertTrue(verified_user.email_verified)

    def test_reset_request_does_not_reveal_whether_an_account_exists(self):
        known = self.client.post("/forgot-password", data={"email": "user@example.com"})
        self.client = self.app.test_client()
        unknown = self.client.post("/forgot-password", data={"email": "missing@example.com"})

        self.assertEqual(known.status_code, 302)
        self.assertEqual(unknown.status_code, 302)
        self.assertEqual(known.headers["Location"], unknown.headers["Location"])
        self.assertEqual(AuthToken.query.filter_by(purpose="password_reset").count(), 1)

    def test_expired_token_cannot_be_exchanged_for_a_password_change(self):
        from blueprints.auth.services import authenticate_user, issue_auth_token

        user = User.query.filter_by(username="user").one()
        raw_token = issue_auth_token(user, "password_reset")
        token = AuthToken.query.filter_by(user_id=user.id, purpose="password_reset").one()
        token.expires_at = datetime.utcnow() - timedelta(seconds=1)
        db.session.commit()

        response = self.client.post(
            f"/reset-password/{raw_token}",
            data={"password": "changed-password", "confirm_password": "changed-password"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertIsNone(authenticate_user("user@example.com", "changed-password"))

    def test_reset_token_is_one_time_and_revokes_existing_sessions(self):
        from blueprints.auth.services import issue_auth_token
        from app import login_manager

        user = User.query.filter_by(username="user").one()
        previous_identity = user.get_id()
        raw_token = issue_auth_token(user, "password_reset")

        reset = self.client.post(
            f"/reset-password/{raw_token}",
            data={"password": "changed-password", "confirm_password": "changed-password"},
        )

        self.assertEqual(reset.status_code, 302)
        self.assertIsNone(login_manager._user_callback(previous_identity))
        self.assertEqual(self.client.get(f"/reset-password/{raw_token}").status_code, 302)
        from blueprints.auth.services import authenticate_user

        self.assertIsNotNone(authenticate_user("user@example.com", "changed-password"))

    def test_password_change_preserves_current_session_and_revokes_other_sessions(self):
        from app import login_manager

        first_client = self.app.test_client()
        first_client.post("/login", data={"email": "user@example.com", "password": "password123"})
        user = User.query.filter_by(username="user").one()
        previous_identity = user.get_id()

        changed = first_client.post(
            "/profile/change-password",
            data={
                "current_password": "password123",
                "new_password": "changed-password",
                "confirm_password": "changed-password",
            },
        )

        self.assertEqual(changed.status_code, 302)
        self.assertIsNone(login_manager._user_callback(previous_identity))
        with first_client.session_transaction() as session:
            self.assertEqual(session["_user_id"], user.get_id())


class RateLimitingTests(AppTestCase):
    config_overrides = {
        "AUTH_RATE_LIMIT_MAX_ATTEMPTS": 1,
        "AUTH_RATE_LIMIT_WINDOW_SECONDS": 3600,
        "UPLOAD_RATE_LIMIT_MAX_ATTEMPTS": 1,
        "UPLOAD_RATE_LIMIT_WINDOW_SECONDS": 3600,
    }

    def test_login_is_limited_and_block_is_audited(self):
        first = self.client.post(
            "/login", data={"email": "admin@example.com", "password": "wrong-password"}
        )
        second = self.client.post(
            "/login", data={"email": "admin@example.com", "password": "wrong-password"}
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)
        self.assertIn("Retry-After", second.headers)
        self.assertEqual(
            SecurityEvent.query.filter_by(event_type="rate_limit.blocked", outcome="blocked").count(), 1
        )

    def test_api_upload_returns_json_when_limited(self):
        first = self.client.post("/api/movies/upload")
        second = self.client.post("/api/movies/upload")

        self.assertEqual(first.status_code, 401)
        self.assertEqual(second.status_code, 429)
        self.assertEqual(second.get_json()["error"], "Too many requests. Please try again later.")


class CsrfTests(AppTestCase):
    config_overrides = {"WTF_CSRF_ENABLED": True}

    def test_json_api_write_requires_csrf_token(self):
        response = self.client.post("/api/favorites", json={"movie_id": self.movie_id})
        self.assertEqual(response.status_code, 400)


class DeleteMovieTests(AppTestCase):
    def test_delete_removes_favorites_and_files(self):
        user = User.query.filter_by(username="user").first()
        db.session.add(Favorite(user_id=user.id, movie_id=self.movie_id))
        db.session.commit()

        self.login("admin")
        response = self.client.delete(f"/api/movies/{self.movie_id}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Favorite.query.count(), 0)
        self.assertFalse(os.path.exists(os.path.join(self.movie_folder, "movie.mp4")))

    def test_files_kept_when_commit_fails(self):
        from blueprints.movies.services import delete_movie_and_files

        with mock.patch.object(db.session, "commit", side_effect=RuntimeError("db down")):
            with self.assertRaises(RuntimeError):
                delete_movie_and_files(db.session.get(Movie, self.movie_id))

        self.assertTrue(os.path.exists(os.path.join(self.movie_folder, "movie.mp4")))


class LibraryScanTests(AppTestCase):
    def test_scan_skips_registered_trailers(self):
        self.login("admin")
        response = self.client.post("/api/movies/scan")
        self.assertEqual(response.get_json()["created_count"], 0)

    def test_scan_registers_new_file(self):
        self.write_file("brand-new.mp4", b"new content")
        self.login("admin")
        response = self.client.post("/api/movies/scan")
        self.assertEqual(response.get_json()["created_count"], 1)


class ProtectedMediaTests(AppTestCase):
    def test_video_stream_requires_login_and_reads_protected_storage(self):
        legacy_static = self.client.get("/static/movies/movie.mp4")
        self.assertEqual(legacy_static.status_code, 404)

        anonymous = self.client.get(f"/watch/{self.movie_id}/video")
        self.assertEqual(anonymous.status_code, 302)

        self.login("user")
        video = self.client.get(
            f"/watch/{self.movie_id}/video", headers={"Range": "bytes=0-3"}
        )
        trailer = self.client.get(f"/watch/{self.movie_id}/trailer")
        download = self.client.get(f"/watch/{self.movie_id}/download")

        self.assertEqual(video.status_code, 206)
        self.assertEqual(video.data, b"main")
        self.assertEqual(trailer.status_code, 200)
        self.assertEqual(trailer.data, b"trailer video")
        self.assertEqual(download.status_code, 200)
        self.assertIn("attachment", download.headers["Content-Disposition"])
        video.close()
        trailer.close()
        download.close()


class LegacyMediaMigrationTests(AppTestCase):
    def test_dry_run_reports_changes_without_mutating_files_or_rows(self):
        legacy_path = self.write_legacy_file("legacy.mp4", b"legacy video")
        self.movie.video_path = "static/movies/legacy.mp4"
        db.session.commit()

        result = self.app.test_cli_runner().invoke(
            args=["migrate-legacy-media", "--dry-run"]
        )

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Dry run complete: moved=1", result.output)
        self.assertTrue(os.path.exists(legacy_path))
        self.assertFalse(os.path.exists(os.path.join(self.movie_folder, "legacy.mp4")))
        self.assertEqual(db.session.get(Movie, self.movie_id).video_path, "static/movies/legacy.mp4")

    def test_migration_moves_media_and_normalizes_legacy_database_paths(self):
        self.write_legacy_file("legacy.mp4", b"legacy video")
        self.write_legacy_file("legacy-trailer.mp4", b"legacy trailer")
        self.movie.video_path = "static/movies/legacy.mp4"
        self.movie.trailer_path = "media/movies/legacy-trailer.mp4"
        db.session.commit()

        result = self.app.test_cli_runner().invoke(args=["migrate-legacy-media"])

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Migration complete: moved=2", result.output)
        self.assertTrue(os.path.exists(os.path.join(self.movie_folder, "legacy.mp4")))
        self.assertTrue(os.path.exists(os.path.join(self.movie_folder, "legacy-trailer.mp4")))
        movie = db.session.get(Movie, self.movie_id)
        self.assertEqual(movie.video_path, "legacy.mp4")
        self.assertEqual(movie.trailer_path, "legacy-trailer.mp4")

    def test_migration_stops_before_changes_when_destination_conflicts(self):
        self.write_legacy_file("collision.mp4", b"legacy video")
        self.write_file("collision.mp4", b"different video")

        result = self.app.test_cli_runner().invoke(args=["migrate-legacy-media"])

        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("Migration stopped", result.output)
        self.assertTrue(
            os.path.exists(os.path.join(self.app.config["LEGACY_MOVIE_FOLDER"], "collision.mp4"))
        )


class UploadTests(AppTestCase):
    def test_failed_commit_removes_saved_files(self):
        from blueprints.movies.services import create_movie_from_upload

        before = set(os.listdir(self.movie_folder))
        error = IntegrityError("INSERT", {}, Exception("unique"))
        with mock.patch.object(db.session, "commit", side_effect=error):
            with self.assertRaises(IntegrityError):
                create_movie_from_upload(
                    title="Race",
                    description="d",
                    genre_id=self.genre.id,
                    language_id=self.language.id,
                    release_year=2024,
                    runtime_minutes=10,
                    video_file=FileStorage(io.BytesIO(b"unique bytes"), filename="race.mp4"),
                    trailer_file=FileStorage(io.BytesIO(b"trailer bytes"), filename="t.mp4"),
                )

        self.assertEqual(set(os.listdir(self.movie_folder)), before)


if __name__ == "__main__":
    unittest.main()
