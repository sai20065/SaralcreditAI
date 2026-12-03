from datetime import date

from backend import own_answers as own
from backend.connectors import csvimport


def test_questions_that_are_not_about_own_records_are_left_alone():
    for question in ("What is the current GST rate on cotton fabric?", "How can I increase my sales?",
                     "Am I eligible for a MUDRA loan for my sales business?", "Who can apply for PMEGP?"):
        assert own.books(None, 1, question) is None, question
        assert own.detail(None, 1, question) is None, question


def test_periods():
    today = date(2026, 12, 1)
    assert own._period("What were my sales last month?", today)[:2] == (date(2026, 11, 1), date(2026, 12, 1))
    assert own._period("my spending in October", today)[:2] == (date(2026, 10, 1), date(2026, 11, 1))
    assert own._period("my sales in December 2025", today)[:2] == (date(2025, 12, 1), date(2026, 1, 1))
    assert own._period("may I know my total sales", today)[0] is None
    assert own._period("my sales this year", today)[:2] == (date(2026, 4, 1), date(2027, 4, 1))


def test_supplier_file_accepts_both_column_names():
    for header in ("supplier_gstin,invoice_no,taxable,tax", "supplier_gstin,invoice_no,taxable_value,tax_amount"):
        line = csvimport.parse_gstr2b(header + "\n29AAAAA0000A1Z5,P1,100,5")[0]
        assert (line["taxable_paise"], line["tax_paise"]) == (10000, 500)
