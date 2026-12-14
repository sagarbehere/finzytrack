# ADR-0042: Licence: owner code GPL-2.0-or-later; notices and licence checks; legal advice before v0.4.0

This record decides the licence of the project's own code and how third-party licences are tracked.

- **Status:** Accepted
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** legal, release

## Context

The project is GPL v2, and the README does not say "or later". Beancount, which the app bundles in its sidecar, is GPL-2.0-only. The app also bundles Apache-2.0 code (the charts library, and the OpenAI SDK in the same Python bundle). The FSF considers Apache-2.0 incompatible with GPL v2. Declaring the owner's code "or later" does not resolve the bundle question, because Beancount stays GPL-2.0-only. This record is not legal advice.

## Decision

(owner, 2026-10-24)
- **The owner's own code is declared GPL-2.0-or-later** (`LICENSE` and README wording, in the first commit on `next`).
- **Get legal advice before v0.4.0** on the bundle question.
- **A `THIRD_PARTY_NOTICES` file** at the repo root and in the packaged app, generated from the lockfiles.
- **Automated licence checks in T1** over the Python, JS and Rust dependency trees against an allowlist: pip-licenses (Python), license-checker-rseidelsohn (JS), cargo-deny + cargo-about (Rust). T1 fails on a dependency whose licence is not allowlisted and when the notices file is stale.

## Alternatives considered and rejected

- **Leave the licence as it is.** Rejected: the "or later" question and the bundle question stay unaddressed.
- **Assume "or later" solves the bundle conflict.** Rejected: it does not, because Beancount is GPL-2.0-only.

## Consequences

- A new dependency with a licence outside the allowlist needs an explicit allowlist change, reviewed like any rule change.
- The legal advice may lead to a superseding ADR (for example a change in bundled components).
- **Amended by ADR-0054 (2026-10-25):** Beancount runs in its own engine process; the main sidecar never imports it and is distributed under GPLv3. The licence check runs per process with two allowlists.

## Amendment (2026-10-25): Rust licence tooling

Owner: "Amend ADR-0042: the Rust licence list comes from `cargo metadata`, judged by the one allowlist; cargo-about collects the licence texts at bundling; cargo-deny is not used for licences (it may be added later for security advisories)." (2026-10-25, in session; `design/inbox/answered/20261025-rust-licence-tooling.md`).
- The Rust licence list comes from `cargo metadata`: the crates reached from the shell through normal dependencies on every target, judged by the one allowlist (`licences.allow.toml`) and the same SPDX rules as Python and JavaScript (`scripts/check_licences.py`, S0010).
- cargo-about 0.9.2 collects the licence texts when the installers are built (M11).
- cargo-deny is not used for licences; it may be added later for security advisories.

## Amendment (2026-12-10): GPL-3.0-only for the main sidecar (ofxtools)

The owner chose `ofxtools` (`GPL-3.0-only`) as the main backend's OFX reader (2026-12-09/10, in session; the Import vertical's IR7, `design/specs/verticals/A-import.md`, Reviews). Asked: "Import I3 (OFX reader): knowing the engine split exists so GPL-3.0/Apache code like ofxtools can live in the GPLv3 main backend (ADR-0054), use ofxtools there (one allowlist line citing ADR-0054)?" Owner (verbatim): "Use ofxtools (Recommended)".
- The reason: ADR-0054's context names ofxtools among the reasons Beancount runs in its own engine process; the main sidecar is distributed under GPLv3 so it can hold it. The engine's allowlist does not change, so the licence check still refuses ofxtools there.
- "GPL-3.0-only" is allowed for the main sidecar only, in the `[backend]` table of `licences.allow.toml`, in the slice that adds the dependency (Import slice I3), with this reason beside it; not before. (First applied to the shared list; S0304 fix round 1 moved it, see the applied note below.)
- It keeps the main sidecar on GPLv3; the pre-v0.4.0 legal review above still covers the bundle.
- Applied by S0304 (Import I3, 2026-12-12) with `ofxtools==1.0.1`. Its METADATA states `License-Expression: GPL-3.0-only`; its LICENSE file's notice reads "version 3 of the License, or (at your option) any later version". The check judges the metadata, the narrower of the two. As first applied, the line went on the shared list, which also judges the frontend and the shell; S0304 fix round 1 (verifier F2) moved it to a `[backend]` table in `licences.allow.toml` that judges the main sidecar only (the shared list plus GPL-3.0-only, without GPL-2.0-only, which cannot be combined with it in one program), so the frontend, the shell and the engine still refuse GPL-3.0-only (tests in `scripts/tests/test_check_licences.py`, `BackendAllowlist`).

## References

review:F §2 item 9, §1 (F63 note); review:22 §2 (licence); review:25 §10 (licence checks); ADR-0007.
