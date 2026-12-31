"""The outgoing HTTP port (S3008's brief: "What leaves the machine", "The caps"). A server on this computer or a
transport in memory answers; no test reaches another host."""

from __future__ import annotations

import socket
import ssl
import threading
from collections.abc import AsyncIterator, Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import override

import anyio
import httpx
import pytest

from app.platform.adapters.http import HttpxHttp
from app.platform.http import HttpAnswer, HttpFailed, HttpGet, HttpWhy

ASK = HttpGet("prices.example.test", ("mf", "a b/c"), (("q", "x&y=é"),))


class ToThisComputer(httpx.AsyncBaseTransport):
    """Sends a request as built to a server on this computer, plain: what the socket reads is what would be sent."""

    def __init__(self, port: int) -> None:
        self._port = port
        self._inner = httpx.AsyncHTTPTransport(trust_env=False)

    @override
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        assert request.url.scheme == "https"
        request.url = request.url.copy_with(scheme="http", host="127.0.0.1", port=self._port)
        return await self._inner.handle_async_request(request)

    @override
    async def aclose(self) -> None:
        await self._inner.aclose()


@contextmanager
def server(answer: bytes) -> Generator[tuple[HttpxHttp, list[bytes]]]:
    """One connection's worth of a server: keeps what it was sent, writes `answer`, closes."""
    seen: list[bytes] = []
    with socket.create_server(("127.0.0.1", 0)) as listening:
        listening.settimeout(30)

        def serve() -> None:
            connection, _ = listening.accept()
            with connection:
                connection.settimeout(30)
                data = b""
                while b"\r\n\r\n" not in data:
                    data += connection.recv(65536)
                seen.append(data)
                connection.sendall(answer)

        thread = threading.Thread(target=serve)
        thread.start()
        try:
            yield HttpxHttp(ToThisComputer(listening.getsockname()[1])), seen
        finally:
            thread.join(30)


def in_memory(handler: Callable[[httpx.Request], httpx.Response]) -> HttpxHttp:
    return HttpxHttp(httpx.MockTransport(handler))


def why(http: HttpxHttp, request: HttpGet = ASK) -> HttpWhy:
    with pytest.raises(HttpFailed) as failed:
        http.get(request)
    assert failed.value.__cause__ is None  # the library's error names the address: it never travels with ours
    assert failed.value.__context__ is None
    assert str(failed.value) == failed.value.why
    return failed.value.why


# -- what leaves this computer -----------------------------------------------------------------------------------------


def test_exactly_this_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    """The whole request, byte for byte: no `User-Agent`, cookie, referrer, key or anything from the environment."""
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    with server(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nSet-Cookie: id=1\r\n\r\n{}") as (http, seen):
        assert http.get(ASK) == HttpAnswer(200, b"{}")
    assert seen == [
        b"GET /mf/a%20b%2Fc?q=x%26y%3D%C3%A9 HTTP/1.1\r\n"
        b"Host: prices.example.test\r\n"
        b"Accept: application/json\r\n"
        b"Accept-Encoding: identity\r\n"
        b"\r\n"
    ]


@pytest.mark.parametrize("segment", ["", ".", ".."])
def test_a_segment_that_names_another_path_is_refused(segment: str) -> None:
    with pytest.raises(ValueError, match="path segment"):
        HttpGet("prices.example.test", ("mf", segment))


@pytest.mark.parametrize("status", [301, 302, 307])
def test_a_redirect_is_never_followed(status: int) -> None:
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(
            status, headers={"location": "https://elsewhere.example.test/"}, stream=httpx.ByteStream(b"")
        )

    assert in_memory(answer).get(ASK).status == status
    assert asked == [ASK.url]


def test_the_network_is_reached_with_the_certificate_check_on_and_no_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """No proxy, certificate file or key log from the environment (round 1, S-F4)."""
    monkeypatch.setenv("SSLKEYLOGFILE", str(tmp_path / "keys"))
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "none.pem"))
    made: list[dict[str, object]] = []

    def transport(**options: object) -> httpx.AsyncBaseTransport:
        made.append(options)
        return httpx.MockTransport(lambda _: httpx.Response(200, stream=httpx.ByteStream(b"{}")))

    monkeypatch.setattr(httpx, "AsyncHTTPTransport", transport)
    assert HttpxHttp().get(ASK).body == b"{}"
    (options,) = made
    context = options.pop("verify")
    assert options == {"trust_env": False}
    assert isinstance(context, ssl.SSLContext)
    assert (context.verify_mode, context.check_hostname) == (ssl.CERT_REQUIRED, True)
    assert context.get_ca_certs()
    assert context.keylog_filename is None


def test_a_certificate_list_that_cannot_be_read_is_no_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(**_: object) -> ssl.SSLContext:
        raise FileNotFoundError

    monkeypatch.setattr(httpx, "create_ssl_context", missing)
    assert why(HttpxHttp()) == "unreachable"


# -- the caps ----------------------------------------------------------------------------------------------------------


class Pieces(httpx.AsyncByteStream):
    def __init__(self, pieces: int, size: int, pause: float = 0.0) -> None:
        self.left, self._size, self._pause = pieces, size, pause

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        while self.left:
            self.left -= 1
            await anyio.sleep(self._pause)
            yield b"x" * self._size


def test_an_answer_at_the_byte_cap_is_read_and_one_past_it_is_refused() -> None:
    asked = HttpGet("prices.example.test", ("mf",), max_bytes=1000)
    assert len(in_memory(lambda _: httpx.Response(200, stream=Pieces(10, 100))).get(asked).body) == 1000
    assert why(in_memory(lambda _: httpx.Response(200, stream=Pieces(1001, 1))), asked) == "too_large"


def test_reading_stops_at_the_byte_cap() -> None:
    endless = Pieces(1_000_000, 100)
    asked = HttpGet("prices.example.test", ("mf",), max_bytes=1000)
    assert why(in_memory(lambda _: httpx.Response(200, stream=endless)), asked) == "too_large"
    assert endless.left == 1_000_000 - 11


def test_the_wait_is_one_deadline_not_one_per_byte() -> None:
    """A service that keeps sending a little is cut too: 1,000 pieces, each well within the wait, 100 s in all."""
    dripping = Pieces(1000, 1, pause=0.1)
    asked = HttpGet("prices.example.test", ("mf",), wait=1.0)
    assert why(in_memory(lambda _: httpx.Response(200, stream=dripping)), asked) == "timed_out"
    assert dripping.left > 0


@pytest.mark.parametrize("encoding", ["gzip", "br", "identity, gzip"])
def test_a_compressed_answer_is_refused(encoding: str) -> None:
    """Unpacked it has no bound; `identity` was asked for."""
    packed = in_memory(
        lambda _: httpx.Response(200, headers={"content-encoding": encoding}, stream=httpx.ByteStream(b"{}"))
    )
    assert why(packed) == "bad_answer"


def test_an_answer_that_says_it_is_not_compressed_is_read() -> None:
    plain = in_memory(
        lambda _: httpx.Response(200, headers={"content-encoding": " Identity "}, stream=httpx.ByteStream(b"{}"))
    )
    assert plain.get(ASK).body == b"{}"


# -- no whole answer ---------------------------------------------------------------------------------------------------


def test_a_service_nobody_can_reach() -> None:
    with socket.create_server(("127.0.0.1", 0)) as gone:
        port = gone.getsockname()[1]
    assert why(HttpxHttp(ToThisComputer(port))) == "unreachable"


@pytest.mark.parametrize(
    "answer",
    [b"", b"nonsense\r\n\r\n", b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\n{}"],
    ids=["none", "no-http", "cut"],
)
def test_an_answer_that_is_not_whole_is_refused(answer: bytes) -> None:
    with server(answer) as (http, _):
        assert why(http) == "bad_answer"


def test_it_refuses_to_run_on_an_event_loop() -> None:
    """EP-25: it blocks its thread."""

    async def on_the_loop() -> None:
        HttpxHttp(httpx.MockTransport(lambda _: httpx.Response(200))).get(ASK)

    with pytest.raises(RuntimeError):
        anyio.run(on_the_loop)
