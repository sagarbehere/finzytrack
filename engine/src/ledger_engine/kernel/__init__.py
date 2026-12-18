"""KERNEL, pure: the ledger's domain values that the ledger and the mirror both use (ARCHITECTURE.md §2.0, §2.4;
S1018, BL-1033). It depends only on the Beancount port and the file-system port's values (`fs.port`,
`fs.pathmodel`); `engine/.importlinter` holds it there (`engine-layers`, `cores-pure`).

`grammar` (account and currency grammar, the balance check), `values` (a number's text, the content hash, the
account kinds, the engine's one exact context), `place` (every reader of an entry's `filename` and `lineno`),
`ledger_set` (the ledger set and its fingerprint), `paths` (a path's key, the encrypted files' suffixes), and `booked`
(the one decoder of the mirror's `postings` rows, S1019, BL-1034).
"""
