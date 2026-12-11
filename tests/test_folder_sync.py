import json
import os
import select
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import import_folder, retrieval, sources
from tests.index_helpers import index_for_test


class FolderSyncTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.folder = self.root / "watched"
        self.folder.mkdir()
        self.env = patch.dict(os.environ, {"EDI_SQLITE_PATH": str(self.root / "test.sqlite3"), "EDI_DEMO_PASSWORD": "test"})
        self.env.start()
        sources.sessions.clear()
        self.auth = "Bearer " + sources.login(sources.Login(username="atlas", password="test"))["token"]

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_changes_deletion_scope_and_restore(self):
        file = self.folder / "one.txt"
        file.write_text("Old content", encoding="utf-8")
        first = import_folder.sync_folder("Atlas", self.folder)
        unchanged = import_folder.sync_folder("Atlas", self.folder)
        self.assertEqual((first["created"], unchanged["unchanged"]), (1, 1))
        source_id = first["files"][0]["source_id"]
        file.write_text("New content", encoding="utf-8")
        changed = import_folder.sync_folder("Atlas", self.folder)
        self.assertEqual((changed["updated"], changed["files"][0]["version"]), (1, 2))
        self.assertEqual([r["text"] for r in retrieval.active_chunks("Atlas")], ["Old content"])
        index_for_test()
        self.assertEqual([r["text"] for r in retrieval.active_chunks("Atlas")], ["New content"])
        other = self.root / "other"
        other.mkdir()
        (other / "two.txt").write_text("Other folder", encoding="utf-8")
        import_folder.sync_folder("Atlas", other)
        sources.ingest("Atlas", "upload:one.txt", "one.txt", b"Uploaded separately")
        import_folder.sync_folder("Borealis", self.folder)
        file.unlink()
        self.assertEqual(import_folder.sync_folder("Atlas", self.folder)["deleted"], 0)
        removed = import_folder.sync_folder("Atlas", self.folder, delete_missing=True)
        self.assertEqual(removed["deleted"], 1)
        self.assertEqual(len(sources.list_sources("Atlas", self.auth)), 2)
        with sources.database() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM versions WHERE source_id=?", (source_id,)).fetchone()[0], 2)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sources WHERE project='Borealis' AND deleted_at IS NULL").fetchone()[0], 1)
        file.write_text("Restored content", encoding="utf-8")
        restored = import_folder.sync_folder("Atlas", self.folder)
        self.assertEqual((restored["updated"], restored["files"][0]["version"]), (1, 3))

    def test_failure_preserves_existing_version_and_blocks_removals(self):
        one = self.folder / "one.txt"
        two = self.folder / "two.txt"
        one.write_text("Original", encoding="utf-8")
        two.write_text("Other original", encoding="utf-8")
        import_folder.sync_folder("Atlas", self.folder)
        one.write_bytes(b"\xff")
        two.unlink()
        failed = import_folder.sync_folder("Atlas", self.folder, delete_missing=True)
        self.assertEqual((len(failed["errors"]), failed["deleted"]), (1, 0))
        self.assertEqual({c["text"] for c in retrieval.active_chunks("Atlas")}, {"Original", "Other original"})
        one.write_text("Valid replacement", encoding="utf-8")
        result = import_folder.sync_folder("Atlas", self.folder, delete_missing=True)
        self.assertEqual((result["updated"], result["deleted"]), (1, 1))

    def test_missing_folder_and_symlink_do_not_retire_sources(self):
        file = self.folder / "one.txt"
        file.write_text("Original", encoding="utf-8")
        import_folder.sync_folder("Atlas", self.folder)
        file.unlink()
        file.symlink_to(self.root / "missing")
        result = import_folder.sync_folder("Atlas", self.folder, delete_missing=True)
        self.assertTrue(result["errors"])
        self.assertEqual(result["deleted"], 0)
        missing = import_folder.sync_folder("Atlas", self.root / "not-mounted", delete_missing=True)
        self.assertTrue(missing["errors"])
        self.assertEqual(len(sources.list_sources("Atlas", self.auth)), 1)

    def test_watcher_rejects_replaced_directory(self):
        (self.folder / "one.txt").write_text("Original", encoding="utf-8")
        first = import_folder.sync_folder("Atlas", self.folder)
        self.folder.rename(self.root / "original-folder")
        self.folder.mkdir()
        (self.folder / "new.txt").write_text("Different directory", encoding="utf-8")
        replaced = import_folder.sync_folder("Atlas", self.folder, delete_missing=True, expected_root=first["folder_identity"])
        self.assertTrue(replaced["errors"])
        self.assertEqual((replaced["created"], replaced["deleted"]), (0, 0))
        self.assertEqual([c["text"] for c in retrieval.active_chunks("Atlas")], ["Original"])

    def test_watcher_detects_an_edit(self):
        file = self.folder / "watch.txt"
        file.write_text("Before", encoding="utf-8")
        proc = subprocess.Popen([sys.executable, "-m", "backend.import_folder", "--project", "Atlas", str(self.folder), "--watch", "--interval", "1"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
        try:
            self.assertTrue(select.select([proc.stdout], [], [], 10)[0], "first scan timed out")
            first = json.loads(proc.stdout.readline())
            self.assertEqual(first["created"], 1)
            file.write_text("After", encoding="utf-8")
            self.assertTrue(select.select([proc.stdout], [], [], 10)[0], "second scan timed out")
            second = json.loads(proc.stdout.readline())
            self.assertEqual(second["updated"], 1)
        finally:
            proc.send_signal(signal.SIGINT)
            proc.communicate(timeout=5)
        self.assertEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
