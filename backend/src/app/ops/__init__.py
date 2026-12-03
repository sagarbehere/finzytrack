"""The operations kernel (ADR-0073 decision 1; `design/specs/shared-layer.md` §2; S0228).

`op` (the declaration), `context` (what a run receives), `registry` (the one explicit tuple, checked), `dispatcher`
(the one way an operation runs), `gate` (the workspace gate's rule), `paging` (`Page[T]` and its cursor), `envelope`
(the answer's models) and `proposal` (a propose's answer, shape only). No fastapi here or below (`.importlinter`);
the HTTP routes are generated from the registry in `app.api.ops_routes`.
"""
