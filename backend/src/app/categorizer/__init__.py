"""The categorizer: what a line's empty side could be, and why (A-import I9a, B-J4; ADR-0027; S1514).

One service for both callers, Import's session lines and Transactions' postings (L4-14), below the slices so neither
imports the other. `core.suggest.to_fill` names the one posting to fill, `ledger.read_ledger` reads what the ledger
teaches, `core.suggest.suggest` asks the tiers in their order. Nothing here writes, and nothing is held between calls:
the classifier and the per-workspace holder are BL-1560.
"""
