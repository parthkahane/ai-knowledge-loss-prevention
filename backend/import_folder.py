"""Import or poll a local folder without removing files from the filesystem."""
import argparse
import json
import os
import sqlite3
import stat
import time
from pathlib import Path

from backend.sources import database, ingest, timestamp

SUFFIXES = {".txt", ".md", ".pdf", ".docx", ".eml"}
MAX_BYTES = 20 * 1024 * 1024


def read_stable_file(path):
    """Reject symlinks, oversized files, and files changed while being read."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("Not a regular file")
        if before.st_size > MAX_BYTES:
            raise ValueError("Maximum file size is 20 MiB")
        data = stream.read(MAX_BYTES + 1)
        after = os.fstat(stream.fileno())
        if len(data) > MAX_BYTES:
            raise ValueError("Maximum file size is 20 MiB")
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
            raise ValueError("File changed during reading; will retry on the next scan")
        current = path.lstat()
        if not stat.S_ISREG(current.st_mode) or (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
            raise ValueError("File was replaced during reading; will retry on the next scan")
        return data


def sync_folder(project, folder, delete_missing=False, expected_root=None):
    """Scan one folder; optionally soft-delete absent folder-owned records.

    Any listing, reading, or parsing failure suspends deletions for the scan.
    Sources are identified by the exact absolute path used by the old importer.
    """
    result = {"created": 0, "updated": 0, "unchanged": 0, "deleted": 0, "errors": [], "files": []}
    try:
        root = Path(folder).resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Folder is not a directory")
        root_stat = root.stat()
        identity = {"path": str(root), "device": root_stat.st_dev, "inode": root_stat.st_ino}
        if expected_root is not None and identity != expected_root:
            raise ValueError("Folder identity changed; verify the folder and restart the watcher")
        result["folder_identity"] = identity
        with os.scandir(root) as entries:
            paths = sorted((Path(entry.path) for entry in entries if Path(entry.name).suffix.lower() in SUFFIXES), key=lambda p: p.name)
    except (OSError, ValueError) as exc:
        result["errors"].append(f"Cannot scan folder: {exc}")
        return result

    seen = set()
    for path in paths:
        try:
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                raise ValueError("Symbolic links are not imported")
            if not stat.S_ISREG(info.st_mode):
                continue
            identity = f"folder:{path}"
            seen.add(identity)
            data = read_stable_file(path)
            imported = ingest(project, identity, path.name, data)
            result[imported["status"]] += 1
            result["files"].append({"filename": path.name, **imported})
        except (OSError, ValueError, sqlite3.Error) as exc:
            result["errors"].append(f"{path.name}: {exc}")

    if delete_missing and not result["errors"]:
        try:
            after = root.stat()
            if (root_stat.st_dev, root_stat.st_ino) != (after.st_dev, after.st_ino):
                raise OSError("Folder was replaced during the scan")
            with database() as conn:
                conn.execute("BEGIN IMMEDIATE")
                candidates = conn.execute("SELECT id,source_identity FROM sources WHERE project=? AND source_identity LIKE 'folder:%' AND deleted_at IS NULL", (project,)).fetchall()
                missing = []
                for row in candidates:
                    path = Path(row["source_identity"][len("folder:"):])
                    if path.parent != root or row["source_identity"] in seen:
                        continue
                    try:
                        path.lstat()
                    except FileNotFoundError:
                        missing.append(row["id"])
                # Re-check the root immediately before recording removals.
                final = root.stat()
                if (root_stat.st_dev, root_stat.st_ino) != (final.st_dev, final.st_ino):
                    raise OSError("Folder was replaced during the scan")
                for source_id in missing:
                    stamp = timestamp()
                    updated = conn.execute("UPDATE sources SET deleted_at=?,status='deleted',updated_at=? WHERE id=? AND project=? AND deleted_at IS NULL", (stamp, stamp, source_id, project))
                    result["deleted"] += updated.rowcount
        except (OSError, sqlite3.Error) as exc:
            result["errors"].append(f"Deletions skipped: {exc}")
    return result


def positive_seconds(value):
    try:
        seconds = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Interval must be a number of seconds") from exc
    if not 1 <= seconds <= 86400:
        raise argparse.ArgumentTypeError("Interval must be between 1 and 86400 seconds")
    return seconds


def local_port(value):
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Port must be an integer") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("Port must be between 1 and 65535")
    return port


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--project", required=True)
    parser.add_argument("--watch", action="store_true", help="Keep scanning until Ctrl+C")
    parser.add_argument("--interval", type=positive_seconds, default=15, help="Seconds between scans (default: 15)")
    parser.add_argument("--delete-missing", action="store_true", help="Soft-delete records for absent files in this folder after a successful scan")
    parser.add_argument("--process", action="store_true", help="Automatically queue processing through the local backend while watching")
    parser.add_argument("--backend-port", type=local_port, default=3000, help="Local backend port used with --process (default: 3000)")
    args = parser.parse_args()
    if not args.project.strip():
        parser.error("project cannot be blank")
    if args.process and not args.watch:
        parser.error("--process requires --watch")
    auto = None
    if args.process:
        from backend.auto_watcher import AutoProcessor, WatcherError
        password = os.environ.get("EDI_DEMO_PASSWORD")
        if not password:
            parser.error("--process requires EDI_DEMO_PASSWORD to match the running backend")
        auto = AutoProcessor(args.project, password, args.backend_port)
    try:
        expected_root = None
        while True:
            if auto:
                try:
                    auto.verify()
                except WatcherError as exc:
                    print(json.dumps({"errors": [str(exc)], "processing": "waiting_for_backend"}, ensure_ascii=False), flush=True)
                    time.sleep(args.interval)
                    continue
            result = sync_folder(args.project, args.folder, args.delete_missing, expected_root)
            if expected_root is None and "folder_identity" in result:
                expected_root = result["folder_identity"]
            if auto and "folder_identity" in result:
                try:
                    result.update(auto.after_scan(result))
                except WatcherError as exc:
                    result["processing_error"] = str(exc)
            print(json.dumps(result, ensure_ascii=False), flush=True)
            if not args.watch:
                return 1 if result["errors"] else 0
            time.sleep(args.interval)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
