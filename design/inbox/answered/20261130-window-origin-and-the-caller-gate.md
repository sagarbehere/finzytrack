# How does the desktop window load the app now that every request needs the shell token?
- Asked: 2026-11-30 by the orchestrator, slice S0194-api-callers (BL-0115), verifier round 1 F1
- blocks: nothing today (the packaged app does not start the sidecar yet); BL-0095 (the shell supervisor) and BL-0324 (browser mode) need the answer before they are built
- Rubric item: 4 (changes ADR-0040's amendment of 2026-11-30, "no route is exempt") and 6 (security posture)
- ADRs checked: ADR-0040 and its 2026-11-30 amendment (your option 1 of 2026-10-28: the shell token on every request plus a `Host` check). It did not consider how the window's own page loads.

## Context (plain language, a concrete example first)
S0194 built your option 1: every request to the sidecar must carry the shell's secret token and name the sidecar's own address, or it is refused before anything runs. The security reviews found no way around it.

But the desktop window itself has to load the app (its page, scripts and styles) and then call the sidecar. A browser cannot attach a custom token header when it loads a page or its scripts, and it cannot attach one to the "may I?" check (the preflight) it sends before a cross-site call. So, as built, neither plan written in the docs works:
- Window loads the app from the sidecar: the page load itself is refused (no token on a page load).
- Window loads the app from the shell's own built-in address and calls the sidecar from there: the preflight is refused (no token on a preflight).

Either way some request must pass without the token. Nothing breaks today: the shipped app does not start the sidecar yet (BL-0095 will).

## Options (cheapest first; PROCESS.md §5)
1. **The window loads the app from the sidecar; only the app's own files are served without the token.** The page, scripts, styles and fonts (the same files anyone can see in the app bundle: no ledger, no settings, no data) load with the address check only; every `/api/` call and `/health` still need the token. A web page using the DNS-rebinding trick still fails the address check. Simplest: one origin, no cross-site rules, the frontend already assumes it.
2. **The window loads from the shell's built-in address; the sidecar allows exactly that one origin for cross-site calls.** The preflight from that exact origin is answered (it runs no route); everything else still needs the token. Works, but the origin differs by platform (`tauri://localhost` on macOS/Linux, `http://tauri.localhost` on Windows) and cross-site rules are easy to get subtly wrong.
3. **The shell relays every call.** The window talks only to the shell, which adds the token and forwards to the sidecar; nothing reaches the sidecar except from the shell. Strongest separation, most work (a relay in the shell for every request, including streaming).

## Recommendation
**Option 1.** It exempts only files that hold nothing private (the app's own code, public in the bundle), keeps the address check on everything, keeps one origin (no cross-site rules to get wrong), and is the smallest change. The security red team's notes for BL-0095 still apply (scope the shell's injected token to the sidecar's origin; block navigation away from it; never log the token).

Review history: the caller gate is new (S0194 round 1: verifier PASS WITH FINDINGS, 1 Medium (this), 1 Low; security red team PASS WITH FINDINGS, 1 Low; no High).

## Answer (owner, verbatim, with date)
"Let's go with option 1" (owner, 2026-11-30, in session; after asking whether option 1 still allows automated full-app runs with Playwright, and what the token is for)
Confirmed to the orchestrator: "Yes, option 1" (owner, 2026-11-30).

## Reopened (2026-12-26, S1036)
The Platform and shell design (`design/specs/platform-shell.md` §0 Q1, §1.2) found three facts this question did not know: with option 1 the window gets no CSP from `tauri.conf.json` (F1), loses the page's stored settings at each launch while the port is picked fresh (F2), and needs a "remote" Tauri capability (F3). Owner, 2026-12-26, question dialog: "D: Tauri's protocol (Rec.)": option 2 of this question (the page from the shell's own protocol, the sidecar answering the preflight for exactly the app's origin), after a half-day spike; option 1 with a stable port if the spike fails. Recorded in ADR-0040's amendment of 2026-12-26.
