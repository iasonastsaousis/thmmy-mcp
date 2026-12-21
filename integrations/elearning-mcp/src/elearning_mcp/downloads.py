"""Confined, additive local saves and provenance for an agent-managed handoff."""

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import stat

from .policy import ElearningError, MAX_BATCH, MAX_FILE, MAX_FILES


def safe_filename(value):
    value = "".join(c if c.isalnum() or c in " ._-" else "_" for c in value).strip(" .")
    return (value.encode("utf-8")[:120].decode("utf-8", errors="ignore").strip(" .") or "material")


class Downloads:
    def __init__(self, root=None):
        self.root = Path(root) if root is not None else Path.home() / "Downloads" / "elearning"

    def _parts(self):
        home = Path.home().resolve(strict=True)
        if not self.root.is_absolute() or ".." in self.root.parts:
            raise ElearningError("Download root must be an absolute, confined directory under the user's home.")
        try:
            parts = self.root.relative_to(home).parts
        except ValueError:
            raise ElearningError("Download root is outside the approved home-directory boundary.") from None
        if not parts:
            raise ElearningError("The home directory itself cannot be the download root.")
        return home, parts

    @staticmethod
    def _check_directory(details):
        if not stat.S_ISDIR(details.st_mode) or details.st_uid != os.getuid() or details.st_mode & 0o022:
            raise ElearningError("Download directories must be user-owned and not writable by others.")

    def validate(self):
        home, parts = self._parts()
        current = home
        for part in parts:
            current = current / part
            try:
                self._check_directory(current.lstat())
            except FileNotFoundError:
                break

    @contextmanager
    def _directory(self, course_id):
        home, parts = self._parts()
        descriptor = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            self._check_directory(os.fstat(descriptor))
            for part in (*parts, f"course-{course_id}"):
                try:
                    os.mkdir(part, mode=0o700, dir_fd=descriptor)
                except FileExistsError:
                    pass
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
                try:
                    self._check_directory(os.fstat(child))
                except Exception:
                    os.close(child)
                    raise
                os.close(descriptor)
                descriptor = child
            yield descriptor
        except OSError:
            raise ElearningError("Confined download directory is unavailable or unsafe. No path fallback was used.") from None
        finally:
            os.close(descriptor)

    @staticmethod
    def _read_existing(descriptor, name, limit):
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=descriptor)
        with os.fdopen(fd, "rb") as stream:
            details = os.fstat(stream.fileno())
            if not stat.S_ISREG(details.st_mode) or details.st_size > limit:
                raise OSError("Existing destination is not a bounded regular file.")
            return stream.read(limit + 1)

    def _publish(self, descriptor, desired, data):
        temporary = ".part-" + secrets.token_hex(16)
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=descriptor)
        identity = os.fstat(fd)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            name = desired
            for _ in range(10):
                try:
                    os.link(temporary, name, src_dir_fd=descriptor, dst_dir_fd=descriptor, follow_symlinks=False)
                    return name, "saved"
                except FileExistsError:
                    try:
                        if self._read_existing(descriptor, name, len(data)) == data:
                            return name, "already_present"
                    except OSError:
                        pass
                    suffix = Path(desired).suffix
                    stem = desired[:-len(suffix)] if suffix else desired
                    name = stem + ".version-" + secrets.token_hex(4) + suffix
            raise ElearningError("Could not publish a non-overwriting local file.")
        finally:
            # Only unlink the private staging file whose inode this operation created.
            details = os.stat(temporary, dir_fd=descriptor, follow_symlinks=False)
            if (details.st_dev, details.st_ino) == (identity.st_dev, identity.st_ino):
                os.unlink(temporary, dir_fd=descriptor)

    def save(self, data, record):
        if len(data) > MAX_FILE:
            raise ElearningError("File exceeded the permanent-fetch size limit.")
        self.validate()
        digest = hashlib.sha256(data).hexdigest()
        course_id = record["course_id"]
        original = safe_filename(record["filename"])
        suffix = Path(original).suffix
        if len(suffix) > 16:
            suffix = ""
        stem = original[:-len(suffix)] if suffix else original
        desired = stem + "--" + digest + suffix
        with self._directory(course_id) as descriptor:
            name, status = self._publish(descriptor, desired, data)
            relative = str(Path(f"course-{course_id}") / name)
            provenance = {"schema": 1, "relative_path": relative, "sha256": digest, "bytes": len(data),
                          "course_id": course_id, "original_filename": record["filename"],
                          "source_url": record["source_url"], "modified_at": record.get("modified_at"),
                          "fetched_at": datetime.now(timezone.utc).isoformat()}
            manifest_name = name + ".provenance.json"
            try:
                previous = json.loads(self._read_existing(descriptor, manifest_name, 16384))
                if status == "already_present" and isinstance(previous, dict) and all(
                        previous.get(key) == value for key, value in provenance.items() if key != "fetched_at"):
                    provenance = previous
            except (OSError, ValueError, UnicodeError):
                pass
            raw = (json.dumps(provenance, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            try:
                manifest_name, _ = self._publish(descriptor, manifest_name, raw)
            except (OSError, ElearningError):
                return {"status": "asset_saved_provenance_failed", "local_path": str(self.root / relative),
                        "relative_path": relative, "sha256": digest, "bytes": len(data),
                        "source_url": record["source_url"], "handoff_ready": False}
        return {"status": status, "local_path": str(self.root / relative), "relative_path": relative,
                "provenance_path": str(self.root / f"course-{course_id}" / manifest_name),
                "sha256": digest, "bytes": len(data), "source_url": record["source_url"], "handoff_ready": True}

    def fetch(self, content, course_id, handles):
        if (not isinstance(handles, list) or not handles or len(handles) > MAX_FILES
                or not all(isinstance(item, str) for item in handles) or len(set(handles)) != len(handles)):
            raise ElearningError("Select one to twenty distinct discovered file handles.")
        self.validate()
        with content.scope(course_id):
            records = [content.resolve_file(course_id, handle) for handle in handles]
            if any(record.get("bytes") is not None and record["bytes"] > MAX_FILE for record in records):
                raise ElearningError("A selected file exceeds the per-file fetch limit.")
            if sum(record.get("bytes") or 0 for record in records) > MAX_BATCH:
                raise ElearningError("The selected batch exceeds the total fetch limit.")
            results, total = [], 0
            for record in records:
                try:
                    if total >= MAX_BATCH:
                        raise ElearningError("The batch has reached its byte limit.")
                    data = content.client.file(record["file_url"], min(MAX_FILE, MAX_BATCH - total))
                    result = self.save(data, record)
                    total += len(data)
                    results.append(result)
                    if not result["handoff_ready"]:
                        raise ElearningError("Asset was saved, but provenance could not be published. Stop before moving it.")
                except (ElearningError, OSError):
                    if not results:
                        raise ElearningError("Fetch stopped without a completed handoff. No existing files were overwritten.") from None
                    return content._result({"files": results, "bytes": total, "stopped": True,
                                            "warning": "Batch stopped; preserve completed files and review before retrying."})
            return content._result({"files": results, "bytes": total, "stopped": False,
                                    "local_move": "Future agent must obtain the project destination before moving assets and provenance."})
