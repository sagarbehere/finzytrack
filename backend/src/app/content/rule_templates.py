"""The parsing rules Finzytrack ships as read-only examples (CAP-IMP-SEED-RULES; A-import I11; S1537): v0.3's eight
CSV and spreadsheet rules (`resources/seed_config/` in the legacy line), each as the text of a rule file. Their keys and
values are v0.3's; only the opening comment is ours, since v0.3 copied them into the user's folder and told him to
delete what he did not need. None states `column_count`: v0.3 did not know it, so it is asked when a rule is used.
Bank names, example accounts and layouts only; nothing of any person. The email rules come with A-email-import EM2."""

from typing import Final

__all__ = ["RULE_TEMPLATES"]

RULE_TEMPLATES: Final[tuple[tuple[str, str], ...]] = (
    (
        "csv-axis-bank-nre.yaml",
        """\
# An example parsing rule shipped with Finzytrack. Check every line against your bank's file and your accounts.
# Add column_count, the number of columns in the file.
name: "Axis Bank NRE Savings"
separator: ","
encoding: "utf-8"
skip_lines_start: 19
skip_lines_end: 20
date_format: "%d-%m-%Y"
decimal_separator: "."
negate_amounts: false
columns:
  date: 1
  memo: 2
  payee: 3
  amount_debit: 4
  amount_credit: 5
default_account: "Assets:Liquid:Savings:AxisBank:NRE"
default_currency: "INR"
""",
    ),
    (
        "csv-axis-bank-nro.yaml",
        """\
# An example parsing rule shipped with Finzytrack. Check every line against your bank's file and your accounts.
# Add column_count, the number of columns in the file.
name: "Axis Bank NRO Account"
separator: ","
encoding: "utf-8"
skip_lines_start: 20   # Row 20 contains column headers (Tran Date, CHQNO, PARTICULARS, DR, CR, BAL, SOL)
skip_lines_end: 20     # Footer rows with disclaimers and legends
date_format: "%d-%m-%Y"
decimal_separator: "."
negate_amounts: false
columns:
  date: 1              # Tran Date column
  payee: 3             # PARTICULARS column (contains transaction descriptions/payees)
  amount_debit: 4      # DR column (money out)
  amount_credit: 5     # CR column (money in)
default_account: "Assets:Liquid:Savings:AxisBank:NRO"
default_currency: "INR"
""",
    ),
    (
        "csv-bofa-checking.yaml",
        """\
# An example parsing rule shipped with Finzytrack. Check every line against your bank's file and your accounts.
# Add column_count, the number of columns in the file.
name: "BofA Checking"
separator: ","
encoding: "utf-8"
skip_lines_start: 7
skip_lines_end: 0
date_format: "%m/%d/%Y"
decimal_separator: "."
negate_amounts: false
columns:
  date: 1
  payee: 2
  amount: 3
default_account: "Assets:Liquid:Checking:BofA"
default_currency: "USD"
""",
    ),
    (
        "csv-bofa-savings.yaml",
        """\
# An example parsing rule shipped with Finzytrack. Check every line against your bank's file and your accounts.
# Add column_count, the number of columns in the file.
name: "BofA Savings"
separator: ","
encoding: "utf-8"
skip_lines_start: 7
skip_lines_end: 0
date_format: "%m/%d/%Y"
decimal_separator: "."
negate_amounts: false
columns:
  date: 1
  payee: 2
  amount: 3
default_account: "Assets:Liquid:Savings:BofA"
default_currency: "USD"
""",
    ),
    (
        "xls-axis-nre.yaml",
        """\
# An example parsing rule shipped with Finzytrack. Check every line against your bank's file and your accounts.
# Add column_count, the number of columns in the file.
name: "Axis Bank NRE"
sheet_index: 0
skip_lines_start: 17
skip_lines_end: 28
date_format: "%d-%m-%Y"
columns:
  date: 2
  memo: 3
  payee: 4
  amount_debit: 5
  amount_credit: 6
default_account: "Assets:Liquid:Savings:AxisBank:NRE"
default_currency: "INR"
""",
    ),
    (
        "xls-axis-nro.yaml",
        """\
# An example parsing rule shipped with Finzytrack. Check every line against your bank's file and your accounts.
# Add column_count, the number of columns in the file.
name: "Axis Bank NRO"
sheet_name: "Statement"
skip_lines_start: 18
skip_lines_end: 28
date_format: "%d-%m-%Y"
columns:
  date: 2
  payee: 4
  memo: 3
  amount_debit: 5
  amount_credit: 6
default_account: "Assets:Liquid:Savings:AxisBank:NRO"
default_currency: "INR"
""",
    ),
    (
        "xls-icici-current.yaml",
        """\
# An example parsing rule shipped with Finzytrack. Check every line against your bank's file and your accounts.
# Add column_count, the number of columns in the file.
name: "ICICI Bank Current Account"
sheet_index: 0
skip_lines_start: 17
skip_lines_end: 37
date_format: "%d/%b/%Y"
columns:
  date: 4
  memo: 6
  payee: 7
  amount_debit: 8
  amount_credit: 9
default_account: "Assets:Liquid:Checking:ICICI"
default_currency: "INR"
""",
    ),
    (
        "xls-icici-savings.yaml",
        """\
# An example parsing rule shipped with Finzytrack. Check every line against your bank's file and your accounts.
# Add column_count, the number of columns in the file.
name: "ICICI Bank Savings"
sheet_index: 0
skip_lines_start: 13
skip_lines_end: 28
date_format: "%d/%m/%Y"
columns:
  date: 4
  payee: 6
  amount_debit: 7
  amount_credit: 8
default_account: "Assets:Liquid:Savings:ICICI"
default_currency: "INR"
""",
    ),
)
"""Each example's file name and text."""
