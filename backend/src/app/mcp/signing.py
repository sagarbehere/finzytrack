"""The agents' signed exchange: how the MCP bridge and the app prove to each other that they hold the agent token,
without ever sending it (S0248 round 1; the owner, 2026-12-06, in session: "Signed exchange now (Recommended)";
ADR-0040's note of that date; `design/specs/shared-layer.md` §4.2).

Why: the bridge finds the app through its run file. A run file left by an app that ended hard names a port and a
pid; if the pid is reused and another program listens on that port, a bridge that sent the token and the request
would hand both to that program and pass its answer to the agent. So the token never leaves either side: each side
signs with it (HMAC-SHA256), and nothing is sent to a peer until it has proved that it holds the token.

**One exchange, two requests on one connection to `POST /mcp`:**
1. **Hello.** The bridge sends `X-FT-Agent-Step: hello`, a fresh nonce `b` (32 random bytes, base64url) and
   `hello_signature(token, b)`, with an empty body. The app (the caller gate, `app.api.callers`) checks the
   signature, issues a fresh nonce `c` of its own (the challenge, kept in `Challenges`, bound to `b`), and answers
   at once, with no work: `X-FT-Agent-Challenge: c` and `X-FT-Agent-Proof: proof_signature(token, b, c)`. The bridge
   checks the proof (`check_proof`); a peer without the token cannot make it, and the bridge then sends it nothing
   more. **What a stranger on the port sees:** the header names, the nonce `b` and the hello signature, which is an
   HMAC of a random nonce: it does not reveal the token, and it is good for nothing but asking the app for a
   challenge. No request body, no client name and no token reach it.
2. **Call.** On the same connection the bridge sends `X-FT-Agent-Step: call`, `b`, `c`, the body, and
   `call_signature(token, b, c, body)`. The gate admits it only if `c` is a challenge it issued for `b` and has not
   used yet (it is used up at once, from the headers, before any byte of the body is read, S0260: **replay** of a
   call is refused, since its challenge exists once; no clock is needed; a caller without the token makes the app
   read no body) and the signature matches. The app's answer is streamed: a space every `HEARTBEAT` seconds while the
   work runs (JSON whitespace), then the answer's bytes, a line break and `answer_signature(token, b, c, answer)`.
   The bridge passes the answer to the agent only when that signature matches (`open_answer`); `b` and `c` are fresh
   for this call, so an old answer cannot be played back.

**The AI app's key** (S0331, BL-0518 K1b; `design/specs/verticals/S-K-ai-app-keys.md` §4.1; the technical review's
T11): the call, and only the call, carries `X-FT-Agent-Key` (`KEY_HEADER`) when the bridge holds a key, outside the
signature, which stays `ft-mcp-call-1`. It goes only to a peer that proved it holds the token, on the connection that
proof came over, to the loopback port the run file names; a relay that could change headers on that connection is
ruled out already (shared-layer §4.2). The app reads it only after the call's signature holds.

Every comparison is `hmac.compare_digest`. The token is in no header, no body and no log line (INV-23).

**What bounds a wait** (the owner's rule: no fixed time budget on work): the hello is answered by the gate at once,
without work, so the bridge waits for the whole hello phase at most `SILENCE` (one deadline, however a peer paces
its bytes: `app.mcp.bridge.HELLO_DEADLINE`, S0260); after it, the bridge gives up only on a peer that has been
silent for `SILENCE` (three heartbeats), however long the work itself takes. Both bound a silent or hung peer, never
the app's work.

**Challenges** are bounded (`Challenges.MOST`, INV-10): issuing one past the bound drops the oldest, whose call is
then refused (the bridge answers "did not answer, try again"). Only a peer that signed its hello can make the app
issue one, so a program without the token cannot crowd them out.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
from collections import OrderedDict
from collections.abc import Callable
from typing import Final

__all__ = [
    "CHALLENGE_HEADER",
    "HEARTBEAT",
    "KEY_HEADER",
    "NONCE_HEADER",
    "PROOF_HEADER",
    "SIGNATURE_HEADER",
    "SILENCE",
    "STEP_HEADER",
    "Challenges",
    "answer_signature",
    "call_headers",
    "call_signature",
    "check_proof",
    "hello_headers",
    "hello_signature",
    "new_nonce",
    "open_answer",
    "proof_signature",
    "signed_answer",
    "valid_nonce",
]

STEP_HEADER: Final = "X-FT-Agent-Step"
NONCE_HEADER: Final = "X-FT-Agent-Nonce"
CHALLENGE_HEADER: Final = "X-FT-Agent-Challenge"
SIGNATURE_HEADER: Final = "X-FT-Agent-Signature"
PROOF_HEADER: Final = "X-FT-Agent-Proof"
KEY_HEADER: Final = "X-FT-Agent-Key"
"""The AI app's key, on a call only, unsigned (S0331; the module's docstring)."""

HEARTBEAT: Final = 5.0
"""Seconds between the app's keep-alive spaces while a call's work runs."""
SILENCE: Final = 3 * HEARTBEAT
"""The bridge gives up on a peer that sent nothing for this long (three missed heartbeats)."""

_NONCE = re.compile(r"[A-Za-z0-9_-]{43}")
_SIGNATURE = re.compile(r"[0-9a-f]{64}")


def new_nonce() -> str:
    """32 random bytes in base64url (43 characters)."""
    return secrets.token_urlsafe(32)


def valid_nonce(text: str) -> bool:
    return _NONCE.fullmatch(text) is not None


def _mac(token: bytes, label: bytes, *parts: bytes) -> str:
    return hmac.new(token, b"\0".join((label, *parts)), hashlib.sha256).hexdigest()


def _same(given: str, expected: str) -> bool:
    return _SIGNATURE.fullmatch(given) is not None and hmac.compare_digest(given.encode(), expected.encode())


def hello_signature(token: bytes, nonce: str) -> str:
    return _mac(token, b"ft-mcp-hello-1", nonce.encode())


def proof_signature(token: bytes, nonce: str, challenge: str) -> str:
    return _mac(token, b"ft-mcp-proof-1", nonce.encode(), challenge.encode())


def call_signature(token: bytes, nonce: str, challenge: str, body: bytes) -> str:
    return _mac(token, b"ft-mcp-call-1", nonce.encode(), challenge.encode(), hashlib.sha256(body).digest())


def answer_signature(token: bytes, nonce: str, challenge: str, answer: bytes) -> str:
    return _mac(token, b"ft-mcp-answer-1", nonce.encode(), challenge.encode(), hashlib.sha256(answer).digest())


def hello_headers(token: bytes, nonce: str) -> dict[str, str]:
    return {STEP_HEADER: "hello", NONCE_HEADER: nonce, SIGNATURE_HEADER: hello_signature(token, nonce)}


def check_proof(token: bytes, nonce: str, challenge: str | None, proof: str | None) -> str | None:
    """The app's challenge when its proof holds (the peer holds the token), else None."""
    if challenge is None or proof is None or not valid_nonce(challenge):
        return None
    return challenge if _same(proof, proof_signature(token, nonce, challenge)) else None


def call_headers(token: bytes, nonce: str, challenge: str, body: bytes, key: str | None = None) -> dict[str, str]:
    """A call's headers; with the AI app's `key` (S0331), outside the signature."""
    headers = {
        STEP_HEADER: "call",
        NONCE_HEADER: nonce,
        CHALLENGE_HEADER: challenge,
        SIGNATURE_HEADER: call_signature(token, nonce, challenge, body),
    }
    if key is not None:
        headers[KEY_HEADER] = key
    return headers


def signed_answer(token: bytes, nonce: str, challenge: str, answer: bytes) -> bytes:
    """The answer's last bytes as the app streams them: the answer, a line break, its signature."""
    return answer + b"\n" + answer_signature(token, nonce, challenge, answer).encode()


def open_answer(token: bytes, nonce: str, challenge: str, streamed: bytes) -> bytes | None:
    """The answer inside what the app streamed (keep-alive spaces, the answer, a line break, its signature), when
    the signature holds; else None. The answer is JSON on one line (the server writes no raw line break)."""
    answer, newline, signature = streamed.lstrip(b" ").rpartition(b"\n")
    if not newline:
        return None
    try:
        text = signature.decode("ascii")
    except UnicodeDecodeError:
        return None
    return answer if _same(text, answer_signature(token, nonce, challenge, answer)) else None


class Challenges:
    """The app's challenges not yet used, each bound to the bridge nonce it answered (the module's docstring)."""

    MOST: Final = 1024
    """At most this many unused challenges (the bridge has at most 16 calls in flight; several bridges fit)."""

    __slots__ = ("_issued", "_lock", "_new")

    def __init__(self, new: Callable[[], str] = new_nonce) -> None:
        self._issued: OrderedDict[str, str] = OrderedDict()
        self._lock = threading.Lock()
        self._new = new

    def issue(self, nonce: str) -> str:
        """A fresh challenge for the bridge nonce `nonce`."""
        challenge = self._new()
        with self._lock:
            self._issued[challenge] = nonce
            while len(self._issued) > self.MOST:
                self._issued.popitem(last=False)
        return challenge

    def use(self, challenge: str, nonce: str) -> bool:
        """Whether `challenge` was issued for `nonce` and not used yet; it is used up either way when it was issued
        for `nonce`. A challenge issued for another nonce is left as it is."""
        with self._lock:
            bound = self._issued.get(challenge)
            if bound is None or not hmac.compare_digest(bound.encode(), nonce.encode()):
                return False
            del self._issued[challenge]
            return True

    def __len__(self) -> int:
        return len(self._issued)
