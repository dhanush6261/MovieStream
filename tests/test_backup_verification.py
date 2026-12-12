import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "verify_backup.py"
SPEC = importlib.util.spec_from_file_location("verify_backup", MODULE_PATH)
verify_backup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify_backup)


class BackupVerificationTests(unittest.TestCase):
    def write_backup(self, directory, *, encrypted=True, corrupt_hash=False):
        directory = Path(directory)
        database = directory / ("database.dump.age" if encrypted else "database.dump")
        media = directory / "media.tar.age"
        database.write_bytes(b"encrypted database")
        media.write_bytes(b"encrypted media")
        database_hash = hashlib.sha256(database.read_bytes()).hexdigest()
        if corrupt_hash:
            database_hash = "0" * 64
        manifest = {
            "format_version": 1,
            "created_at": "2026-12-13T00:00:00Z",
            "alembic_revision": "f19526e5a5b1",
            "artifacts": {
                "database": {"filename": database.name, "encrypted": encrypted, "sha256": database_hash},
                "media": {"filename": media.name, "encrypted": True, "sha256": hashlib.sha256(media.read_bytes()).hexdigest()},
            },
        }
        (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def test_verifies_a_complete_encrypted_backup(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            self.write_backup(temporary_directory)
            result = verify_backup.verify_backup(temporary_directory)
        self.assertEqual(result["artifacts"]["database"], "database.dump.age")

    def test_rejects_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            self.write_backup(temporary_directory, corrupt_hash=True)
            with self.assertRaisesRegex(verify_backup.BackupVerificationError, "SHA-256 mismatch"):
                verify_backup.verify_backup(temporary_directory)

    def test_rejects_unencrypted_database_artifact(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            self.write_backup(temporary_directory, encrypted=False)
            with self.assertRaisesRegex(verify_backup.BackupVerificationError, "must be encrypted"):
                verify_backup.verify_backup(temporary_directory)
