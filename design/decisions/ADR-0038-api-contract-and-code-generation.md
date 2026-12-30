# ADR-0038: API contract: one envelope, plans and confirm, offline OpenAPI, openapi-typescript

This record decides the API's shape and how the frontend client is generated from it.

- **Status:** Accepted. Note of 2026-12-14 (S0335): recipe documents after format 3.
- **Date:** 2026-10-24
- **Deciders:** agent (within the decided stack), following owner-approved positions
- **Area:** API, codegen

## Context

v0.3 generated its client with `openapi-typescript-codegen`, which is unmaintained, only after the developer restarted the backend; streaming endpoints were hand-written; recipe endpoints returned raw JSON outside the envelope. Domain types were lost at the wire.

## Decision

- **Schemas are the single source** (EP-16). `backend/scripts/export_openapi.py` imports the app with a no-I/O container and writes `contracts/openapi.json` **offline**; no server is started. The pre-commit hook re-exports and regenerates when a schema, router or error file is staged; CI regenerates from a clean checkout and fails on a diff. The old "restart the backend, then regenerate" rule is retired.
- **`openapi-typescript` + `openapi-fetch`** (types plus a small runtime with `AbortSignal` and middleware). Hand-written, thin TanStack Query hooks per feature use keys from a generated `keys.gen.ts`.
- **Vendor extensions** on every operation: `x-ft-scope: app | config | ledger` (route-scope test, key factory) and `x-ft-writes: ledger | config | none` (invalidation).
- **Domain types survive codegen:** schema annotations (`x-ft-type: Money`, `AccountName`, `CivilDate`, `WorkspaceKey`, `TransactionId`, `UntrustedText`, …) map to TS brands; a generated `decode.gen.ts` lifts wire values to domain values at the edge (Money grammar check, `Temporal.PlainDate`).
- **One envelope for every endpoint:** `{data, meta: {request_id, workspace_id, ledger_version, config_version}}` or `{error: {code, class, message, data_safe, next_step, issues, retryable, retry_after_ms, details, correlation_id}, meta}`. Recipe documents travel as `data` with unknown properties preserved.
- **Writes follow plans as data:** a mutating capability exposes `…:preview` returning a `WritePlan {plan_id, preview_hash, diff, new_error_keys, warnings}`, and one shared `POST /api/w/{ws}/plans/{plan_id}:confirm {preview_hash, acknowledged_error_keys}`. A non-destructive insert with nothing to acknowledge may combine both. AI proposals use the same store and endpoint.
- **Lists are cursor-paginated and filterable.**
- **Streams:** chat speaks the AI SDK UI message stream v7 (ADR-0034); other streams (email fetch, rebuild progress) are typed SSE event unions exported into the spec.
- A breaking-change check (`oasdiff`) against the previous release's spec fails on an unlabelled break.

## Alternatives considered and rejected

- **`openapi-typescript-codegen`.** Rejected: unmaintained.
- **`@hey-api/openapi-ts`.** Rejected: its generated query hooks build their own keys (no prefix invalidation by scope), and it was still at 0.x with frequent breaking minor releases.
- **A raw-JSON exception for recipes.** Rejected: AI capabilities call use cases directly, so the reason is gone.

## Consequences

- A schema change and its client regeneration land in the same commit.
- Acceptance tests still run against a running backend that the agent starts on its own port and data dir (INV-24).

## Amendment (2026-10-25, owner-accepted, spike S7)

Owner: "I'm accepting your recommendations/actions on questions 5-11." (owner, 2026-10-25, in session)
- **Response models carry no server-side defaults**, so every output field is required in the generated TypeScript types (one schema per model; FastAPI's separate input/output schemas are not used).
- **Unknown keys on closed objects:** the decoder rejects them in tests and development builds (catches contract drift) and drops them in production builds.
- From spike S7: decoding happens in a small typed wrapper around openapi-fetch (middleware cannot return decoded values); civil dates in query strings use a custom serializer; parameters use the `Annotated[..., Query()]` form so `x-ft-type` survives; decimals serialize with `format(d, "f")`.

## Amendment (2026-12-03, owner, in session): direct save in the window

Owner, to the transaction table's direct save (⌘S applies at once; the review only when needed): "Yes to the direct save with one comment. The same rule should also apply for an AI agent. I don't foresee myself reviewing every single edit proposed by an AI agent."

- **Preview and confirm may combine for the user's own edits in the window** when the plan has nothing to acknowledge (no broken reconciled balance, no new ledger error) and every row it changes is on screen. The toast then says what was saved and offers Undo. Otherwise the review opens and applies only on a press (`design/specs/shared-layer.md` §2.4 item 5 and §6, ProposalReview; `design/specs/verticals/A-transactions.md`, "The draft and saving"). This widens "a non-destructive insert with nothing to acknowledge may combine both" above to any window edit that meets these conditions, deletes included.
- **Agents are unchanged at this layer:** they still propose and then call apply with the plan id and hash (INV-13). The owner's "same rule" for agents is how the MCP instructions tell them when to ask the user (ADR-0073 note of 2026-12-03; shared-layer §4.4).

## Note (2026-12-14): recipe documents after format 3 (S0335)

A consequence of ADR-0029's amendments of 2026-12-14 (owner: strict checks from the start, "as recommended" for Q4 (b); format 3), recorded with the B-core design (`design/specs/verticals/B-dashboards-core.md` B.3, B.7, B.17). The Decision's "Recipe documents travel as `data` with unknown properties preserved" now holds only for a format 2 document in transport (it is read and upgraded on load; its unknown keys are kept in the file until a save writes format 3). A format 3 document is a closed object: an unknown key is an error with a located issue, never carried. To an AI caller a recipe document is one untrusted text (the JSON text, `UntrustedText`), since its strings come from files, other apps and other AIs; an issue goes out as its code, its words' template and typed arguments, never a composed sentence with recipe or ledger text inside it.

## Note (2026-12-29): a fourth scope, `trail` (S1057)

A fact correction to the Decision's vendor extensions (S1057, BL-1043; verifier round 1, F5): `x-ft-scope` is now `app | config | ledger | trail` and `x-ft-writes` is `ledger | config | trail | none`. `trail` is the workspace's change log: its reads (`changes.list`, `changes.get`) and the writes that change only the log (Mark as reviewed, Set aside). The decision and its reasons are ADR-0037's amendment of 2026-12-29 (owner: "Declared scope + afterWrite (Rec.)"); `x-ft-writes` now drives the window's one refresh after a write (`frontend/src/api/afterWrite.ts`).

## References

review:25 §4.1–§4.3, §13 items 5, 7; review:10 D9; ADR-0018, ADR-0034, ADR-0037, ADR-0050; INV-19, INV-24, INV-28; EP-14, EP-16, EP-21.
