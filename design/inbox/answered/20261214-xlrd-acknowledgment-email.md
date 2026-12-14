# xlrd's required acknowledgment holds its author's email address, which the privacy gate refuses: may the repo carry it?
- Asked: 2026-12-14 by the implementer of S0332 (BL-0512, the old .xls reader)
- blocks: S0332's hand-off commit (the reader, its tests and docs are done and green on disk, not committed)
- Rubric item: 4 (INV-23's privacy gate) and 6 (privacy posture)
- ADRs checked: ADR-0042, ADR-0054 (licence lists and acknowledgments: TatSu-LTS's sentence holds a web address, not an email); the answered note `answered/20261211-xlrd-licence-old-xls.md` (your choice to bundle xlrd with its acknowledgment in THIRD_PARTY_NOTICES); INV-23 and `scripts/privacy_scan.py` (any email outside example domains is refused; only `noreply@anthropic.com` is allowed). None settles an address a licence requires.

## Context (plain language, a concrete example first)
xlrd's licence says every copy we ship must keep this exact sentence: "This product includes software developed by David Giffin <and his email address>." So, as you decided, THIRD_PARTY_NOTICES must print it word for word, and our licence check compares the sentence in `licences.allow.toml` with the one in xlrd's licence file and refuses any difference.

The pre-commit privacy scan refuses every email address that is not an example one, to keep personal data out of this public repo. This address is not your data or a user's: it is a public author credit, printed in xlrd's own licence on PyPI. But the scan cannot tell, so the hand-off commit is refused (THIRD_PARTY_NOTICES, `licences.allow.toml`, the backlog's BL-0085 row and the licence check's test each hold it). I tried adding this one address to the scanner's allowed list; that is a loosening of a privacy gate, so it is yours, and it was refused.

## Options (cheapest first)
1. **Allow this one address in the privacy scan** (`ALLOWED_EMAILS` in `scripts/privacy_scan.py`, beside `noreply@anthropic.com`, with a comment citing xlrd's clauses 3 and 4 and your 2026-12-12 answer). Minutes of work; every other address is still refused. *Cheapest and cleanest*: one visible, reviewed entry says "this public address is required", and the notices stay exactly what ships.
2. **Per-line allow marks** (`privacy-scan: allow email`, the scan's existing escape) on each hand-written line, and the notices generator writing the mark on the acknowledgment line. About an hour. The shipped THIRD_PARTY_NOTICES would carry a scanner mark on that line, and each new file that quotes the sentence needs its own mark.
3. **Keep the address out of the repo**: commit the sentence with the address replaced, and have the packaging step (BL-0053, not built yet) write the real sentence into the notices it ships. About half a day now plus the packaging work; the committed notices would no longer be what ships, and the licence check would have to accept a sentence that differs from the licence.
4. **Switch to python-calamine now** (MIT, no acknowledgment; your recorded fallback): about a day; it does not report a cell's number format, so a number would lose the decimals the sheet shows (`1,234.50` read as `1234.5`; INV-06 keeps the written scale).

## Recommendation
Option 1: the address is a published author credit the licence makes us print, not personal data; one exact entry is the narrowest change and keeps the shipped notices honest. Review history: the privacy scan's allow lists were set in S0031 (verifier rounds on the history baseline, no High about the allow lists); nothing else changes. Until you answer, S0332's work stays uncommitted in the `lane/import` checkout.

## Answer (owner, verbatim, with date)

## Answer (owner, verbatim, with date)
"Add David Giffin's address" (owner, 2026-12-14, in session), after the orchestrator recommended option 1 (allow this one exact address in the privacy scan; Cheapest and Cleanest). Applied: `scripts/privacy_scan.py` `ALLOWED_EMAILS` gains the one address with its reason.
