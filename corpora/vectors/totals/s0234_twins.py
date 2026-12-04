"""Totals corpus plugin (S0234, synthetic): for each transaction tagged #twin, a copy with its first leg moved to
Expenses:Fees. The copy keeps the entry's metadata (its place and `id:`), date, payee, narration and source leg, so it
is alike in TransactionId, content hash and metadata, the case only the mirror's transaction ordinal tells apart."""

from beancount.core import data

__plugins__ = ["twins"]


def twins(entries, options_map):
    out = []
    for e in entries:
        out.append(e)
        if isinstance(e, data.Transaction) and "twin" in (e.tags or ()):
            first = e.postings[0]._replace(account="Expenses:Fees")
            out.append(e._replace(postings=[first, *e.postings[1:]]))
    return out, []
