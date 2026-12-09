import json
import os
import sqlite3
import subprocess
import sys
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
    assert not (isolated_cache / "build.lock").exists()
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


def test_lock_blocks_a_second_build_and_expires_when_abandoned(isolated_cache):
    with BuildLock(isolated_cache):
        with pytest.raises(BuildInProgress, match="Another build"):
            BuildLock(isolated_cache).__enter__()
    lock = isolated_cache / "build.lock"
    lock.write_text(json.dumps({"pid": 1}))
    old = time.time() - 3600
    os.utime(lock, (old, old))
    with BuildLock(isolated_cache):
        assert json.loads(lock.read_text())["pid"] == os.getpid()
    assert not lock.exists()


def _finished_process_id() -> int:
    """Return the id of a process that has already exited."""
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    return process.pid


def test_a_lock_left_by_a_killed_process_is_taken_over_at_once(isolated_cache, health_canada):
    # Before 0.1.4 a lock left by a killed build blocked every build for 15 minutes.
    lock = isolated_cache / "build.lock"
    isolated_cache.mkdir(parents=True, exist_ok=True)
    lock.write_text(json.dumps({"pid": _finished_process_id(), "started_at": "2026-12-09T00:00:00Z"}))
    assert BuildLock(isolated_cache).holder() is None
    meta = build(http=health_canada.client())
    assert meta["extract_date"] == "2026-08-31"
    assert not lock.exists()


def test_a_lock_of_a_running_process_names_that_process(isolated_cache):
    lock = isolated_cache / "build.lock"
    isolated_cache.mkdir(parents=True, exist_ok=True)
    lock.write_text(json.dumps({"pid": os.getppid(), "started_at": "2026-12-09T00:00:00Z"}))
    holder = BuildLock(isolated_cache).holder()
    assert holder["pid"] == os.getppid() and holder["idle_seconds"] < 60
    with pytest.raises(
        BuildInProgress, match=rf"Another build .* is running \(process {os.getppid()}, started 2026-12-09"
    ):
        BuildLock(isolated_cache).__enter__()
    assert lock.exists()


def test_manager_says_that_another_process_is_building(isolated_cache, health_canada):
    # Before 0.1.4 the answer was "The last attempt to build the database failed ... Retrying now."
    isolated_cache.mkdir(parents=True, exist_ok=True)
    (isolated_cache / "build.lock").write_text(json.dumps({"pid": os.getppid(), "started_at": "2026-12-09T00:00:00Z"}))
    manager = Manager(http=health_canada.client())
    for _ in range(2):
        with pytest.raises(
            ToolError, match=rf"Another process is building .*process {os.getppid()}.*Call the tool again"
        ):
            manager.database()
    assert manager._thread is None and manager.status.stage == "not started"
    assert health_canada.requests == []


def test_manager_builds_when_the_lock_belongs_to_a_killed_process(isolated_cache, health_canada):
    isolated_cache.mkdir(parents=True, exist_ok=True)
    (isolated_cache / "build.lock").write_text(json.dumps({"pid": _finished_process_id(), "started_at": "x"}))
    manager = Manager(http=health_canada.client())
    with pytest.raises(ToolError, match="has started building it"):
        manager.database()
    manager._thread.join(timeout=30)
    assert manager.status.stage == "done"
    assert manager.database().meta()["extract_date"] == "2026-08-31"


def test_manager_builds_in_the_background_on_first_use(health_canada):
    manager = Manager(http=health_canada.client())
    with pytest.raises(ToolError, match="has started building it"):
        manager.database()
    manager._thread.join(timeout=30)
    assert manager.status.stage == "done"
    database = manager.database()
    assert database.meta()["extract_date"] == "2026-08-31"
    assert database.connection().execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 100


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
