"""Where the local database lives, how it is built and refreshed, and read access for the tools.

The first tool call on a machine without a database starts a build in a background thread and answers with its
progress, so the agent is not left waiting on a 365 MB download. ``canada-vigilance-mcp build`` does the same in a
terminal beforehand. A lock file keeps two processes from building at once, and a lock left by a process that no
longer exists is taken over.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import platformdirs
from mcp.server.mcpserver.exceptions import ToolError

from canada_vigilance_mcp._extract import Extract
from canada_vigilance_mcp._http import HttpClient
from canada_vigilance_mcp._source import BUILD_COMMAND
from canada_vigilance_mcp._store import SCHEMA_VERSION, build_database, read_meta

EXTRACT_URL = (
    "https://www.canada.ca/content/dam/hc-sc/migration/hc-sc/dhp-mps/alt_formats/zip/medeff/databasdon/"
    "extract_extrait.zip"
)
DB_FILE = "canada_vigilance.sqlite"
ZIP_FILE = "extract_extrait.zip"
FRESHNESS_FILE = "freshness.json"
LOCK_FILE = "build.lock"
FRESHNESS_INTERVAL = 24 * 3600
LOCK_STALE_AFTER = 15 * 60
# Measured on the 2026-08-31 extract: a 365 MB ZIP and a database of 1.65 GB (1.3 GB with the schema of 0.1.3), and a
# rebuild keeps the old database until the new one is complete.
MIN_FREE_BYTES = 3_000_000_000


def utc_now() -> str:
    """Return the current UTC time as an ISO 8601 string with seconds precision."""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def cache_dir() -> Path:
    """Return the folder for the download and the database, creating it if needed."""
    override = os.environ.get("CANADA_VIGILANCE_MCP_CACHE_DIR")
    folder = Path(override) if override else Path(platformdirs.user_cache_dir("canada-vigilance-mcp"))
    folder.mkdir(parents=True, exist_ok=True)
    return folder


class BuildInProgress(ToolError):
    """Another process or thread is building the database."""


def _process_alive(pid: int) -> bool | None:
    """Say whether a process with this id exists, or ``None`` where that cannot be asked safely."""
    if os.name != "posix" or pid <= 0:
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return None
    return True


class BuildLock:
    """A lock file that marks a running build and holds the id and start time of the building process.

    A lock whose process no longer exists is taken over at once, so a build that was killed does not block the next
    one. Where the process cannot be checked, or its id now belongs to another program, a lock that has not been
    touched for 15 minutes is treated as abandoned.
    """

    def __init__(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / LOCK_FILE

    def holder(self) -> dict[str, Any] | None:
        """Return the process id, start time and idle seconds of a build in progress, or ``None`` if there is none."""
        try:
            idle = time.time() - self.path.stat().st_mtime
            text = self.path.read_text()
        except OSError:
            return None
        try:
            info = json.loads(text)
            pid = int(info["pid"])
        except (ValueError, TypeError, KeyError):
            info, pid = {}, None
        if idle > LOCK_STALE_AFTER or (pid is not None and _process_alive(pid) is False):
            return None
        return {"pid": pid, "started_at": info.get("started_at"), "idle_seconds": int(idle)}

    def describe(self, holder: dict[str, Any]) -> str:
        """Describe a build in progress in one clause."""
        return (
            f"process {holder['pid']}, started {holder['started_at']}, last progress {holder['idle_seconds']} s ago, "
            f"lock file {self.path}"
        )

    def __enter__(self) -> BuildLock:
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                holder = self.holder()
                if holder is None:
                    self.path.unlink(missing_ok=True)
                    continue
                raise BuildInProgress(
                    f"Another build of the Canada Vigilance database is running ({self.describe(holder)}). "
                    "Wait for it to finish."
                ) from None
            with os.fdopen(fd, "w") as handle:
                json.dump({"pid": os.getpid(), "started_at": utc_now()}, handle)
            return self
        raise BuildInProgress(f"Could not take the build lock {self.path}.")

    def heartbeat(self) -> None:
        """Mark the build as still alive."""
        if self.path.exists():
            os.utime(self.path)

    def __exit__(self, *exc: object) -> None:
        self.path.unlink(missing_ok=True)


@dataclass
class BuildStatus:
    """Progress of a build, readable from another thread."""

    stage: str = "not started"
    detail: str = ""
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    bytes_received: int = 0
    bytes_total: int | None = None
    updated: float = field(default_factory=time.monotonic)

    def describe(self) -> str:
        """Summarise the status in one sentence for the agent."""
        if self.stage == "downloading":
            total = f" of {self.bytes_total / 1e6:.0f} MB" if self.bytes_total else ""
            return f"downloading the Health Canada extract ({self.bytes_received / 1e6:.0f} MB{total})"
        if self.stage == "loading":
            return f"loading the extract into SQLite ({self.detail})"
        return f"{self.stage}{': ' + self.detail if self.detail else ''}"


def _disk_check(folder: Path) -> None:
    free = shutil.disk_usage(folder).free
    if free < MIN_FREE_BYTES:
        raise ToolError(
            f"Only {free / 1e9:.1f} GB are free under {folder}; building the database needs about "
            f"{MIN_FREE_BYTES / 1e9:.0f} GB (365 MB download plus a 1.65 GB database). Free some space or set "
            "CANADA_VIGILANCE_MCP_CACHE_DIR to a folder on a larger disk."
        )


def database_path() -> Path:
    """Return the path of the database file (which may not exist yet)."""
    return cache_dir() / DB_FILE


def current_meta(path: Path | None = None) -> dict[str, Any] | None:
    """Return the metadata of the existing database, or ``None`` if there is no usable one."""
    path = path or database_path()
    if not path.exists():
        return None
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as connection:
            meta = read_meta(connection)
    except sqlite3.Error:
        return None
    return meta if meta.get("schema_version") == SCHEMA_VERSION else None


def built_by_another_version(path: Path | None = None) -> bool:
    """Say whether the database file was built with another schema version, so that it has to be rebuilt."""
    path = path or database_path()
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as connection:
            return read_meta(connection).get("schema_version") != SCHEMA_VERSION
    except sqlite3.Error:
        return False


def build(
    *,
    force: bool = False,
    keep_zip: bool = False,
    from_file: Path | None = None,
    http: HttpClient | None = None,
    status: BuildStatus | None = None,
) -> dict[str, Any]:
    """Download the latest extract (unless ``from_file`` is given) and build the database.

    Skips the work when the existing database was built from the extract Health Canada currently serves, unless
    ``force`` is set. Returns the metadata of the database in place afterwards.
    """
    folder = cache_dir()
    status = status or BuildStatus()
    status.started_at, status.error = utc_now(), None
    http = http or HttpClient(timeout=120.0)
    with BuildLock(folder) as lock:

        def progress(stage: str, count: int) -> None:
            detail = f"{stage}: {count:,} rows" if count else stage
            status.stage, status.detail, status.updated = "loading", detail, time.monotonic()
            lock.heartbeat()

        if from_file is not None:
            zip_path = Path(from_file)
            source: dict[str, Any] = {"source_url": EXTRACT_URL, "source_file": str(zip_path), "downloaded_at": None}
        else:
            status.stage, status.detail = "checking", "asking Health Canada for the current extract date"
            remote = http.head(EXTRACT_URL)
            existing = current_meta()
            _record_freshness(remote.last_modified)
            if not force and existing and existing.get("source_last_modified") == remote.last_modified:
                status.stage, status.detail, status.finished_at = "done", "already up to date", utc_now()
                return existing
            _disk_check(folder)
            status.stage = "downloading"

            def on_bytes(received: int, total: int | None) -> None:
                status.bytes_received, status.bytes_total, status.updated = received, total, time.monotonic()
                lock.heartbeat()

            zip_path = folder / ZIP_FILE
            download = http.download(EXTRACT_URL, zip_path, on_bytes)
            source = {
                "source_url": download.url,
                "source_last_modified": download.last_modified,
                "source_etag": download.etag,
                "source_bytes": download.size,
                "source_sha256": download.sha256,
                "download_seconds": download.seconds,
                "downloaded_at": utc_now(),
            }
        status.stage, status.detail = "loading", "opening the extract"
        with Extract(zip_path) as extract:
            meta = build_database(extract, folder / DB_FILE, meta=source, progress=progress)
        if from_file is None and not keep_zip:
            zip_path.unlink(missing_ok=True)
    status.stage, status.detail, status.finished_at = "done", f"built in {meta['build_seconds']} s", utc_now()
    return meta


def _record_freshness(remote_last_modified: str | None) -> None:
    path = cache_dir() / FRESHNESS_FILE
    path.write_text(json.dumps({"checked_at": utc_now(), "remote_last_modified": remote_last_modified}))


def freshness() -> dict[str, Any] | None:
    """Return the result of the last check for a newer extract, if any."""
    path = cache_dir() / FRESHNESS_FILE
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


class Database:
    """Read-only access to the local database, reopened when a rebuild replaces the file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._connection: sqlite3.Connection | None = None
        self._stamp: float | None = None
        self._meta: dict[str, Any] | None = None
        self._lock = threading.Lock()

    def connection(self) -> sqlite3.Connection:
        """Return a connection, reopening it if the database file changed."""
        with self._lock:
            stamp = self.path.stat().st_mtime
            if self._connection is None or stamp != self._stamp:
                if self._connection is not None:
                    self._connection.close()
                self._connection = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, check_same_thread=False)
                self._connection.row_factory = sqlite3.Row
                self._stamp, self._meta = stamp, None
            return self._connection

    def meta(self) -> dict[str, Any]:
        """Return the stored metadata (extract date, source, load checks)."""
        connection = self.connection()
        if self._meta is None:
            self._meta = read_meta(connection)
        return self._meta


class Manager:
    """Gives tools a database, building one in the background when there is none yet."""

    def __init__(self, http: HttpClient | None = None) -> None:
        self.http = http
        self.status = BuildStatus()
        self._thread: threading.Thread | None = None
        self._freshness_thread: threading.Thread | None = None
        self._database: Database | None = None
        self._lock = threading.Lock()

    def _run_build(self) -> None:
        try:
            build(http=self.http, status=self.status)
        except Exception as exc:  # noqa: BLE001 - reported to the agent through the status
            self.status.stage, self.status.error, self.status.finished_at = "failed", str(exc), utc_now()

    def _start_build(self) -> None:
        self.status = BuildStatus(stage="starting")
        self._thread = threading.Thread(target=self._run_build, name="canada-vigilance-build", daemon=True)
        self._thread.start()

    def _check_freshness(self) -> None:
        try:
            remote = (self.http or HttpClient(timeout=30.0, retries=1)).head(EXTRACT_URL)
            _record_freshness(remote.last_modified)
        except Exception:  # noqa: BLE001 - a failed check only means no freshness note
            return

    def _maybe_check_freshness(self) -> None:
        last = freshness()
        if last is not None:
            checked = datetime.fromisoformat(last["checked_at"].replace("Z", "+00:00"))
            if (datetime.now(UTC) - checked).total_seconds() < FRESHNESS_INTERVAL:
                return
        if self._freshness_thread is None or not self._freshness_thread.is_alive():
            self._freshness_thread = threading.Thread(target=self._check_freshness, daemon=True)
            self._freshness_thread.start()

    def database(self) -> Database:
        """Return the database, or raise a ``ToolError`` that explains the build in progress."""
        path = database_path()
        with self._lock:
            if path.exists() and current_meta(path) is not None:
                if self._database is None or self._database.path != path:
                    self._database = Database(path)
                if os.environ.get("CANADA_VIGILANCE_MCP_OFFLINE") != "1":
                    self._maybe_check_freshness()
                return self._database
            state = (
                "on this machine was built by an earlier version of this server and has to be rebuilt"
                if built_by_another_version(path)
                else "has not been built yet"
            )
            if os.environ.get("CANADA_VIGILANCE_MCP_AUTO_BUILD", "1") == "0":
                raise ToolError(
                    f"The Canada Vigilance database {state}. Run {BUILD_COMMAND} in a terminal once (it downloads "
                    "about 365 MB from Health Canada and takes a few minutes)."
                )
            running = self._thread is not None and self._thread.is_alive()
            lock = BuildLock(path.parent)
            holder = None if running else lock.holder()
            if holder is not None:
                raise ToolError(
                    f"Another process is building the Canada Vigilance database ({lock.describe(holder)}). "
                    "Call the tool again in a few minutes."
                )
            if not running and self.status.stage == "failed":
                message = f"The last attempt to build the database failed: {self.status.error}. Retrying now."
                self._start_build()
                raise ToolError(message)
            if not running:
                self._start_build()
                raise ToolError(
                    f"The Canada Vigilance database {state}, so the server has started building "
                    "it: it downloads the Health Canada data extract (about 365 MB) and loads it into SQLite, "
                    "which takes a few minutes. Call the tool again in a few minutes. To build it ahead of time, "
                    f"run {BUILD_COMMAND} in a terminal."
                )
            raise ToolError(
                f"The Canada Vigilance database is still being built ({self.status.describe()}, started "
                f"{self.status.started_at}). Call the tool again in a minute or two."
            )

    def status_dict(self) -> dict[str, Any]:
        """Return the build status as plain data."""
        data = asdict(self.status)
        data.pop("updated", None)
        return data


_manager: Manager | None = None


def get_manager() -> Manager:
    """Return the shared manager."""
    global _manager
    if _manager is None:
        _manager = Manager()
    return _manager


def use_manager(manager: Manager | None) -> None:
    """Replace the shared manager (used by tests)."""
    global _manager
    _manager = manager
