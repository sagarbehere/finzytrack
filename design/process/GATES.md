# Gates: what runs where

Reference for PROCESS.md §6 and §8: what each gate runs today, in which mode, and its stated limits. The rules live in PROCESS.md; this file describes behaviour. A change to a gate updates this file in the same commit.

## T0 pre-commit

Every commit and merge commit (`.githooks/pre-commit`, `.githooks/pre-merge-commit`, `.githooks/commit-msg`), staged files only, within 30 s (a ceiling only the owner raises): the staged-file guard, the privacy scan of the files and of the commit message, generated headers, format and lint of the staged backend, engine and frontend files (a package's missing tool fails the commit).

## T0 pre-push and the Stop hook

`.githooks/pre-push` on every push; `.claude/hooks/stop_checks.py` at the end of an agent session.

**Before any check:** git's repository-locating variables are cleared (`scripts/git_env.py`), so a linked worktree's hook and the test helpers reach only their own repository. The owner's push switch: a clone pushes only with `git config finzytrack.allowPush true`, which only the owner sets. The push gate (pre-push only): every pushed ref is HEAD, the tree is clean, and no replacement object or graft exists, else the push is refused before any check; the tree and the repository's git config are checked again after the last check, so the pushed tree must not change while the hook runs.

**Every push** runs: the staged-file guard and the privacy scan over every blob the pushed commits add or change, the privacy scan of their messages and of pushed tag messages; the deferral check over the pushed range (an open row moved to a later milestone, parked, deferred, removed or deleted since the remote's version cites an ADR, the owner's words, or `moves with <ID> (IMP-0070)`); the staged-file guard and the privacy scan over all tracked files; invariants; the workflow parse (every file in `.github/workflows/` one YAML 1.2 workflow); the Cargo 14-day rule for new `Cargo.lock` entries. The range checks start at the remote's tip, which the push moves.

**Three modes** (`scripts/check_push.py --mode`) decide the rest:
- **Mid-slice** (HEAD's message ends with the trailer block whose first line is exactly `Gate: mid-slice`): only the frontend's types (`vue-tsc`, about 5 s, outside the heavy slot).
- **Docs** (an unmarked branch push whose every change since this clone's green record is a regular file under `design/` outside `check_push.PACKAGE_READS`, or one of `check_push.ROOT_DOCS`): the checks that read documents (meta-tests, capability map, generated artifacts, write corpus, oracle tests), no package check. The green record is the last commit whose full or docs push passed every check with the tree unchanged, written by the hook's last step in the git folder; the base is that record, never the remote's tip. No record, a record not below HEAD, a link, a submodule, a tag or anything unreadable runs everything. Markdown outside `design/` (but the root documents) runs everything.
- **Full** (every other push, the landing push, a missing or misplaced mark, and any tag): `vue-tsc`; the check-script meta-tests in parallel (`scripts/run_meta_tests.py`, one process per test class, exactly `unittest discover -s scripts/tests`), among them each git hook pinned byte for byte (`scripts/tests/hook_pins/`) with its shape rules (every check wrapped in `run`, no `|| true`, no early `exit`), and the failure-mode spec and retired-terms checks over the real repository; capability map, generated artifacts, the D1 write corpus; the oracle tests in the Beancount environment; format, lint, types (once per target platform, `scripts/pyright_platforms.py`) and unit tests of each package, the engine's in its own environment, the backend's with `FT_REQUIRE_PROCESS_TESTS=1` (a process test the OS cannot run fails the push, never skips); the backend and engine suites under pytest-xdist (`-n auto --dist loadgroup`, `-x`); after the last runner, the proof that every test file an `enforced` invariant names ran at least one test and skipped none (JUnit reports).

A mid-slice push skips the checks that read the whole tree's code; they run at the next full push, on a tree that holds that commit.

**Heavy slot:** the full and docs modes take one of the machine's three heavy-run slots (`scripts/heavy_gate.py acquire --pid $$`, outside the hang detector, so a wait is not read as a hang) before their first check past the mid-slice set, and release it after the last test runner; the checks get the slot's worker count, a third of the cores (`FT_HEAVY_WORKERS`, `PYTEST_XDIST_AUTO_NUM_WORKERS`, `VITEST_MAX_WORKERS`). A push therefore waits for a slot with no time limit: run it in the background.

**Hang detector, no budget:** each check runs under `scripts/gate_timer.py`: over 8× the median of its last 5 green runs in the clone (at least 60 s) it is stopped and fails with the numbers; with fewer than 3 green runs it has no limit. A check whose time grows with its input (the pushed commits or tag, new Cargo.lock entries, the Stop hook's changed files) is `--size-dependent` and has no history limit. Each check's time is reported against its usual one; slowness alone never fails. The unit-test runners set no per-test limit (vitest's `testTimeout` and `hookTimeout` are 0, pinned by `frontend/tests/unit/gates.test.ts`; pytest has no pytest-timeout; the meta-test runner none). Kept on purpose, far above their usual time: a test's wait for a child process or an event, which names what hung, and the per-test hang guards of six backend test files (`faulthandler.dump_traceback_later`, 60-300 s). The Stop hook's backstop (1500 s) sits below the harness's Stop timeout (1800 s); the Stop hook also fails when `core.hooksPath` is not `.githooks`, and is green at once on a tree it already passed (a key of the tree's content and the Python version, in the git folder).

**Stated limit:** while a check has fewer than 3 green runs in a clone, a hung unit test holds the push until stopped by hand (in CI only a job's `timeout-minutes` applies).

**Approved, not built yet** (owner, 2026-12-18, OQ-6 B; IMP-0134): the whole-tree privacy and staged-file pass only in full mode or after the scanners or their lists changed (the range scan still on every push), the byte pins removed with their shape rules kept, and the digits of a GitHub run link (or after `gh run view`) no longer read as an account number (all three BL-1023); the workflow parse only when a workflow file is pushed (IMP-0142, BL-1074).

## T1 and T2 (GitHub)

- **T1**, `.github/workflows/ci.yml`: the repository checks, the backend, engine and frontend jobs on Linux (`ubuntu-24.04`), the engine and backend also on Windows (`windows-2022`); macOS runs only in T2's packaged build and in the T0 gate on the owner's Mac; the shell, the oracle unit tests: unit and property tests, licence checks and `THIRD_PARTY_NOTICES` (a package bundled only on another OS judged from a reviewed entry for its exact version; an editable or path dependency fails closed), golden corpora, architecture, invariant and capability checks, concept counters, the Playwright flows through the acceptance harness.
- **T2**, `.github/workflows/nightly.yml`: the packaged three-OS build with `--smoke-test` (`packaged.yml`) and the re-read of every Cargo publish date. Planned: the deep write-path profiles (`FT_WRITE_MODEL=long`, `FT_PRODUCERS_PROPERTY=deep`) and the mutation run (mutmut over the engine's write path and the backend's finance domain; BL-1024); the full acceptance suite in both engines, 54k performance and memory against the baseline, the D1 corpus at full size, the docs link check; Stryker on the frontend and the mutation-score floor at release hardening (ADR-0043).
- **When:** started by hand (a dispatcher on `main` calls them with a ref): by the orchestrator after each landing and integration merge until the nightly schedule runs (BL-1024; PROCESS.md §6.4-6.5), before each lane merge, at each milestone exit, before a release, and on demand. A milestone-exit run sets `milestone_exit`.
- **The packaged macOS app cannot be driven** (`tauri-driver` has no macOS support): macOS relies on `--smoke-test`, the sidecar and API checks, Playwright WebKit against the sidecar-served bundle, and the owner's own use.

## T-local (owner's machine, before promotions and release)

On copies of the owner's real ledgers in the folder `FT_LOCAL_TIER_DIR` names, outside the repository: the oracle harness (`scripts/oracle/harness.py`), the D2 runner (`engine/scripts/d2_local.py`: the overlay load against Beancount's own load) and G1's refusal rate (`scripts/oracle/g1_refusals.py`: generated intents through the write core, one fresh copy per case). Output: counts, codes and case IDs only.

## The privacy scan and the staged-file guard (INV-23)

- `scripts/privacy_scan.py`: card and account numbers (also 6-10 digits right after an account word), PAN, IBAN, emails, UPI addresses, statement excerpts in Markdown, text files and commit messages (three or more dated lines with amounts within six lines; an ISO-dated line whose text has a Beancount account name, or which ends in one amount and an ISO 4217 currency code, does not count, so a price table without currency codes needs the allow mark on its lines), API keys and tokens, detect-secrets' vendor-key, keyword and entropy rules (its pinned environment, never over the network), home paths, and the owner's amount and name denylist kept outside the repository (`$FT_PRIVACY_DENYLIST` or `~/.config/finzytrack/privacy-denylist.txt`). Stated limit: a real statement row in one of the two exempt ISO shapes passes.
- `scripts/check_staged.py`: refuses ledgers, env files, mirror databases and app config outside `corpora/` and `fixtures/`; refuses bank and broker exports unless `corpora/MANIFEST.tsv` lists them with their SHA-256 and the owner's review date; sniffs data-like text (UTF-8, UTF-16, UTF-32) for statement content everywhere, `corpora/` and `fixtures/` included; validates every MANIFEST row. The guard hooks refuse agent writes to the MANIFEST. `STATEMENT_SNIFF_EXEMPT` lists accepted mock-up files by exact path (PROCESS.md §3.8); the privacy scan still runs on them.

## Deferred tests (`scripts/check_invariants.py`)

A `fixme` is accepted only as ADR-0061 allows (a costly, non-safety test failing only on Linux or Windows, with its row). A test failing only in WebKit on Linux is marked `fixmeOnLinuxWebkit({ id, due, until, reason }, browserName)` (`frontend/e2e/fixme.ts`): `id` an open row due at `due`, `until` a date at most 7 days ahead and refused once past, and never in a file that names an invariant; elsewhere the test runs (IMP-0144).

## The capability check

`scripts/check_capabilities.py` (pre-push, T1) refuses a `built` capability without a real tagged test (the tag on a test, not in a comment or on a helper, in a file with no fixme and no switched-off test) and a row whose `code` or `tests` names a missing path.

## Built, not built, parked

- Not built (tracked): duplicate-code detection (BL-0251); the tested user-doc snippets with screenshots from the Playwright suite, and the symbol-reference checker (PROCESS.md §7.1), with the first user-docs slice.
- Parked until evidence asks (ADR-0058): `tests-fail-on-base`, the verifier-SHA, approval-quote and golden-justification checks (BL-0034), the protected-file guard (BL-0036), the PROCESS no-drift checks (BL-0038), the stricter invariant check (BL-0040). The verifier covers them meanwhile.
