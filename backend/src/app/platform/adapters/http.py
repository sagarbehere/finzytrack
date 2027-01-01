"""The `Http` port over `httpx` (ARCHITECTURE.md §2.3, §10; S3008).

`httpx`'s transport is used without its client. The client is what would add to a request (a `User-Agent`, cookies, a
`.netrc` user, a proxy from the environment), follow a redirect to another host, unpack an answer past its cap and
write the address to a log. So a request carries `Host`, `Accept: application/json` and `Accept-Encoding: identity`,
and nothing else. The server's certificate is checked against `certifi`'s list; `SSL_CERT_FILE` is not read, and
`SSLKEYLOGFILE`, which Python's own default context honours, is cleared, so no key of a connection is written down.

The caps: `max_bytes` counts the body as it arrives, and an answer that carries a content encoding is refused, since
unpacked it has no bound; `wait` is one deadline over the whole request, so a service that sends a byte now and then is
cut too. Stated limits: `max_bytes` counts the body alone, so a service that streams only overhead (chunk framing) is
ended by `wait`, not by the byte cap; a name look-up that hangs is ended by the system's resolver, not by `wait`; a
network whose proxy or own certificate is needed to go out cannot be used.

Every request has its own event loop and connection, closed with it, on the caller's thread; called on a thread that
runs an event loop, `anyio.run` refuses.
"""

from __future__ import annotations

import ssl

import anyio
import httpx

from app.platform.http import HttpAnswer, HttpFailed, HttpGet, HttpWhy

__all__ = ["HttpxHttp"]


def _tls() -> ssl.SSLContext:
    context = httpx.create_ssl_context(trust_env=False)
    context.keylog_filename = None  # type: ignore[assignment]  # None ends the log; typeshed says str
    return context


class HttpxHttp:
    """`Http` (the module's docstring); `transport` replaces the network in a test."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    def get(self, request: HttpGet) -> HttpAnswer:
        outcome: HttpAnswer | HttpWhy
        try:
            transport = self._transport or httpx.AsyncHTTPTransport(verify=_tls(), trust_env=False)
        except OSError:  # certifi's file cannot be read
            outcome = "unreachable"
        else:
            outcome = anyio.run(self._outcome, transport, request)
        if isinstance(outcome, HttpAnswer):
            return outcome
        raise HttpFailed(outcome)  # outside every `except`: the library's error names the address

    async def _outcome(self, transport: httpx.AsyncBaseTransport, request: HttpGet) -> HttpAnswer | HttpWhy:
        try:
            with anyio.fail_after(request.wait):
                return await self._send(transport, request)
        except (TimeoutError, httpx.TimeoutException):
            return "timed_out"
        except (httpx.ProtocolError, httpx.DecodingError):
            return "bad_answer"
        except (httpx.TransportError, OSError):
            return "unreachable"

    async def _send(self, transport: httpx.AsyncBaseTransport, request: HttpGet) -> HttpAnswer | HttpWhy:
        headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
        sent = httpx.Request("GET", request.url, headers=headers)
        async with transport:
            response = await transport.handle_async_request(sent)
            try:
                return await self._read(response, request.max_bytes)
            finally:
                await response.aclose()

    async def _read(self, response: httpx.Response, max_bytes: int) -> HttpAnswer | HttpWhy:
        if response.headers.get("content-encoding", "identity").strip().lower() != "identity":
            return "bad_answer"
        body = bytearray()
        async for chunk in response.aiter_raw():
            body.extend(chunk)
            if len(body) > max_bytes:
                return "too_large"
        return HttpAnswer(response.status_code, bytes(body))
