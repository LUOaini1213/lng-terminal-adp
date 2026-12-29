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
CELL = re.compile(r"\| ([^|]+) \| `results/(\w+)\.json#([^`]+)` \|")
RESULT = {n: json.loads((ROOT / "results" / f"{n}.json").read_text(encoding="utf-8"))
          for n in ("study", "web_board", "web_check", "web_mutations", "lighthouse", "billing")}


def test_there_are_numbers_to_check():
    assert len(CELL.findall(README)) == 27


@pytest.mark.parametrize("value, name, key", CELL.findall(README))
def test_readme_table(value, name, key):
    x = RESULT[name]
    for part in key.split("."):
        x = x[part]
    assert f"{x:,}" == value


def test_what_the_readme_says_about_the_board():
    text, check, light = " ".join(README.split()), RESULT["web_check"], RESULT["lighthouse"]
    board, n = RESULT["web_board"], RESULT["web_mutations"]["planted"]
    assert f"Changes tried: {board['ships_that_can_move']} ships" in text
    assert f"On {check['drawn']} changes drawn at random" in text and f"identical {check['identical']} times" in text
    assert text.count(f"at most {check['largest_curve_gap_m3']} m³") == 1
    assert f"{n} mistakes in the board" in text and RESULT["web_mutations"]["noticed"] == n
    import runpy
    assert set(runpy.run_path(str(ROOT / "tools" / "mutation_check_web.py"))["MUTANTS"][i][0] for i in range(n)) == set(RESULT["web_mutations"]["each"])
    assert f"gives {light['accessibility']} for accessibility and {light['performance']} for performance" in text and light["accessibility"] >= 95
    assert f"{board['ships_that_can_move']} 条船前后十天共 {board['answers']:,} 个答案" in text
    assert f"随机抽 {check['drawn']} 个" in text and f"最大相差 {check['largest_curve_gap_m3']} 立方米" in text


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


def test_most_refusals_are_the_customers_own_borrowing_limit():
    answers = json.loads((ROOT / "web" / "public" / "board.json").read_text(encoding="utf-8"))["answers"].values()
    no = [{r["rule"] for r in x["reasons"]} for a in answers for x in a.values() if x["status"] == "no"]
    own = sum("borrowing limit" in rules for rules in no)
    assert f"In {own} of the {len(no)} cases" in " ".join(README.split())


@pytest.mark.parametrize("slow", ["plan_a", "fewest_cuts"])
def test_a_slow_computer_does_not_turn_into_no_plan(monkeypatch, slow):
    from lngadp import planner, study

    def stop(kind):
        def f(case):
            raise kind("stopped")
        return f
    monkeypatch.setattr(planner, "plan_a", stop(planner.NoPlan))
    monkeypatch.setattr(planner, slow, stop(planner.OutOfTime))
    with pytest.raises(planner.OutOfTime):
        study.one_variant("base")


def test_the_same_request_on_the_board():
    a = json.loads((ROOT / "web" / "public" / "board.json").read_text(encoding="utf-8"))["answers"]["B15"]["214"]
    assert a["status"] == "consent" and [(o["ship"], abs(o["to"] - o["from"])) for o in a["others"]] == [("A18", 1)]
