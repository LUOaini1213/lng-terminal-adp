"""The stored answers behind the web board, and the words it shows."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

import build_web_data as w
from lngadp import changes as ch
from lngadp import checker as c
from lngadp import planner as pl
from lngadp.model import HOURS, ROOT, make_case

CASE, PLAN = make_case(), w.plan_in_force()
BOARD = json.loads(w.BOARD.read_text(encoding="utf-8"))
STORED = [(s, int(d), a) for s, days in BOARD["answers"].items() for d, a in days.items()]
OWNER = {s.id: s.customer for s in CASE.ships}


def some(status: str, n: int):
    found = [x for x in STORED if x[2]["status"] == status]
    return [found[i] for i in np.random.default_rng(7).choice(len(found), min(n, len(found)), replace=False)]


def test_the_stored_file_belongs_to_this_code_and_these_inputs():
    assert BOARD["fingerprint"] == w.fingerprint(), "run python tools/build_web_data.py"
    assert json.loads(w.SUMMARY.read_text(encoding="utf-8")) == w.summary(BOARD)


def test_every_ship_that_can_move_has_an_answer_for_every_day():
    assert set(BOARD["answers"]) == {s for s, d in PLAN.items() if d >= 59}  # 1 March
    for s, days in BOARD["answers"].items():
        assert sorted(map(int, days)) == [d for d in range(PLAN[s] - 10, PLAN[s] + 11) if 59 <= d <= 362 and d != PLAN[s]]


def test_days_to_try_end_at_the_lock_and_at_the_end_of_the_year():
    assert w.days_to_try(62) == [59, 60, 61, *range(63, 73)] and w.days_to_try(358) == [*range(348, 358), 359, 360, 361, 362]


def test_every_no_names_a_rule_the_page_can_explain():
    for _, _, a in STORED:
        assert (a["status"] == "free") == (not a.get("reasons"))
        assert (a["status"] == "consent") == bool(a.get("others"))
        assert all(r["rule"] in BOARD["rules"] and r["text"].endswith(".") for r in a.get("reasons", []))


def test_a_yes_is_a_yes():
    for ship, day, _ in some("free", 40):
        assert ch.judge(CASE, PLAN, {**PLAN, ship: day}) == ()


def test_with_the_moves_of_the_others_the_day_works_and_without_them_it_does_not():
    for ship, day, a in some("consent", 25):
        alone = {**PLAN, ship: day}
        assert ch.judge(CASE, PLAN, alone)
        for o in a["others"]:
            assert PLAN[o["ship"]] == o["from"] >= 59 and OWNER[o["ship"]] != OWNER[ship] and abs(o["to"] - o["from"]) <= 7
        assert ch.judge(CASE, PLAN, {**alone, **{o["ship"]: o["to"] for o in a["others"]}}) == ()


def test_two_answers_worked_out_again():
    for ship, day, a in some("consent", 1) + some("no", 1):
        again = w.as_json(ch.change_date(CASE, PLAN, ship, [day])[0])
        # two ways can cost the same number of days; which one the solver names may differ between computers
        days = lambda x: sum(abs(o["to"] - o["from"]) for o in x.get("others", []))
        assert (again["status"], again.get("reasons"), days(again)) == (a["status"], a.get("reasons"), days(a))


def test_running_out_of_time_is_not_a_no():
    ship, day, _ = some("consent", 1)[0]
    with pytest.raises(pl.OutOfTime):
        ch.change_date(CASE, PLAN, ship, [day], seconds=1e-6)


def test_a_way_found_when_time_ran_out_is_not_called_the_fewest_moves(monkeypatch):
    ship, day, _ = some("consent", 1)[0]
    monkeypatch.setattr(pl.Program, "solve", lambda self, *_, **__: (None, SimpleNamespace(status=1, message="time limit")))
    with pytest.raises(pl.OutOfTime):
        ch.change_date(CASE, PLAN, ship, [day])


def test_the_line_without_ships_is_straight_between_two_days():
    base, h = w.without_ships(CASE), np.arange(HOURS)
    high, low = c.lines(CASE, {})
    for name, line in (("plan", c.stock(CASE, {})), ("high", high), ("low", low)):
        edges = np.array(base[name])
        between = edges[h // 24] + (edges[h // 24 + 1] - edges[h // 24]) * (h % 24 + 1) / 24
        assert np.abs(between - line).max() < 0.2


@pytest.mark.parametrize("problem, text", [
    (("berth", 214, 1, "A18, B15, C10"), "A18, B15 and C10 would need three berths at once on 3 Aug; there are two."),
    (("tank bottom with margin", 246, 28781.4, "terminal"),
     "If ships come late and send-out is high, the tanks could fall below their lowest level from 4 Sep, by up to 28,781 m³."),
    (("tank top with margin", 59, 0.2, "terminal"),
     "If ships come early and send-out is low, the tanks could pass their highest level from 1 Mar, by up to 1 m³."),
    (("borrowing limit", 244, 10851, "Dogwood"), "Dogwood would borrow 10,851 m³ more gas than allowed, from 2 Sep."),
    (("ships per month", 212, 1, "terminal"), "Aug would have 1 ship more than the monthly limit."),
])
def test_rules_in_words(problem, text):
    assert w.sentence(c.Problem(*problem)) == text


def test_an_answer_without_proof_is_marked():
    r = (c.Problem("borrowing limit", 244, 1, "Dogwood"),)
    assert "unproven" not in w.as_json(ch.Answer(5, ch.NO, r)) and w.as_json(ch.Answer(5, ch.NO, r, (), False))["unproven"]


def test_a_part_from_other_inputs_is_not_used(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "PARTS", tmp_path)
    (tmp_path / "B15.json").write_text(json.dumps({"fingerprint": "old", "ship": "B15", "answers": []}))
    assert w.stored("B15", "new") is None and w.stored("B15", "old") == {} and w.stored("B16", "new") is None


def test_the_simple_method_is_counted_as_described():
    limit, margin = {"rule": "berth"}, {"rule": "berth with margin"}
    s = w.summary({"ships": [1, 2, 3], "answers": {"X": {
        "1": {"status": "free"}, "2": {"status": "no", "reasons": [margin]}, "3": {"status": "consent", "reasons": [margin], "others": [1]},
        "4": {"status": "no", "reasons": [limit, margin]}}}})
    assert s["by_status"] == {"free": 1, "consent": 1, "no": 2} and s["ships_locked"] == 2 and s["no_without_a_rule"] == 0
    assert s["limits_only_method"] == {"says_yes": 3, "of_these_need_consent": 1, "of_these_not_possible": 1}


def test_the_page_was_compared_with_the_planner():
    x = json.loads((ROOT / "results" / "web_check.json").read_text(encoding="utf-8"))
    assert x["identical"] == x["drawn"] == 100 and x["different"] == [] and x["largest_curve_gap_m3"] < 1
    assert x["fingerprint"] == BOARD["fingerprint"]
    assert min(x["drawn_by_status"].values()) > 0
