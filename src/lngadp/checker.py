"""One function per rule. Knows nothing about how a plan was made. Works hour by hour."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .model import DAYS, HOURS, Case


@dataclass(frozen=True)
class Problem:
    rule: str
    day: int  # first day it happens
    amount: float  # worst size: m3, or number of ships
    who: str  # customer or ships concerned

    def key(self) -> tuple[str, str]:
        return self.rule, self.who


@dataclass(frozen=True)
class Extra:
    """Spot business. Gas comes in on `day`; it leaves by ship after `stay` days, or is sent out evenly over `regas`."""

    day: int
    volume: float
    stay: int = 0
    regas: int = 0
    replaces: float = 0.0  # share of the regas gas that contract customers then do not take


def flow(case: Case, day: int, volume: float, shift_h: int = 0) -> np.ndarray:
    """Hourly volume moved by one ship berthing on `day`."""
    p, out = case.p, np.zeros(HOURS)
    start = day * 24 + int(p["arrive_hour"] + p["first_gas_h"]) + shift_h
    left, h = volume, start
    while left > 1e-9:
        v = min(left, p["unload_m3h"])
        if h < HOURS:
            out[max(h, 0)] += v
        left, h = left - v, h + 1
    return out


def ship_flows(case: Case, plan: dict[str, int], shift_h: int = 0) -> dict[str, np.ndarray]:
    out = {c.name: np.zeros(HOURS) for c in case.customers}
    for s in case.ships:
        if s.id in plan:
            out[s.customer] += flow(case, plan[s.id], s.volume, shift_h)
    return out


def extra_flow(case: Case, extras: tuple[Extra, ...], in_shift: int = 0, out_shift: int = 0) -> np.ndarray:
    """Net hourly change in tank stock from spot business, compared with the contract plan."""
    net = np.zeros(HOURS)
    for e in extras:
        net += flow(case, e.day, e.volume, in_shift)
        if e.stay:
            net -= flow(case, e.day + e.stay, e.volume, out_shift)
        if e.regas:
            a, b = (e.day + 1) * 24, (e.day + 1 + e.regas) * 24
            net[min(a, HOURS) : min(b, HOURS)] -= (1 - e.replaces) * e.volume / (e.regas * 24)
    return net


def balances(case: Case, plan: dict[str, int]) -> dict[str, np.ndarray]:
    """Gas each customer owns in the shared tanks, at the end of every hour. Below zero means borrowed."""
    flows = ship_flows(case, plan)
    return {c.name: c.opening + np.cumsum(flows[c.name] - np.repeat(case.sendout[c.name], 24) / 24) for c in case.customers}


def stock(case: Case, plan: dict[str, int], extras: tuple[Extra, ...] = ()) -> np.ndarray:
    """Physical stock in the tanks from total flows, not from the customer accounts."""
    inflow = sum(ship_flows(case, plan).values())
    return case.opening() + np.cumsum(inflow - np.repeat(case.total_sendout, 24) / 24 + extra_flow(case, extras))


def lines(case: Case, plan: dict[str, int], extras: tuple[Extra, ...] = ()) -> tuple[np.ndarray, np.ndarray]:
    """Highest and lowest stock if ships are early or late and send-out is off by the agreed margin.

    High: every unloading early, every reloading late, send-out low. Low: the other way round.
    """
    p, use = case.p, np.repeat(case.total_sendout, 24) / 24
    window, run = int(p["dev_days"] * 24), np.cumsum(use)
    recent = run - np.concatenate([np.zeros(window), run[:-window]]) if window else np.zeros(HOURS)
    e, base = int(p["early_late_days"] * 24), case.opening() - run
    high = base + np.cumsum(sum(ship_flows(case, plan, -e).values()) + extra_flow(case, extras, -e, e)) + p["sendout_dev"] * recent
    low = base + np.cumsum(sum(ship_flows(case, plan, e).values()) + extra_flow(case, extras, e, -e)) - p["sendout_dev"] * recent
    return high, low


def _limits(rule: str, over: np.ndarray, who: str) -> list[Problem]:
    bad = np.flatnonzero(over > 1e-6)
    return [Problem(rule, int(bad[0] // 24), float(over.max()), who)] if len(bad) else []


def tank_top(case, plan, extras=()):
    return _limits("tank top", stock(case, plan, extras) - np.repeat(case.top(), 24), "terminal")


def tank_bottom(case, plan, extras=()):
    return _limits("tank bottom", case.bottom() - stock(case, plan, extras), "terminal")


def tank_top_margin(case, plan, extras=()):
    return _limits("tank top with margin", lines(case, plan, extras)[0] - np.repeat(case.top(), 24), "terminal")


def tank_bottom_margin(case, plan, extras=()):
    return _limits("tank bottom with margin", case.bottom() - lines(case, plan, extras)[1], "terminal")


def _alongside(case: Case, plan: dict[str, int], extras, slack_h: int) -> list[tuple[int, int, str]]:
    first, stay = int(case.p["arrive_hour"]), int(case.p["berth_h"])
    calls = [(d, s) for s, d in plan.items()]
    calls += [(e.day, f"spot {e.day}") for e in extras] + [(e.day + e.stay, f"reload {e.day}") for e in extras if e.stay]
    return [(d * 24 + first - slack_h, d * 24 + first + stay + slack_h, who) for d, who in sorted(calls)]


def _berth(rule: str, case: Case, plan, extras, slack_h: int) -> list[Problem]:
    calls, count = _alongside(case, plan, extras, slack_h), np.zeros(HOURS + 24 * 40, int)
    for a, b, _ in calls:
        count[max(a, 0) : b] += 1
    over = count[:HOURS] - np.repeat(case.berths(), 24)
    bad = np.flatnonzero(over > 0)
    if not len(bad):
        return []
    who = sorted({w for a, b, w in calls if np.any((bad >= a) & (bad < b))})
    return [Problem(rule, int(bad[0] // 24), float(over.max()), ", ".join(who))]


def berth(case, plan, extras=()):
    return _berth("berth", case, plan, extras, 0)


def berth_margin(case, plan, extras=()):
    """Two neighbours may both be off by the margin, so each stay is widened by half of the total on either side."""
    return _berth("berth with margin", case, plan, extras, int(case.p["early_late_days"] * 24))


def customer_cap(case, plan, extras=()):
    return [x for c in case.customers for x in _limits("customer stock limit", balances(case, plan)[c.name] - c.cap, c.name)]


def borrowing(case, plan, extras=()):
    b = balances(case, plan)
    return [x for c in case.customers for x in _limits("borrowing limit", -case.p["borrow_m3"] - b[c.name], c.name)]


MONTH_START = np.array([0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334, 365])


def month_max(case, plan, extras=()):
    n = np.histogram([d for d in plan.values() if d < DAYS], bins=MONTH_START)[0]
    return [Problem("ships per month", int(MONTH_START[m]), float(n[m] - case.p["month_max"]), "terminal")
            for m in np.flatnonzero(n > case.p["month_max"])]


def contract_slots(case, plan, extras=()):
    count = {c.name: sum(s.customer == c.name and s.id in plan for s in case.ships) for c in case.customers}
    return [Problem("contract slots", 0, float(count[c.name] - c.ships), c.name) for c in case.customers if count[c.name] > c.ships]


def send_out(case, plan, extras=()):
    use = case.total_sendout.copy()
    for e in extras:
        if e.regas:
            use[e.day + 1 : e.day + 1 + e.regas] += (1 - e.replaces) * e.volume / e.regas
    return (_limits("send-out capacity", np.repeat(use - case.p["regas_max_m3d"], 24), "terminal")
            + _limits("lowest send-out", np.repeat(case.p["sendout_min_m3d"] - use, 24), "terminal"))


HARD = (tank_top, tank_bottom, berth, customer_cap, borrowing, month_max, contract_slots, send_out)
MARGIN = (tank_top_margin, tank_bottom_margin, berth_margin)


def check(case: Case, plan: dict[str, int], extras: tuple[Extra, ...] = (), rules=HARD + MARGIN) -> list[Problem]:
    return [x for rule in rules for x in rule(case, plan, extras)]


def three_ledgers_agree(case: Case, plan: dict[str, int]) -> float:
    """Largest gap between physical stock and heel + reserve + everything customers own."""
    return float(np.abs(stock(case, plan) - case.bottom() - sum(balances(case, plan).values())).max())
