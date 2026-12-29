"""results/plan.xlsx holds live formulas and the values WPS calculated for them. Both must match the program."""
import json

import openpyxl
import pytest

from lngadp import workbook as w


@pytest.fixture(scope="module")
def made():
    return w.build()


def test_every_formula_cell_shows_the_value_worked_out_by_the_program(made):
    _, want = made
    shown = openpyxl.load_workbook(w.PATH, data_only=True)
    assert w.compare(shown, want) == []
    assert f"all {len(want):,} formula cells" in (w.ROOT / "README.md").read_text(encoding="utf-8")
    # the comparison notices one changed cell and one emptied cell
    shown["Daily"]["E100"].value += 5
    shown["Plan"]["K5"].value = None
    assert [x.split(":")[0] for x in w.compare(shown, want)] == ["Plan!K5", "Daily!E100"]


def test_the_stored_formulas_are_the_ones_this_code_writes(made):
    book, want = made
    stored = openpyxl.load_workbook(w.PATH)
    found = {(s.title, c.coordinate): c.value for s in stored for row in s.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")}
    plain = lambda f: f.replace(" ", "").replace("'", "").upper()
    assert found.keys() == want.keys()
    assert [k for k in want if plain(found[k]) != plain(book[k[0]][k[1]].value)] == []


def test_a_broken_limit_turns_red(monkeypatch, tmp_path):
    """Move a ship onto two others: the flag says CHECK, and the format for CHECK has a colour that a spreadsheet program shows."""
    study = json.loads(w.OUT.read_text(encoding="utf-8"))
    study["plans"]["A"]["A05"] = study["plans"]["A"]["D03"]  # C04, D03 and now A05 within two days
    monkeypatch.setattr(w, "OUT", tmp_path / "study.json")
    w.OUT.write_text(json.dumps(study), encoding="utf-8")
    flags = [cell for (sheet, cell), v in w.build()[1].items() if sheet == "Daily" and cell[0] == "J" and v == "CHECK"]
    assert "J73" in flags  # 11 March: three ships at two berths
    for cell in flags:
        rules = [rule for area in openpyxl.load_workbook(w.PATH)["Daily"].conditional_formatting if cell in area.sqref for rule in area.rules]
        assert [(rule.operator, rule.formula, rule.dxf.fill.bgColor.rgb[-6:]) for rule in rules] == [("equal", ['"CHECK"'], "F8CBAD")]


def test_the_file_names_nobody():
    import zipfile
    with zipfile.ZipFile(w.PATH) as z:
        assert "docProps/custom.xml" not in z.namelist()
    p = openpyxl.load_workbook(w.PATH).properties
    assert (p.creator, p.lastModifiedBy) == ("lngadp", "lngadp")
