# S1517: decisions on flagged lines, and an import's totals (A-import I6, part P3)

## Brief
Part P3 of `S1515-import-draft-edits.md` ("Parts", E9, E13 and E14, "Shapes decided here", "Caps", "Acceptance tests", "Neighbours"): that brief binds here, and this one adds only what is P3's own.

- **Policy question** (PROCESS.md §3.1): answered in S1515's Brief, items 1 to 3 (the rows "A decision" and "`drafts.totals`"). The guesses, and the stated fact used instead:

  | # | The guess | The stated fact acted on instead |
  |---|---|---|
  | E9 | A line decided once stays decided | A decision is kept with a digest of the candidates the line listed then. "Decided" is that digest equal to the digest of the candidates listed now, worked out at each read. Not equal: the line needs review again and says what was decided before (`reopened`) |
  | E14 | Undoing "Keep" means "Leave out" | `undecided` is a value of its own: it takes the decision away |
  | D1 | A line whose candidates went away needs no decision any more | It was decided for other candidates: flagged again (a flag is never cleared by a file; S1510 RT2-3) |
  | D2 | A line with no candidate has nothing to decide | Any line may be left out: it is the only way out for a wrong statement line (S1515, item 1). Nothing is said to be flagged that was not |
  | D3 | Who decided is the import's owner, so it need not be kept | The caller the kernel admitted is kept with the decision, for I8's record |
  | D4 | The opening's sign follows from the closing's | A closing of 0.00 reads the same either way. The opening after the rule's sign is kept when the file is read, as the closing is |
  | D5 | Two files of one account can be added up | Never: overlapping files hold the same lines (E13). Each source has its own totals, in its one currency; there is no sum over sources |

  No inference is kept.
- **Goal:** keep a flagged line, leave it out, or take the decision back, one line per call; and read what each file adds up to and how many lines are still to decide.
- **Vertical design:** A-import B.2 (`import.drafts.update`, `import.drafts.totals`, "The Draft", "Matching"), Part A item 5 (A-J17, A-J23, A-J29), B.3, B.4; shared-layer §2.8.
- **Implements:** ADR-0027, ADR-0076; BL-1542 (2), (4) and (6), the operation half; J-D1, J-D4, B-J17, T3.
- **Owner's words:** "Every flagged line is decided by you one by one"; "Remove the bulk buttons"; for AI apps "A. Yes, one line at a time (recommended): the app is told to ask you first, and Activity shows what it decided. Finzytrack can't check that it really asked." ("yes one line at a time").
- **Capabilities:** CAP-IMP-REVIEW, CAP-IMP-DEDUPE, CAP-IMP-SESSION-PERSIST (in part).
- **Invariants touched:** INV-06, INV-09, INV-10, INV-14, INV-17, INV-22, INV-23.
- **Kind and weight:** product code (shipped); Full: a decision settles which lines are saved, and the totals are money. Verifier, data-safety and finance red teams, mutants.
- **Write path:** no ledger byte. The bytes protected are the user's decisions in `local/<key>/import-sessions/`: never lost, never applied to other candidates than those shown.
- **Session format:** a decision is a new kind of edit (shared-layer §2.8): format 5. A build before this one would show a line you left out as undecided.
- **Caps:** `decide` holds one line's id and one word, by its shape. `drafts.totals` takes one session id and reads the import once (at most 64 MiB).
- **Dependencies added:** none. **Boards:** none (no screen).
- **Not here:** the `needs` filter and the chips' own counts (P4), `stage_rows` (P5), hand lines (P6), the Save gate and Activity's record (I8), revalidation at a ledger change (I9).
- **Acceptance tests:** S1515's P3 line: `backend/tests/importing/test_drafts_decide.py`, `backend/tests/importing/test_drafts_totals.py`. *Must not pass:* two decisions in one call, in any shape; a decision in `edits` or `scope`; one that survives another candidate; one lost to a file that brings none; an undone Keep that reads "left out"; an evidence label deciding a line; another caller's import; totals that differ from the statement check's sum; a rounded sum; currencies added together; one line in two counts.
- **Neighbours:** a file added after a decision, with and without a new candidate; the candidates changed and changed back; an edit or a scope over a decided line; a fold between a decision and a file; a repeat of the request; a held, a proposed and a discarded import; an older build; the window's discard while an AI app decides.
- **Expected doc impact:** A-import B.2 (the two rows, The Draft, As built, the cost table) and B.7; shared-layer §2.8 (format 5); `capabilities.toml`; `mcp/jobs.py`; contracts and the generated client; the backlog.
- **Open questions:** none.
