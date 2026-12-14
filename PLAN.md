# MovieStream Engineering Plan

## Purpose

MovieStream is a server-rendered Flask application for catalog browsing, authenticated streaming, personal lists/ratings/watch history, and administrator-managed media. This plan turns the existing local-development application into a production-ready service without replacing its current UI or implemented user flows.

## Architecture baseline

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
SQLite locally / PostgreSQL in production
```

## Delivery phases

### Phase 0 — Establish the release baseline

**Goal:** make the current codebase reproducible and auditable.

- Preserve the current UI and user flows.
- Use tracked Alembic migrations for every schema change; never use application startup to create or migrate tables.
- Keep the README, TODO, plan, dependency manifest, and contributor guidance synchronized with implementation.
- Run the regression suite and `git diff --check` before each pull request.
- Treat malformed API input as a client error, never as an unhandled server error; validate a complete mutation before changing persistent state.

**Exit criteria:** a fresh Windows setup can migrate, optionally seed local demo data, run tests, and start the application using documented commands.

### Phase 1 — Close critical production gaps

**Goal:** remove direct public access to legacy media and make deployment configuration explicit.

**Progress:** secure media migration and production configuration validation are complete. The backup/recovery runbook and encrypted-artifact verifier are in place; a recorded non-production restore drill remains before this phase can close.

1. [x] Complete secure migration from `static/movies/` to protected `media/movies/` storage.
2. [x] Validate production configuration: PostgreSQL URL, secret key, secure cookies, trusted proxy/HTTPS assumptions, and administrator bootstrap process.
3. Define and test database/media backup, restore, and rollback procedures.

**Exit criteria:** deployed media is never statically reachable, a production config fails safely when incomplete, and recovery has been exercised.

### Phase 2 — Harden security and operational controls

**Goal:** protect accounts, uploads, and administrative actions.

1. [x] Add rate limiting, security headers, request-size/error handling verification, and audit events.
2. [x] Implement email verification and expiring one-time password reset flows, including global session revocation after a password change/reset.
3. Formalize media quotas, retention, cleanup, and database/media consistency rules.

**Exit criteria:** high-risk endpoints have automated authorization/abuse tests and security-sensitive events are traceable.

### Phase 3 — Build delivery confidence

**Goal:** prevent regressions and deploy predictably.

1. Add CI checks for tests, migrations, linting/formatting, and dependency/security scanning.
2. Expand unit, integration, and browser-based critical-path coverage.
3. Add container packaging, staging configuration, WSGI deployment guidance, health checks, structured logging, metrics, and error reporting.

**Exit criteria:** every main-branch change is validated automatically, staging deployments are repeatable, and operators can observe failures.

### Phase 4 — Scale and product evolution

**Goal:** evolve safely after the platform is operationally stable.

1. Profile/search-query optimization, indexes, caching, background media processing, and capacity planning.
2. Evaluate adaptive streaming, subtitles, multi-audio, and resumable uploads.
3. Add series/episodes, reviews/moderation, and only then a versioned external API with scoped authentication.

**Exit criteria:** each feature has a defined data model, authorization boundary, operational impact, and automated acceptance coverage.

## Engineering decisions

| Area | Decision |
| --- | --- |
| Database changes | SQLAlchemy model update plus reviewed Alembic migration in the same pull request. |
| Local database | SQLite is supported for developer workflows only. |
| Production database | PostgreSQL with an installed driver, managed backups, and migration-before-release. |
| Movie/trailer delivery | Store outside `static/`; use authenticated streaming/download routes. |
| UI | Retain the current Jinja/CSS/vanilla-JS interface unless a product task explicitly authorizes redesign. |
| Testing | Add a regression test with every defect fix or security-sensitive change. |
| Pull requests | Keep scopes small, include validation evidence, and avoid mixing documentation, UI, and security changes unnecessarily. |

## Current release gate

MovieStream should not be declared production-ready until every Critical and High item in [TODO.md](TODO.md) is complete and Phase 3 delivery checks are operating on pull requests.
