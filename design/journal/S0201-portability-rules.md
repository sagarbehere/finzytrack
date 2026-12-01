# S0201: Portability rules: phone-ready checks and VPS self-hosting

## Brief
- Goal: record two owner decisions of 2026-12-01. (1) Four phone-ready checks join the verifier checklist (as EP-31) and the visual language, so the desktop app does not foreclose a phone or iPad layout later (ADR-0036's phone principle); no phone or iPad layout is built before the desktop app is done. (2) v0.4 is self-hostable on a power user's VPS in headless mode, single user: BL-0359 is widened to the VPS case, a new row adds a server-only Linux package, multi-user hosting stays deferred.
- Implements: ADR-0036 (desktop first, phone not precluded), ADR-0040 (headless LAN mode; amendment of 2026-11-30, the caller gate), ADR-0056 (packaging; amended here for the server-only package), ADR-0007, ADR-0061.
- Capabilities: CAP-DESK-HEADLESS, CAP-DESK-INSTALLERS, CAP-DASH-HELP (notes only); CAP-HOSTED-WORKSPACES and CAP-PHONE-UI unchanged.
- Invariants touched: none (INV-33's keyboard rule sits beside the new EP-31; no invariant text changes).
- Kind: docs only (ENGINEERING.md, IMPROVEMENTS.md, visual-language, backlog, capabilities, roadmap, ARCHITECTURE pointer, ADR-0056 amendment, this journal). Review row "Docs only": the verifier on facts and doc consistency, no fresh round.
- Risk class / lane: Low / light.
- Acceptance tests: none (docs only; PROCESS.md §3 step 3 has nothing to fail on the base commit). The gates: `check_invariants.py`, `check_capabilities.py`, `check_generated.py`, `check_retired_terms.py`, `run_meta_tests.py`.
- Expected doc impact: ENGINEERING.md §2 (EP-31) and §3 (its checklist row); IMPROVEMENTS.md IMP-0091; visual-language §16 and its Orientation; backlog BL-0359 widened, BL-0362 and BL-0363 new; capabilities.toml notes and the regenerated capabilities.md; roadmap §1 (steps 12, 14, 18, 19) and M11; ARCHITECTURE.md §5's headless line; ADR-0056 amendment. User docs: none now (the VPS page is a line on BL-0359, written at M2's end, light lane).
- Open questions: none for the inbox now. Three security-model questions are left, on purpose, to BL-0359's brief, which must take them to the owner (escalation rubric: security model): the token in a cookie, what triggers the LAN guard behind a proxy, and plain-HTTP LAN use with a `Secure` cookie (Decisions D5). One scope question goes with BL-0362's brief: arm64 VPSs (D7).

## The owner's words (2026-12-01, relayed by the orchestrator)

**1. Phone-ready checks.** The orchestrator proposed: "add those four checks to the verifier checklist now, and the second-device point to BL-0359; no phone or iPad layouts until the desktop app is done", the four being: nothing hover-only (anything a tooltip or hover reveals is also reachable by tap or focus); no right-click-only actions (every context-menu action also has a visible button or a ⋯ menu); pointer events, not mouse-only events; primitives work at 400 px without the page scrolling sideways. The owner answered:

> "Yes. And for what it's worth, by the time v0.4 is released, it should be self-hostable on a power user's VPS, and be able to run there also in headless mode, just as v0.3 can do today. Is that already in the plan?"

**2. VPS self-hosting.** The orchestrator's question: "Self-hosting v0.4 on a VPS in headless mode: which kind, as v0.3 does it today for you?". The owner picked "Single user (Recommended)", whose option read:

> "One person (you) uses it from a browser, as v0.3's default mode does. v0.4 adds: allowed host names behind a reverse proxy, a token entered once in the browser (kept in a secure cookie), HTTPS from the proxy, a server-only package. Multi-user hosting stays deferred past v0.4."

## What v0.3 does today (read from the legacy worktree, read-only; nothing run there)
- `backend/app/main.py` (click): `--mode desktop|hosted` (the brief said `--app-mode`; the flag is `--mode`, its parameter `app_mode`; environment `FINZYTRACK_MODE`, default desktop), `--server-host`, `--server-port` (override the YAML config), `--static-dir` (serves the built frontend), `--ledger-file`.
- `backend/app/middleware/auth.py`: desktop mode has **no authentication at all**: every request is the fixed user `local`. Hosted mode trusts an `X-User-ID` header that finzytrack-cloud, the external auth proxy, injects, and validates only its shape (`[a-zA-Z0-9_-]{1,64}`); the JWT is checked by that proxy, not by v0.3.
- So "as v0.3 can do today" on a VPS means desktop mode bound to a non-loopback host: whoever reaches the port has full access unless the proxy in front adds its own login. v0.4's single-user headless mode is stricter by design: every request needs the token (ADR-0040 amendment of 2026-11-30), so the VPS case needs the token's browser delivery that BL-0359 now names.

## Decisions
- D1 (owner, quoted above): the four phone-ready checks become **EP-31** in `design/ENGINEERING.md` §2, with a checklist row in §3, and visual-language §16. A new EP, not four loose rows, because §3 is one row per EP and every finding must cite an ID; EP-31 gives the four checks one ID to cite. It is a tightening (a new EP), logged as IMP-0091 (PROCESS.md §9; ENGINEERING.md §4 "Governance"); the owner approved it before the fact.
- D2 (agent): the hover check is worded so it does not forbid the icon button's tooltip: a tooltip may repeat the control's own accessible name or show its keyboard shortcut; anything else a hover reveals (a value, an explanation, a chart's hovered figure, an action) must also be reachable by tap and by focus. Two planned capabilities would otherwise be hover-only: CAP-DASH-HELP ("Widget help text on hover", its note now says tap and focus too) and CAP-VIZ-PIVOT's "crosshair hover" (left to EP-31 at M7; its note is not changed, since a crosshair is a visual aid and the values it points at are in the table's cells).
- D3 (agent): "primitives work at 400 px without the page scrolling sideways" matches ADR-0036's "tables scroll horizontally on narrow screens" and visual-language §7 ("It scrolls sideways inside its card, never the page"): a wide table scrolls inside its own card; the page itself never does. The check covers primitives (`components/ui`, `components/app`), not the desktop shell: the 240 px sidebar and its mobile drawer are CAP-UI-NAV's, not built (desktop first, ADR-0036).
- D4 (agent): the dev gallery already scrolls sideways at 400 px, a known leftover (the orchestrator's observation), confirmed: Vite's dev server on a spare port and Chromium at a 400 px viewport (a throwaway script in the session scratchpad; nothing of the owner's touched) measured the page 593 px wide. The gallery's own sidebar copy (`GalleryPage.vue`, `w-60 shrink-0`) keeps 240 px; in the 160 px left, the segmented period control (to 578 px, no wrap), the parts' cards (to 593 px), a button and the type filter's label stick out; the accounts table (788 px) scrolls inside its card as §7 says. None of batch 7's rows covers it (checked: L2-07, L2-10, L2-11, L2-nits, L8-08, L11.M-8 are data-layer and storage rows; BL-0327 the theme check; BL-0351 a lint; BL-0354 toast focus; BL-0361 field errors; L1-12 dead code), so it is a new row, **BL-0363**, planned with batch 7 (roadmap §1 step 14). A grep found no mouse-only handler or `contextmenu` in `frontend/src` today (one comment in `PageTabs.vue` mentions Reka's mousedown).
- D5 (agent): BL-0359 widened to the VPS case, with what the code shows today:
  - `app.api.callers.Callers.loopback` admits exactly one `Host` header equal to `127.0.0.1:<port>` or `localhost:<port>`, and `CallerGate` answers anything else `403 CALLER_NOT_ALLOWED`. A reverse proxy that forwards the browser's `Host` (Caddy's default, nginx with `proxy_set_header Host $host`) therefore gets every request refused. A proxy that rewrites `Host` to the upstream would pass, but that makes the check meaningless for the public name, so the VPS case needs a configured list of allowed Host names.
  - The token in a cookie changes how the token travels. Today the gate reads only the `X-FT-Token` header, which a hostile page cannot send without a preflight (no CORS). A browser sends a cookie by itself, also on a request another site starts, so a cookie-only gate would reopen the cross-site write that the header closed. BL-0359's brief must check ADR-0040 and S0194/BL-0115 and take the change to the owner (for example: a `HttpOnly; Secure; SameSite=Strict` cookie plus a custom header every API call sends, so a cross-site request still meets a preflight).
  - ADR-0040's trigger "when the backend is bound beyond loopback" does not hold behind a proxy: on a VPS the sidecar binds `127.0.0.1` and the proxy forwards the world to it, so a rule keyed on the bind address would treat every remote caller as local. The trigger must be headless mode itself (corrected after verifier round 1, V1: a `Host`-keyed trigger is not safe, since nginx's default `proxy_pass http://127.0.0.1:N;` sends `Host $proxy_host`, so every request arrives as `127.0.0.1:N` and the loopback gate admits it; only "headless mode" is a safe trigger). This is an ADR-0040 amendment for BL-0359's slice, with the owner.
  - A `Secure` cookie is not set over plain HTTP (except on `localhost`), so headless mode on a home LAN without HTTPS needs its own answer; the brief says which.
  - The workspace is given at start with `--workspace` (`app.main` already parses it), since the LAN guard disables the path-taking endpoints; pairing a second device (phone, iPad) later is not precluded.
  - `app.main` has `--port` but no `--host` today; CAP-DESK-CLI lists `--host`.
- D6 (agent): the server-only package is **BL-0362**, filed on **M11** directly, where CAP-DESK-INSTALLERS, the Linux port (ADR-0061) and `release.yml` are built; it is its natural milestone, so no `moves with` citation (IMP-0070). CAP-DESK-INSTALLERS's note names it; ADR-0056 gets an amendment (its decision fixed the Linux package set to AppImage and `.deb`). Updates are by hand: the Tauri updater (CAP-DESK-AUTOUPDATE) is the shell's and does not apply. A container image is the brief's call, not promised.
- D7 (agent): BL-0362 says x86-64, ADR-0061's Linux target. Cheap arm64 VPSs are common; an arm64 build would need its own python-build-standalone target and a CI runner, so its brief puts arm64 to the owner rather than deciding it here.
- D8 (agent): the user-docs page "Self-hosting on a VPS" goes on BL-0359 (no headless docs row exists: BL-0336 is one instance per account, BL-0339 one set of files per workspace, CAP-DESK-HEADLESS has `doc` unset), written at M2's end with the other docs (roadmap §1 step 19); BL-0362 adds the install step to that page at M11.
- D9 (agent): CAP-HOSTED-WORKSPACES is unchanged (deferred). CAP-DESK-HEADLESS's note names the VPS case and both rows.

## Changes
- `design/ENGINEERING.md`: EP-31 (§2) and its §3 row.
- `design/process/IMPROVEMENTS.md`: IMP-0091.
- `design/specs/visual-language.md`: §16 "Phone-ready"; the Orientation cites ADR-0036 and EP-31.
- `design/backlog.md`: BL-0359 widened; BL-0362 (server-only Linux package, M11) and BL-0363 (primitives at 400 px, the gallery's sideways scroll, M2, batch 7).
- `design/capabilities.toml` (and the regenerated `capabilities.md`): CAP-DESK-HEADLESS, CAP-DESK-INSTALLERS, CAP-DASH-HELP notes.
- `design/specs/roadmap.md`: §1 steps 12, 14, 18 and 19, a line on S0201; M11's "Built".
- `design/ARCHITECTURE.md` §5: the headless line points to the VPS case.
- `design/decisions/ADR-0056-…`: amendment of 2026-12-01; its line in `design/decisions/README.md`.
- No backlog row changes status: the slice closes none (BL-0359, BL-0362 and BL-0363 stay open for their own slices).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test: none in code. EP-31 is a verifier checklist question (Automated? "no"); its must-not-pass cases are written into the EP itself (a hover-only value, a right-click-only action, a `@mouseenter`-only handler, a primitive that widens the page at 400 px).
- Self-mutation: not applicable (no check script changed).
- Population: the hover-only scan of planned capabilities came from `design/capabilities.toml`, searched for "hover", "right-click", "context menu" and "mouse" (`grep -n -i`): three rows match. Two planned rows say hover (CAP-DASH-HELP, CAP-VIZ-PIVOT); CAP-UI-A11Y already asks for "keyboard alternatives to mouse-only actions", which EP-31 agrees with; none says right-click or context menu. The mouse-only scan of built code: `frontend/src` searched for `@mouse`, `mouse(down|up|enter|leave|over|out|move)` and `contextmenu`: no handler found.

## Verifier
- Round 1, head 7be32bb6 (range 3803e5de..7be32bb6): PASS WITH FINDINGS, no High, all class (d). The code facts, the v0.3 facts, the roadmap's coverage (80 IDs), BL-0362, the ADR-0056 amendment and IMP-0091 held. Docs only: fixed in the landing commit, no further round (PROCESS.md §3 review budget).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Medium | d | Fixed: BL-0359 point (3) and D5 offered "or an allowed Host beyond loopback" as a LAN-guard trigger; behind nginx's default `proxy_pass` (`Host $proxy_host`) every request arrives as `127.0.0.1:N` and the loopback gate admits it (the verifier's repro confirmed it), so only headless mode is named as a safe trigger, with this failure stated |
| V2 | Low | d | Fixed: EP-31's Enforcement and checklist row say "partly": `vuejs-accessibility/mouse-events-have-key-events` is an error through the plugin's `flat/recommended` preset (`frontend/eslint.config.js`) and refuses `@mouseover`/`@mouseout` without `@focus`/`@blur` |
| V3 | Low | d | Fixed: EP-31's Why no longer says a mouse-only handler has no touch equivalent; browsers fire compatibility mouse events after a tap, and what touch and pen lose is a drag, hover without a press and several pointers |
| (optional) | — | — | Done: one line in `frontend/CLAUDE.md` points to EP-31 |

## Retro
- Build 20 min, fix 5 min, 1 verifier round, findings 0H/1M/2L (all d). Cheaper gate: none fits; V1 was a security inference stated too broadly, which only a reader who knows proxy defaults catches, and the verifier did. Process checks: invariants 1 catch / 0 false positive (a `|` inside BL-0359's cell split the table row), push gate 0 / 0, retired terms 0 / 0, capabilities 0 / 0, generated 0 / 0.
