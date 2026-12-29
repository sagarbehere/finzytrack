"""Helpers other test modules use, moved out of `tests.mirror.test_query` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

REFUSED = (
    "PRAGMA table_info(m_postings)",
    "PRAGMA query_only = 0",
    "SELECT * FROM pragma_table_info('m_postings')",
    "SELECT name FROM PRAGMA_TABLE_LIST",
    "ATTACH DATABASE ':memory:' AS other",
    "ATTACH DATABASE '{dir}/attached.db' AS other",
    "VACUUM INTO '{dir}/copy.db'",
    "VACUUM",
    "CREATE TEMP TABLE t (a)",
    "CREATE TEMP VIEW v AS SELECT 1",
    "CREATE TABLE t (a)",
    "INSERT INTO m_meta VALUES ('k', 'v')",
    "WITH x AS (SELECT 1) INSERT INTO m_meta SELECT 'k', 'v' FROM x",
    "UPDATE m_meta SET value = 'x'",
    "DELETE FROM m_meta",
    "DROP VIEW postings",
    "BEGIN",
    "SAVEPOINT s",
    "ANALYZE",
    "REINDEX",
    "-- only a comment",
    "SELECT load_extension('{dir}/x')",
    "SELECT LOAD_EXTENSION('{dir}/x')",
    "SELECT fts3_tokenizer('simple')",
    "SELECT * FROM dbstat",
    "SELECT * FROM DBSTAT",
    "SELECT * FROM temp.sqlite_master",
    "SELECT * FROM sqlite_temp_master",
    # A read that names no column comes with no schema (verifier S0052 F2): the name is checked all the same.
    "SELECT count(*) FROM dbstat",
    "SELECT count(*) FROM dbstat('main', 1)",
    "SELECT (SELECT count(*) FROM dbstat) > 0",
    "SELECT EXISTS (SELECT 1 FROM dbstat)",
    "SELECT 1 FROM DBSTAT",
    "SELECT count(*) FROM pragma_table_info('m_meta')",
    "SELECT count(*) FROM pragma_module_list",
    "SELECT count(*) FROM temp.sqlite_master",
    "SELECT count(*) FROM sqlite_temp_master",
    "SELECT count(*) FROM fts3tokenize",
    "WITH dbstat AS (SELECT 1) SELECT count(*) FROM dbstat",  # a CTE named like one is refused too: harmless
)
