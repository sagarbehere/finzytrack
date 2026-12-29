"""The `Llm` port's adapter, loaded at the first AI call (S1507): `app.platform.adapters.llm` imports Pydantic AI and
both providers' SDKs, about 70 MB and half a second, so the app starts without them (memory-frugal hosting) and loads
them on a worker thread the first time an AI call is made, never on the event loop (EP-25). The composition root
wires `LazyLlm` (AI0a2); two first calls at once load the module once (Python's import lock)."""

from __future__ import annotations

import importlib
from collections.abc import Sequence
from typing import Protocol, cast

import anyio
import anyio.to_thread
from pydantic import BaseModel

from app.platform.llm import Emit, KeySource, Kind, Limits, Llm, Model, Part, Probe, Tool, TurnResult

__all__ = ["LazyLlm"]

ADAPTER = "app.platform.adapters.llm"


class _Adapter(Protocol):
    def PydanticAiLlm(self, *, limiter: anyio.CapacityLimiter | None = None) -> Llm: ...


class LazyLlm:
    """`Llm`, loading its adapter at the first call (the module's docstring); `limiter` as the adapter's."""

    def __init__(self, *, limiter: anyio.CapacityLimiter | None = None) -> None:
        self._limiter = limiter
        self._llm: Llm | None = None

    async def _loaded(self) -> Llm:
        if self._llm is None:
            module = cast(
                "_Adapter", await anyio.to_thread.run_sync(importlib.import_module, ADAPTER, limiter=self._limiter)
            )
            self._llm = module.PydanticAiLlm(limiter=self._limiter)
        return self._llm

    async def read[T: BaseModel](
        self,
        model: Model,
        key: KeySource,
        instructions: str,
        content: Sequence[Part],
        schema: type[T],
        limits: Limits,
    ) -> T:
        return await (await self._loaded()).read(model, key, instructions, content, schema, limits)

    async def converse(
        self,
        model: Model,
        key: KeySource,
        instructions: str,
        history: bytes,
        prompt: Sequence[Part],
        tools: Sequence[Tool],
        limits: Limits,
        emit: Emit,
    ) -> TurnResult:
        return await (await self._loaded()).converse(model, key, instructions, history, prompt, tools, limits, emit)

    async def probe(self, model: Model, key: KeySource, limits: Limits) -> Probe:
        return await (await self._loaded()).probe(model, key, limits)

    async def models(self, kind: Kind, address: str, key: KeySource, limits: Limits) -> tuple[str, ...]:
        return await (await self._loaded()).models(kind, address, key, limits)
