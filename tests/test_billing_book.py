"""The stored bills, results and workbook belong to this code, and the README quotes them correctly."""
import csv
import json
import runpy
import zipfile

import changed_copy
import make_bills as made
import openpyxl
import pytest
from test_billing import SINGLE_MISTAKES, SMALL_MISTAKES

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
    shown["Bills"]["S5"].value += 0.01  # one cent is noticed
    assert [x.split(":")[0] for x in compare(shown, want, within=0.0005)] == ["Bills!S5"]


def test_the_stored_formulas_are_the_ones_this_code_writes(built):
    book, want = built
    plain = lambda f: f.replace(" ", "").replace("'", "").upper()
    for path in (bb.PATH, changed_copy.PATH):
        found = {(s.title, c.coordinate): c.value for s in openpyxl.load_workbook(path) for row in s.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")}
        assert found.keys() == want.keys()
        assert [k for k in want if plain(found[k]) != plain(book[k[0]][k[1]].value)] == []


def test_the_formulas_follow_when_a_user_changes_yellow_cells():
    """tests/changed_bills.xlsx is the stored workbook with other bills, bookings, certificates, rates, payments and securities typed in."""
    cells, (_, want) = changed_copy.changed_cells(), changed_copy.build()
    shown = openpyxl.load_workbook(changed_copy.PATH, data_only=True)
    typed = lambda v: v or None
    assert [k for k, v in cells.items() if typed(shown[k[0]][k[1]].value) != typed(v)] == []
    assert compare(shown, want, within=0.0005) == []
    assert f"{len(cells)} yellow cells" in README
    lines = [[shown["Bills"][f"{c}{r}"].value for c in "DEPQRST"] for r in range(4, 4 + STORED["score"]["lines_on_the_bills"])]
    assert {x[3] for x in lines} == {*bb.CAUSES, "ok"}  # every branch of the formula is used
    of = lambda charge, reference: [x[2:] for x in lines if x[:2] == [charge, reference] and x[2:4] != ["ok", "ok"]]
    assert of("throughput", "A02") == of("throughput", "B02") == [["ok", "wrong rate or unit shown", 0, 0, 0]]
    assert of("port dues", "C02") == [["ok", "not explained", 0, 0.01, 0]]
    assert [x[:2] for x in of("throughput", "D08")] == [["wrong month", "old tariff"]] and [x[:2] for x in of("LNG credited", "C09")] == [["wrong month", "retainage taken twice"]]
    assert of("surveyor", "SV050") == [["ok", "billed twice", 0, 4500, 0]] and of("LNG credited", "D05") == [["ok", "billed twice", 0, 0, 158000]]
    row = next(r for r in range(4, 480) if shown["Expected"][f"A{r}"].value == "reload credit|SR1")  # a booking cancelled in time
    assert [shown["Expected"][f"{c}{row}"].value for c in "CFM"] == [4, -3788570, "missing"]
    assert next(x for x in shown["Summary"].iter_rows(values_only=True) if x[0] == "missing credit")[1:3] == (1, 795599.7)  # 3,788,570 at the changed rate of 0.21


def test_red_lines_are_where_the_note_says():
    shown = openpyxl.load_workbook(bb.PATH, data_only=True)
    bills, expected = shown["Bills"], shown["Expected"]
    here = sum((bills[f"P{r}"].value, bills[f"Q{r}"].value) != ("ok", "ok") for r in range(4, bills.max_row + 1))
    there = sum(expected[f"M{r}"].value == "missing" for r in range(4, expected.max_row + 1))
    assert (here, there) == (6, 2) and f"{here} red lines here, {there} on Expected" in bills["A2"].value
    for sheet in ("Bills", "Expected", "Credit", "Security", "Stock"):
        assert [rule.dxf.fill.bgColor.rgb[-6:] for area in openpyxl.load_workbook(bb.PATH)[sheet].conditional_formatting for rule in area.rules] == ["F8CBAD"], sheet


def test_a_bill_line_without_a_record_does_not_stop_the_workbook(monkeypatch):
    real = b.table
    monkeypatch.setattr(b, "table", lambda n: real(n) + [{**real(n)[0], "reference": "A99"}] if n == "bills" else real(n))
    assert "no record for this line" in {v for (sheet, cell), v in bb.build()[1].items() if sheet == "Bills" and cell[0] == "Q"}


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
    assert f"{SMALL_MISTAKES:,} small ones" in README
    n = len(runpy.run_path(str(b.ROOT / "tools" / "mutation_check_billing.py"))["MUTANTS"])
    assert f"{n} mistakes in the bill check" in README


def test_the_credit_table_in_the_readme():
    day = lambda d: f"{d.day} {d:%B}"
    rows = credit.year(b.should_be())
    short = {s.customer: [r for r in rows if r.customer == s.customer and r.cover == "SHORT"] for s in credit.read_security()}
    worst = {who: max(-r.headroom for r in x) / 1e6 for who, x in short.items() if x}
    assert max(worst, key=worst.get) == "Birch" and short["Birch"][0].headroom == min(r.headroom for r in rows)
    assert f"USD {worst['Birch']:.2f} million it owes on {day(short['Birch'][0].day)} has no cover at all" in README
    assert f"Cedar is short by {worst['Cedar']:.2f} million on {day(short['Cedar'][0].day)}" in README and len(short["Cedar"]) == 1
    assert f"Dogwood by up to {worst['Dogwood']:.2f} million from {day(short['Dogwood'][0].day)} to {day(short['Dogwood'][-1].day)}" in README
    for s in credit.read_security():
        mine = [r for r in rows if r.customer == s.customer]
        top, first = max(mine, key=lambda r: r.exposure), next((r for r in mine if r.action != "none"), None)
        until = f", valid until {day(s.expires)}" if s.expires and s.expires.year == 2027 else ""
        assert f"| {s.customer} | {s.kind}, {s.amount / 1e6:.2f}{until} | {top.exposure / 1e6:.2f} on {day(top.day)} | {day(first.day) + ': ' if first else 'nothing'}" in README
