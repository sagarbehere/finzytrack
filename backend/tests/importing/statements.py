"""Invented statement files and v0.3's rule files for the import reader's tests (S0282; INV-23: every name,
amount and date here is made up). They live in test code, not as `.csv` files, so the staged-file guard's export
rule never sees them (it leaves source code to the privacy scan, scripts/check_staged.py).

Each rule is transcribed key for key from v0.3's shipped seed rules, plus two keys: `column_count`, the number of
cells in the invented file (S0282 round 4: the rule states its columns, owner, "B: Rule states its columns
(Recommended)"; the true seed values come with real exports, slice I11), and `columns.balance`, where the bank's
export has a running balance column (BofA's column 4, Axis's column 6; S0282 round 2, F3: v0.4's seed rules map it,
slice I11, so a dated opening or closing balance row stays quiet, the owner's answer of 2026-12-10). The source
files: legacy worktree HEAD 0b2f855d, `backend/resources/seed_config/csv_rules/*.yaml`, and
`backend/app/templates/rules/csv-template.yaml`, as YAML loads them; reading the YAML files themselves comes with
the RuleStore (A-import slice I11). The files follow the layout each rule was written for (BofA: six summary lines
and a header row with a running balance; Axis: nineteen preamble lines, a header row, Dr and Cr columns and a
balance column, twenty footer rows counting the empty record after the last line break, as v0.3 counted them)."""

from __future__ import annotations

from typing import Final

# --- v0.3's seed rules (CAP-IMP-SEED-RULES), as YAML loads them -------------------------------------------------

BOFA_CHECKING_RULE: Final[dict[str, object]] = {
    "name": "BofA Checking",
    "separator": ",",
    "encoding": "utf-8",
    "skip_lines_start": 7,
    "skip_lines_end": 0,
    "date_format": "%m/%d/%Y",
    "decimal_separator": ".",
    "negate_amounts": False,
    "columns": {"date": 1, "payee": 2, "amount": 3, "balance": 4},
    "default_account": "Assets:Liquid:Checking:BofA",
    "default_currency": "USD",
    "column_count": 4,
}

BOFA_SAVINGS_RULE: Final[dict[str, object]] = {
    "name": "BofA Savings",
    "separator": ",",
    "encoding": "utf-8",
    "skip_lines_start": 7,
    "skip_lines_end": 0,
    "date_format": "%m/%d/%Y",
    "decimal_separator": ".",
    "negate_amounts": False,
    "columns": {"date": 1, "payee": 2, "amount": 3, "balance": 4},
    "default_account": "Assets:Liquid:Savings:BofA",
    "default_currency": "USD",
    "column_count": 4,
}

AXIS_NRE_RULE: Final[dict[str, object]] = {
    "name": "Axis Bank NRE Savings",
    "separator": ",",
    "encoding": "utf-8",
    "skip_lines_start": 19,
    "skip_lines_end": 20,
    "date_format": "%d-%m-%Y",
    "decimal_separator": ".",
    "negate_amounts": False,
    "columns": {"date": 1, "memo": 2, "payee": 3, "amount_debit": 4, "amount_credit": 5, "balance": 6},
    "default_account": "Assets:Liquid:Savings:AxisBank:NRE",
    "default_currency": "INR",
    "column_count": 7,
}

AXIS_NRO_RULE: Final[dict[str, object]] = {
    "name": "Axis Bank NRO Account",
    "separator": ",",
    "encoding": "utf-8",
    "skip_lines_start": 20,
    "skip_lines_end": 20,
    "date_format": "%d-%m-%Y",
    "decimal_separator": ".",
    "negate_amounts": False,
    "columns": {"date": 1, "payee": 3, "amount_debit": 4, "amount_credit": 5, "balance": 6},
    "default_account": "Assets:Liquid:Savings:AxisBank:NRO",
    "default_currency": "INR",
    "column_count": 7,
}

TEMPLATE_RULE: Final[dict[str, object]] = {
    "name": "My Bank Checking",
    "separator": ",",
    "encoding": "utf-8",
    "skip_lines_start": 0,
    "skip_lines_end": 0,
    "date_format": "%Y-%m-%d",
    "decimal_separator": ".",
    "columns": {"date": 1, "amount": 2, "payee": 3, "narration": 4},
    "default_account": "Assets:Bank:Checking",
    "default_currency": "USD",
    "negate_amounts": False,
    "column_count": 4,
}

SEED_RULES: Final = {
    "bofa-checking.yaml": BOFA_CHECKING_RULE,
    "bofa-savings.yaml": BOFA_SAVINGS_RULE,
    "axis-bank-nre.yaml": AXIS_NRE_RULE,
    "axis-bank-nro.yaml": AXIS_NRO_RULE,
    "csv-template.yaml": TEMPLATE_RULE,
}

# --- Files -----------------------------------------------------------------------------------------------------

# A-import's worked example (Finance meaning, board 3): opening 3,732.95, eight lines summing to +1,528.45, closing
# 5,261.40, in BofA's layout (rows 1-7 skipped by the rule; row 8 is the bank's own "beginning balance" row with no
# amount; rows 9-16 are the lines; row 17 is the empty record after the last line break).
BOFA_CHECKING_CSV: Final = """Description,,Summary Amt.
Beginning balance as of 03/01/2026,,"3,732.95"
Total credits,,"2,400.00"
Total debits,,"-871.55"
Ending balance as of 03/15/2026,,"5,261.40"

Date,Description,Amount,Running Bal.
03/01/2026,Beginning balance as of 03/01/2026,,"3,732.95"
03/02/2026,"CORNER BAKERY","-42.50","3,690.45"
03/03/2026,"CITY TRANSIT","-18.20","3,672.25"
03/05/2026,"PAYROLL NORTHWIND LTD","2,400.00","6,072.25"
03/07/2026,"GREEN GROCER","-96.10","5,976.15"
03/07/2026,"MUSEUM CAFE","-12.00","5,964.15"
03/10/2026,"TRANSFER TO SAVINGS","-250.00","5,714.15"
03/12/2026,"POWER AND LIGHT CO","-63.75","5,650.40"
03/14/2026,"AUTO LOAN PAYMENT","-389.00","5,261.40"
"""

_AXIS_PREAMBLE: Final = "".join(f"Statement header line {n} (invented)\n" for n in range(1, 20))
_AXIS_FOOTER: Final = "".join(f"Footer note line {n} (invented)\n" for n in range(1, 20))

# Rows 1-19 preamble, row 20 the column header, rows 21-27 data, rows 28-47 the footer (19 lines and the empty
# record after the last line break). Row 24: a withdrawal with "0.00" in the Cr column (L4-03); row 26: 31 February.
AXIS_NRO_CSV: Final = (
    _AXIS_PREAMBLE
    + "Tran Date,CHQNO,PARTICULARS,DR,CR,BAL,SOL\n"
    + '01-03-2026,,OPENING BALANCE,,,"50,000.00",\n'
    + '02-03-2026,,UPI/P2M/REF0001/CORNER BAKERY,420.00,,"49,580.00",0001\n'
    + '04-03-2026,,NEFT/SALARY NORTHWIND,,"85,000.00","1,34,580.00",0001\n'
    + '05-03-2026,,ATM-CASH WDL,"5,000.00",0.00,"1,29,580.00",0001\n'
    + '06-03-2026,,IMPS/P2A/RENT,"25,000.00",,"1,04,580.00",0001\n'
    + '31-02-2026,,ROW WITH AN IMPOSSIBLE DATE,100.00,,"1,04,480.00",0001\n'
    + '07-03-2026,,INT.CREDIT,,312.40,"1,04,792.40",0001\n'
    + _AXIS_FOOTER
)

# Rows 1-19 preamble (the NRE rule skips 19), row 20 the column header (not skipped: it has no amount), rows 21-23
# lines, rows 24-43 the footer.
AXIS_NRE_CSV: Final = (
    _AXIS_PREAMBLE
    + "Tran Date,CHQNO,PARTICULARS,DR,CR,BAL,SOL\n"
    + '02-03-2026,000101,CHQ PAID HOUSE PAINTER,"12,000.00",,"88,000.00",0002\n'
    + '03-03-2026,,INWARD REMITTANCE,," 1,50,000.00 ","2,38,000.00",0002\n'
    + '04-03-2026,,BANK CHARGES,59.00,,"2,37,941.00",0002\n'
    + _AXIS_FOOTER
)

# Every sign and date form of review:L3 D3 and A-import F6, under a rule like the template (day first, a header row).
EDGE_RULE: Final[dict[str, object]] = {
    "name": "Edge cases",
    "skip_lines_start": 1,
    "date_format": "%d/%m/%Y",
    "columns": {"date": 1, "amount": 2, "payee": 3, "narration": 4},
    "default_account": "Assets:Bank:Checking",
    "default_currency": "EUR",
    "column_count": 4,
}

EDGE_CSV: Final = """Date,Amount,Payee,Narration
02/03/2026,"1,234.00 Dr",SHOP A,a Dr suffix
03/03/2026,\u221245.00,SHOP B,a Unicode minus
04/03/2026,1.23E+05,SHOP C,scientific notation
05/03/2026,(12.00),SHOP D,parentheses
31/02/2026,10.00,SHOP E,an impossible date
06/03/2026 10:22,11.00,SHOP F,a date with a time
07/03/2026,,SHOP G,no amount
,13.00,SHOP H,no date
08/03/2026,abc,SHOP I,not a number
09/03/2026,"12,50",SHOP J,a decimal comma under a dot rule
10/03/2026,"$1,234.56",SHOP K,a currency symbol
11/03/2026,+5.00,SHOP L,a plus sign
12/03/2026,"500.00 Cr",SHOP M,a Cr suffix
13/03/2026,7,SHOP N,a whole number
5/3/2026,8.00,SHOP O,a one-digit day and month
"""

# A decimal comma, a semicolon separator and a trailing minus (review:L3 D3).
COMMA_RULE: Final[dict[str, object]] = {
    "name": "Decimal comma",
    "separator": ";",
    "skip_lines_start": 1,
    "date_format": "%d.%m.%Y",
    "decimal_separator": ",",
    "columns": {"date": 1, "amount": 2, "payee": 3},
    "column_count": 3,
}

COMMA_CSV: Final = """Datum;Betrag;Empfaenger
02.03.2026;1.234,56-;SHOP P
03.03.2026;-12,00;SHOP Q
04.03.2026;1.234,5;SHOP R
"""

# Month names (%b): v0.3's CSV reader knew no %b (review:L3 D3: the row was dropped); its XLS reader did.
MONTHS_RULE: Final[dict[str, object]] = {
    "name": "Month names",
    "date_format": "%d-%b-%Y",
    "columns": {"date": 1, "amount": 2, "payee": 3},
    "column_count": 3,
}

MONTHS_CSV: Final = """05-Oct-2026,-20.00,SHOP S
06-OCT-2026,-21.00,SHOP T
"""
