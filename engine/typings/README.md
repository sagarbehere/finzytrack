# typings/: local type stubs for the parts of the pinned Beancount (3.2.3, ADR-0004) that carry no type information

pyright (strict, EP-22) reads these in place of the library's own modules (`stubPath` defaults to `typings`). Each
stub replaces its whole module for the type checker, so it declares exactly the names the engine and its tests
use, with the types the pinned Beancount's code has (read from its source, S0049; re-read for 3.2.3 in S0213, where only
`interpolate.infer_tolerances` changed: its `mode`). Only `ledger_engine.ledger.beancount_port`
imports Beancount in product code (INV-02); the engine's tests may too. A Beancount upgrade (ADR-0004) re-reads
every stub against the new source.
