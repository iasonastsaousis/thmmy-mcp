from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from elearning_mcp.auth import scratch_directory
from elearning_mcp.content import Content
from elearning_mcp.downloads import Downloads
from elearning_mcp.policy import ElearningError, MAX_FILE, ORIGIN
from tests.test_client import FILE_BYTES, FILE_URL, TOKEN, make_client


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="ed-", dir=scratch_directory()))
        self.root = Path(self.temp) / "downloads"
        self.downloads = Downloads(self.root)
        self.record = {"course_id": 7, "filename": "notes.pdf", "file_url": FILE_URL,
                       "source_url": ORIGIN + "/mod/resource/view.php?id=31", "modified_at": None}

    def test_atomic_save_no_overwrite_provenance_and_extension(self):
        first = self.downloads.save(FILE_BYTES, self.record)
        second = self.downloads.save(FILE_BYTES, self.record)
        self.assertEqual(first["status"], "saved")
        self.assertEqual(second["status"], "already_present")
        self.assertEqual(first["local_path"], second["local_path"])
        path = Path(first["local_path"])
        self.assertEqual(path.suffix, ".pdf")
        self.assertEqual(path.read_bytes(), FILE_BYTES)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        provenance = json.loads(Path(first["provenance_path"]).read_text())
        self.assertEqual(provenance["sha256"], hashlib.sha256(FILE_BYTES).hexdigest())
        self.assertFalse(Path(provenance["relative_path"]).is_absolute())
        self.assertNotIn(TOKEN, json.dumps(provenance))
        self.assertEqual(list(self.root.rglob(".part-*")), [])

    def test_changed_contents_and_colliding_modified_file_are_preserved(self):
        original = self.downloads.save(FILE_BYTES, self.record)
        old_path = Path(original["local_path"])
        old_path.write_bytes(b"user-modified local file")
        retry = self.downloads.save(FILE_BYTES, self.record)
        changed = self.downloads.save(FILE_BYTES + b"new", self.record)
        self.assertEqual(old_path.read_bytes(), b"user-modified local file")
        self.assertNotEqual(retry["local_path"], original["local_path"])
        self.assertNotEqual(changed["local_path"], retry["local_path"])

    def test_symlink_parent_is_rejected_without_following_it(self):
        target = Path(self.temp) / "target"
        target.mkdir()
        self.root.symlink_to(target, target_is_directory=True)
        with self.assertRaises(ElearningError):
            self.downloads.save(FILE_BYTES, self.record)
        self.assertEqual(list(target.iterdir()), [])

    def test_root_cannot_escape_home_or_use_parent_traversal(self):
        for root in (Path("relative"), Path("/tmp/outside-root"), Path.home() / "Downloads" / ".." / "escape", Path.home()):
            with self.assertRaises(ElearningError):
                Downloads(root).validate()

    def test_external_agent_move_does_not_leave_false_already_present_result(self):
        client, portal = make_client()
        content = Content(client)
        listing = content.browse_course(7)
        handle = next(item["files"][0]["file_handle"] for item in listing["items"] if item.get("files"))
        first = self.downloads.fetch(content, 7, [handle])["files"][0]
        project = Path(self.temp) / "study-project"
        project.mkdir()
        asset, provenance = Path(first["local_path"]), Path(first["provenance_path"])
        asset.rename(project / asset.name)
        provenance.rename(project / provenance.name)
        second = self.downloads.fetch(content, 7, [handle])["files"][0]
        self.assertEqual(second["status"], "saved")
        self.assertTrue(Path(second["local_path"]).is_file())
        self.assertTrue((project / asset.name).is_file())

    def test_rejects_duplicate_or_oversized_batch_before_file_network(self):
        client, portal = make_client()
        content = Content(client)
        listing = content.browse_course(7)
        handle = next(item["files"][0]["file_handle"] for item in listing["items"] if item.get("files"))
        for handles in ([], [handle, handle], [handle] * 21):
            with self.assertRaises(ElearningError):
                self.downloads.fetch(content, 7, handles)
        content._files[handle][1]["bytes"] = MAX_FILE + 1
        with self.assertRaises(ElearningError):
            self.downloads.fetch(content, 7, [handle])
        self.assertFalse(any(url == FILE_URL for url, _, _ in portal.calls))
        self.assertFalse(self.root.exists())

    def test_provenance_failure_preserves_asset_but_blocks_handoff(self):
        publish = self.downloads._publish
        def fail_manifest(descriptor, name, data):
            if name.endswith(".provenance.json"):
                raise OSError("synthetic private local path")
            return publish(descriptor, name, data)
        with patch.object(self.downloads, "_publish", side_effect=fail_manifest):
            result = self.downloads.save(FILE_BYTES, self.record)
        self.assertFalse(result["handoff_ready"])
        self.assertTrue(Path(result["local_path"]).is_file())
        self.assertNotIn("synthetic private local path", str(result))

    def test_partial_batch_reports_completed_asset_without_retry(self):
        client, portal = make_client()
        content = Content(client)
        with content.scope(7):
            refs, _ = content.files([
                {"fileurl": FILE_URL, "filename": "one.pdf", "filesize": len(FILE_BYTES)},
                {"fileurl": FILE_URL.replace("notes.pdf", "two.pdf"), "filename": "two.pdf", "filesize": len(FILE_BYTES)},
            ], 7, self.record["source_url"])
        with patch.object(client, "file", side_effect=[FILE_BYTES, ElearningError("Stop.")]) as fetch:
            result = self.downloads.fetch(content, 7, [item["file_handle"] for item in refs])
        self.assertTrue(result["stopped"])
        self.assertEqual(len(result["files"]), 1)
        self.assertTrue(Path(result["files"][0]["local_path"]).is_file())
        self.assertEqual(fetch.call_count, 2)

    def test_asset_only_move_keeps_old_manifest_and_records_new_fetch(self):
        first = self.downloads.save(FILE_BYTES, self.record)
        old_manifest = Path(first["provenance_path"])
        old_provenance = old_manifest.read_text()
        Path(first["local_path"]).rename(Path(self.temp) / "moved-notes.pdf")
        second = self.downloads.save(FILE_BYTES, self.record)
        self.assertEqual(second["status"], "saved")
        self.assertEqual(old_manifest.read_text(), old_provenance)
        self.assertNotEqual(second["provenance_path"], first["provenance_path"])
        self.assertNotEqual(json.loads(old_provenance)["fetched_at"],
                            json.loads(Path(second["provenance_path"]).read_text())["fetched_at"])
