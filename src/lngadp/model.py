"""The fictional terminal, its customers and their requested ships. Volumes are m3 of LNG, day 0 is 1 January."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DAYS, HOURS = 365, 365 * 24


def read_assumptions(path: Path = ROOT / "data" / "assumptions.csv") -> dict[str, float]:
    with open(path, encoding="utf-8", newline="") as f:
        return {r["key"]: float(r["value"]) for r in csv.DictReader(f)}


@dataclass(frozen=True)
class Customer:
    name: str
    ships: int  # contract slots in the year
    signed: int  # contract year; the earlier contract goes first if volumes are equal
    cap: float
    opening: float


@dataclass(frozen=True)
class Ship:
    id: str
    customer: str
    requested: int  # day
    volume: float


@dataclass(frozen=True)
class Case:
    p: dict[str, float]
    customers: tuple[Customer, ...]
    ships: tuple[Ship, ...]
    sendout: dict[str, np.ndarray]  # planned send-out per customer and day
    tanks_out: tuple[tuple[int, int], ...] = ()  # (first day, last day) with one tank out of service
    jetty_out: tuple[tuple[int, int], ...] = ()
    since: int = 0  # today: earlier days are history and are not judged, earlier ships are already in

    @property
    def total_sendout(self) -> np.ndarray:
        return sum(self.sendout.values())

    def top(self) -> np.ndarray:
        """Highest allowed stock for each day."""
        t = np.full(DAYS, self.p["tanks"] * self.p["tank_m3"] * self.p["fill_max"])
        for a, b in self.tanks_out:
            t[a : b + 1] -= self.p["tank_m3"] * self.p["fill_max"]
        return t

    def bottom(self) -> float:
        return self.p["tanks"] * self.p["tank_m3"] * self.p["heel"] + self.p["reserve_m3"]

    def opening(self) -> float:
        return self.p["tanks"] * self.p["tank_m3"] * self.p["opening"]

    def berths(self) -> np.ndarray:
        n = np.full(DAYS, int(self.p["jetties"]))
        for a, b in self.jetty_out:
            n[a : b + 1] -= 1
        return n


def day_name(d: int, year: int = 2027) -> str:
    return f"{date(year, 1, 1) + timedelta(days=int(d)):%d %b}"


NAMES, SHARES, SIGNED = ("Alder", "Birch", "Cedar", "Dogwood"), (0.35, 0.30, 0.20, 0.15), (2013, 2016, 2016, 2019)


def make_case(p: dict[str, float] | None = None, ships: int = 80, seed: int | None = None) -> Case:
    """Customers ask for a ship when their own use has consumed the last one, give or take five days."""
    p = dict(p or read_assumptions())
    rng = np.random.default_rng(int(p["seed"]) if seed is None else seed)
    n = np.round(np.array(SHARES) * ships).astype(int)
    n[0] += ships - n.sum()
    working = p["tanks"] * p["tank_m3"] * (p["fill_max"] - p["heel"])
    opening = p["tanks"] * p["tank_m3"] * (p["opening"] - p["heel"]) - p["reserve_m3"]  # what customers own on day 0
    t, customers, fleet, sendout = np.arange(DAYS), [], [], {}
    for k, name in enumerate(NAMES):
        use = 1 + p["season"] * np.sin(2 * np.pi * (t / DAYS + 0.1 * k))
        use *= n[k] * p["cargo_m3"] / use.sum()
        sendout[name] = use
        used, phase = np.cumsum(use), rng.uniform(0.35, 0.65)
        days = np.searchsorted(used, (np.arange(n[k]) + phase) * p["cargo_m3"]) + rng.integers(-5, 6, n[k])
        days = np.sort(np.clip(days, 0, DAYS - 4))
        fleet += [Ship(f"{name[0]}{i + 1:02d}", name, int(d), p["cargo_m3"]) for i, d in enumerate(days)]
        customers.append(Customer(name, int(n[k]), SIGNED[k], p["cap_share"] * working, opening * n[k] / ships))
    return Case(p, tuple(customers), tuple(fleet), sendout)


def with_params(case: Case, **changes: float) -> Case:
    return replace(case, p={**case.p, **changes})
