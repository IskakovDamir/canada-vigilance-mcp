import json
import os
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


def test_manager_builds_in_the_background_on_first_use(health_canada):
    manager = Manager(http=health_canada.client())
    with pytest.raises(ToolError, match="has started building it"):
        manager.database()
    manager._thread.join(timeout=30)
    assert manager.status.stage == "done"
    database = manager.database()
    assert database.meta()["extract_date"] == "2026-08-31"
    assert database.connection().execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 95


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
    with pytest.raises(ToolError, match="Run `canada-vigilance-mcp build`"):
        Manager().database()


def test_current_meta_ignores_a_missing_or_foreign_file(isolated_cache):
    assert current_meta() is None
    (isolated_cache / "canada_vigilance.sqlite").write_text("not sqlite")
    assert current_meta() is None
