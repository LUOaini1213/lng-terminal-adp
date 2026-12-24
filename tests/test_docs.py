"""Every figure in the README tables and the one-page note must come from results/study.json."""
import json
import re
from datetime import datetime

import pytest

from lngadp.model import ROOT
from lngadp.study import recheck

STUDY = json.loads((ROOT / "results" / "study.json").read_text(encoding="utf-8"))
README = (ROOT / "README.md").read_text(encoding="utf-8")
PAGE = " ".join((ROOT / "docs" / "one_page.md").read_text(encoding="utf-8").split())
CELL = re.compile(r"\| ([^|]+) \| `results/study\.json#([^`]+)` \|")


def test_there_are_numbers_to_check():
    assert len(CELL.findall(README)) == 14


@pytest.mark.parametrize("value, key", CELL.findall(README))
def test_readme_table(value, key):
    x = STUDY
    for part in key.split("."):
        x = x[part]
    assert str(x) == value


def test_stored_plans_still_pass():
    assert recheck(STUDY) == []


def long(day: str) -> str:
    return f"{datetime.strptime(day, '%d %b'):%#d %B}" if __import__("os").name == "nt" else f"{datetime.strptime(day, '%d %b'):%-d %B}"


def test_the_example_in_words():
    c = STUDY["change_request"]
    assert (c["ship"], long(c["today"]), long(c["from"]), long(c["to"])) == ("B15", "16 May", "29 July", "3 August")
    assert [d for d, s in c["days"].items() if s == "can be given"] == [f"{d} Jul" for d in range(22, 32)]
    assert [d for d, s in c["days"].items() if s == "needs consent"] == [f"{d:02d} Aug" for d in range(1, 6)]
    assert c["others"] == [{"ship": "C10", "customer": "Cedar", "from": "05 Aug", "to": "06 Aug"}]
    assert [(x["rule"], x["first_day"]) for x in c["reasons"]] == [("berth with margin", "04 Aug")]
    assert [(x["rule"], x["first_day"]) for x in c["already_wrong_before"]] == [("tank bottom with margin", "12 Jun")]


def test_the_one_page_note():
    asked = {x["rule"]: x["first_day"] for x in STUDY["as_requested"]["problems"]}
    assert f"berths clash first, on {long(asked['berth'])}" in PAGE and f"lowest level on {long(asked['tank bottom'])}" in PAGE
    a = STUDY["plan_a"]
    assert f"Moving ships by {a['moved']} ship-days" in PAGE
    assert f"is {long(a['room']['on_'])}, with {a['room']['above_tank_bottom_m3']:,} m³ to spare" in PAGE
    first = STUDY["which_first"]
    assert first["A"]["given_up"] == 0 and first["A"]["store_windows_alone"] == 4 and "Four fit as the plan stands" in PAGE
    assert f"{first['B+10']['store_windows_alone']} fit." in PAGE and first["B+10"]["given_up"] == 1
    assert f"more than {first['B+10']['break_even']:.0f} times" in PAGE
    drop = STUDY["spot_gas"]["all_replacing_with_contract_ships_dropped"]
    assert all(v["ships"] == int(n) == len(v["dropped"]) for n, v in drop.items())


def test_statements_without_a_table():
    v = STUDY["what_changes_the_answer"]
    assert {k for k, x in v.items() if not x["plan"]} == {"opening stock 30 %", "strategic reserve 100,000 m3"}
    assert all(x["windows"] == x["upper_bound"] for x in v.values() if x["plan"])  # all solved to the end
    assert all(x["windows"] == x["upper_bound"] for x in STUDY["plan_b"].values())
    import runpy
    assert f"{len(runpy.run_path(str(ROOT / 'tools' / 'mutation_check.py'))['MUTANTS'])} mistakes were planted" in README
