# ADR-0021: Workspace policy: AI on by default, scoped secrets, copy-based sharing

This record decides the AI scope per workspace, how secrets are scoped, and how settings are shared between workspaces.

- **Status:** Accepted. Amended by ADR-0063 (2026-10-27): "Copy to workspace…" is carried across a switch.
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** workspaces, AI, secrets

## Context

A user may keep personal and business books in separate workspaces. A business ledger may need to stay away from cloud models. A rule file synced from elsewhere must not be able to pull an unrelated secret into a field such as a host or URL. The user wants the same dashboards in two workspaces but different rules.

## Decision

(owner, 2026-10-24)
- **AI provider is app-level** (one provider, model and key). Each workspace has an **"Allow AI in this workspace"** switch in `.finzytrack/settings.yaml`, so the policy travels with the folder. **Default: on.** This means: AI stays unavailable until the user configures a provider; once one is configured, every workspace may use it unless the user switches it off for that workspace. The default never enables AI by itself. An imported workspace keeps its value.
- **Secrets are scoped to one workspace.** A workspace's rules resolve `${VAR}` only from `app/secrets/<key>.env`. The AI key lives in `app/secrets/app.env` and is not referenceable from rules. Secret **names** are declared in the folder; values never are.
- After a move or import, a **Connect** card lists each missing secret and the rule that uses it. A rule missing a secret is disabled, never run with an empty value.
- Secrets are resolved through an injected per-user resolver, never a raw environment lookup from tenant text. The OS keychain is later hardening (CAP-SEC-KEYCHAIN).
- **Sharing is copy-based in v0.4.0:**
  - "New workspace → start from the settings of another workspace" copies dashboards, rules, themes and settings (not the ledger, not secret values);
  - "Copy to workspace…" on a dashboard, rule or theme keeps its `origin` and runs the target's validator; accounts missing in the target are reported, never "fixed" (INV-15);
  - shipped dashboards and widgets are already shared by reference into the content pack (`pack:core/net-worth@3` style URIs; a later `lib:` source fits without a format change).

## Alternatives considered and rejected

- **A provider per workspace.** Not needed now; it can be added later without breaking anything.
- **A live app-level user library referenced by workspaces.** Deferred (CAP-WS-LIBRARY): a `lib:` reference breaks the tar round trip unless embedded, and editing a shared dashboard for one workspace would silently change the other.
- **Secrets readable across workspaces or from the process environment.** Rejected: leaks through synced rule files.

## Consequences

- Per-workspace secret scoping is a row in the isolation matrix on desktop too.
- Finzytrack AI mode is deferred (ADR-0034, ADR-0043); bring-your-own providers and local models stay.

## Amendment (2026-10-27): "Copy to workspace…" across a switch (ADR-0063)

Owner: "1. Yes to forbidding two workspaces sharing a file. If it'll help we can simplify further: No sharing anywhere, no multiple instances of Finzytrack anywhere. Period. Finzytrack is just about one instance, working with one workspace at a time." (2026-10-27, in session; the full quote is in ADR-0063). Details marked "(agent)" are ADR-0063's.
- **Superseded:** "Copy to workspace…" writing into a target workspace that is not open. **Instead** (agent): the item is held in the user container, the switch to the target runs, and the target asks "Add <item> from <source>?" and runs its own validator; accounts missing in the target are reported, never fixed (INV-15). Nothing writes a workspace that is not open.
- "New workspace → start from the settings of another workspace" reads the source's tool state without opening it, and writes only the new folder (unchanged in effect); it is refused while an unfinished save that could not be undone names a file it would read (ADR-0063 decision 2).
- The deferred live library (CAP-WS-LIBRARY) stays deferred; building it needs an ADR that revisits ADR-0063 ("no sharing anywhere").
- **Unchanged:** the rest of this ADR, including copy-based sharing of settings and shipped items shared read-only by `pack:` reference.

## Amendment (2026-12-17): email passwords are kept per mailbox sign-in
Owner, 2026-12-17, on the email import design's Q16, verbatim: "Per mailbox sign-in (Recommended)".
- An email rule's password is stored in the workspace's `app/secrets/<key>.env` under its **mailbox sign-in** (server, port, user name), not under a name. A rule finds its password by its own sign-in; rules that read one mailbox share it.
- A v0.3 rule's `${IMAP_PASSWORD}` (or any `${NAME}` in `imap_server.password`) is read as "this rule's sign-in's password"; the name is kept in the file and no longer chooses the value.
- Changing a rule's server, port or user name never drops or renames a stored password: the rule finds the other sign-in's password, or reads "needs its password" until one is typed in the window. Undo of the change finds the old one. A password is only ever sent to the sign-in it was typed for, so a synced rule file or an AI app's rule change cannot redirect it.
- A password no rule uses any more is listed with the workspace's secrets, with Remove.
- **Unchanged:** secrets are scoped to one workspace and never in the folder; other rules' `${NAME}` secrets resolve by name as decided above; the AI key stays in `app.env`, unreachable from rules; a missing secret disables the rule, never runs it empty; the Connect card lists what is missing (per sign-in for email rules).
- A user name written as `${NAME}` (`imap_server.username`, as v0.3 allowed) resolves by name, as decided above, before the sign-in is formed (joint read L9).
- References: `design/specs/verticals/A-email-import.md` (B.2 "Secrets", Flow 6, Q16); its technical review T12, T38.
- **Confirmed and recorded:** the owner confirmed this text, 2026-12-17: "Confirm all three (Recommended)" (with the ADR-0021, ADR-0026 and ADR-0027 amendments of the same day); appended by S1502 with the email import design.

## Amendment (2026-12-19): the AI provider's address and request headers
Owner, 2026-12-19, in session: on mock-up 1, board 2 (verbatim): "Should there be a custom headers setting for the AI assistant? My own AI assistant is Hermes on a VPS and it is behind Cloudflare Access which needs custom headers."; on the AI Assistant design's Q1 (plain http without a key to another machine), verbatim: "A"; on Q2 (the provider and model to AI apps), verbatim: "A".
- **Request headers** (a name and a value, under Advanced) are secrets like the key: kept in `app/secrets/app.env`, never referenceable from rules, never shown back after saving (the name only), never logged.
- **Tied to the address:** the key and the request headers are saved with the origin of the provider's address and sent only there; changing the address (or the provider) to another host asks "Remove the key and request headers, or keep them for <new host>?", focus on Remove, and nothing is sent until it is answered.
- **The address:** the key, the request headers and every request go over https; plain http only to a loopback address (this computer: a local model). Redirects are not followed.
- **Who sees the provider:** its kind, address, model and header names reach the window (Settings) only; AI apps and the built-in assistant never get them (they are read only through `ai.provider.get` and `settings.app.get`, both window only).
- **Unchanged:** one app-level provider, model and key; "Allow AI in this workspace" (default on).
- References: `verticals/L-assistant.md` §A.3.1 AI Assistant, §B.7, AI0a2; A-email-import EM11.

## Amendment of 2026-12-19: Forget removes the workspace's secrets file (L-Workspaces)
Owner, 2026-12-19, on the L-Workspaces re-read (Q-A), verbatim: "As written + Forget (Rec.)". Forgetting a workspace removes its secrets file on this computer (`app/secrets/<key>.env`); the Forget dialog says "Its saved passwords on this computer are removed." Opening the folder again later gives it a new key, so the passwords are entered again (the Connect card's Needed rows). INV-25 as amended 2026-12-19.

## References

review:23 §1.3, §2, §2a, §7.3 Q1–Q2; review:13 §5 Q2; review:18 M-3; ADR-0017, ADR-0033, ADR-0034; INV-13, INV-15, INV-27; CAP-WS-ALLOW-AI, CAP-WS-SECRETS, CAP-WS-COPY-ITEM, CAP-WS-LIBRARY; ADR-0063.
