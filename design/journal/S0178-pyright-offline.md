# S0178: The type check does not ask the network

## Brief
- Goal: `scripts/pyright_platforms.py` runs the PyPI `pyright` wrapper (1.1.414) with no network request, so the pre-push gate's two type checks do not depend on the network's latency. Today the wrapper asks pypi.org on every run whether a newer pyright exists (`pyright/utils.py` `get_latest_version`, `PYPI_API_URL`); `PYRIGHT_PYTHON_IGNORE_WARNINGS` skips that question (`pyright/_utils.py` `_should_warn_version`). Since the OS sandbox was switched off (IMP-0085) the request reaches the network: the coordinator measured the engine check at 15-16 s with it and 5.8 s without, and the pre-push gate saw 47 s and 50 s at the S0175 and S0177 landings (usual 6 s). Also audit the other gate checks for network calls (list only; a real one becomes a backlog row).
- Implements: PROCESS.md §6 (T0 pre-push, the per-platform type check of S0113); ADR-0045 (CI and gates run deterministic checks only).
- Capabilities: none (gate tooling).
- Invariants touched: none directly (INV-24: hooks unchanged and never skipped).
- Kind: a tool: the T0 pre-push gate and the manual CI run, every push, on the owner's machine and in agent sessions. Review row "Tooling, gates, measurement": one verifier round.
- Risk class / lane: Low / light.
- Acceptance tests: `scripts/tests/test_pyright_platforms.py` new class `Offline`: the child pyright sees `PYRIGHT_PYTHON_IGNORE_WARNINGS=1` and `PYRIGHT_PYTHON_USE_BUNDLED_PYRIGHT=1` whatever the parent environment holds, and never sees `PYRIGHT_PYTHON_FORCE_VERSION` or `PYRIGHT_PYTHON_PYLANCE_VERSION`; must-not-pass: the script without the variable fails it.
- Expected doc impact: the script's docstring; ARCHITECTURE.md's pyright pin row (how it runs). PROCESS.md §6 names the script but not how it starts pyright, so it does not change and no IMPROVEMENTS.md entry is needed.
- Which real setup needs this, and can a policy forbid the rest? Every push on every machine with network access (the owner's, with the sandbox off). Nothing to forbid: the change removes a dependency.
- Has this mechanism or its family needed two or more fix rounds before? S0113 (the per-platform script) and S0127 (Windows): one round each, no repeated fixes.
- The bytes it protects: none (gate speed and determinism; no ledger or user data).
- Open questions: none.

## Decisions
- What else in the wrapper touches the network, read from its source (`pyright/_utils.py`, `node.py`, `utils.py`, 1.1.414) and confirmed with a Python audit hook logging `socket.getaddrinfo`, `socket.connect` and `subprocess.Popen` around `pyright.cli.main` (agent):
  - with the default environment: `getaddrinfo pypi.org`, a `connect`, then `node <venv>/site-packages/pyright/dist/index.js`;
  - with `PYRIGHT_PYTHON_IGNORE_WARNINGS=1`: only the node child. The bundled `dist/` is used because the wrapper's version equals the bundled pyright's (1.1.414 in both packages) and `PYRIGHT_PYTHON_USE_BUNDLED_PYRIGHT` defaults to true, so no `npm install`.
  - Other network paths, each closed by a variable only when the parent environment sets it: `PYRIGHT_PYTHON_USE_BUNDLED_PYRIGHT=0` (an `npm install pyright@<v>` into the user cache), `PYRIGHT_PYTHON_FORCE_VERSION` (`latest` asks npm; another version installs it, and also re-enables the pypi question), `PYRIGHT_PYTHON_PYLANCE_VERSION` (fetches a release file from GitHub). The script pins `PYRIGHT_PYTHON_USE_BUNDLED_PYRIGHT=1` and removes the other two from the child's environment, the same way as the main fix: a gate checks with the locked pyright, never with one a shell variable picked.
  - Not closed: with no `node` on `PATH` (and no `nodejs-wheel` installed), the wrapper downloads node once with `nodeenv` into the user cache and reuses it afterwards. Every machine that runs the gate has node (the frontend needs it; GitHub's runners ship it), so this is a stated limit, not a row.
  - Also not closed (verifier F1): a parent `PYRIGHT_PYTHON_GLOBAL_NODE=0` sends every pass to `nodeenv` (a node download the first time, even with node on PATH), and a parent `PYRIGHT_PYTHON_NODE_VERSION` re-installs node with `nodeenv --force` on every pass. Nothing here sets either; a stated limit in the docstring, under the tooling rule (one round, limits stated rather than widened fixes).
- Why the spike was 10 s and not 1 s: the wrapper's request has `timeout=1`, but a Python socket timeout does not bound the DNS lookup (`getaddrinfo`), and three passes run in parallel per package. A slow resolver stalls each pass. (agent, inferred from the code; the slow-network case was not reproduced, see the measurements.)
- `--outputjson` would also skip the question, but it changes the output the gate prints; the variable changes nothing else. (agent)

### Measurements
Wall time of `python3 scripts/pyright_platforms.py <package>` (three passes in parallel), this session, 2026-11-29, network on and fast (the pypi lookup alone took 0.12-0.18 s three times):

| Package | Before (3 runs) | After (3 runs) |
|---|---|---|
| backend | 4.5, 4.9, 4.6 s | 4.5, 4.4, 4.5 s |
| engine | 6.1, 6.0, 5.9 s | 5.8, 6.2, 6.3 s |

The network was fast during these runs, so the before times do not show the spike; the coordinator's 15-16 s against 5.8 s is the slow-network evidence. What this slice proves instead is that no request is made: a `sitecustomize` audit hook on `PYTHONPATH` logged every `socket.getaddrinfo` and `socket.connect` in the script's children. Base script (`git show HEAD:scripts/pyright_platforms.py`, engine): three `getaddrinfo pypi.org` and three `connect`, one per pass. After: zero calls for backend and for engine. With outbound network and the DNS socket denied (`sandbox-exec`), the script passes after the change in 4.8 s (backend) and 6.3 s (engine), 0 errors on every platform. (The base script also passes there, because a refused lookup fails at once; a slow one is what costs time.)

### Network audit of the other gate checks (list only)
Searched `.githooks/*`, `.claude/hooks/stop_checks.py`, `scripts/` (urllib, http.client, socket, crates.io, npm, pypi) and the commands the hooks run; each candidate was run under `sandbox-exec` with outbound network and the DNS socket denied:
- `scripts/check_cargo_age.py --verify-since <upstream>` (pre-push): asks crates.io, by design (ADR-0060), only when `Cargo.lock` gained entries since the remote branch. Not a defect.
- `uv run --project scripts/oracle --locked` (pre-push: workflow files parse, oracle tests): ran with the network denied in 0.1 s, so it stays offline when the environment is in sync (it downloads only when the lock changed, which is setup).
- `cargo clippy/test --locked` (pre-push): clippy ran with the network denied in 0.3 s; cargo fetches only for crates not yet in its cache (a lock change).
- Frontend tools (prettier, eslint, vue-tsc, vitest, knip) run from `node_modules/.bin`: no network step. The stop hook runs only local scripts. Meta-tests that use `http.client` talk to `127.0.0.1` stubs.
- Result: no other gate check depends on the network in the steady state; no backlog row.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed. The slice changes the environment the type check's children run in; what pyright accepts or refuses is unchanged (same binary, same config, same arguments, pinned by `PyrightPlatforms.test_every_platform_is_checked_with_the_packages_own_config`).
- The new pin, with its must-not-pass tests: `Offline.test_every_pass_skips_the_version_question_and_runs_the_bundled_pyright` (a pass without `PYRIGHT_PYTHON_IGNORE_WARNINGS=1` or `PYRIGHT_PYTHON_USE_BUNDLED_PYRIGHT=1` fails it) and `Offline.test_the_parents_version_and_bundling_variables_do_not_reach_a_pass` (renamed after verifier F1; the parent's `IGNORE_WARNINGS=0`, `USE_BUNDLED_PYRIGHT=0`, `FORCE_VERSION` or `PYLANCE_VERSION` reaching a child fails it; an unrelated `PYRIGHT_PYTHON_CACHE_DIR` must pass through). Both failed on the base commit (2 failures, output in the session) and pass now.
- Self-mutation (tooling, so optional; run anyway, plan in the session scratchpad): six mutants of `scripts/pyright_platforms.py` with `scripts/mutants.py`: drop `IGNORE_WARNINGS`, drop `USE_BUNDLED_PYRIGHT`, parent values win over the pins, nothing dropped, `FORCE_VERSION` not dropped, `env` not passed to `Popen`. 6 killed, 0 survived.
- Population: the network audit covers the commands `.githooks/pre-commit`, `.githooks/pre-push` and `.claude/hooks/stop_checks.py` run (listed by reading their `run` lines and check tuples) and the scripts under `scripts/` that import a network module (grep for urllib, http.client, socket, crates.io, npm, pypi: 4 product scripts, 3 test files with localhost stubs or literal URLs). Findings above.

## Verifier
- Round 1, head 4776addc: PASS WITH FINDINGS. One Low.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | c | A parent `PYRIGHT_PYTHON_GLOBAL_NODE=0` or `PYRIGHT_PYTHON_NODE_VERSION` passes through and makes each pass run `nodeenv`, which downloads node; the test's name claimed every parent variable was covered. Fixed in tests and docs only: stated in the module docstring beside "no node on PATH", the test renamed and its docstring names the four variables it covers. |

## Retro
- Build about 45 min, fix about 10 min (estimates), 1 verifier round, findings 0H/0M/1L. Cheaper gate: none; listing every `PYRIGHT_PYTHON_*` variable the wrapper reads (`grep environ` over its package) before naming the test would have caught F1 at build time. Process checks: none fired.
