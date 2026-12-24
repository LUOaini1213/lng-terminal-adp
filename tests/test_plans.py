"""The planner against full enumeration, and the answers to change requests."""
import itertools
from dataclasses import replace
from datetime import date

import numpy as np
import pytest

from lngadp import changes as ch
from lngadp import checker as c
from lngadp import model as m
from lngadp import planner as pl

P = m.read_assumptions()
V = P["cargo_m3"]


def small(seed):
    """Two customers, four ships, moves of up to two days: 625 plans, all of which can be tried."""
    rng = np.random.default_rng(seed)
    p = {**P, "flex_days": 2, "opening": 0.55, "borrow_m3": 60000}
    days = sorted(int(x) for x in rng.integers(4, 15, 4))
    ships = tuple(m.Ship(f"{'AB'[i % 2]}{i}", ("Ash", "Beech")[i % 2], d, V) for i, d in enumerate(days))
    use = np.where(np.arange(m.DAYS) < 45, 9000.0 + 1000 * rng.integers(0, 6), 7600.0)
    own = 760000 * 0.5 / 2
    who = tuple(m.Customer(n, 2, y, 420000.0, own) for n, y in (("Ash", 2013), ("Beech", 2016)))
    k = m.Case(p, who, ships, {"Ash": use, "Beech": use})
    # judge the first 40 days only: afterwards nothing arrives and the tanks simply run dry
    return replace(k, sendout={n: np.where(np.arange(m.DAYS) < 40, u, 0.0) for n, u in k.sendout.items()}, p={**p, "sendout_min_m3d": 0})


@pytest.mark.parametrize("seed", range(8))
def test_plan_a_equals_the_best_of_all_plans(seed):
    k = small(seed)
    best = None
    for shifts in itertools.product(range(-2, 3), repeat=4):
        plan = {s.id: s.requested + d for s, d in zip(k.ships, shifts)}
        moved = sum(map(abs, shifts))
        if (best is None or moved < best) and not c.check(k, plan):
            best = moved
    if best is None:
        with pytest.raises(pl.NoPlan):
            pl.plan_a(k)
    else:
        assert pl.plan_a(k).moved == best


def test_the_small_cases_are_not_all_easy():
    found = []
    for seed in range(8):
        try:
            found.append(pl.plan_a(small(seed)).moved)
        except pl.NoPlan:
            found.append(None)
    assert len(set(found)) >= 3  # some need no move, some need several


@pytest.fixture(scope="module")
def year():
    k = m.make_case()
    return k, pl.plan_a(k)


def test_year_plan(year):
    k, a = year
    assert c.check(k, a.plan) == [] and len(a.plan) == 80
    assert c.check(k, {s.id: s.requested for s in k.ships})  # the requests themselves do not work
    assert pl.plan_a(k).plan == a.plan  # same plan every time


def test_one_window_is_offered_exactly_where_the_checker_allows_it(year):
    k, a = year
    q = pl.Program(k, pl.store_and_reload(k), fixed=a.plan)
    base, rows, lo, hi = np.concatenate([np.ones(q.nx), np.zeros(q.ny)]), pl.vstack(q.rows).tocsc(), np.concatenate(q.lo), np.concatenate(q.hi)
    by_program = lambda d: bool(np.all((v := rows @ base + rows[:, q.nx + d].toarray().ravel()) <= hi + 1e-6) and np.all(v >= lo - 1e-6))
    days = range(3, 325, 3)
    said = [by_program(d) for d in days]
    allowed = [not c.check(k, a.plan, (c.Extra(d, V, stay=30),)) for d in days]
    assert said == allowed and 3 <= sum(said) < len(days) / 2


def test_windows_work_with_and_without_the_spot_ships(year):
    k, a = year
    r = pl.windows(k, a.plan, pl.store_and_reload(k))
    assert len(r.extras) == r.bound > 0
    assert c.check(k, a.plan, r.extras) == [] and c.check(k, a.plan) == []


def test_spot_gas_that_replaces_contract_gas_needs_a_contract_ship_dropped(year):
    k, a = year
    lead = int(P["spot_lead_days"])
    assert len(pl.windows(k, a.plan, pl.spot_regas(k, 1.0), lead).extras) == 0
    ships, dropped = pl.replacing_with_cuts(k, a.plan, 2, lead)
    assert ships == 2 and len(dropped) == 2


def seen_from(k, plan, today, below=0.0):
    planned = {x.name: c.balances(k, plan)[x.name][today * 24 - 1] for x in k.customers}
    total = sum(planned.values())
    return ch.at_date(k, plan, today, {n: v - below * v / total for n, v in planned.items()})


def test_real_stock_moves_the_whole_line_and_keeps_the_ledgers_equal(year):
    k, a = year
    now = seen_from(k, a.plan, 135, 30000)
    assert c.stock(now, a.plan)[-1] == pytest.approx(c.stock(k, a.plan)[-1] - 30000)
    assert c.three_ledgers_agree(now, a.plan) < 1e-6
    assert c.check(seen_from(k, a.plan, 135), a.plan) == []


def test_answers(year):
    k, a = year
    now = seen_from(k, a.plan, 135, 30000)
    old = a.plan["B15"]
    got = {x.day - old: x for x in ch.change_date(now, a.plan, "B15", range(old - 7, old + 8), 135)}
    before = c.margin_excess(now, a.plan)
    for x in got.values():
        new = {**a.plan, "B15": x.day}
        worse = c.check_limits(now, new) + c.margins(now, new, before=before)
        assert (x.status == ch.FREE) == (not worse)
        if x.status == ch.CONSENT:
            for ship, was, to in x.others:
                assert a.plan[ship] == was and ship[0] != "B" and was >= ch.locked_until(135)
                new[ship] = to
            assert not c.check_limits(now, new) + c.margins(now, new, before=before)
    assert {x.status for x in got.values()} == {ch.FREE, ch.CONSENT}


def test_an_old_problem_is_not_blamed_on_the_customer_and_does_not_hide_a_new_one(year):
    k, a = year
    now = seen_from(k, a.plan, 135, 30000)
    assert "tank bottom with margin" in {x.rule for x in c.check(now, a.plan)}  # there before anyone asked
    assert ch.judge(now, a.plan, a.plan) == ()
    old = a.plan["D08"]
    new = [x for x in ch.judge(now, a.plan, {**a.plan, "D08": old + 5}) if x.rule == "tank bottom with margin"]
    assert new and new[0].day > 200  # later and separate from the old problem in June


def test_locked_ships_cannot_move(year):
    k, a = year
    soon = next(i for i, d in a.plan.items() if 140 < d < 175)
    with pytest.raises(ValueError, match="locked"):
        ch.change_date(seen_from(k, a.plan, 135), a.plan, soon, [200], 135)
    assert ch.locked_until(135) == 181  # 16 May: May and June are locked


def test_reply_dates_skip_weekends():
    assert ch.reply_by(m.make_case(), date(2027, 5, 14), ch.FREE) == date(2027, 5, 17)
    assert ch.reply_by(m.make_case(), date(2027, 5, 14), ch.CONSENT) == date(2027, 5, 19)


def test_letters_say_nothing_about_other_customers(year):
    k, a = year
    now, old = seen_from(k, a.plan, 135, 30000), a.plan["D08"]
    answers = ch.change_date(now, a.plan, "D08", range(old - 7, old + 8), 135)
    for x in answers:
        text = ch.letter(k, "D08", old, x.day, answers, date(2027, 5, 16))
        assert not any(n in text for n in ("Alder", "Birch", "Cedar", "m3"))
        assert not any(s.id in text for s in k.ships if s.id != "D08")
        assert ("We can confirm" in text) == (x.status == ch.FREE)
        assert ("cannot offer" in text) == (x.status == ch.NO)
