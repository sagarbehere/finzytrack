"""The origin of an AI provider's address (S1508; `app.platform.origin`; ADR-0021 amendment of 2026-12-19; L-assistant
§A.3.1 "Where it may send", T14).

Spec: the key and request headers are saved with the origin (scheme, host, port) of the address they were given for
and sent only there. An address is usable only over https, or plain http to this computer; never with a user or
password, a query or a fragment. The origin the key is saved under must be the one the adapter's guard sends to, so
the adapter refuses any address on which its own parser and `origin_of` disagree.
"""

from __future__ import annotations

import pytest

from app.platform.adapters.llm import check_address
from app.platform.origin import Origin, origin, origin_of

pytestmark = [pytest.mark.cap("CAP-AI-PROVIDERS")]


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("https://api.anthropic.com", Origin("https", "api.anthropic.com", 443)),
        ("https://API.Example.NET/v1", Origin("https", "api.example.net", 443)),
        ("HTTPS://api.example.net/v1", Origin("https", "api.example.net", 443)),  # round 1 (F-8): a scheme in any case
        ("https://api.example.net:8443/v1/", Origin("https", "api.example.net", 8443)),
        ("http://127.0.0.1:1234/v1", Origin("http", "127.0.0.1", 1234)),
        ("http://localhost:11434/v1", Origin("http", "localhost", 11434)),
        ("http://[::1]:8080/v1", Origin("http", "::1", 8080)),
        ("https://[2001:db8::1]/v1", Origin("https", "2001:db8::1", 443)),
        ("https://xn--bcher-kva.example/v1", Origin("https", "xn--bcher-kva.example", 443)),
    ],
)
def test_a_usable_address_has_its_origin(address: str, expected: Origin) -> None:
    assert origin_of(address) == expected
    assert check_address(address) == expected  # the guard reads the same origin


@pytest.mark.parametrize(
    "address",
    [
        "http://api.example.net/v1",  # plain http to another computer
        "http://192.168.1.20:1234/v1",
        "http://127.0.0.1.example.test/v1",
        "http://localhost.example.test/v1",
        "ftp://api.example.net",
        "https://user:pw@api.example.net/v1",  # privacy-scan: allow secret-entropy (invented)
        "https://@api.example.net/v1",
        "https://api.example.net/v1?key=x",
        "https://api.example.net/v1#x",
        "https://api.example.net:0/v1",
        "https://api.example.net:99999/v1",
        "https://api.example.net:x/v1",
        "https://api example.net/v1",
        "https://api.example.net\\@evil.example/v1",
        "https://bücher.example/v1",
        "https://[fe80::1%25en0]/v1",
        "https://[127.0.0.1]/v1",
        "https:///v1",
        "https:api.example.net",
        "//api.example.net/v1",
        "api.example.net",
        "",
        pytest.param("https://" + "a" * 2050, id="https-host-of-2050-chars"),
        "https://-bad.example/v1",
        "https://a..b.example/v1",
        # round 1 (RT1): a host ending in a dot is a name the resolver looks up, never this computer's literal
        "http://127.0.0.1.:1234/v1",
        "http://localhost.:1234/v1",
        "https://api.example.net./v1",
    ],
)
def test_an_unusable_address_has_no_origin(address: str) -> None:
    assert origin_of(address) is None
    assert check_address(address) is None


@pytest.mark.parametrize(
    "address",
    [
        "https://127.1/v1",  # one parser may read it as 127.0.0.1, the other as a name: refused unless both agree
        "https://0x7f.0.0.1/v1",
        "https://api.example.net:0443/v1",
        "https://api.example.net:/v1",
        "HTTPS://api.example.net/v1",
        "https://api.example.net/v1/%2e%2e/",
        "https://api.example.net/a b",
        "http://LOCALHOST:1234/v1",
    ],
)
def test_the_guard_never_reads_another_origin_than_the_one_saved(address: str) -> None:
    """Whatever each parser makes of an odd address, the adapter takes it only when both read the same origin."""
    saved, guard = origin_of(address), check_address(address)
    assert guard is None or guard == saved


def test_origin_parts_are_held_to_their_normal_form() -> None:
    assert origin("https", "API.example.net", 443) == Origin("https", "api.example.net", 443)
    assert origin("https", "api.example.net.", 443) is None  # round 1 (RT1): a trailing dot is never taken off
    assert origin("http", "127.0.0.1.", 80) is None
    assert origin("http", "api.example.net", 80) is None
    assert origin("https", "api.example.net", 0) is None
    assert origin("https", "api.example.net", True) is None
    assert origin("wss", "api.example.net", 443) is None
    assert origin("https", "", 443) is None


def test_an_origins_label_is_its_host_and_its_port_when_not_the_schemes() -> None:
    assert Origin("https", "api.example.net", 443).label() == "api.example.net"
    assert Origin("https", "api.example.net", 8443).label() == "api.example.net:8443"
    assert Origin("http", "::1", 8080).label() == "[::1]:8080"
