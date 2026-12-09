"""Where the local database lives, how it is built and refreshed, and read access for the tools.

The first tool call on a machine without a database starts a build in a background thread and answers with its
progress, so the agent is not left waiting on a 365 MB download. ``canada-vigilance-mcp build`` does the same in a
terminal beforehand. An operating-system lock on a lock file keeps two processes from building at once, and the
kernel releases it when its process ends.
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
from typing import IO, Any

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


# Windows locks a range of bytes and keeps other processes from reading it, so the lock sits on one byte far behind
# the few bytes of information at the start of the file.
_LOCKED_BYTE = 1 << 30


def _try_lock(handle: IO[bytes]) -> bool:
    """Take an exclusive operating-system lock on an open file without waiting; ``False`` if another open file has it."""
    if os.name == "nt":
        import msvcrt

        handle.seek(_LOCKED_BYTE)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _unlock(handle: IO[bytes]) -> None:
    if os.name == "nt":
        import msvcrt

        handle.seek(_LOCKED_BYTE)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class BuildLock:
    """The lock of a running build: an operating-system lock held on the open lock file for the whole build.

    The kernel gives the lock to one open file at a time and takes it back when the process ends, however it ends.
    Two builds can therefore never run at once, and a build that was killed never blocks the next one. The content
    of the file, the process id and the start time of the build, is only information for the message that another
    build is running; nothing is decided from it. The file is never removed, because another process may have it
    open and be about to lock it.
    """

    def __init__(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / LOCK_FILE
        self._handle: IO[bytes] | None = None

    def _running_build(self) -> str:
        """Describe the build that holds the lock, from what its process wrote into the file."""
        try:
            idle = int(time.time() - self.path.stat().st_mtime)
            info = json.loads(self.path.read_text())
            return f"process {int(info['pid'])}, started {info['started_at']}, last progress {idle} s ago"
        except (OSError, ValueError, TypeError, KeyError):
            return "its process has not written its id yet"

    def acquire(self) -> BuildLock:
        """Take the lock, or raise :class:`BuildInProgress` if a running build has it. A held lock stays held."""
        if self._handle is not None:
            return self
        handle = open(self.path, "a+b")  # creates the file if needed and leaves the holder's information alone
        try:
            locked = _try_lock(handle)
        except OSError as exc:
            handle.close()
            raise ToolError(
                f"The folder {self.path.parent} does not support file locks ({exc}), and the build needs one. Set "
                "CANADA_VIGILANCE_MCP_CACHE_DIR to a folder on a local disk."
            ) from exc
        if not locked:
            handle.close()
            raise BuildInProgress(
                f"Another build of the Canada Vigilance database is running ({self._running_build()}, lock file "
                f"{self.path}). Wait for it to finish."
            )
        handle.seek(0)
        handle.truncate()
        handle.write(json.dumps({"pid": os.getpid(), "started_at": utc_now()}).encode())
        handle.flush()
        self._handle = handle
        return self

    def release(self) -> None:
        """Give the lock back and leave the file in place, empty."""
        handle, self._handle = self._handle, None
        if handle is None:
            return
        try:
            handle.seek(0)
            handle.truncate()
            handle.flush()
            _unlock(handle)
        finally:
            handle.close()

    def heartbeat(self) -> None:
        """Record that the build made progress, for the message another process shows."""
        if self._handle is not None:
            os.utime(self.path)

    def __enter__(self) -> BuildLock:
        return self.acquire()

    def __exit__(self, *exc: object) -> None:
        self.release()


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
    lock: BuildLock | None = None,
) -> dict[str, Any]:
    """Download the latest extract (unless ``from_file`` is given) and build the database.

    Skips the work when the existing database was built from the extract Health Canada currently serves, unless
    ``force`` is set. Returns the metadata of the database in place afterwards.

    The whole build runs under the build lock, including the removal of the partial files that an earlier build
    left behind, so one build never touches the files of another. ``lock`` is a lock the caller already holds;
    it is released when the build ends.
    """
    folder = cache_dir()
    status = status or BuildStatus()
    status.started_at, status.error = utc_now(), None
    http = http or HttpClient(timeout=120.0)
    with lock or BuildLock(folder) as lock:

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

    def _run_build(self, lock: BuildLock) -> None:
        try:
            build(http=self.http, status=self.status, lock=lock)
        except Exception as exc:  # noqa: BLE001 - reported to the agent through the status
            self.status.stage, self.status.error, self.status.finished_at = "failed", str(exc), utc_now()
        finally:
            lock.release()

    def _start_build(self) -> None:
        """Take the build lock and start the build thread, or raise ``BuildInProgress`` and start nothing.

        The lock is taken here, in the calling thread, so that the answer to this very tool call already knows
        whether this process builds or another one does.
        """
        lock = BuildLock(cache_dir()).acquire()
        self.status = BuildStatus(stage="starting")
        self._thread = threading.Thread(
            target=self._run_build, args=(lock,), name="canada-vigilance-build", daemon=True
        )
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
            if self._thread is not None and self._thread.is_alive():
                raise ToolError(
                    f"The Canada Vigilance database is still being built ({self.status.describe()}, started "
                    f"{self.status.started_at}). Call the tool again in a minute or two."
                )
            failed = self.status.error if self.status.stage == "failed" else None
            try:
                self._start_build()
            except BuildInProgress as exc:
                raise ToolError(f"{exc} Call the tool again in a few minutes.") from None
            if failed is not None:
                raise ToolError(f"The last attempt to build the database failed: {failed}. Retrying now.")
            raise ToolError(
                f"The Canada Vigilance database {state}, so the server has started building "
                "it: it downloads the Health Canada data extract (about 365 MB) and loads it into SQLite, "
                "which takes a few minutes. Call the tool again in a few minutes. To build it ahead of time, "
                f"run {BUILD_COMMAND} in a terminal."
            )

    def status_dict(self) -> dict[str, Any]:
        """Return the build status as plain data."""
        data = asdict(self.status)
        data.pop("updated", None)
        return data


_manager: Manager | None = None
_manager_lock = threading.Lock()


def get_manager() -> Manager:
    """Return the shared manager.

    Tool calls run in worker threads, and two that arrive together must get the same manager: with two managers
    the second would find the build lock taken by the first and report a build by another process.
    """
    global _manager
    with _manager_lock:
        if _manager is None:
            _manager = Manager()
        return _manager


def use_manager(manager: Manager | None) -> None:
    """Replace the shared manager (used by tests)."""
    global _manager
    _manager = manager
