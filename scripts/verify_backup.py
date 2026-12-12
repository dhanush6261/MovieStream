"""Verify the integrity and expected encryption state of a MovieStream backup.

This utility deliberately does not decrypt, restore, or upload data. It is
safe to run in an automated backup job and before a restore drill. The
manifest format is documented in docs/backup-recovery-runbook.md.
"""

import argparse
import hashlib
import json
from pathlib import Path


REQUIRED_ARTIFACTS = {"database", "media"}


class BackupVerificationError(ValueError):
    """Raised when a backup cannot be trusted for restore."""


def sha256_file(path):
    """Return the SHA-256 digest of a file without loading it into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_backup(backup_directory):
    """Validate a backup manifest and every encrypted artifact it references."""
    backup_directory = Path(backup_directory)
    manifest_path = backup_directory / "manifest.json"
    if not manifest_path.is_file():
        raise BackupVerificationError("manifest.json is missing.")

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise BackupVerificationError("manifest.json is not valid JSON.") from error

    if manifest.get("format_version") != 1:
        raise BackupVerificationError("Unsupported or missing manifest format_version.")
    if not isinstance(manifest.get("created_at"), str) or not manifest["created_at"]:
        raise BackupVerificationError("manifest created_at is required.")
    if not isinstance(manifest.get("alembic_revision"), str):
        raise BackupVerificationError("manifest alembic_revision is required.")

    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, dict) or set(artifacts) != REQUIRED_ARTIFACTS:
        raise BackupVerificationError("manifest must contain exactly database and media artifacts.")

    verified = {}
    for artifact_name in sorted(REQUIRED_ARTIFACTS):
        artifact = artifacts[artifact_name]
        if not isinstance(artifact, dict):
            raise BackupVerificationError(f"{artifact_name} artifact is invalid.")
        filename = artifact.get("filename")
        expected_sha256 = artifact.get("sha256")
        encrypted = artifact.get("encrypted")
        if not isinstance(filename, str) or Path(filename).name != filename:
            raise BackupVerificationError(f"{artifact_name} filename must be a plain filename.")
        if encrypted is not True or not filename.endswith(".age"):
            raise BackupVerificationError(f"{artifact_name} must be encrypted with age.")
        if not isinstance(expected_sha256, str) or len(expected_sha256) != 64:
            raise BackupVerificationError(f"{artifact_name} SHA-256 is invalid.")

        artifact_path = backup_directory / filename
        if not artifact_path.is_file():
            raise BackupVerificationError(f"{artifact_name} artifact is missing: {filename}")
        actual_sha256 = sha256_file(artifact_path)
        if actual_sha256 != expected_sha256:
            raise BackupVerificationError(f"{artifact_name} SHA-256 mismatch: {filename}")
        verified[artifact_name] = filename

    return {"created_at": manifest["created_at"], "artifacts": verified}


def main():
    parser = argparse.ArgumentParser(description="Verify a MovieStream encrypted backup.")
    parser.add_argument("backup_directory", help="Directory containing manifest.json and .age artifacts")
    args = parser.parse_args()
    try:
        result = verify_backup(args.backup_directory)
    except BackupVerificationError as error:
        parser.error(str(error))
    print(
        "Backup verified: "
        f"{result['created_at']} (database: {result['artifacts']['database']}, "
        f"media: {result['artifacts']['media']})"
    )


if __name__ == "__main__":
    main()
