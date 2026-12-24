"""The rule checker, against cases small enough to work out by hand."""
from dataclasses import replace

import numpy as np
import pytest

from lngadp import checker as c
from lngadp import model as m

P = m.read_assumptions()
V = P["cargo_m3"]


def tiny(days, use=15000.0, **changes):
    """One customer, a few ships, flat send-out."""
    p = {**P, **changes}
    own = p["tanks"] * p["tank_m3"] * (p["opening"] - p["heel"])
    ships = tuple(m.Ship(f"S{i}", "Solo", d, V) for i, d in enumerate(days))
    case = m.Case(p, (m.Customer("Solo", len(days), 2013, 1e9, own),), ships, {"Solo": np.full(m.DAYS, use)})
    return case, {s.id: s.requested for s in ships}


def rules(problems):
    return {x.rule for x in problems}


def test_customers_receive_what_they_use_and_own_what_is_in_the_tanks():
    k = m.make_case()
    assert [x.ships for x in k.customers] == [28, 24, 16, 12]
    for x in k.customers:
        assert k.sendout[x.name].sum() == pytest.approx(x.ships * V)
    assert sum(x.opening for x in k.customers) == pytest.approx(760000 * (0.45 - 0.05))
    assert c.three_ledgers_agree(k, {s.id: s.requested for s in k.ships}) < 1e-6


def test_a_wrong_opening_balance_shows_up_in_the_ledgers():
    k = m.make_case()
    first = replace(k.customers[0], opening=k.customers[0].opening + 10000)
    wrong = replace(k, customers=(first, *k.customers[1:]))
    assert c.three_ledgers_agree(wrong, {s.id: s.requested for s in k.ships}) == pytest.approx(10000)


def test_unloading_starts_at_16_00_and_takes_fourteen_and_a_half_hours():
    k, _ = tiny([10])
    f = c.flow(k, 10, V)
    assert f.sum() == pytest.approx(V)
    assert np.flatnonzero(f)[0] == 10 * 24 + 16 and np.count_nonzero(f) == 15
    assert f.max() == 11000 and f[10 * 24 + 30] == pytest.approx(V - 14 * 11000)


def test_stock_by_hand():
    k, plan = tiny([10])
    s = c.stock(k, plan)
    assert s[10 * 24 - 1] == pytest.approx(342000 - 10 * 15000)
    assert s[12 * 24 - 1] == pytest.approx(342000 - 12 * 15000 + V)


def test_margin_lines_by_hand():
    k, plan = tiny([10])
    high, low = c.lines(k, plan)
    # end of day 10, ship a day early: it is in; send-out 10 % low for at most 14 days
    assert high[11 * 24 - 1] == pytest.approx(342000 - 11 * 15000 + V + 0.1 * 11 * 15000)
    # end of day 10, ship a day late: not in yet; send-out 10 % high
    assert low[11 * 24 - 1] == pytest.approx(342000 - 11 * 15000 - 0.1 * 11 * 15000)
    assert high[40 * 24 - 1] == pytest.approx(342000 - 40 * 15000 + V + 0.1 * 14 * 15000)


def test_two_early_neighbours_overfill_the_tanks_although_on_time_they_fit():
    k, plan = tiny([5, 6], opening=0.6974)
    assert rules(c.check_limits(k, plan)) & {"tank top", "tank bottom"} == {"tank bottom"}  # runs dry only at year end
    assert "tank top with margin" in rules(c.check(k, plan))
    for one in plan:
        assert "tank top with margin" not in rules(c.check(k, {one: plan[one]}))


def test_three_ships_at_two_berths():
    k, plan = tiny([10, 11, 12], use=40000.0)
    b = c.berth(k, plan)
    assert [(x.day, x.amount) for x in b] == [(12, 1.0)]
    assert "berth" in rules(c.check_limits(k, plan))
    assert c.berth(k, {"S0": 10, "S1": 11}) == []
    far, plan = tiny([10, 11, 13], use=40000.0)  # 55 h alongside: S0 leaves on day 12 at 13:00
    assert c.berth(far, plan) == [] and "berth with margin" in rules(c.margins(far, plan))


def test_a_berth_out_of_service_counts():
    k, plan = tiny([10, 11], use=30000.0)
    assert c.berth(replace(k, jetty_out=((11, 11),)), plan)[0].day == 11


def test_a_tank_out_of_service_lowers_the_top_only_on_those_days():
    k, plan = tiny([10], opening=0.80, use=15000.0)
    assert "tank top" not in rules(c.check_limits(k, plan))
    out = c.tank_top(replace(k, tanks_out=((12, 13),)), plan)
    assert out[0].day == 12
    assert out[0].amount == pytest.approx(c.stock(k, plan)[12 * 24] - 3 * 190000 * 0.985)


def test_spot_cargoes():
    k, plan = tiny([], use=15000.0)
    store, regas = c.Extra(20, V, stay=30), c.Extra(20, V, regas=30, replaces=0.25)
    f = np.cumsum(c.extra_flow(k, (store,)))
    assert f[21 * 24 + 23] == pytest.approx(V) and f[52 * 24] == pytest.approx(0)
    g = np.cumsum(c.extra_flow(k, (regas,)))
    assert g[-1] == pytest.approx(0.25 * V)  # what replaces contract gas stays in the tanks
    top = c.send_out(replace(k, p={**k.p, "regas_max_m3d": 18000}), plan, (regas,))
    assert top[0].amount == pytest.approx(15000 + 0.75 * V / 30 - 18000)
    # a reload is late when the high line is drawn and early when the low line is
    high, low = c.lines(k, plan, (store,))
    base_high, base_low = c.lines(k, plan)
    assert (high - base_high)[51 * 24] == pytest.approx(V) and (low - base_low)[50 * 24 + 12] == pytest.approx(0)


def test_customer_and_contract_rules():
    k, plan = tiny([5, 7, 9], use=15000.0)
    solo = replace(k.customers[0], cap=400000.0, ships=2)
    k = replace(k, customers=(solo,), p={**k.p, "month_max": 2})
    found = {x.rule: x.amount for x in c.check_limits(k, plan)}
    assert found["contract slots"] == 1 and found["ships per month"] == 1
    assert found["customer stock limit"] == pytest.approx(c.balances(k, plan)["Solo"].max() - 400000)
    dry, none = tiny([], use=15000.0)
    assert c.borrowing(dry, none)[0].amount == pytest.approx(365 * 15000 - 760000 * 0.4 - P["borrow_m3"])


def test_a_large_old_problem_does_not_cover_a_smaller_new_one():
    k, plan = tiny([10, 11, 13], use=40000.0)
    over = c.margin_excess(k, plan)
    new = {x.rule: x for x in c.margins(k, plan)}["berth with margin"]
    before = {rule: np.full(m.HOURS, -1.0) for rule in over}
    before["berth with margin"][:24] = 5.0  # a worse clash, but in another week
    assert {x.rule: x for x in c.margins(k, plan, before=before)}["berth with margin"].day == new.day
    assert c.margins(k, plan, before=over) == []


def test_every_rule_is_in_force():
    from lngadp.changes import WORDS
    k, plan = tiny([10, 11, 12], use=60000.0, month_max=1, borrow_m3=0)
    k = replace(k, customers=(replace(k.customers[0], cap=0.0, ships=1),))
    low = replace(k, sendout={"Solo": np.full(m.DAYS, 1000.0)}, p={**k.p, "opening": 0.98})
    assert rules(c.check(k, plan)) | rules(c.check(low, plan)) == set(WORDS)
