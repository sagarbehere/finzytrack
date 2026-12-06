"""What binds each signature of the agents' exchange to this exchange (S0248 round 2, the verifier's V2-1;
`app.mcp.signing`; the owner, 2026-12-06: "Signed exchange now (Recommended)").

Spec: the module's docstring: the call is signed "with both nonces" and its challenge "is used up at once: replay of a
call is refused"; the answer is signed over "both nonces and its bytes", so "an old answer cannot be played back"; the
proof shows the peer holds the token for this hello. Each signature here is checked against one made for another nonce,
challenge, body or answer (EP-29). The first test is the verifier's proposed test, adopted: a replayed hello earns a
fresh challenge, so only the call's signature over the challenge refuses the replayed call.
"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.mcp.signing import (
    CHALLENGE_HEADER,
    PROOF_HEADER,
    answer_signature,
    call_headers,
    call_signature,
    check_proof,
    hello_headers,
    hello_signature,
    new_nonce,
    open_answer,
    proof_signature,
    signed_answer,
)
from app.workspaces.access import Unknown
from tests.api.support import AGENT_TOKEN, PORT, FakeContainer, FixedAccess, create_app

KEY = AGENT_TOKEN.encode()
OTHER_KEY = b"another-agent-token-" + b"9" * 30
PING = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode()


@pytest.mark.cap("CAP-MCP-SERVER")
def test_a_captured_call_replayed_with_a_fresh_challenge_from_its_replayed_hello_is_refused() -> None:
    """An eavesdropper keeps one hello (b, its signature) and one call (b, c, signature, body). The hello's signature
    covers b only, so replaying the hello earns a fresh challenge c2 for b. The call's signature covers c, so the old
    signature with c2 is refused."""
    container = FakeContainer(FixedAccess(Unknown()), agents=True)
    app = create_app(lambda: container, routers=())

    async def go() -> int:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=f"http://127.0.0.1:{PORT}") as c:
            nonce = new_nonce()
            hello = hello_headers(KEY, nonce)
            h1 = await c.post("/mcp", content=b"", headers=hello)
            c1 = check_proof(KEY, nonce, h1.headers.get(CHALLENGE_HEADER), h1.headers.get(PROOF_HEADER))
            assert c1 is not None
            captured = call_headers(KEY, nonce, c1, PING)
            first = await c.post("/mcp", content=PING, headers=captured)
            assert first.status_code == 200
            h2 = await c.post("/mcp", content=b"", headers=hello)  # the replayed hello is answered
            assert h2.status_code == 200
            replay = {**captured, CHALLENGE_HEADER: h2.headers[CHALLENGE_HEADER]}
            again = await c.post("/mcp", content=PING, headers=replay)
            return again.status_code

    assert asyncio.run(go()) == 403


def test_an_answer_signed_for_another_exchange_does_not_open() -> None:
    answer = b'{"jsonrpc":"2.0","id":1,"result":{}}'
    b1, c1, b2, c2 = new_nonce(), new_nonce(), new_nonce(), new_nonce()
    old = signed_answer(KEY, b1, c1, answer)
    assert open_answer(KEY, b1, c1, old) == answer
    assert open_answer(KEY, b2, c1, old) is None
    assert open_answer(KEY, b1, c2, old) is None
    assert open_answer(OTHER_KEY, b1, c1, old) is None
    assert open_answer(KEY, b1, c1, old.replace(b'"result":{}', b'"result":{"x":1}')) is None


def test_a_proof_is_bound_to_its_nonce_its_challenge_and_the_token() -> None:
    b1, c1, b2, c2 = new_nonce(), new_nonce(), new_nonce(), new_nonce()
    proof = proof_signature(KEY, b1, c1)
    assert check_proof(KEY, b1, c1, proof) == c1
    assert check_proof(KEY, b1, c2, proof) is None  # a stranger cannot reuse a proof with a challenge of its own
    assert check_proof(KEY, b2, c1, proof) is None
    assert check_proof(OTHER_KEY, b1, c1, proof) is None
    assert check_proof(KEY, b1, c1, None) is None
    assert check_proof(KEY, b1, None, proof) is None


def test_a_call_signature_is_bound_to_both_nonces_the_body_and_the_token() -> None:
    b1, c1, b2, c2 = new_nonce(), new_nonce(), new_nonce(), new_nonce()
    signed = call_signature(KEY, b1, c1, PING)
    assert signed != call_signature(KEY, b1, c2, PING)
    assert signed != call_signature(KEY, b2, c1, PING)
    assert signed != call_signature(KEY, b1, c1, PING + b" ")
    assert signed != call_signature(OTHER_KEY, b1, c1, PING)


def test_each_step_signs_under_its_own_label() -> None:
    """A signature of one step is never another step's (a hello's is no proof, a proof no call, a call no answer)."""
    b, c = new_nonce(), new_nonce()
    made = {
        hello_signature(KEY, b),
        proof_signature(KEY, b, c),
        call_signature(KEY, b, c, b""),
        answer_signature(KEY, b, c, b""),
    }
    assert len(made) == 4
