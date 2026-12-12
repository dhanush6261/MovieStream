# MovieStream backup and recovery runbook

## Purpose and scope

This runbook protects the two stateful production assets that must be restored
together: the PostgreSQL database and `media/movies/` protected video/trailer
storage. It is for operators; it must not run as part of web-app startup.

Backups are encrypted before they leave the application host. Use the approved
secret manager for the age identity/recipient, database credentials, and object
storage credentials. Never place them in this repository, a backup manifest, or
command history.

## Recovery objectives and retention

Set the values below with the service owner before the first production release:

| Control | Initial policy | Owner action |
| --- | --- | --- |
| Recovery point objective (RPO) | 24 hours maximum data loss | Run and retain a daily backup; use PITR if the business requires a smaller RPO. |
| Recovery time objective (RTO) | 4 hours | Exercise the restore drill quarterly and record the measured time. |
| Retention | 35 daily, 12 monthly copies | Enable immutable/versioned object storage and lifecycle expiry. |
| Encryption | age public-key encryption before upload | Keep the private identity in the secret manager with break-glass access. |
| Access | Least privilege | Backup writer cannot delete retained backups; restore access is limited to operators. |

The policy is incomplete until the service owner names the storage location,
backup job owner, and on-call escalation path in the deployment environment.

## Backup procedure

Run this on a trusted production worker or scheduled job where `pg_dump`,
`tar`, `age`, `sha256sum` (or an equivalent), and the object-storage CLI are
available. Do not run it on a developer laptop.

1. Create a private working directory outside the repository, with restrictive
   permissions. Set `DATABASE_URL` and `BACKUP_AGE_RECIPIENT` from the secret
   manager in the job environment.
2. Read the current migration revision with `flask --app app db current` and
   record it in the manifest.
3. Export a consistent PostgreSQL custom-format dump, encrypt it immediately,
   and remove the plaintext dump:

   ```powershell
   pg_dump --format=custom --no-owner --no-privileges --dbname "$env:DATABASE_URL" `
     --file database.dump
   age --recipient $env:BACKUP_AGE_RECIPIENT --output database.dump.age database.dump
   Remove-Item -LiteralPath database.dump
   ```

4. Archive the protected media directory without following links, encrypt it,
   and remove the plaintext archive:

   ```powershell
   tar --create --file media.tar --directory <deployment-root> media/movies
   age --recipient $env:BACKUP_AGE_RECIPIENT --output media.tar.age media.tar
   Remove-Item -LiteralPath media.tar
   ```

5. Create `manifest.json` beside the two `.age` files. It must use this exact
   shape; calculate SHA-256 on the encrypted files, not on plaintext:

   ```json
   {
     "format_version": 1,
     "created_at": "2026-12-13T00:00:00Z",
     "alembic_revision": "<flask db current output>",
     "artifacts": {
       "database": {"filename": "database.dump.age", "encrypted": true, "sha256": "<64 hex characters>"},
       "media": {"filename": "media.tar.age", "encrypted": true, "sha256": "<64 hex characters>"}
     }
   }
   ```

6. Run `python scripts/verify_backup.py <backup-directory>`. It fails if the
   manifest is malformed, either artifact is missing, a hash differs, or an
   artifact is not an `.age` encrypted file.
7. Upload the directory to the approved versioned/immutable storage prefix.
   Confirm the remote object checksums and retention lock, then delete the
   local encrypted working copy according to the host policy.
8. Alert the on-call operator on any failure. A failed backup is an incident;
   do not silently continue to the next scheduled run.

## Non-production restore drill

Run this at least quarterly and after a significant schema/media-storage
change. The target must be an isolated non-production PostgreSQL instance and
an empty, non-static media directory. Never restore into production to test a
backup.

1. Download one complete backup set and run `python scripts/verify_backup.py`.
2. Check that its `alembic_revision` is compatible with the checkout used for
   recovery. Use a checkout at that revision or run reviewed migrations after
   restore; do not downgrade a live database speculatively.
3. Decrypt outside the repository using a short-lived identity supplied by the
   secret manager:

   ```powershell
   age --decrypt --identity <identity-file> --output database.dump database.dump.age
   age --decrypt --identity <identity-file> --output media.tar media.tar.age
   ```

4. Restore the database to an empty target and extract media to the configured
   `MEDIA_ROOT`:

   ```powershell
   pg_restore --clean --if-exists --no-owner --dbname <non-production-database-url> database.dump
   tar --extract --file media.tar --directory <non-production-deployment-root>
   ```

5. Set non-production environment variables, run `flask --app app db current`,
   start the app, and verify: an administrator can log in, catalog rows load,
   a protected movie plays through its authenticated route, and one trailer
   plays. Record row counts, migration revision, media-file count, duration,
   and result in the operations log.
6. Securely remove the decrypted files and ephemeral restore environment.

## Production rollback and incident recovery

- **Bad application release:** first roll back application code/configuration.
  Do not restore data unless the release changed data or media incorrectly.
- **Data/media corruption or loss:** declare an incident, freeze writes if
  feasible, identify the last known good backup, and restore to an isolated
  target first. Verify it using the drill steps before a controlled production
  cutover.
- **Partial media restore:** do not point the application at a partial media
  directory. Restore the database and media pair from the same manifest so
  stored filenames remain consistent.
- **After recovery:** rotate any credentials exposed during the incident,
  inspect application/audit logs, run a focused smoke test, and document the
  actual RPO/RTO achieved.

## Evidence to retain

For every restore drill retain the backup identifier, manifest SHA-256,
migration revision, operator, start/end times, verification results, row/media
counts, and any remediation. T-04 can be marked complete only after this
non-production drill has succeeded and its evidence is recorded.
