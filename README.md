# MovieStream

MovieStream is a Flask-based movie catalog and authenticated streaming platform with a Netflix-inspired interface. It provides a public catalog, account-backed personal features, administrator-managed media, and database-backed API endpoints.

> **Project status:** actively under development. The application is suitable for local development and feature validation. Review the [Known limitations](#known-limitations-and-roadmap) before using it in production.

## What the application does

### Catalog and discovery

- Featured hero, trending, top-rated, recently added, genre, and Continue Watching rows.
- Server-side search and filters for title/description, genre, language, release year, and minimum rating.
- Debounced live-search suggestions, keyboard navigation, sorting, and pagination.
- Movie detail pages with metadata, similar titles, trailers, and ratings.

### Streaming experience

- Custom HTML5 player with play/pause, seeking, 10-second skip controls, volume, mute, playback speed, fullscreen, Picture-in-Picture, and keyboard shortcuts.
- Authenticated video and trailer streaming with HTTP range-request support for seeking and resume behavior.
- Account-linked watch progress and a Continue Watching shelf for signed-in users.
- Optional authenticated movie download.

### Accounts and personalization

- Registration, login, logout, seven-day remember-me sessions, profile editing, avatar upload/removal, password change, email verification, and password reset.
- Passwords are stored with bcrypt hashes; plaintext passwords are not stored.
- Server-side Favorites / My List for authenticated users.
- Guest My List fallback in browser localStorage, with favorites synchronization after login or registration.
- One 1-to-10 rating per user per movie, including average rating and rating count.

### Administration and media management

- Admin-only dashboard with catalog, user, favorite, category, and storage statistics.
- Admin-only movie upload, edit, replacement, delete, and filesystem library scan workflows.
- Genre creation and safe deletion checks; a genre in use cannot be deleted.
- User activation/deactivation and admin-role management, with self-lockout protections.
- SHA-256 duplicate-video detection, optional ffprobe duration detection, and optional ffmpeg poster generation.

## Access model

| Role | Capabilities |
| --- | --- |
| Guest | Browse the catalog, search, view movie pages, use a local My List. |
| Authenticated user | Stream and download available media, manage Favorites, ratings, profile, password, and watch progress. |
| Administrator | All user capabilities plus upload, library scan, movie/category/user administration, and dashboard access. |

Administrator-only routes are enforced server-side with `@admin_required`; hiding a navigation item is not the authorization mechanism.

## Architecture

```text
Browser (Jinja templates + vanilla JavaScript)
        |
Flask application factory
        |
Blueprints: main | movies | auth | api | admin
        |
Services, forms, media helpers, authorization decorators
        |
SQLAlchemy models + Alembic migrations
        |
SQLite (development) / PostgreSQL (production configuration)
```

- **Backend:** Python, Flask, Flask-SQLAlchemy, Flask-Migrate, Flask-Login, Flask-WTF, Flask-Bcrypt.
- **Frontend:** Jinja templates, CSS, and vanilla JavaScript; no separate SPA build step.
- **Database:** SQLite by default for local development; `DATABASE_URL` supports PostgreSQL in production configuration.
- **Media:** posters and avatars are static assets. Movie and trailer bytes are stored under `media/movies/` and served through login-protected routes.

## Repository layout

```text
MovieStream/
├── app.py                 # App factory, extension setup, CLI commands, error handlers
├── config.py              # Development and production configuration
├── database.py            # SQLAlchemy instance, seed helpers, migration upgrade helper
├── models.py              # Catalog, user, favorite, rating, and watch-history models
├── forms.py               # CSRF-protected Flask-WTF forms
├── media.py               # Upload, hashing, ffprobe, and ffmpeg helpers
├── migrations/            # Tracked Alembic migration environment and revisions
├── blueprints/
│   ├── main/              # Home, search, My List, Continue Watching
│   ├── movies/            # Detail page, protected streams/downloads, upload services
│   ├── auth/              # Registration, login, profile, password change
│   ├── api/               # JSON catalog, favorites, ratings, watch-history endpoints
│   └── admin/             # Dashboard and administrator workflows
├── templates/             # Jinja page and partial templates
├── static/                # CSS, JavaScript, posters, avatars, offline assets
├── media/movies/          # Non-static movie/trailer storage (gitignored user media)
├── instance/              # Local SQLite database (gitignored)
└── tests/                 # Regression and migration tests
```

## Local setup on Windows

### Prerequisites

- A supported Python 3 installation.
- `pip`.
- Optional: `ffmpeg` and `ffprobe` for automatic duration detection and poster extraction.

### 1. Create and activate a virtual environment

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
pip install -r requirements.txt
```

### 3. Create local environment configuration

```powershell
Copy-Item .env.example .env
```

For local development, replace the sample `SECRET_KEY` with a unique value. Generate one with:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

### 4. Initialize the local database

```powershell
# Apply every tracked migration.
flask --app app initialize-instance

# Optional local demo catalog and development admin.
flask --app app initialize-instance --with-demo-data --with-admin
```

The database initialization is explicit by design. Starting the web application does not create or migrate database tables.

### 5. Run the application

```powershell
flask --app app run --debug
```

Open <http://127.0.0.1:5000>.

## Environment variables

| Variable | Purpose | Required |
| --- | --- | --- |
| `FLASK_ENV` | Selects `development` or `production` configuration. | No; defaults to `development`. |
| `SECRET_KEY` | Secures Flask sessions and CSRF tokens; must be at least 32 characters. | Yes in production. |
| `DEV_DATABASE_URL` | Optional local development database URL. | No. |
| `DATABASE_URL` | Production PostgreSQL URL. Placeholder/sample URLs and non-PostgreSQL URLs are rejected. | Yes in production. |
| `TRUSTED_PROXY_COUNT` | Exact number of trusted reverse proxies. Enables forwarded HTTPS/host handling only when greater than zero. | Yes; use `0` for direct HTTPS. |
| `ADMIN_EMAIL` | Email used by the explicit `--with-admin` seed operation. It must not be the demo address in production. | Yes in production. |
| `ADMIN_PASSWORD` | Password used by `--with-admin`; demo/default password is rejected in production. | Yes in production. |
| `MAX_UPLOAD_SIZE_GB` | Maximum movie upload request size in GB; default is 20. | No. |
| `AUTH_RATE_LIMIT_MAX_ATTEMPTS` / `AUTH_RATE_LIMIT_WINDOW_SECONDS` | Maximum login/registration attempts per source-address fingerprint and fixed window; defaults to 5 / 900 seconds. | No. |
| `UPLOAD_RATE_LIMIT_MAX_ATTEMPTS` / `UPLOAD_RATE_LIMIT_WINDOW_SECONDS` | Maximum protected upload attempts per source-address fingerprint and fixed window; defaults to 5 / 3600 seconds. | No. |
| `AUTH_TOKEN_TTL_SECONDS` | Lifetime in seconds for password-reset and email-verification links; defaults to 3600. | No. |
| `AUTH_EMAIL_BACKEND` | `console` for local development or `smtp` for real delivery. Production requires `smtp`. | Yes in production. |
| `AUTH_EMAIL_FROM` / `AUTH_SMTP_HOST` | Sender identity and SMTP host used for account emails. | Yes in production. |
| `AUTH_SMTP_PORT`, `AUTH_SMTP_USERNAME`, `AUTH_SMTP_PASSWORD`, `AUTH_SMTP_STARTTLS` | SMTP transport settings. Store credentials only in environment/secret management. | As required by provider. |
| `PUBLIC_BASE_URL` | Canonical public origin used in account-email links; must be HTTPS in production. | Yes in production. |

Never commit `.env`, credentials, production database URLs, or user-uploaded media.

## Database migrations

Alembic migration files are version-controlled in `migrations/`. Do **not** run `flask db init` in an existing clone; the migration environment already exists.

For a normal schema change:

```powershell
# After changing SQLAlchemy models, review the generated migration carefully.
flask --app app db migrate -m "describe schema change"

# Apply the reviewed migration.
flask --app app db upgrade
```

For production deployment, run `flask --app app db upgrade` as a deliberate deployment step. Production startup fails
closed unless its PostgreSQL URL, 32+ character secret, HTTPS cookie settings, trusted-proxy count, and non-demo admin
bootstrap credentials are configured. Do not seed demo data in production.

### Migrating legacy media

Older installations can still contain movie and trailer files under `static/movies/`. Move them explicitly before deployment; the command performs no migration during web-app startup.

```powershell
# Inspect planned file moves and legacy database-path normalization first.
flask --app app migrate-legacy-media --dry-run

# Move safe files into media/movies/ and normalize stored legacy paths.
flask --app app migrate-legacy-media
```

If a destination filename already exists with different bytes, the command stops before changing anything. Resolve the reported collision manually, then rerun it.

### Backup and recovery

MovieStream backups must capture the PostgreSQL database and protected
`media/movies/` storage as one encrypted backup set. The operator procedure,
retention policy, manifest format, restore drill, and rollback guidance are in
[docs/backup-recovery-runbook.md](docs/backup-recovery-runbook.md). Before a
production release, run and record a successful restore drill against an
isolated non-production PostgreSQL environment. The included verifier checks
that an encrypted backup set has both artifacts and matching SHA-256 hashes:

```powershell
python scripts/verify_backup.py <backup-directory>
```

## API overview

All JSON endpoints are under `/api`. State-changing browser requests include an `X-CSRFToken` header via `static/js/api.js`. Programmatic clients must provide a valid CSRF token when CSRF protection is enabled.

### Catalog

- `GET /api/movies` — list, filter, sort, and paginate movies.
- `GET /api/movies/search` — lightweight live-search results.
- `GET /api/movies/<id>` — one movie.
- `GET /api/genres` and `GET /api/languages` — catalog metadata.

### User features

- `GET|POST /api/favorites`, `DELETE /api/favorites/<movie_id>`, `POST /api/favorites/sync`.
- `GET|POST|DELETE /api/movies/<movie_id>/rating`.
- `GET|POST|DELETE /api/movies/<movie_id>/watch-history` and `GET /api/watch-history`.

### Administrator-only operations

- `POST /api/movies/upload`.
- `PATCH|PUT|DELETE /api/movies/<movie_id>`.
- `POST /api/movies/scan`.

Unauthenticated API requests requiring a login return JSON `401`; non-administrators receive `403` for restricted operations.

## Security model

- Bcrypt password hashes, Flask-Login sessions, HTTP-only session cookies, and `SameSite=Lax` cookies.
- Production configuration fails closed without a strong secret, a real PostgreSQL URL, non-demo administrator bootstrap
  credentials, secure cookies, and explicit trusted-proxy configuration; it uses HTTPS URLs and applies forwarding
  headers only when the configured proxy count is trusted.
- CSRF protection on forms and state-changing API requests.
- Server-side authorization for administrator actions and protected media routes.
- Stored media is outside `static/`; movie and trailer bytes are delivered only through authenticated routes.
- Upload extension allowlists, secure generated filenames, hash-based duplicate detection, and cleanup on failed media/database operations.
- Nonce-based Content Security Policy, `Referrer-Policy`, `Permissions-Policy`, `X-Content-Type-Options`, and `X-Frame-Options` response headers. HSTS is emitted only for secure production requests.
- Database-backed rate limiting for login, registration, and administrator upload endpoints. Limits key on a keyed source-address fingerprint, so raw source addresses are not stored.
- Queryable security audit events for authentication, rate-limit blocks, and upload outcomes. Audit records intentionally exclude passwords, tokens, request bodies, email addresses, and raw IP addresses.
- Email verification and password-reset flows use random, SHA-256-hashed, one-time database tokens with a short expiry. Reset requests use the same response for unknown and known accounts to reduce account enumeration.
- Changing or resetting a password rotates a per-user session version and signs out every other browser/remember-me session. New registrations and email-address changes remain usable but visibly pending verification; migrated accounts retain verified status to avoid an unexpected lockout.
- Custom 403, 404, 413, 429, and 500 pages.

## Tests

Run the available regression and migration test suite from the repository root:

```powershell
python -m unittest discover tests -v
```

The current suite covers authorization, safe login redirects, production secret-key enforcement, migration initialization, JSON CSRF enforcement, CSP/HSTS and other security headers, rate limiting, audit-event privacy, movie/file deletion integrity, library scanning, failed-upload cleanup, and backup-manifest integrity validation.

## Known limitations and roadmap

The project is not production-ready yet. Planned work includes:

- Running the explicit `flask --app app migrate-legacy-media` command on deployments that still have legacy `static/movies` artifacts.
- Supplying the missing `last-call-at-comet-diner` demo media or removing that seed entry; no replacement media is fabricated by the application.
- Password-reset emails and email verification.
- Comments/reviews, subtitles, multi-audio support, quality selection, and series/episode modeling.
- API authentication suitable for third-party clients.
- A recorded non-production PostgreSQL restore drill for the documented backup/recovery procedure, plus operational monitoring.
- Docker packaging, CI/CD, deployment documentation, and automated pull-request checks.
- Expanded unit, integration, and end-to-end test coverage.

## Contributing workflow

1. Create one focused branch per task.
2. Keep database schema changes accompanied by a reviewed Alembic migration.
3. Run the test suite and `git diff --check` before opening a pull request.
4. Keep pull requests scoped; avoid mixing UI redesigns with security or database changes.
