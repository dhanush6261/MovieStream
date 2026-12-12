# MovieStream Agent Guide

## Scope and priorities

- Work only inside this repository unless the task explicitly expands scope.
- Preserve current user-facing functionality and the existing Netflix-inspired UI. Do not redesign pages as part of infrastructure, security, or documentation work.
- Treat `TODO.md` and `PLAN.md` as the current delivery source of truth. Update them when implementation changes their status or scope.

## Application conventions

- The application uses the factory in `app.py`, blueprints under `blueprints/`, SQLAlchemy models in `models.py`, forms in `forms.py`, and Jinja templates under `templates/`.
- Keep route functions thin. Put reusable business logic in the appropriate `services.py` module.
- Enforce authorization server-side. UI visibility is never authorization.
- Preserve Flask-WTF CSRF protection for forms and state-changing JSON requests.
- Use `secure_filename`, generated storage names, extension allowlists, and cleanup/rollback handling for uploads.

## Data and migrations

- Never call `db.create_all()` or seed data during web-app startup.
- Every model/schema change requires a reviewed Alembic migration in `migrations/versions/`.
- Use `flask --app app initialize-instance` for local initialization and `flask --app app db upgrade` as an explicit deployment step.
- Do not run `flask db init` in this repository; the migration environment is tracked already.

## Media and secrets

- Movie and trailer bytes must stay outside `static/` and be served through authenticated routes. `static/movies/` is legacy content pending T-02 migration.
- Never commit `.env`, production credentials, database URLs, local databases, user-uploaded media, or generated secrets.
- Production changes must retain `SECRET_KEY` enforcement and secure session-cookie behavior.

## Verification checklist

Run these from the repository root before handing off a code change:

```powershell
python -m unittest discover tests -v
git diff --check
```

For migrations, also validate upgrade behavior against a clean temporary database. For media/auth changes, add focused regression coverage rather than relying only on manual testing.

## Git workflow

- Use one focused branch and pull request per task.
- State the base branch, affected files, user-visible behavior, migration impact, and validation results in the PR description.
- Do not merge, delete branches, push, install dependencies, or make external changes unless the user asks for that action.
