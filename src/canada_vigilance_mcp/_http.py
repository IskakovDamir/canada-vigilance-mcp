"""HTTP access to Health Canada with retries, an honest User-Agent and explicit errors.

canada.ca sits behind a bot filter that resets connections from clients that present a browser User-Agent without
being a browser, so this module always identifies itself as this project.
"""

from __future__ import annotations

import hashlib
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import certifi
import httpx
from mcp.server.mcpserver.exceptions import ToolError

USER_AGENT = "canada-vigilance-mcp (https://github.com/IskakovDamir/canada-vigilance-mcp)"
RETRY_STATUS = {429, 500, 502, 503, 504}


class SourceError(ToolError):
    """A failure while talking to Health Canada, with a message meant for the agent."""


def _is_tls_failure(exc: BaseException) -> bool:
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, ssl.SSLCertVerificationError):
            return True
        if "CERTIFICATE_VERIFY_FAILED" in str(current) or "UNABLE_TO_VERIFY_LEAF_SIGNATURE" in str(current):
            return True
        current = current.__cause__ or current.__context__
    return False


def tls_error_message(host: str, exc: BaseException) -> str:
    """Build the message shown when certificate verification fails."""
    return (
        f"TLS certificate verification failed for {host}: {exc}. "
        f"The installed certifi bundle is version {certifi.__version__}. "
        "Upgrade it with `pip install -U certifi` (or reinstall this package) and try again. "
        "This server never turns certificate verification off."
    )


@dataclass(frozen=True)
class RemoteFile:
    """What a HEAD request says about a file."""

    url: str
    last_modified: str | None
    etag: str | None
    size: int | None


@dataclass(frozen=True)
class Download:
    """A finished download."""

    url: str
    path: Path
    last_modified: str | None
    etag: str | None
    size: int
    sha256: str
    seconds: float


class HttpClient:
    """A small synchronous wrapper around ``httpx.Client``."""

    def __init__(
        self,
        *,
        timeout: float = 60.0,
        retries: int = 3,
        backoff: float = 2.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._timeout = timeout
        self._retries = retries
        self._backoff = backoff
        self._transport = transport

    def _client(self) -> httpx.Client:
        return httpx.Client(
            timeout=self._timeout,
            headers={"User-Agent": USER_AGENT},
            transport=self._transport,
            follow_redirects=True,
        )

    def _attempts(self, url: str, action: Callable[[httpx.Client], object]) -> object:
        last_error = ""
        with self._client() as client:
            for attempt in range(1, self._retries + 1):
                try:
                    return action(client)
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code not in RETRY_STATUS:
                        raise SourceError(f"{url} returned HTTP {exc.response.status_code}.") from exc
                    last_error = f"HTTP {exc.response.status_code}"
                except httpx.HTTPError as exc:
                    if _is_tls_failure(exc):
                        raise SourceError(tls_error_message(httpx.URL(url).host, exc)) from exc
                    last_error = f"{type(exc).__name__}: {exc}"
                if attempt < self._retries:
                    time.sleep(self._backoff * attempt)
        raise SourceError(f"{url} failed after {self._retries} attempts ({last_error}). The service may be down.")

    def head(self, url: str) -> RemoteFile:
        """Return the Last-Modified date, ETag and size that the server reports for ``url``."""

        def action(client: httpx.Client) -> RemoteFile:
            response = client.head(url)
            response.raise_for_status()
            size = response.headers.get("content-length")
            return RemoteFile(
                url=str(response.url),
                last_modified=response.headers.get("last-modified"),
                etag=response.headers.get("etag"),
                size=int(size) if size and size.isdigit() else None,
            )

        result = self._attempts(url, action)
        assert isinstance(result, RemoteFile)
        return result

    def download(self, url: str, dest: Path, progress: Callable[[int, int | None], None] | None = None) -> Download:
        """Stream ``url`` into ``dest`` through a ``.partial`` file, reporting bytes received to ``progress``."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        partial = dest.with_name(dest.name + ".partial")

        def action(client: httpx.Client) -> Download:
            started = time.monotonic()
            digest = hashlib.sha256()
            received = 0
            # canada.ca gzips the ZIP when asked to, which only costs CPU on both ends; ask for the file as it is.
            with client.stream("GET", url, headers={"Accept-Encoding": "identity"}) as response:
                response.raise_for_status()
                length = response.headers.get("content-length")
                encoded = response.headers.get("content-encoding", "identity") != "identity"
                total = int(length) if length and length.isdigit() and not encoded else None
                with open(partial, "wb") as handle:
                    for chunk in response.iter_bytes(1024 * 1024):
                        handle.write(chunk)
                        digest.update(chunk)
                        received += len(chunk)
                        if progress is not None:
                            progress(received, total)
                if total is not None and received != total:
                    raise httpx.ReadError(f"received {received} of {total} bytes")
                partial.replace(dest)
                return Download(
                    url=str(response.url),
                    path=dest,
                    last_modified=response.headers.get("last-modified"),
                    etag=response.headers.get("etag"),
                    size=received,
                    sha256=digest.hexdigest(),
                    seconds=round(time.monotonic() - started, 1),
                )

        try:
            result = self._attempts(url, action)
        finally:
            partial.unlink(missing_ok=True)
        assert isinstance(result, Download)
        return result
