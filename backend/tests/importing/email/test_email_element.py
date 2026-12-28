"""The `email` element of the import key, frozen by test vectors (A-email-import B.4 `keys.py`, T6; ADR-0026 amendment
of 2026-12-17, item 1; INV-21: a stored element is read forever, so a change of these bytes is a `v2`, never an edit).

The definition (ADR-0026, with the exact bytes S1512 fixed in its note of 2026-12-27):
- with a Message-ID: `v1:email:` and the first 32 hex digits of SHA-256 over `mid:` and the Message-ID's bytes, the
  header's value unfolded (CR and LF removed), surrounding spaces and tabs stripped, one pair of enclosing angle
  brackets removed;
- with none (or an empty one): `v1:emailh:` (its own kind since the note of 2026-12-28: a hash Finzytrack makes, never a
  bank-given id) and the first 32 hex digits of SHA-256 over `raw:`, the raw `From` value, LF, the raw `Date:` value
  (each unfolded and stripped as above; empty when missing), LF, and the lowercase hex SHA-256 of the raw body bytes
  (everything after the header block's first empty line), never the extracted text.
The header block ends at its first empty line; a header's name is matched without regard to case; the first field of
a name counts.

Every expected value below was computed outside the code, with `printf '<bytes>' | shasum -a 256` (journal S1512,
Hand-off), never by running `keys.py`."""

from __future__ import annotations

import re

import pytest

from app.domain.match import BANK_KINDS, element_kind
from app.importing.email.core.keys import email_element, email_element_of_message_id
from tests.importing.email.messages import ALERT_DATE, ALERT_FROM, CRLF, alert_headers, message

pytestmark = [pytest.mark.cap("CAP-IMP-EMAIL")]

V1 = "v1:email:fb41ee6f8312bafd1ed62876c398a8d1"
"""`mid:20261213094107.ABC123@mail.example.test`."""
V3 = "v1:email:7aec91a9e5dbd5872842ddc5d0b94e6a"
"""`mid:abc@example.test`."""
V5 = "v1:emailh:3a0e8f5bc8d3e27176259534e44e0fec"
"""`raw:Example Bank Alerts <alerts@example.test>\\nSun, 13 Dec 2026 09:41:07 +0530\\n` + sha256(b"hello\\r\\n")."""
V5_OTHER_BODY = "v1:emailh:cb6a3bd9e820b12de22d8290d4505572"
"""As V5 with the body `hello\\r\\n!`."""
V6 = "v1:emailh:8661bbfcfd3655b1b94aedae0b474576"
"""`raw:\\n\\n` + sha256(b"")."""
V9 = "v1:email:358795d5f7b582fe559fabfcc71dd308"
"""`mid:café@example.test`, the é as its UTF-8 bytes."""


def test_the_element_of_a_message_id_is_frozen() -> None:
    assert email_element(message(alert_headers(), b"hello" + CRLF)) == V1


def test_the_element_has_the_frozen_form() -> None:
    assert re.fullmatch(r"v1:email:[0-9a-f]{32}", email_element(message(alert_headers(), b"x")))
    assert re.fullmatch(r"v1:emailh:[0-9a-f]{32}", email_element(b"From: a@example.test\r\n\r\nx"))


def test_the_fallback_is_never_the_message_id_kind() -> None:
    """Note of 2026-12-28: an element Finzytrack makes from the content is its own kind, so the matcher never reads it
    as an id the sender gave (S1510's `BANK_KINDS` holds `email`, never `emailh`)."""
    assert email_element(b"From: a@example.test\r\n\r\nx").startswith("v1:emailh:")
    assert email_element(b"Message-ID: <>\r\n\r\nx").startswith("v1:emailh:")


def test_the_matcher_reads_the_message_id_kind_as_the_banks_and_the_fallback_as_not() -> None:
    """The merge with S1510 (2026-12-28): `match.BANK_KINDS` holds `email` and never `emailh`, so a fallback element
    never makes a line identical ("Same bank ID"; the owner's S1512 Q8, "Approve 'emailh' (Rec.)", and S1510's "Bank
    IDs only (Rec.)")."""
    assert "emailh" not in BANK_KINDS
    assert element_kind(email_element(b"From: a@example.test\r\n\r\nx")) == "emailh"
    assert element_kind(email_element_of_message_id(b"<a@b>")) == "email"
    assert "email" in BANK_KINDS


@pytest.mark.parametrize(
    "header",
    [
        pytest.param(b"Message-ID: <abc@example.test>\r\n", id="plain"),
        pytest.param(b"message-id: <abc@example.test>\r\n", id="lower-case-name"),
        pytest.param(b"Message-Id: abc@example.test\r\n", id="no-brackets"),
        pytest.param(b"Message-ID:\r\n  <abc@example.test>  \r\n", id="folded-and-spaced"),
        pytest.param(b"Message-ID:\t<abc@example.test>\t\r\n", id="tabs"),
        pytest.param(b"Message-ID:\r\n\t<abc@example.test>\r\n", id="folded-with-a-tab"),
        pytest.param(b"Message-ID: <abc@example.test>\n", id="lf-line-ends"),
    ],
)
def test_the_message_ids_spelling_does_not_change_the_element(header: bytes) -> None:
    data = b"From: a@example.test\r\n" + header + b"Subject: s\r\n\r\nbody"
    assert email_element(data) == V3


def test_the_body_and_other_headers_do_not_change_a_message_id_element() -> None:
    a = b"From: a@example.test\r\nMessage-ID: <abc@example.test>\r\n\r\none body"
    b = b"From: b@example.test\r\nDate: x\r\nMessage-ID: <abc@example.test>\r\n\r\nanother body"
    assert email_element(a) == email_element(b) == V3


def test_the_first_message_id_counts() -> None:
    data = b"Message-ID: <abc@example.test>\r\nMessage-ID: <other@example.test>\r\n\r\nx"
    assert email_element(data) == V3


def test_a_message_id_is_hashed_as_its_bytes() -> None:
    assert email_element("Message-ID: <café@example.test>\r\n\r\nx".encode()) == V9


def test_the_element_of_a_stored_message_id_is_the_same() -> None:
    """BL-1530: a v0.2.x `external_id` of type `EMAIL_MESSAGE_ID` (the Message-ID as v0.3 kept it) hashes the same."""
    assert email_element_of_message_id(b"<abc@example.test>") == V3
    assert email_element_of_message_id(b"  abc@example.test ") == V3


def test_without_a_message_id_the_raw_from_date_and_body_decide() -> None:
    head = [(b"From", ALERT_FROM), (b"Subject", b"s"), (b"Date", ALERT_DATE)]
    assert email_element(message(head, b"hello\r\n")) == V5


def test_the_fallback_reads_folded_from_and_date_unfolded() -> None:
    data = (
        b"From: Example Bank Alerts\r\n <alerts@example.test>\r\nDate:  Sun, 13 Dec 2026 09:41:07 +0530 \r\n"
        b"\r\nhello\r\n"
    )
    assert email_element(data) == V5


@pytest.mark.parametrize(
    "mid",
    [pytest.param(b"Message-ID: <>\r\n", id="brackets-only"), pytest.param(b"Message-ID:   \r\n", id="blank")],
)
def test_an_empty_message_id_falls_back(mid: bytes) -> None:
    data = b"From: " + ALERT_FROM + b"\r\n" + mid + b"Date: " + ALERT_DATE + b"\r\n\r\nhello\r\n"
    assert email_element(data) == V5


def test_with_no_headers_and_no_body_the_fallback_is_frozen() -> None:
    assert email_element(b"\r\n") == V6
    assert email_element(b"") == V6


# --- must not pass: what must change the element -----------------------------------------------------------------


def test_another_body_byte_changes_the_fallback() -> None:
    head = [(b"From", ALERT_FROM), (b"Date", ALERT_DATE)]
    assert email_element(message(head, b"hello\r\n!")) == V5_OTHER_BODY != V5


def test_another_message_id_changes_the_element() -> None:
    assert email_element(b"Message-ID: <abd@example.test>\r\n\r\nx") != V3


def test_a_message_id_in_the_body_is_not_a_header() -> None:
    data = b"From: " + ALERT_FROM + b"\r\nDate: " + ALERT_DATE + b"\r\n\r\nMessage-ID: <abc@example.test>\r\n"
    assert email_element(data) != V3


def test_a_header_named_like_message_id_is_not_it() -> None:
    assert email_element(b"X-Message-ID: <abc@example.test>\r\n\r\nx") != V3
    assert email_element(b"Message-ID : <abc@example.test>\r\n\r\nx") != V3
