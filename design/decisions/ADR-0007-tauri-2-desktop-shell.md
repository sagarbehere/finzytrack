# ADR-0007: Tauri 2 desktop shell with a Python sidecar

This record decides the desktop shell, its signing and update model, the permanent app identifier and the supported platforms.

- **Status:** Accepted. Amended on 2026-12-03 (ADR-0072, S0215): the updater is deferred.
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** desktop, release

## Context

v0.2/v0.3 ship as PyInstaller + pywebview. There is no auto-updater, installers are hand-rolled, and macOS builds are ad-hoc signed. Tauri 2 offers a built-in signed updater and installers for all three OSes. Both shells use the same system webviews, so the frontend does not change. The owner has no Apple Developer membership yet.

## Decision

(owner, 2026-10-24)
- **Shell:** Tauri 2 (2.12.x). The Python backend runs as a **PyInstaller onedir sidecar**, loopback only.
- **The shell is thin.** It supplies paths, native dialogs, process control and updates; it holds no business logic. The web UI talks to the shell only through one `ShellPort`. No `fs` plugin and no `shell:allow-execute` for the webview. A strict CSP is set (ADR-0040).
- **Sidecar lifecycle:** spawn with `--port 0`, a one-line `FT_READY` handshake, wait for `GET /api/boot`, graceful `quiesce` on exit, orphan kill (process group / Job Object), restart with backoff and a "backend stopped" screen after three crashes.
- **Identifier:** `com.finzytrack.desktop` (permanent; it fixes the data dirs and how updates find the app). Product name "Finzytrack".
- **Platforms for v0.4.0:** Apple-silicon macOS (ad-hoc signed, **not notarized**), Windows 10/11 x64 (unsigned; the SmartScreen first-run warning is documented), Linux x64 (Ubuntu 22.04 or newer; the updater updates the AppImage only). **Intel Macs are dropped.**
- **Updates:** the Tauri updater with the project's own signing key pair (generated once, two offline backups; the key and its password are the only release secrets in CI). The signed manifest is on GitHub Releases. **Stable channel only** in v0.4.0 (beta deferred, ADR-0043). An update never runs migrations silently; rollback = install the previous version + "restore pre-upgrade backup". Install never proceeds while a write journal is open (ADR-0012).
- **Headless mode** (`--headless --host … --port N`) keeps browser and phone access, with the headless access token (ADR-0040; its path rule as amended 2026-12-18: path fields admitted with the token).
- Spike S1 verifies that on an ad-hoc-signed build the updater replaces the app without a new Gatekeeper prompt. If it does not, the behaviour is documented.

## Alternatives considered and rejected

- **Keep pywebview.** Rejected: no updater, and installers and signing would be hand-built.
- **Notarized macOS builds for v0.4.0.** Rejected: no Apple Developer ID yet. Notarization and Windows code signing become later release-pipeline tasks, not release blockers.
- **The legacy identifier `com.finzytrack.app`.** Rejected: the Tauri bundle must differ from the pywebview build, and Tauri advises against an identifier ending in `.app`.
- **`app.finzytrack`.** Rejected in favour of the `finzytrack.com` form.
- **Tauri 3** (alpha) and **PyInstaller onefile** (slower start). Rejected.

## Consequences

- Rust/Cargo joins CI on all three OSes; a packaged-build matrix runs nightly.
- The packaged macOS UI cannot be driven by `tauri-driver`; macOS relies on `--smoke-test`, sidecar and API checks, Playwright WebKit against the sidecar-served bundle, and dogfooding.
- Users see a Gatekeeper first-run warning on macOS; the install docs explain it.

## Amendment (2026-10-25): minimum macOS 14

Owner: "I accept your recommendation of Macos 14 or later" (2026-10-25, in session).
- **macOS 14 (Sonoma) or newer on Apple silicon** is the minimum supported version (`bundle.macOS.minimumSystemVersion = "14.0"`).
- **The WebKit baseline is Safari 17**, the system WebKit of macOS 14. The frontend lint bans browser APIs newer than that baseline, including the global `Temporal` (dates use temporal-polyfill), `ReadableStream.from` and async iteration of streams (spike S2). Playwright's WebKit is newer than the shipped one, so a Playwright pass alone does not prove an API is available.
- Windows and Linux minimums are unchanged (Windows 10/11 x64, Ubuntu 22.04 or newer).

## References

review:22 §2; review:25 §5, §9.8; review:F §2 item 8, steering 2; ADR-0012, ADR-0040, ADR-0043.

## Amendment of 2026-12-03: the updater is deferred (ADR-0072, S0215)
Owner, 2026-12-03, in session (ADR-0072 decision 2): "v0.4.0 supports what v0.3 does (macOS, Windows, Linux, headless/self-hosted) at v0.3's level plus the fixes the review asked for (e.g. headless security). Extra depth beyond that (more Windows durability modes, drive-type detection, etc.) only if it fixes a finding or a user asks."
- **Deferred past v0.4.0:** the **Updates** bullet (the Tauri updater, its signing key pair, the signed manifest and the update channel; CAP-DESK-AUTOUPDATE, CAP-SET-UPDATE-CHANNEL). v0.3 had no updater, and no review finding asks for one. In v0.4.0 an upgrade is a manual install of the new version; boot recovers every unfinished save before any workspace opens (ADR-0063), and the migration rules of ADR-0019 apply as for any start.
- **Unchanged:** the rest of this record (the shell, the sidecar, the bundles on three platforms).
