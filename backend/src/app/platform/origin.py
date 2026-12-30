"""The origin of an AI provider's address: where the key and the request headers may go (ADR-0021 amendment of
2026-12-19; L-assistant §A.3.1 "Where it may send", "The key and headers belong to their address", §B.7, T14;
S1508).

An **origin** is a scheme, a host and a port (`https://api.example.net` is `("https", "api.example.net", 443)`). The
key and each request header are saved with the origin of the address they were given for (`app.env`,
`app.platform.secrets`) and sent only there: the `Llm` adapter's request guard sends every request of a call to one
origin and asks for that origin's credentials (`app.platform.llm.KeySource`).

**`origin_of(address)`**, the address's origin when the address may be used, else None. It is strict, so what it
accepts the adapter's own parser (`httpx2.URL`) reads the same way; the adapter refuses an address on which the two
disagree (`app.platform.adapters.llm.check_address`), so the origin a key is saved under is the origin its requests
go to. Accepted: printable ASCII with no space or backslash, at most `MAX_ADDRESS` characters; scheme `https`, or
`http` to this computer only (`localhost` or a loopback IP literal; owner, draft 3 Q1: "A"); a host of letters,
digits, `.`, `-` (an IDN host is written in its `xn--` form), or an IP literal (IPv6 in brackets, no zone); an
optional port 1-65535; an optional path; no user or password, no query, no fragment. The scheme is read in any case.
The host is lower-cased and nothing else: **a host ending in a dot is refused** (round 1, RT1: `127.0.0.1.` is no IP
literal to the system's resolver but a name it looks up, so a host is judged, loopback included, exactly as the
connection will use it); the port defaults by the scheme.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Final, Literal
from urllib.parse import urlsplit

__all__ = ["MAX_ADDRESS", "MAX_HOST", "Origin", "loopback", "origin", "origin_of"]

MAX_ADDRESS: Final = 2048
MAX_HOST: Final = 253
_NAME: Final = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*")
_PRINTABLE: Final = re.compile(r"[\x21-\x7e]+")
_HOST_PORT: Final = re.compile(r"([^:]*)(:[0-9]*)?")
_PATH_CHARS: Final = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._~!$&'()*+,;=:@%-/")

type Scheme = Literal["https", "http"]


@dataclass(frozen=True, slots=True, order=True)
class Origin:
    """A scheme, a host (lower case, its normal form) and a port; made only through `origin_of` or `origin`."""

    scheme: Scheme
    host: str
    port: int

    def label(self) -> str:
        """The host as the user reads it ("keep them for api.example.net?"), with its port when not the scheme's."""
        default = 443 if self.scheme == "https" else 80
        host = f"[{self.host}]" if ":" in self.host else self.host
        return host if self.port == default else f"{host}:{self.port}"


def loopback(host: str) -> bool:
    """This computer: `localhost`, or a loopback IP literal (`127.0.0.1`, `::1`)."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _host(host: str) -> str | None:
    """The host's normal form, or None: a DNS name of ASCII labels, or an IP literal (no IPv6 zone)."""
    host = host.lower()  # S1508 round 1 (RT1): no trailing dot is taken off; a host ending in one is refused
    if not 1 <= len(host) <= MAX_HOST:
        return None
    if ":" in host:
        try:
            return str(ipaddress.IPv6Address(host))
        except ValueError:
            return None
    return host if _NAME.fullmatch(host) else None


def origin(scheme: str, host: str, port: int) -> Origin | None:
    """The origin of these parts when it may be used (the module's docstring), else None. The port is given."""
    normal = _host(host)
    if normal is None or scheme not in ("https", "http"):
        return None
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:  # pyright: ignore[reportUnnecessaryIsInstance]
        return None
    if scheme == "http" and not loopback(normal):
        return None
    return Origin("https" if scheme == "https" else "http", normal, port)


def origin_of(address: str) -> Origin | None:
    """The address's origin when the address may be used (the module's docstring), else None."""
    if not 1 <= len(address) <= MAX_ADDRESS or not _PRINTABLE.fullmatch(address) or "\\" in address:
        return None
    try:
        parts = urlsplit(address)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("https", "http") or address[: len(parts.scheme) + 3].lower() != parts.scheme + "://":
        return None
    if "@" in parts.netloc or parts.query or parts.fragment or "?" in address or "#" in address:
        return None
    if parts.path and (not parts.path.startswith("/") or not set(parts.path) <= _PATH_CHARS):
        return None
    raw = parts.netloc
    if raw.startswith("["):
        end = raw.find("]")
        if end < 0 or "%" in raw[:end]:
            return None
        host = raw[1:end]
        if ":" not in host:  # a bracketed name or IPv4 is no IPv6 literal
            return None
    else:
        found = _HOST_PORT.fullmatch(raw)
        if found is None:
            return None
        host = found.group(1)
    if parts.hostname is None or _host(host) != _host(parts.hostname):
        return None
    default = 443 if parts.scheme == "https" else 80
    return origin(parts.scheme, host, default if port is None else port)
