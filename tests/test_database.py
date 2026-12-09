import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
from collections import namedtuple

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from canada_vigilance_mcp import _database
from canada_vigilance_mcp._database import BuildInProgress, BuildLock, Manager, build, current_meta, freshness


def test_build_downloads_loads_and_removes_the_zip(isolated_cache, health_canada):
    meta = build(http=health_canada.client())
    assert meta["extract_date"] == "2026-08-31"
    assert meta["source_last_modified"] == health_canada.last_modified
    assert meta["source_bytes"] == len(health_canada.body)
    assert len(meta["source_sha256"]) == 64
    assert (isolated_cache / "canada_vigilance.sqlite").exists()
    assert not (isolated_cache / "extract_extrait.zip").exists()
    assert (isolated_cache / "build.lock").read_text() == ""
    assert freshness()["remote_last_modified"] == health_canada.last_modified
    request = next(r for r in health_canada.requests if r.method == "GET")
    assert request.headers["user-agent"].startswith("canada-vigilance-mcp (")
    assert request.headers["accept-encoding"] == "identity"


def test_build_skips_download_when_the_extract_has_not_changed(health_canada):
    build(http=health_canada.client())
    status = _database.BuildStatus()
    build(http=health_canada.client(), status=status)
    assert health_canada.gets() == 1
    assert status.detail == "already up to date"
    build(http=health_canada.client(), force=True)
    assert health_canada.gets() == 2


def test_build_rebuilds_when_health_canada_publishes_a_new_extract(health_canada):
    build(http=health_canada.client())
    health_canada.last_modified = "Sat, 02 Jan 2027 10:00:00 GMT"
    meta = build(http=health_canada.client())
    assert health_canada.gets() == 2
    assert meta["source_last_modified"] == "Sat, 02 Jan 2027 10:00:00 GMT"


def test_keep_zip_and_build_from_a_local_file(isolated_cache, health_canada, tmp_path):
    build(http=health_canada.client(), keep_zip=True)
    assert (isolated_cache / "extract_extrait.zip").exists()
    local = tmp_path / "copy.zip"
    local.write_bytes(health_canada.body)
    meta = build(from_file=local)
    assert meta["source_file"] == str(local)
    assert local.exists()


def test_build_refuses_when_the_disk_is_nearly_full(monkeypatch, health_canada):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(_database.shutil, "disk_usage", lambda _: usage(100, 99, 500_000_000))
    with pytest.raises(ToolError, match="Only 0.5 GB are free"):
        build(http=health_canada.client())
    assert health_canada.gets() == 0


# A process that takes the build lock, says so, and holds it until its input is closed or it is killed.
HOLDER = (
    "import sys; from pathlib import Path; from canada_vigilance_mcp._database import BuildLock; "
    "lock = BuildLock(Path(sys.argv[1])).acquire(); print('held', flush=True); sys.stdin.read()"
)
# A process that waits for a given moment, tries once to take the lock, and holds it for a fifth of a second.
CONTENDER = """
import sys, time
from pathlib import Path
from canada_vigilance_mcp._database import BuildInProgress, BuildLock

lock = BuildLock(Path(sys.argv[1]))
time.sleep(max(0.0, float(sys.argv[2]) - time.time()))
try:
    lock.acquire()
except BuildInProgress as exc:
    print("busy", exc)
else:
    start = time.time()
    time.sleep(0.2)
    end = time.time()
    lock.release()
    print("held", start, end)
"""


def _holder(folder) -> subprocess.Popen:
    """Start a process that holds the build lock of ``folder`` and return it once it has the lock."""
    process = subprocess.Popen(
        [sys.executable, "-c", HOLDER, str(folder)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    assert process.stdout.readline().strip() == "held"
    return process


def _stop(process: subprocess.Popen, *, kill: bool = False) -> None:
    """End a holder, by closing its input or by killing it while it holds the lock."""
    if kill:
        process.kill()
    process.stdin.close()
    process.wait(timeout=30)
    process.stdout.close()


def _contend(folder, processes: int = 5) -> list[str]:
    """Let several processes try to take the lock at the same moment and return what each one printed."""
    moment = time.time() + 2.0
    started = [
        subprocess.Popen([sys.executable, "-c", CONTENDER, str(folder), str(moment)], stdout=subprocess.PIPE, text=True)
        for _ in range(processes)
    ]
    return [process.communicate(timeout=60)[0].strip() for process in started]


def _holders_at_once(lines: list[str]) -> int:
    """Count the processes that took the lock while another one still held it."""
    spans = sorted(tuple(map(float, line.split()[1:3])) for line in lines if line.startswith("held"))
    return sum(1 for earlier, later in zip(spans, spans[1:], strict=False) if later[0] < earlier[1])


def test_the_lock_is_held_by_one_open_file_and_leaves_its_file_in_place(isolated_cache):
    lock_file = isolated_cache / "build.lock"
    with BuildLock(isolated_cache) as lock:
        assert json.loads(lock_file.read_text())["pid"] == os.getpid()
        assert lock.acquire() is lock
        with pytest.raises(BuildInProgress, match=rf"Another build .* is running \(process {os.getpid()}, started 20"):
            BuildLock(isolated_cache).acquire()
    # Release removes nothing, because another process may have the file open and be about to lock it.
    assert lock_file.read_text() == ""
    with BuildLock(isolated_cache):
        pass


def test_a_folder_without_file_locks_is_named_in_the_error(isolated_cache, monkeypatch):
    def no_locks(handle):
        raise OSError(45, "Operation not supported")

    monkeypatch.setattr(_database, "_try_lock", no_locks)
    with pytest.raises(ToolError, match="does not support file locks .*CANADA_VIGILANCE_MCP_CACHE_DIR"):
        BuildLock(isolated_cache).acquire()


def test_a_lock_left_by_a_killed_process_is_free_at_once(isolated_cache, health_canada):
    # Before 0.1.4 a lock file left by a killed build blocked every build for 15 minutes.
    holder = _holder(isolated_cache)
    with pytest.raises(BuildInProgress, match=f"process {holder.pid}, started 20"):
        BuildLock(isolated_cache).acquire()
    _stop(holder, kill=True)
    assert json.loads((isolated_cache / "build.lock").read_text())["pid"] == holder.pid
    meta = build(http=health_canada.client())
    assert meta["extract_date"] == "2026-08-31"
    assert (isolated_cache / "build.lock").read_text() == ""


def test_what_the_lock_file_says_decides_nothing(isolated_cache, health_canada):
    # The content is information only. A file that names a running process, as happens when the id of a killed
    # build is given to another program, holds no lock, and neither does a file with garbage in it.
    lock_file = isolated_cache / "build.lock"
    isolated_cache.mkdir(parents=True, exist_ok=True)
    for content in (json.dumps({"pid": os.getppid(), "started_at": "2026-12-09T00:00:00Z"}), "\x00{not json", ""):
        lock_file.write_text(content)
        with BuildLock(isolated_cache):
            assert json.loads(lock_file.read_text())["pid"] == os.getpid()
    holder = _holder(isolated_cache)
    try:
        lock_file.write_text("\x00{not json")
        with pytest.raises(BuildInProgress, match="its process has not written its id yet"):
            BuildLock(isolated_cache).acquire()
    finally:
        _stop(holder)
    assert build(http=health_canada.client())["extract_date"] == "2026-08-31"


def test_processes_that_start_together_never_hold_the_lock_together(isolated_cache):
    # With a lock taken over by checking a process id, two of several processes that started at the same moment on
    # a stale lock file could both hold it. Here each round starts from a lock file left by a killed holder.
    two_holders = 0
    for _ in range(3):
        _stop(_holder(isolated_cache), kill=True)
        lines = _contend(isolated_cache)
        assert len(lines) == 5 and all(line.startswith(("held", "busy Another build")) for line in lines), lines
        assert sum(line.startswith("held") for line in lines) >= 1
        two_holders += _holders_at_once(lines)
    assert two_holders == 0


def test_manager_says_that_another_process_is_building(isolated_cache, health_canada):
    # Before 0.1.4 the answer was "The last attempt to build the database failed ... Retrying now."
    holder = _holder(isolated_cache)
    manager = Manager(http=health_canada.client())
    try:
        for _ in range(2):
            with pytest.raises(ToolError, match=rf"Another build .* \(process {holder.pid}, .*Call the tool again"):
                manager.database()
        assert manager._thread is None and manager.status.stage == "not started"
        assert health_canada.requests == []
    finally:
        _stop(holder)
    with pytest.raises(ToolError, match="has started building it"):
        manager.database()
    manager._thread.join(timeout=30)
    assert manager.database().meta()["extract_date"] == "2026-08-31"


def test_manager_builds_when_the_lock_file_is_left_by_a_killed_process(isolated_cache, health_canada):
    _stop(_holder(isolated_cache), kill=True)
    manager = Manager(http=health_canada.client())
    with pytest.raises(ToolError, match="has started building it"):
        manager.database()
    manager._thread.join(timeout=30)
    assert manager.status.stage == "done"
    assert manager.database().meta()["extract_date"] == "2026-08-31"


def test_tool_calls_that_arrive_together_start_one_build(isolated_cache, health_canada, monkeypatch):
    # Tool calls run in worker threads. Each of them must hear that the build has started or is running, and none
    # may hear of a failed build or of a build by another process.
    monkeypatch.setattr(_database, "Manager", lambda: Manager(http=health_canada.client()))
    for _ in range(5):
        _database.use_manager(None)
        (isolated_cache / "canada_vigilance.sqlite").unlink(missing_ok=True)
        before = health_canada.gets()
        barrier = threading.Barrier(8)
        answers: list[str] = []

        def call(barrier=barrier, answers=answers):
            barrier.wait()
            try:
                _database.get_manager().database()
                answers.append("ready")
            except ToolError as exc:
                answers.append(str(exc))

        threads = [threading.Thread(target=call) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        _database.get_manager()._thread.join(timeout=30)
        assert len(answers) == 8
        assert all("started building it" in a or "still being built" in a or a == "ready" for a in answers), answers
        assert sum("started building it" in a for a in answers) == 1
        assert health_canada.gets() == before + 1
        assert _database.get_manager().database().meta()["extract_date"] == "2026-08-31"


def test_manager_builds_in_the_background_on_first_use(health_canada):
    manager = Manager(http=health_canada.client())
    with pytest.raises(ToolError, match="has started building it"):
        manager.database()
    manager._thread.join(timeout=30)
    assert manager.status.stage == "done"
    database = manager.database()
    assert database.meta()["extract_date"] == "2026-08-31"
    assert database.connection().execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 102


def test_manager_reports_a_failed_build_and_retries(health_canada):
    health_canada.body = b"not a zip"
    manager = Manager(http=health_canada.client())
    with pytest.raises(ToolError):
        manager.database()
    manager._thread.join(timeout=30)
    assert manager.status.stage == "failed"
    with pytest.raises(ToolError, match="last attempt to build the database failed"):
        manager.database()
    manager._thread.join(timeout=30)


def test_manager_without_auto_build_explains_the_cli(monkeypatch):
    monkeypatch.setenv("CANADA_VIGILANCE_MCP_AUTO_BUILD", "0")
    # People who start the server with uvx have no canada-vigilance-mcp command, so the message names both ways.
    with pytest.raises(
        ToolError, match=r"Run `uvx canada-vigilance-mcp build` \(or `canada-vigilance-mcp build` after"
    ):
        Manager().database()


def _make_the_database_look_older(cache) -> None:
    with sqlite3.connect(cache / "canada_vigilance.sqlite") as connection:
        connection.execute("UPDATE meta SET value = '1' WHERE key = 'schema_version'")


def test_a_database_of_an_earlier_schema_is_rebuilt_and_the_answer_says_why(isolated_cache, health_canada):
    # 0.1.4 changes the schema, so a database built by 0.1.3 must be rebuilt and must not answer in the meantime.
    build(http=health_canada.client())
    _make_the_database_look_older(isolated_cache)
    assert current_meta() is None
    manager = Manager(http=health_canada.client())
    with pytest.raises(ToolError, match="was built by an earlier version of this server .* has started building"):
        manager.database()
    manager._thread.join(timeout=30)
    assert manager.status.stage == "done"
    assert manager.database().meta()["schema_version"] == _database.SCHEMA_VERSION
    assert health_canada.gets() == 2


def test_a_database_of_an_earlier_schema_without_auto_build(isolated_cache, health_canada, monkeypatch):
    from click.testing import CliRunner

    from canada_vigilance_mcp.main import run_app

    build(http=health_canada.client())
    _make_the_database_look_older(isolated_cache)
    monkeypatch.setenv("CANADA_VIGILANCE_MCP_AUTO_BUILD", "0")
    with pytest.raises(ToolError, match="built by an earlier version of this server and has to be rebuilt. Run `uvx"):
        Manager().database()
    status = CliRunner().invoke(run_app, ["status"])
    assert status.exit_code == 1
    assert "was built by an earlier version of this package" in status.output


def test_current_meta_ignores_a_missing_or_foreign_file(isolated_cache):
    assert current_meta() is None
    (isolated_cache / "canada_vigilance.sqlite").write_text("not sqlite")
    assert current_meta() is None
