"""The one envelope of every answer (ADR-0038; ARCHITECTURE.md §4.1).

Success: `{data, meta}`; error: `{error, meta}` (`app.api.errors`). `meta` always has its four fields, null where the
server has no value: `workspace_id` is the workspace that served the request (null for app-scoped routes and for any
refusal before a workspace was served); `ledger_version` is the generation a workspace route's data came from
(`<N>/<digest>`, mirror `publish.md` §8; S0204), set by the route that read it and null on every other answer, errors
included; `config_version` arrives with the settings store. The models live in `app.ops.envelope` since S0228 (the
dispatcher builds the envelope below the edge). Response models carry no defaults, so every field is
required in the generated types (ADR-0038 amendment).
"""

from __future__ import annotations

from fastapi import Request

from app.api.container import RequestContext
from app.ops.envelope import Envelope, Meta, ft_type

__all__ = ["STATE_KEY", "Envelope", "Meta", "NoRequestContext", "context_of", "ft_type", "meta_of", "ok"]


STATE_KEY = "ft"
"""The key of the request's `RequestContext` in its ASGI scope's `state`."""


class NoRequestContext(RuntimeError):
    """A handler ran without the edge's middleware: a wiring bug."""


def context_of(request: Request) -> RequestContext:
    ctx: object = request.scope.get("state", {}).get(STATE_KEY)
    if not isinstance(ctx, RequestContext):
        raise NoRequestContext
    return ctx


def meta_of(ctx: RequestContext | None, request_id: str) -> Meta:
    return Meta(
        request_id=request_id,
        workspace_id=ctx.workspace_id if ctx else None,
        ledger_version=None,
        config_version=None,
    )


def ok[T](request: Request, data: T) -> Envelope[T]:
    """The success envelope of `data` for this request."""
    ctx = context_of(request)
    return Envelope(data=data, meta=meta_of(ctx, ctx.request_id))
