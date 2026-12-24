"""Yearly plans by integer programming (HiGHS), one row per day at the hours when stock is highest and lowest.

The planner keeps room for early and late ships and for send-out off plan. Its answer is never trusted on its own:
`checker` re-examines every plan hour by hour.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_matrix, hstack, vstack

from .checker import MONTH_START, Extra, check
from .model import DAYS, Case

T = np.arange(DAYS)


@dataclass(frozen=True)
class Result:
    plan: dict[str, int]
    moved: int  # ship-days away from the requested days
    extras: tuple[Extra, ...]
    bound: int | None  # no plan can hold more windows than this
    optimal: bool


class NoPlan(RuntimeError):
    """No plan keeps every rule within the allowed moves."""


def _hours(case: Case) -> tuple[float, float]:
    """Hour of the day when an unloading starts, and hours it runs."""
    p = case.p
    return p["arrive_hour"] + p["first_gas_h"], p["cargo_m3"] / p["unload_m3h"]


class Program:
    """Rows shared by all plans. Columns: one per ship and allowed day, then one per day for spot business."""

    def __init__(self, case: Case, spot: Extra | None = None, fixed: dict[str, int] | None = None, pad: float = 0.0,
                 allowed: dict[str, list[int]] | None = None, base: dict[str, int] | None = None, cuts: bool = False,
                 slack: dict[str, np.ndarray] | None = None):
        p, self.case, self.spot = case.p, case, spot
        flex, e = int(p["flex_days"]), int(p["early_late_days"])
        start, run = _hours(case)
        full = (start + run) / 24 - 1  # share of the next day gone when an unloading ends
        cols = []
        for i, s in enumerate(case.ships):
            want = base[s.id] if base else s.requested
            days = ([fixed[s.id]] if fixed else allowed[s.id] if allowed
                    else range(max(0, want - flex), min(DAYS - 3, want + flex) + 1))
            cols += [(i, d, abs(d - want), s.volume) for d in days]
        self.ship, self.day, self.move, vol = (np.array(x) for x in zip(*cols))
        self.nx, self.ny = len(cols), DAYS if spot else 0
        use, dev = case.total_sendout, p["sendout_dev"]
        before = np.concatenate([[0.0], np.cumsum(use)[:-1]])  # sent out up to the start of day t
        n = int(p["dev_days"])

        def sent(part):
            """Sent out by the given part of each day, and how much of it in the last `dev_days` days (from today on)."""
            now = before + part * use
            then = np.concatenate([np.zeros(n), now[:-n]]) if n else now
            return now, now - np.maximum(then, before[case.since])

        self.rows, self.lo, self.hi, self.judged = [], [], [], T >= case.since
        past = self.day < case.since  # already in: neither early nor late
        x_in = lambda lag: vol * (self.day[None, :] <= T[:, None] - np.where(past, 1, lag))
        # slack: what the plan in force already misses, day by day; a change must not add to it
        worst = lambda rule: np.maximum(slack[rule].reshape(DAYS, 24).max(axis=1) + 0.5, 0) if slack else np.zeros(DAYS)
        opening = case.opening()
        tops = case.top() + worst("tank top with margin")
        floor = case.bottom() - worst("tank bottom with margin")
        berths = case.berths() + np.floor(worst("berth with margin"))
        # highest: unloadings a day early have just ended; send-out has been low for the longest allowed run
        out, recent = sent(full)
        high = opening - out + dev * recent
        # lowest: just before an unloading that is a day late; send-out has been high
        out, recent = sent(start / 24)
        low = opening - out - dev * recent
        y_high, y_low = self._spot_rows(full, start / 24, e)
        self.add(x_in(1 - e), y_high, -np.inf, tops - pad - high)
        self.add(x_in(1 + e), None, floor + pad - low, np.inf)  # nobody comes
        if spot:
            self.add(x_in(1 - e), None, -np.inf, tops - pad - high)
            self.add(x_in(1 + e), y_low, floor + pad - low, np.inf)  # everybody comes
        # berths, every stay widened by the margin on both sides
        a, b = p["arrive_hour"] - 24 * e, p["arrive_hour"] + p["berth_h"] + 24 * e
        for clock in (p["arrive_hour"], (b - 1) % 24):  # stays begin at one clock time and end at another
            at = lambda d: (d * 24 + a <= T[:, None] * 24 + clock) & (T[:, None] * 24 + clock < d * 24 + b)
            d = np.arange(DAYS)[None, :]
            y = at(d) * 1.0 + (at(d + spot.stay) if spot.stay else 0) if spot else None
            self.add(at(self.day[None, :]) * 1.0, y, -np.inf, berths.astype(float))
        # customer accounts, on plan
        owner = np.array([case.ships[i].customer for i in self.ship])
        for c in case.customers:
            s = case.sendout[c.name]
            sent = np.concatenate([[0.0], np.cumsum(s)[:-1]])
            mine = x_in(1) * (owner == c.name)
            self.add(mine, None, -np.inf, c.cap - c.opening + sent + full * s)
            self.add(mine, None, -p["borrow_m3"] - c.opening + sent + start / 24 * s, np.inf)
        month = np.searchsorted(MONTH_START, self.day, side="right") - 1
        self.add(np.array([(month == m) * 1.0 for m in range(12)]), None, -np.inf, np.full(12, p["month_max"]))
        self.add(np.array([(self.ship == i) * 1.0 for i in range(len(case.ships))]), None, 0.0 if cuts else 1.0, np.ones(len(case.ships)))
        rank = {c.name: r for r, c in enumerate(sorted(case.customers, key=lambda c: (c.ships, -c.signed)))}
        self.rank = np.array([rank[o] for o in owner])  # 0 = smallest contract, moves first

    def add(self, x, y, lo, hi) -> None:
        m = len(x)
        y = np.zeros((m, self.ny)) if y is None else y
        if m == DAYS:  # one row per day: history is not judged
            x, y, m = x[self.judged], y[self.judged], int(self.judged.sum())
            lo, hi = (v[self.judged] if np.ndim(v) else v for v in (lo, hi))
        self.rows.append(csr_matrix(np.hstack([x, y])))
        self.lo.append(np.broadcast_to(lo, (m,)).astype(float))
        self.hi.append(np.broadcast_to(hi, (m,)).astype(float))

    def _spot_rows(self, full: float, start: float, e: int):
        if not self.spot:
            return None, None
        s, d, t = self.spot, np.arange(DAYS)[None, :], T[:, None]
        if s.stay:
            high = (d <= t - 1 + e) & (d + s.stay + e >= t)
            low = (d <= t - 1 - e) & (d + s.stay - e >= t)
            return s.volume * high, s.volume * low
        sent = lambda part: (1 - s.replaces) * s.volume / s.regas * np.clip(t + part - (d + 1), 0, s.regas)
        end = s.volume - (1 - s.replaces) * s.volume / s.regas * np.clip(DAYS - (np.arange(DAYS) + 1), 0, s.regas)
        self.add(np.zeros((1, self.nx)), end[None, :], -np.inf, np.array([self.case.p["yearend_extra_m3"]]))
        daily = ((d + 1 <= t) & (t < d + 1 + s.regas)) * (1 - s.replaces) * s.volume / s.regas
        self.add(np.zeros((DAYS, self.nx)), daily, -np.inf, self.case.p["regas_max_m3d"] - self.case.total_sendout)
        return s.volume * (d <= t - 1 + e) - sent(full), s.volume * (d <= t - 1 - e) - sent(start)

    def solve(self, objective: np.ndarray, extra_rows=(), first_day: int = 0, seconds: float = 20):
        upper = np.ones(self.nx + self.ny)
        if self.spot:
            last = DAYS - (self.spot.stay + 4 if self.spot.stay else 4)
            upper[self.nx :] = (T >= first_day) & (T < last)
        a = vstack(self.rows + [csr_matrix(r[None, :]) for r, _, _ in extra_rows])
        lo = np.concatenate(self.lo + [[r[1]] for r in extra_rows])
        hi = np.concatenate(self.hi + [[r[2]] for r in extra_rows])
        r = milp(objective, constraints=LinearConstraint(a, lo, hi), integrality=np.ones(len(upper)),
                 bounds=Bounds(np.zeros(len(upper)), upper), options={"time_limit": seconds, "mip_rel_gap": 0.0})
        if r.x is None:
            raise NoPlan(r.message)
        return np.round(r.x), r

    def pad_y(self, v: np.ndarray) -> np.ndarray:
        return np.concatenate([v, np.zeros(self.ny)])

    def read(self, x: np.ndarray, bound, optimal) -> Result:
        on = x[: self.nx] > 0.5
        plan = {self.case.ships[i].id: int(d) for i, d in zip(self.ship[on], self.day[on])}
        s = self.spot
        extras = tuple(Extra(int(d), s.volume, s.stay, s.regas, s.replaces) for d in np.flatnonzero(x[self.nx :] > 0.5))
        return Result(plan, int(self.move[on].sum()), extras, bound, optimal)


def _settle(q: Program, rows: list, first_day: int = 0) -> np.ndarray:
    """Among equally good plans: fewest moves, then small contracts move first, then the earliest days."""
    for cost in (self_cost for self_cost in (q.move, q.move * q.rank, q.day * (1 + q.ship / 1000))):
        x, r = q.solve(q.pad_y(cost.astype(float)), rows, first_day)
        rows.append((q.pad_y(cost.astype(float)), -np.inf, float(cost @ x[: q.nx]) + 1e-6))
    return x


def _checked(make, case: Case) -> Result:
    """Solve, let the checker look at it, and leave a little more room if it finds anything."""
    for pad in (0.0, 2e3, 5e3, 1e4, 2e4):
        r = make(pad)
        if not check(case, r.plan) and not check(case, r.plan, r.extras):
            return r
    raise NoPlan(f"checker still objects: {check(case, r.plan, r.extras)[:3]}")


def plan_a(case: Case) -> Result:
    """Fewest ship-days away from what customers asked for."""
    def make(pad):
        q = Program(case, pad=pad)
        return q.read(_settle(q, []), None, True)
    return _checked(make, case)


def store_and_reload(case: Case) -> Extra:
    return Extra(0, case.p["cargo_m3"], stay=int(case.p["store_days"]))


def spot_regas(case: Case, replaces: float) -> Extra:
    return Extra(0, case.p["cargo_m3"], regas=int(case.p["spot_regas_days"]), replaces=replaces)


def plan_b(case: Case, budget: int, seconds: float = 20) -> Result:
    """At most `budget` ship-days of moves; as many store-and-reload windows as possible."""
    def make(pad):
        q = Program(case, store_and_reload(case), pad=pad)
        limit = (q.pad_y(q.move.astype(float)), -np.inf, budget + 1e-6)
        want = np.concatenate([np.zeros(q.nx), -np.ones(q.ny)])
        x, r = q.solve(want, [limit], seconds=seconds)
        best, bound = int(x[q.nx :].sum()), int(np.floor(-r.mip_dual_bound + 1e-6))
        keep = (-want, best - 1e-6, np.inf)
        try:
            x = _settle(q, [limit, keep])
        except NoPlan:
            pass  # out of time on a tie-break; the first answer stands
        return q.read(x, bound, best == bound)
    return _checked(make, case)


def fewest_cuts(case: Case) -> tuple[int, dict[str, int]]:
    """When no plan exists: the smallest number of ships that must be dropped, and the plan for the rest."""
    q = Program(case, cuts=True)
    x, _ = q.solve(q.pad_y(q.move - 1000.0))
    r = q.read(x, None, True)
    return len(case.ships) - len(r.plan), r.plan


def windows(case: Case, plan: dict[str, int], spot: Extra, first_day: int = 0, most: int | None = None) -> Result:
    """Most spot ships of one kind that fit together into a fixed plan."""
    def make(pad):
        q = Program(case, spot, fixed=plan, pad=pad)
        want = np.concatenate([np.zeros(q.nx), -np.ones(q.ny)])
        rows = [] if most is None else [(-want, -np.inf, most + 1e-6)]
        x, r = q.solve(want, rows, first_day)
        best, bound = int(x[q.nx :].sum()), int(np.floor(-r.mip_dual_bound + 1e-6))
        x, _ = q.solve(np.concatenate([np.zeros(q.nx), T * 1.0]), rows + [(-want, best - 1e-6, np.inf)], first_day)
        return q.read(x, bound, best == bound)
    return _checked(make, case)
