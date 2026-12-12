# MovieStream Development Context

## Project summary

MovieStream is a Flask movie catalog and authenticated streaming application. It uses Jinja templates and vanilla JavaScript on the frontend, Flask blueprints on the backend, SQLAlchemy/Flask-Migrate for persistence, and SQLite locally with PostgreSQL intended for production.

## Important commands

```powershell
# Create and activate a Windows virtual environment
python -m venv venv
.\venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt

# Initialize a local database from tracked migrations
flask --app app initialize-instance

# Optional local demo catalog and development admin
flask --app app initialize-instance --with-demo-data --with-admin

# Run checks
python -m unittest discover tests -v
git diff --check
```

## Non-negotiable constraints

- Do not change the existing UI design unless the requested task explicitly requires it.
- Do not create/migrate/seed a database during application startup.
- Do not use `flask db init`; Alembic is already initialized in `migrations/`.
- Keep movies/trailers out of `static/`; serve them through authenticated routes. Treat `static/movies/` as legacy data until T-02 is completed.
- Do not expose secrets, commit `.env`, or use demo/admin defaults for production.
- Add or update tests for behavior, authorization, migration, upload, or cleanup changes.

## Code navigation

- `app.py`: application factory, extension wiring, CLI commands, error handlers.
- `config.py`: development/production settings and storage paths.
- `models.py`: database models.
- `blueprints/*/routes.py`: HTTP endpoints.
- `blueprints/*/services.py`: domain logic.
- `forms.py`: validated CSRF-protected forms.
- `media.py`: upload, hashing, media inspection, and cleanup helpers.
- `migrations/`: tracked Alembic configuration and revisions.
- `tests/test_app.py`: regression and migration tests.

## Before submitting a change

1. Keep the task scoped and describe any migration or security impact.
2. Run the test suite and whitespace check.
3. Update `README.md`, `TODO.md`, or `PLAN.md` when externally visible behavior, setup, architecture, or delivery status changes.
