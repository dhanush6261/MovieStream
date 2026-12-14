# MovieStream Delivery TODO

This list is intentionally ordered by production impact. Check an item only when its acceptance criteria and tests have been completed.

## Critical

- [x] **T-02 Secure legacy media migration** — tracked demo video/trailer files now live under protected `media/movies/`; the explicit `migrate-legacy-media` CLI provides dry-run, collision detection, resumable duplicate handling, and legacy database-path normalization. Authenticated streaming, HTTP range requests, downloads, deletion, upload-failure cleanup, and library scanning are covered by regression tests.
- [x] **T-03 Production configuration validation** — production startup now fails closed without a PostgreSQL URL, 32+ character secret, secure HTTPS settings, valid trusted-proxy count, and explicit non-demo administrator bootstrap credentials. Forwarded headers are honored only behind the configured trusted proxy count; regression tests cover invalid and valid configurations.
- [ ] **T-04 Backup and recovery runbook** — encrypted database/media backup, retention, restore verification, rollback procedures, and an automated manifest verifier are documented. It remains open until a complete non-production PostgreSQL restore drill succeeds and its evidence is recorded.

## High

- [x] **T-05 Security hardening** — nonce-based CSP, Referrer-Policy, Permissions-Policy, HSTS only on secure production requests, database-backed authentication/upload rate limits, and privacy-minimized security-event audit logging. Regression coverage validates headers, limiting, audit records, and the migration.
- [x] **T-06 Authentication lifecycle** — email verification and password reset use short-lived, one-time, database-hashed tokens; new registrations and changed email addresses require verification, reset/change revokes other sessions, and SMTP is required in production.
- [ ] **T-07 Database and media durability** — use PostgreSQL in staging, define media storage ownership, transaction/rollback rules, storage quotas, and a background-safe cleanup strategy.
- [ ] **T-08 Automated delivery** — add CI for dependency installation, unit/integration tests, migration checks, formatting/linting, and security/dependency scanning; require checks before merge.

## Medium

- [ ] **T-09 Test coverage expansion** — cover upload validation, streaming ranges, download authorization, profile/avatar paths, admin mutations, failure recovery, and browser-level critical journeys.
- [ ] **T-10 Observability** — add structured logs, error reporting, health/readiness endpoints, request metrics, and alerts for failed uploads, errors, and storage capacity.
- [ ] **T-11 Performance and scale** — profile catalog/search queries, add indexes validated by query plans, configure caching, paginate admin pages, and move long media operations off request threads.
- [ ] **T-12 Deployment packaging** — add Docker/Compose, production WSGI configuration, environment-specific deployment docs, and a staging deployment checklist.

## Low / Product evolution

- [ ] **T-13 Streaming enhancements** — subtitles, multi-audio, quality selection, resumable uploads, and adaptive streaming evaluation.
- [ ] **T-14 Social and catalog features** — reviews/comments moderation, series/episodes, richer discovery, and recommendation experiments.
- [ ] **T-15 Third-party API strategy** — versioned API authentication, authorization scopes, documentation, quotas, and revocation before external-client access.
- [ ] **T-16 Demo seed asset integrity** — supply the original `last-call-at-comet-diner` movie/trailer files or remove that unavailable demo seed entry. Do not substitute unrelated media.

## Completed

- [x] **T-01 Database migrations and explicit initialization** — Alembic baseline, explicit initialization CLI, and migration regression tests.
- [x] **Current-state README refresh** — public documentation now reflects the application’s implemented functionality, setup, security model, and known limitations.
- [x] **API input-validation regression fixes** — catalog pagination/search safely handle malformed limits, JSON booleans and identifiers are validated explicitly, rejected movie updates remain atomic, and watch completion is recorded only when the client explicitly reports it.
