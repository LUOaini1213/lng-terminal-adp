"""The bill check and the credit exposure: worked by hand, against a second calculation, and with mistakes planted in the bills."""
from dataclasses import replace
from datetime import date, timedelta
from random import Random

import make_bills as made
import pytest

from lngadp import billing as b
from lngadp import checker as c
from lngadp import credit
from lngadp.model import ROOT, make_case

T, RIGHT, BILLS = b.tariff(), b.should_be(), b.read_bills()
LINE = {x.key: x for x in RIGHT}
SINGLE_MISTAKES, SMALL_MISTAKES = 1299, 1872  # quoted in the README
findings = lambda bills: [(f.cause, f.line.key, f.usd) for f in b.check(bills, RIGHT, T)]
as_lines = lambda rows: b.read_bills([{k: str(v) for k, v in x.items()} for x in rows])


def test_one_ship_by_hand():
    # 158,000 m3 after 2 % retainage: 158,000 / 0.98 = 161,224.490 m3 at 25,334 MJ/m3 = 3,871,086 MMBtu
    x = LINE["throughput", "A01"]
    assert (x.month, x.quantity, x.rate, x.amount) == (1, 3871090, 0.08, 309687.20)
    assert (LINE["LNG credited", "A01"].quantity, LINE["berth", "A01"].amount, LINE["port dues", "A01"].amount) == (158000, 12000, 16122.45)


def test_one_month_of_reservation_by_hand():
    # a planned ship is 161,224.490 x 25,300 / 1055.12 = 3,865,890 MMBtu; Dogwood has 12 a year: 46,390,680 MMBtu
    # January: 46,390,680 / 365 x 31 = 3,940,030.4, to the nearest 10: 3,940,030; x 0.28 = 1,103,208.40
    assert b.contract_ship(T) == (161224.490, 3865890)
    x = LINE["reservation", "2027-01 Dogwood"]
    assert (x.quantity, x.amount) == (3940030, 1103208.40)
    assert LINE["reservation", "2027-07 Dogwood"].rate == 0.2867 and LINE["reservation", "2027-06 Dogwood"].rate == 0.28


def test_a_cargo_belongs_to_the_day_unloading_ends():
    assert (LINE["throughput", "A08"].month, LINE["throughput", "A08"].rate) == (4, 0.08)  # berths on 31 March
    assert (LINE["throughput", "B13"].month, LINE["throughput", "B13"].rate) == (7, 0.0819)  # berths on 30 June
    case, plan = make_case(), made.json.loads((ROOT / "results" / "study.json").read_text(encoding="utf-8"))["plans"]["A"]
    for x in b.table("certificates"):
        first = (date.fromisoformat(x["berthed"]) - date(2027, 1, 1)).days
        assert x["call"].startswith("SR") or first == plan[x["call"]]
        assert date.fromisoformat(x["completed"]) == date(2027, 1, 1) + timedelta(days=int(c.flow(case, first, 158000).nonzero()[0][-1]) // 24)


def test_halves_are_rounded_up_like_in_a_spreadsheet():
    assert (b.half_up(4.095), b.half_up(2.675), b.half_up(-4.095), b.half_up(125, -1)) == (4.10, 2.68, -4.10, 130)


def test_a_second_calculation_gives_the_same_lines():
    """tools/make_bills.py works out the right bills without lngadp.billing."""
    source = (ROOT / "tools" / "make_bills.py").read_text(encoding="utf-8")
    assert "import lngadp" not in source and "from lngadp" not in source
    other = {x.key: x for x in as_lines(made.right_bills())}
    mine = {k: x for k, x in LINE.items() if x.quantity}
    assert other.keys() == mine.keys() and len(other) > 450
    for k, x in other.items():
        y = mine[k]
        assert (x.customer, x.month, x.unit) == (y.customer, y.month, y.unit), k
        assert (x.quantity, x.rate, x.amount) == pytest.approx((y.quantity, y.rate, y.amount), abs=1e-6), k


def test_the_eight_planted_mistakes_and_nothing_else():
    found = b.check(BILLS, RIGHT, T)
    assert b.score(found, BILLS) == {"planted": 8, "found_with_cause_and_amount": 8, "lines_on_the_bills": 467, "right_lines": 461, "right_lines_questioned": 0}
    assert {f.cause for f in found} == set(made.KINDS)
    assert b.check(as_lines(made.right_bills()), RIGHT, T) == []


def test_each_kind_of_mistake_on_every_line_it_can_change():
    lines, tried = made.right_bills(), 0
    ready = as_lines(lines)
    for kind in made.KINDS:
        for i, line in enumerate(lines):
            wrong = made.plant(kind, line)
            if wrong is None:
                continue
            found = b.check(ready[:i] + as_lines(wrong) + ready[i + 1 :], RIGHT, T)
            assert [(f.cause, f.line.key) for f in found] == [(kind, ready[i].key)]
            tried += 1
    assert tried == SINGLE_MISTAKES


def test_rate_unit_and_one_cent_are_checked_on_every_line():
    good, tried = as_lines(made.right_bills()), 0
    for i, x in enumerate(good):
        ten = replace(x, rate=x.rate * 10 if x.rate else 1.0)  # 0.80 printed for 0.08, amount right
        other = replace(x, unit="m3" if x.unit != "m3" else "MMBtu")
        for y, cause, usd in ((ten, "wrong rate or unit shown", 0), (other, "wrong rate or unit shown", 0),
                              (replace(x, amount=x.amount + 0.01), "not explained", 0.01), (replace(x, amount=x.amount - 0.01), "not explained", -0.01)):
            assert findings(good[:i] + [y] + good[i + 1 :]) == [(cause, x.key, usd)]
            tried += 1
    assert tried == SMALL_MISTAKES


def test_a_wrong_month_does_not_hide_a_second_mistake():
    lines, tried = made.right_bills(), 0
    good = as_lines(lines)
    for i, line in enumerate(lines):
        for kind in ("cubic metres billed as MMBtu", "retainage taken twice", "old tariff", "rounded to 1,000"):
            wrong = made.plant(kind, line)
            if wrong and line["month"] < 13:
                y = as_lines([{**wrong[0], "month": line["month"] % 12 + 1}])[0]
                assert findings(good[:i] + [y] + good[i + 1 :]) == [("wrong month", y.key, y.amount), (kind, y.key, b.half_up(y.amount - good[i].amount))]
                tried += 1
    assert tried > 300


def test_a_line_billed_twice_is_reported_once_wherever_the_extra_one_stands():
    good = as_lines(made.right_bills())
    for i, x in enumerate(good):
        for month in {x.month - 1, x.month, x.month + 1} & set(range(1, 14)):
            extra = replace(x, month=month)
            assert findings([extra] + good) == [("billed twice", x.key, x.amount)] == findings(good + [extra])


def test_findings_add_up_to_the_settlement_whatever_is_wrong():
    lines = made.right_bills()
    for seed in range(40):
        dice, bills = Random(seed), []
        for line in lines:
            kind = dice.choice([*made.KINDS, "customer", "reference", "cent"]) if dice.random() < 0.2 else None
            x = {"customer": [{**line, "customer": "Birch" if line["customer"] != "Birch" else "Cedar"}], "reference": [{**line, "reference": "Z9"}],
                 "cent": [{**line, "amount": line["amount"] + made.CENT}]}.get(kind) or (made.plant(kind, line) if kind else None)
            bills += [line] if x is None else x
        bills = as_lines(bills)
        found, year = b.check(bills, RIGHT, T), b.settle(bills, RIGHT)
        for who, x in year.items():
            mine = [f for f in found if f.line.customer == who and f.cause != "wrong month"]
            assert x["to_settle_usd"] == pytest.approx(-sum(f.usd for f in mine), abs=0.001)
            assert x["lng_to_give_back_m3"] == pytest.approx(-sum(f.m3 for f in mine), abs=0.0005)


def test_what_the_list_of_causes_does_not_cover_is_still_questioned():
    i = next(i for i, x in enumerate(BILLS) if x.key == ("berth", "A02"))
    odd = [replace(BILLS[i], amount=12500.0), replace(BILLS[i], reference="A99"), replace(BILLS[i], customer="Birch")]
    before = {(f.cause, f.line.key) for f in b.check(BILLS, RIGHT, T)}
    new = [[(f.cause, f.usd) for f in b.check(BILLS[:i] + [x] + BILLS[i + 1 :], RIGHT, T) if (f.cause, f.line.key) not in before] for x in odd]
    assert new[0] == [("not explained", 500.0)]
    assert new[1] == [("no record for this line", 12000.0), ("line is missing", -12000.0)]
    assert new[2] == [("no record for this line", 12000.0), ("line is missing", -12000.0)]  # one customer pays for the other


def test_a_reload_slot_is_credited_only_with_21_days_of_notice(monkeypatch):
    real = b.table

    def cancelled(day):
        monkeypatch.setattr(b, "table", lambda n: [{**x, "cancelled": day if x["booking"] == "SR2" else x["cancelled"]} for x in real(n)] if n == "bookings" else real(n))
        return [x.amount for x in b.should_be() if x.charge == "reload credit" and x.month]
    assert cancelled("2027-09-16") == [-775899.14]  # 21 days before 7 October
    assert cancelled("2027-09-17") == []


def test_the_reload_slots_fit_the_plan():
    plan = made.json.loads((ROOT / "results" / "study.json").read_text(encoding="utf-8"))["plans"]["A"]
    extras = tuple(c.Extra((date.fromisoformat(x["slot"]) - date(2027, 1, 1)).days, 158000.0, stay=30) for x in b.table("bookings"))
    assert len(extras) == 3 and c.check(make_case(), plan, extras) == []


def test_the_year_adds_up():
    found, year = b.check(BILLS, RIGHT, T), b.settle(BILLS, RIGHT)
    for who, x in year.items():
        off = sum(f.usd for f in found if f.line.customer == who and f.cause != "wrong month")  # a wrong month evens out over the year
        assert x["to_settle_usd"] == pytest.approx(-off, abs=0.005)
        energy = sum(y.quantity for y in RIGHT if y.customer == who and y.charge in ("throughput", "minimum bill"))
        assert energy >= next(k.ships for k in make_case().customers if k.name == who) * 3865890  # nobody pays for less than the contract
    assert [who for who, x in year.items() if x["minimum_bill_inside_should_be_usd"] == 0] == ["Birch"]
    assert year["Birch"]["lng_to_give_back_m3"] == 3160


def test_stock_accounts_agree_with_the_hourly_ledger():
    """They differ only while a ship is unloading over midnight at a month end: 8 hours at 11,000 m3 are in the tanks but not credited yet."""
    case, plan = make_case(), made.json.loads((ROOT / "results" / "study.json").read_text(encoding="utf-8"))["plans"]["A"]
    hourly, late = c.balances(case, plan), {("Alder", 3): 88000, ("Birch", 6): 88000}
    for who, rows in b.stock_account(BILLS, RIGHT).items():
        for m, x in enumerate(rows, 1):
            end = (date(2027 + m // 12, m % 12 + 1, 1) - date(2027, 1, 1)).days * 24 - 1
            assert x["closing"] == pytest.approx(hourly[who][end] - late.get((who, m), 0), abs=0.01)
            assert x["closing_on_bills"] - x["closing"] == pytest.approx(-3160 if who == "Birch" and m >= 4 else 0)


def test_one_month_end_of_credit_by_hand():
    # Dogwood on 31 July: May (due 5 July, paid 11 August) and June (due 4 August) are open, July is not billed yet
    r = next(x for x in credit.year(RIGHT) if (x.customer, x.day) == ("Dogwood", date(2027, 7, 31)))
    may, june, july = 1439809.25, 1405651.65, 1475766.82
    assert (r.billed, r.overdue, r.unbilled) == (pytest.approx(may + june), may, july)
    assert (r.exposure, r.headroom) == (pytest.approx(4321227.72), pytest.approx(3500000 - 4321227.72))
    assert (r.payment, r.cover, r.expiry) == ("OVERDUE", "SHORT", "ok")
    assert r.action == "notice: pay within 14 days; ask for top-up within 14 days"


def one(day=date(2027, 3, 31), held=1000.0, expires=None, charge=300.0, before=0.0, due=date(2027, 4, 4), paid=None):
    charges = {("X", m): 0.0 for m in range(1, 14)} | {("X", 3): charge, ("X", 2): before, ("X", 13): 50.0}
    return credit.at(day, credit.Security("X", "k", held, expires), [credit.Bill("X", 2, date(2027, 3, 5), due, paid)], charges, T)


def test_cover_at_its_limits():
    assert (one(charge=900).cover, one(charge=900.01).cover, one(charge=1000).cover, one(charge=1000.01).cover) == ("ok", "watch", "watch", "SHORT")


def test_a_bill_is_open_until_it_is_paid_and_overdue_from_the_day_after_it_is_due():
    end = date(2027, 3, 31)
    assert one(before=100).billed == 100 and one(before=100, paid=end).billed == 0 and one(before=100, paid=end + timedelta(1)).billed == 100
    assert one(before=100, due=end).payment == "ok" and one(before=100, due=end - timedelta(1)).payment == "OVERDUE"
    assert one(day=date(2027, 2, 28), before=100).billed == 0  # not issued yet


def test_expiry_at_its_limits():
    end, seen = date(2027, 3, 31), {}
    for days in (91, 90, 30, 29, 0, -1):
        r = one(expires=end + timedelta(days=days))
        seen[days] = (r.expiry, r.held)
    assert seen == {91: ("ok", 1000), 90: ("remind", 1000), 30: ("remind", 1000), 29: ("LATE", 1000), 0: ("LATE", 1000), -1: ("EXPIRED", 0)}
    assert one(expires=end + timedelta(days=45)).action == "remind: replace by 2027-04-15"
    assert one().expiry == "no expiry"


def test_a_look_once_a_month_leaves_a_month_to_replace_the_security():
    first = {}
    for r in credit.year(RIGHT):
        if r.expiry == "remind":
            first.setdefault(r.customer, r.day)
    assert first == {"Birch": date(2027, 7, 31), "Dogwood": date(2027, 11, 30)}  # replacements are due on 31 August and 1 January
    assert T["remind_days"] >= T["replace_days"] + 31


def test_december_includes_the_minimum_bill():
    assert one(day=date(2027, 12, 31)).unbilled == 50


def test_security_must_outlive_the_year_by_a_month():
    s = lambda day: credit.Security("X", "k", 1.0, day).long_enough
    assert (s(date(2028, 1, 31)), s(date(2028, 1, 30)), s(None)) == (True, False, True)
