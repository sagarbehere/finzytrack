"""`Page[T]` and the opaque cursor (S0228; `design/specs/shared-layer.md` §5 "Paging").

Spec: §5 ("The cursor is opaque. It carries (op name, digest of the filters and sort, generation, last keys, last id).
A cursor reused with other filters or another op answers `CURSOR_MISMATCH`. A cursor from another generation answers
`CURSOR_STALE` (retryable: start again)"); `app.ops.paging`'s docstring (any text that is not one of ours is
`CURSOR_MISMATCH`; no float inside). The two codes are triggered through the API by a test operation that pages
(`@pytest.mark.error_code`; no product operation pages before S-Q). Each refusal sits beside the cursor that must pass.
"""

from __future__ import annotations

import base64
import json
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import BaseModel, ConfigDict

from app.domain.errors import DomainError
from app.ops.context import OpContext
from app.ops.op import query
from app.ops.paging import MAX_CURSOR_CHARS, Cursor, Page, PageInput, decode_cursor, encode_cursor, filters_digest
from app.ops.registry import Registry
from app.platform.errors import ErrorCode
from app.workspaces.access import Open, WorkspaceKey
from app.workspaces.containers import GenerationFloors, WorkspaceContainer
from tests.api.support import FakeContainer, FixedAccess, body, client, create_app
from tests.ops.test_dispatcher import Everyone

DIGEST = filters_digest({"account": "Assets:Bank", "sort": "date"})
CURSOR = Cursor("transactions.list", DIGEST, 7, ("2026-12-03", 12), 345)


def code(text: str, *, op: str = "transactions.list", filters: str = DIGEST, generation: int = 7) -> str:
    with pytest.raises(DomainError) as e:
        decode_cursor(text, op=op, filters=filters, generation=generation)
    return e.value.code


def test_a_cursor_reads_back_as_itself() -> None:
    assert decode_cursor(encode_cursor(CURSOR), op="transactions.list", filters=DIGEST, generation=7) == CURSOR


@given(
    keys=st.lists(st.one_of(st.none(), st.integers(-(2**63), 2**63 - 1), st.text(max_size=30)), max_size=4),
    last=st.one_of(st.integers(0, 2**63 - 1), st.text(min_size=1, max_size=30)),
    generation=st.integers(1, 999_999_999_999),
)
def test_any_cursor_of_ours_reads_back(keys: list[Any], last: int | str, generation: int) -> None:
    cursor = Cursor("a.b", DIGEST, generation, tuple(keys), last)
    text = encode_cursor(cursor)
    assert text.isascii()
    assert decode_cursor(text, op="a.b", filters=DIGEST, generation=generation) == cursor


def test_the_filters_digest_ignores_their_order_and_sees_every_value() -> None:
    assert filters_digest({"a": 1, "b": "x"}) == filters_digest({"b": "x", "a": 1})
    assert filters_digest({"a": 1, "b": "x"}) != filters_digest({"a": 1, "b": "y"})
    assert filters_digest({"a": 1}) != filters_digest({"a": 1, "b": None})


def test_a_cursor_of_another_operation_is_a_mismatch() -> None:
    assert code(encode_cursor(CURSOR), op="accounts.list") == ErrorCode.CURSOR_MISMATCH


def test_a_cursor_of_other_filters_is_a_mismatch() -> None:
    assert code(encode_cursor(CURSOR), filters=filters_digest({"account": "Assets:Cash"})) == ErrorCode.CURSOR_MISMATCH


def test_a_cursor_of_another_generation_is_stale() -> None:
    assert code(encode_cursor(CURSOR), generation=8) == ErrorCode.CURSOR_STALE
    assert code(encode_cursor(CURSOR), generation=6) == ErrorCode.CURSOR_STALE


def b64(value: list[Any] | dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not a cursor!",
        "é",
        encode_cursor(CURSOR)[:-3],
        encode_cursor(CURSOR) + "AAAA",
        "A" * (MAX_CURSOR_CHARS + 1),
        b64([2, "transactions.list", DIGEST, 7, [], 1]),  # another format
        b64([1, "transactions.list", DIGEST, 7, []]),  # too short
        b64([1, "transactions.list", DIGEST, "7", [], 1]),  # generation as text
        b64([1, "transactions.list", DIGEST, True, [], 1]),  # a boolean is no number
        b64([1, "transactions.list", DIGEST, 7, [1.5], 1]),  # a float key (money is text)
        b64([1, "transactions.list", DIGEST, 7, [{"x": 1}], 1]),  # a structured key
        b64([1, "transactions.list", DIGEST, 7, [], None]),  # no last id
        b64({"op": "transactions.list"}),
        base64.urlsafe_b64encode(b"\xff\xfe").decode(),
        # S0228 verifier V2: characters outside base64url, which a lenient decoder drops
        encode_cursor(CURSOR)[:5] + "!!*$" + encode_cursor(CURSOR)[5:],
        # four spaces keep the length's padding, so a lenient decoder drops them and reads the cursor (S0228 R2 F4;
        # `+` and `/` are `test_V2_a_cursor_spelled_in_standard_base64_is_not_ours`'s)
        encode_cursor(CURSOR)[:5] + "    " + encode_cursor(CURSOR)[5:],
        encode_cursor(CURSOR)[:5] + "\n\t\n\t" + encode_cursor(CURSOR)[5:],
        encode_cursor(CURSOR) + "==",
    ],
)
def test_a_text_that_is_not_one_of_our_cursors_is_a_mismatch(text: str) -> None:
    assert code(text) == ErrorCode.CURSOR_MISMATCH


def test_page_input_bounds() -> None:
    assert PageInput().limit == 100
    assert PageInput(limit=1000).limit == 1000
    for bad in (0, 1001):
        with pytest.raises(ValueError, match="limit"):
            PageInput(limit=bad)


# -- through the API ---------------------------------------------------------------------------------------------------

K = WorkspaceKey("000000000000000a")


class Row(BaseModel, frozen=True):
    n: int


class Listing(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    cursor: str | None = None


def first_page(ctx: OpContext, inp: Listing) -> Page[Row]:
    if inp.cursor is not None:
        decode_cursor(inp.cursor, op="test.list", filters=DIGEST, generation=7)
    return Page[Row](items=[Row(n=1)], next_cursor=encode_cursor(Cursor("test.list", DIGEST, 7, (), 1)), total=None)


TEST_LIST = query(
    name="test.list",
    version=1,
    scope="ledger",
    summary="A test list that pages.",
    input=Listing,
    output=Page[Row],
    errors=(ErrorCode.CURSOR_STALE, ErrorCode.CURSOR_MISMATCH),
    run=first_page,
)


def api() -> Any:
    container = FakeContainer(FixedAccess(Open(K)))
    container.containers[K] = WorkspaceContainer(K, "/unused", GenerationFloors(Everyone()))  # the run reads nothing
    return client(create_app(lambda: container, ops=Registry((TEST_LIST,))), raise_app_exceptions=False)


def test_a_page_and_its_next_cursor_through_the_api() -> None:
    c = api()
    first = body(c.get(f"/api/w/{K}/ops/test.list"))
    assert first["data"]["items"] == [{"n": 1}]
    assert first["data"]["total"] is None
    r = c.get(f"/api/w/{K}/ops/test.list", params={"cursor": first["data"]["next_cursor"]})
    assert r.status_code == 200, r.text


@pytest.mark.error_code("CURSOR_STALE")
def test_a_stale_cursor_through_the_api_is_retryable() -> None:
    stale = encode_cursor(Cursor("test.list", DIGEST, 6, (), 1))
    r = api().get(f"/api/w/{K}/ops/test.list", params={"cursor": stale})
    assert r.status_code == 409
    error = body(r)["error"]
    assert (error["code"], error["retryable"]) == ("CURSOR_STALE", True)


@pytest.mark.error_code("CURSOR_MISMATCH")
def test_a_cursor_of_another_list_through_the_api_is_a_mismatch() -> None:
    other = encode_cursor(Cursor("other.list", DIGEST, 7, (), 1))
    r = api().get(f"/api/w/{K}/ops/test.list", params={"cursor": other})
    assert r.status_code == 422
    error = body(r)["error"]
    assert (error["code"], error["retryable"]) == ("CURSOR_MISMATCH", False)


def test_V2_a_cursor_spelled_in_standard_base64_is_not_ours() -> None:
    """S0228 verifier V2: the same bytes spelled with `+` and `/` (standard base64) decode under a lenient reader;
    ours reads base64url only."""
    cursor = next(
        c
        for c in (Cursor("transactions.list", DIGEST, 7, (), "?~>" * n) for n in range(1, 50))
        if any(ch in encode_cursor(c) for ch in "-_")
    )
    text = encode_cursor(cursor)
    assert decode_cursor(text, op="transactions.list", filters=DIGEST, generation=7) == cursor
    assert code(text.translate(str.maketrans("-_", "+/")), generation=7) == ErrorCode.CURSOR_MISMATCH
