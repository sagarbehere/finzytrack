"""KERNEL, pure: the ledger's domain values that the ledger and the mirror both use (ARCHITECTURE.md §2.0, §2.4;
S1018, BL-1033). It depends only on the Beancount port and the file-system port's values (`fs.port`,
`fs.pathmodel`); `engine/.importlinter` holds it there (`engine-layers`, `cores-pure`).

`grammar` (account and currency grammar, the balance check), `values` (a number's text, a place, the content hash,
the account kinds, the exact context), `ledger_set` (the ledger set and its fingerprint), `paths` (a path's key), and
the `postings` rows read back: `booked` (the preview's baseline) and `found` (a reference's targets; BL-1034 makes
them one decoder).
"""
