"""The stored bills, results and workbook belong to this code, and the README quotes them correctly."""
import csv
import json
import runpy
import zipfile

import make_bills as made
import openpyxl
import pytest
from test_billing import SINGLE_MISTAKES

from lngadp import billing as b
from lngadp import billing_book as bb
from lngadp import credit
from lngadp.workbook import compare

README = " ".join((b.ROOT / "README.md").read_text(encoding="utf-8").split())
STORED = json.loads(b.OUT.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def built():
    return bb.build()


def test_the_stored_figures_are_what_the_code_works_out():
    assert json.loads(json.dumps(b.compute())) == STORED


def test_the_stored_records_and_bills_are_what_the_script_makes():
    as_text = lambda rows: [{k: str(v) for k, v in x.items()} for x in rows]
    certificates, invoices = made.records()
    bills, key = made.planted(made.right_bills())
    for name, rows in (("certificates", certificates), ("surveyor_invoices", invoices), ("payments", made.payments()), ("bills", bills), ("bills_key", key)):
        with open(b.DATA / f"{name}.csv", encoding="utf-8", newline="") as f:
            assert list(csv.DictReader(f)) == as_text(rows), name


def test_every_formula_cell_shows_the_value_of_the_module(built):
    want = built[1]
    shown = openpyxl.load_workbook(bb.PATH, data_only=True)
    assert compare(shown, want, within=0.0005) == []
    assert f"all {len(want):,} formula cells of the bill workbook" in README
    shown["Bills"]["P5"].value += 0.01  # one cent is noticed
    assert [x.split(":")[0] for x in compare(shown, want, within=0.0005)] == ["Bills!P5"]


def test_the_stored_formulas_are_the_ones_this_code_writes(built):
    book, want = built
    found = {(s.title, c.coordinate): c.value for s in openpyxl.load_workbook(bb.PATH) for row in s.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")}
    plain = lambda f: f.replace(" ", "").replace("'", "").upper()
    assert found.keys() == want.keys()
    assert [k for k in want if plain(found[k]) != plain(book[k[0]][k[1]].value)] == []


def test_a_bill_line_without_a_record_does_not_stop_the_workbook(monkeypatch):
    real = b.table
    monkeypatch.setattr(b, "table", lambda n: real(n) + [{**real(n)[0], "reference": "A99"}] if n == "bills" else real(n))
    assert "no record for this line" in {v for (sheet, cell), v in bb.build()[1].items() if sheet == "Bills" and cell[0] == "O"}


def test_the_file_names_nobody():
    with zipfile.ZipFile(bb.PATH) as z:
        assert "docProps/custom.xml" not in z.namelist()
    p = openpyxl.load_workbook(bb.PATH).properties
    assert (p.creator, p.lastModifiedBy) == ("lngadp", "lngadp")


def test_what_the_readme_says():
    f = {x["cause"]: x for x in STORED["findings"]}
    assert f"{f['missing credit']['off_usd']:,.2f}" in README and f"{-f['cubic metres billed as MMBtu']['off_usd']:,.2f}" in README
    assert f"gets back USD {-STORED['year_end']['Cedar']['to_settle_usd']:,.2f}" in README
    assert f"{-f['retainage taken twice']['off_m3']:,.0f} m³ of LNG" in README
    assert f"{SINGLE_MISTAKES:,} single mistakes" in README and f"{sum(x.quantity != 0 for x in b.should_be())} right lines" in README
    n = len(runpy.run_path(str(b.ROOT / "tools" / "mutation_check_billing.py"))["MUTANTS"])
    assert f"{n} mistakes in the bill check" in README


def test_the_credit_table_in_the_readme():
    day = lambda d: f"{d.day} {d:%B}"
    rows = credit.year(b.should_be())
    for s in credit.read_security():
        mine = [r for r in rows if r.customer == s.customer]
        top, first = max(mine, key=lambda r: r.exposure), next((r for r in mine if r.action != "none"), None)
        until = f", valid until {day(s.expires)}" if s.expires and s.expires.year == 2027 else ""
        assert f"| {s.customer} | {s.kind}, {s.amount / 1e6:.2f}{until} | {top.exposure / 1e6:.2f} on {day(top.day)} | {day(first.day) + ': ' if first else 'nothing'}" in README
