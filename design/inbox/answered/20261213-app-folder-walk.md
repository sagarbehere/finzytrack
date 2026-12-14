# After tightening the app folder, how should Finzytrack check what is already inside it?
- Asked: 2026-12-13 by the orchestrator (S0323 = K1a, verifier round 3)
- blocks: S0323 (landing); K1b and the rest of BL-0518 wait behind it
- Rubric item: 6 (security posture); also ADR-0068 D6 (a third fix round on one mechanism needs the owner's options note)
- ADRs checked: ADR-0040 (and its 2026-12-13 note), ADR-0017: neither settles how entries already in the folder are checked. Your answer of 2026-12-13 on S0323 V2-1: "Yes, option b" (tighten a folder you own; refuse only one owned by another account).

## Context (plain language, a concrete example first)
Finzytrack's own app folder on Ubuntu is made group-writable by the desktop shell. Under your option b, Finzytrack removes that write access at start. Fix round 2 also added a one-time check of the folder's contents: if another account had planted a file in it while it was open (say a doctored `workspaces.json`), the start refuses.

The verifier found two problems with that check:
- **V3-1 High:** the check runs only on the start that tightens the folder. The next start sees an already-private folder, skips the check, and trusts the planted file. The refusal lasts one start.
- **V3-2 Medium:** a file disappearing during the check (the desktop window writes in that folder while starting) gives a false "other accounts may change the folder" refusal. In the verifier's test this happened on every start.

Likelihood: a planted file needs another account to have had write access to your app folder before, which is rare on a personal computer. The false refusal (V3-2) is likely on Linux once the desktop shell starts the backend (BL-0095).

## Options (cheapest first; mark Cheapest and Cleanest; PROCESS.md §5, IMP-0114)
1. **Drop the content check; tighten only (Cheapest).** State the limit: a file another account planted while the folder was open is not detected. Removes V3-1 and V3-2 by removing the mechanism; back to round 1's scope plus your option b.
2. **Check ownership of every entry at every start (Cleanest; Recommended).** A plain walk on each start checking only who owns each entry (a file that vanished mid-walk counts as gone); tighten only when the folder is open, as now. Fixes V3-1 and V3-2 in one change; measured 0.27 s for 50,000 files, a few milliseconds for a normal folder of a few hundred.
3. **Restore the folder's old mode after a refusal, so the next start checks again.** Keeps the folder open to others until you act; not recommended.

## Recommendation
Option 2: one small change closes both findings at a cost of milliseconds, and the design's "the start refuses such an entry" then holds on every start. Option 1 is a fair choice if you prefer the smallest mechanism: the planted-file case is rare. Mechanism history (the app-folder check, S0323): round 1 added the owner/mode refusal (RT-1); verifier round 2 found the Ubuntu false refusal (V2-1, your option b); fix round 2 added the content walk (implementer's addition); verifier round 3: V3-1 High (a), V3-2 Medium (a). Report: finzytrack-design session-1213/reviews/S0323-verifier-r3.md (repros in reviews/s0323-v3/). The other findings (a test gap; a stated limit for macOS ACLs) are fixed in the same round whatever you choose.

## Answer (owner, verbatim, with date)
The owner, 2026-12-14, in session, verbatim: **"As recommended for all 5 open questions."** For this question: option 2 (an owner check of every entry at every start; a vanished entry counts as gone; tighten only an open folder; any entry of another account refuses the start). Built in S0323 fix round 3 (journal `design/journal/S0323-agent-key-store.md`, Round 3).
