"""The outgoing HTTP port (ARCHITECTURE.md §2.3; EP-07, EP-08; S3008): one GET over https, described as data.

A price source builds an `HttpGet` and reads the `HttpAnswer`; the adapter (`app.platform.adapters.http`) sends it and
holds its caps. What leaves this computer is the request's address (`HttpGet.url`) and three fixed headers (the
adapter's docstring): a caller can add no header, body, user or password.

`get` blocks its caller's thread (a worker thread, never the event loop: EP-25) for `wait` seconds at most, and answers
whatever status the service gave, a redirect included, which is never followed. A request that got no whole answer
raises `HttpFailed`, whose `why` is all it says: neither the address nor the service's text travels with it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal, Protocol
from urllib.parse import quote, urlencode

__all__ = ["MAX_BYTES", "WAIT", "Http", "HttpAnswer", "HttpFailed", "HttpGet", "HttpWhy"]

MAX_BYTES: Final = 2 * 1024 * 1024
"""The most bytes of an answer's body that are read; its headers and chunk framing are not counted (the adapter)."""

WAIT: Final = 15.0
"""Seconds for one request in all, from the connection to the answer's last byte."""

type HttpWhy = Literal["unreachable", "timed_out", "too_large", "bad_answer"]


@dataclass(frozen=True, slots=True)
class HttpGet:
    """One GET over https: `path` holds the segments and `query` the fields as plain text, encoded only here, so no
    character of theirs adds a segment or a field. An empty, `.` or `..` segment is refused: it names another path."""

    host: str
    path: tuple[str, ...]
    query: tuple[tuple[str, str], ...] = ()
    max_bytes: int = MAX_BYTES
    wait: float = WAIT

    def __post_init__(self) -> None:
        if any(segment in ("", ".", "..") for segment in self.path):
            msg = "a path segment is empty or names a folder"
            raise ValueError(msg)

    @property
    def url(self) -> str:
        path = "/".join(quote(segment, safe="") for segment in self.path)
        query = urlencode(self.query, quote_via=quote, safe="")
        return f"https://{self.host}/{path}" + (f"?{query}" if query else "")


@dataclass(frozen=True, slots=True)
class HttpAnswer:
    status: int
    body: bytes


class HttpFailed(Exception):
    """No whole answer (the module's docstring)."""

    def __init__(self, why: HttpWhy) -> None:
        super().__init__(why)
        self.why: HttpWhy = why


class Http(Protocol):
    def get(self, request: HttpGet) -> HttpAnswer: ...
