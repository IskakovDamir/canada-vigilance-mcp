import io
import os
import zipfile
from collections import namedtuple
from pathlib import Path

import httpx
import pytest

from canada_vigilance_mcp import _database
from canada_vigilance_mcp._extract import Extract
from canada_vigilance_mcp._http import HttpClient
from canada_vigilance_mcp._store import build_database

pytest_plugins = ("pytest_asyncio",)

DiskUsage = namedtuple("DiskUsage", "total used free")

FIXTURES = Path(__file__).parent / "fixtures" / "cvponline_extract_20260831"
# The cache folder the caller asked for, read before the fixture below points every test at a folder of its own.
# The live tests use it, so that `CANADA_VIGILANCE_MCP_CACHE_DIR=... pytest --live` checks the database built there.
CALLER_CACHE_DIR = os.environ.get("CANADA_VIGILANCE_MCP_CACHE_DIR")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--live", action="store_true", default=False, help="run tests that download data from Health Canada"
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--live"):
        return
    skip_live = pytest.mark.skip(reason="live test; run with --live")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip_live)


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path, monkeypatch):
    """Give every test its own cache folder, no network checks and a fresh shared manager."""
    cache = tmp_path / "cache"
    monkeypatch.setenv("CANADA_VIGILANCE_MCP_CACHE_DIR", str(cache))
    monkeypatch.setenv("CANADA_VIGILANCE_MCP_OFFLINE", "1")
    # The build refuses to start on a nearly full disk, and the tests must not depend on this machine's free space.
    monkeypatch.setattr(_database.shutil, "disk_usage", lambda _: DiskUsage(10**12, 0, 10**12))
    _database.use_manager(None)
    yield cache
    _database.use_manager(None)


def nested_zip_bytes() -> bytes:
    """Package the fixture files the way Health Canada ships the extract: a ZIP inside a ZIP."""
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(FIXTURES.glob("*.txt")):
            archive.writestr(path.name, path.read_bytes())
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr("extract_extrait.zip/cvponline_extract_20260831.zip", inner.getvalue())
    return outer.getvalue()


class FakeHealthCanada:
    """Serves the fixture extract over a mock transport and counts requests."""

    def __init__(self, last_modified: str = "Thu, 03 Dec 2026 19:28:50 GMT") -> None:
        self.body = nested_zip_bytes()
        self.last_modified = last_modified
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        headers = {"last-modified": self.last_modified, "content-length": str(len(self.body))}
        if request.method == "HEAD":
            return httpx.Response(200, headers=headers)
        return httpx.Response(200, headers=headers, content=self.body)

    def client(self) -> HttpClient:
        return HttpClient(transport=httpx.MockTransport(self.handler), backoff=0)

    def gets(self) -> int:
        return sum(1 for r in self.requests if r.method == "GET")


@pytest.fixture
def health_canada():
    return FakeHealthCanada()


@pytest.fixture(scope="session")
def fixture_db(tmp_path_factory) -> Path:
    """A database built once from the fixture extract."""
    path = tmp_path_factory.mktemp("db") / "canada_vigilance.sqlite"
    with Extract(FIXTURES) as extract:
        build_database(
            extract, path, meta={"source_url": _database.EXTRACT_URL, "downloaded_at": "2026-12-08T00:00:00Z"}
        )
    return path


class FixedManager(_database.Manager):
    """A manager that always hands out the fixture database."""

    def __init__(self, path: Path) -> None:
        super().__init__()
        self._fixed = _database.Database(path)

    def database(self) -> _database.Database:
        return self._fixed


@pytest.fixture
def db_manager(fixture_db):
    manager = FixedManager(fixture_db)
    _database.use_manager(manager)
    return manager
