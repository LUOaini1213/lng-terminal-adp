"""Checks made-up monthly bills line by line against the ship and stock records. Rules and sources: docs/billing.md.

    python -m lngadp bills      writes results/billing.json
"""
from __future__ import annotations

import csv
import json
from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .model import ROOT, make_case

DATA, OUT = ROOT / "data", ROOT / "results" / "billing.json"
YEAR, YEAR_END = 2027, 13  # bill 13 is the year-end statement
MISSING = {"reload credit": "missing credit", "minimum bill": "minimum bill left out"}


def table(name: str) -> list[dict[str, str]]:
    with open(DATA / f"{name}.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def tariff() -> dict[str, float]:
    return {r["key"]: float(r["value"]) for r in table("tariff")}


def half_up(x: float, digits: int = 2) -> float:
    """Rounds halves away from zero, as spreadsheets do. Python's round() does not."""
    step = Decimal(1).scaleb(-digits)
    return float(Decimal(repr(round(x, 7))).quantize(step, ROUND_HALF_UP))


@dataclass(frozen=True)
class Line:
    customer: str
    month: int
    charge: str
    reference: str
    quantity: float
    unit: str
    rate: float
    amount: float
    m3: float = 0.0  # volume behind an energy quantity
    old_rate: float = 0.0  # rate before the new tariff
    record: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return self.charge, self.reference


@dataclass(frozen=True)
class Finding:
    cause: str
    line: Line  # as billed, or as it should have been billed if it is missing
    usd: float  # too much (+) or too little (-) on this bill
    m3: float
    record: str


def rates(t: dict[str, float], charge: str, month: int) -> tuple[float, float]:
    """The rate in force in a month, and the one before the new tariff."""
    old = t[charge]
    return (half_up(old * (1 + t["new_rate_share"]), 4) if month >= t["new_rate_month"] else old), old


def energy(t: dict[str, float], m3: float, heat: float) -> float:
    return half_up(m3 * heat / t["mj_per_mmbtu"] / t["round_mmbtu"], 0) * t["round_mmbtu"]


def contract_ship(t: dict[str, float]) -> tuple[float, float]:
    """Volume and planned energy of one contract ship, before retainage."""
    m3 = half_up(make_case().p["cargo_m3"] / (1 - t["retainage"]), 3)
    return m3, energy(t, m3, t["plan_heat"])


def unloaded(t: dict[str, float], by: str = "completed") -> list[Line]:
    """Throughput of the contract ships. A cargo belongs to the month in which its unloading is completed."""
    out = []
    for c in table("certificates"):
        if c["call"].startswith("SR"):
            continue
        day, m3 = date.fromisoformat(c[by]), float(c["m3"])
        q, (r, old) = energy(t, m3, float(c["mj_m3"])), rates(t, "throughput", day.month)
        out.append(Line(c["customer"], day.month, "throughput", c["call"], q, "MMBtu", r, half_up(q * r), m3, old,
                        f"certificate {c['call']}: completed {c['completed']}, {m3:,.3f} m3 at {c['mj_m3']} MJ/m3"))
    return out


def should_be(by: str = "completed") -> list[Line]:
    """Every line the bills of the year should have, from the records alone."""
    t, case = tariff(), make_case()
    ship_m3, ship_energy = contract_ship(t)
    ships = unloaded(t, by)
    done = {c["call"]: (c["customer"], date.fromisoformat(c[by]).month, float(c["m3"])) for c in table("certificates")}
    out = list(ships)
    for s in ships:
        net = half_up(s.m3 * (1 - t["retainage"]), 3)
        out.append(Line(s.customer, s.month, "LNG credited", s.reference, net, "m3", 0.0, 0.0, s.m3, 0.0,
                        f"certificate {s.reference}: {s.m3:,.3f} m3 received, less {t['retainage']:.0%} once"))
    for call, (who, month, m3) in done.items():
        out.append(Line(who, month, "berth", call, 1, "call", t["berth"], t["berth"], record=f"berth log: call {call}"))
        out.append(Line(who, month, "port dues", call, m3, "m3", t["port"], half_up(m3 * t["port"]), record=f"certificate {call}: {m3:,.3f} m3"))
    for i in table("surveyor_invoices"):
        who, month, _ = done[i["call"]]
        out.append(Line(who, month, "surveyor", i["invoice"], 1, "invoice", float(i["fee"]), float(i["fee"]),
                        record=f"surveyor's invoice {i['invoice']}: call {i['call']}, {i['visit']}"))
    for b in table("bookings"):
        booked = date.fromisoformat(b["booked"])
        m3 = case.p["cargo_m3"]
        q, (r, old) = energy(t, m3, t["plan_heat"]), rates(t, "reload", booked.month)
        out.append(Line(b["customer"], booked.month, "reload", b["booking"], q, "MMBtu", r, half_up(q * r), m3, old, f"booking {b['booking']} of {booked}"))
        off = date.fromisoformat(b["cancelled"]) if b["cancelled"] else None
        notice = (date.fromisoformat(b["slot"]) - off).days if off else 0
        due = off is not None and notice >= t["cancel_days"]  # every booking has a credit line; month 0 and nothing in it if no credit is due
        out.append(Line(b["customer"], off.month if due else 0, "reload credit", b["booking"], -q if due else 0.0, "MMBtu", r, half_up(-q * r) if due else 0.0,
                        -m3 if due else 0.0, old, f"booking {b['booking']}: " + (f"cancelled {off}, {notice} days before the slot" if off else "not cancelled")))
    for c in case.customers:
        year = c.ships * ship_energy
        for m in range(1, 13):
            days, (r, old) = monthrange(YEAR, m)[1], rates(t, "reservation", m)
            q = half_up(year / 365 * days / t["round_mmbtu"], 0) * t["round_mmbtu"]
            out.append(Line(c.name, m, "reservation", f"{YEAR}-{m:02d} {c.name}", q, "MMBtu", r, half_up(q * r), 0.0, old,
                            f"contract: {year:,.0f} MMBtu a year, {days} days"))
        short, (r, old) = max(0.0, year - sum(s.quantity for s in ships if s.customer == c.name)), rates(t, "throughput", 12)
        out.append(Line(c.name, YEAR_END, "minimum bill", f"{YEAR} {c.name}", short, "MMBtu", r, half_up(short * r), 0.0, old,
                        f"contract {year:,.0f} MMBtu, unloaded {year - short:,.0f} MMBtu" if short else "contract quantity reached"))
    return out


def read_bills(rows: list[dict] | None = None) -> list[Line]:
    return [Line(x["customer"], int(x["month"]), x["charge"], x["reference"], float(x["quantity"]), x["unit"], float(x["rate"]), float(x["amount"]))
            for x in (table("bills") if rows is None else rows)]


def cause_of(billed: Line, right: Line, t: dict[str, float]) -> str:
    """The first explanation that reproduces quantity, unit, rate and amount as printed. Empty if the line is right. The month is judged apart."""
    q = right.quantity

    def shows(quantity: float, rate: float) -> bool:
        return (abs(billed.quantity - quantity) < 0.0005 and billed.unit == right.unit and abs(billed.rate - rate) < 0.0000005
                and abs(billed.amount - half_up(quantity * rate)) < 0.005)
    if shows(q, right.rate):
        return ""
    if right.unit == "MMBtu" and right.m3 and shows(right.m3, right.rate):
        return "cubic metres billed as MMBtu"
    if right.charge == "LNG credited" and shows(half_up(q * (1 - t["retainage"]), 3), right.rate):
        return "retainage taken twice"
    if right.old_rate and right.old_rate != right.rate and shows(q, right.old_rate):
        return "old tariff"
    if right.unit == "MMBtu" and shows(half_up(q / 1000, 0) * 1000, right.rate):
        return "rounded to 1,000"
    if abs(billed.quantity - q) < 0.0005 and abs(billed.amount - right.amount) < 0.005:
        return "wrong rate or unit shown"
    return "not explained"


def check(bills: list[Line], right: list[Line] | None = None, t: dict[str, float] | None = None) -> list[Finding]:
    """A line can have two findings: wrong month, and something else. Of several lines for one record, the best match counts and the others are extra."""
    right, t = should_be() if right is None else right, t or tariff()
    want, cause, best, out = {x.key: x for x in right if x.month}, {}, {}, []
    in_kind = lambda x: x.quantity if x.charge == "LNG credited" else 0.0
    for i, b in enumerate(bills):
        r = want.get(b.key)
        if r and r.customer == b.customer:
            cause[i] = cause_of(b, r, t)
            rank = 2 if b.month != r.month else 1 if cause[i] else 0
            best[b.key] = min(best.get(b.key, (rank, i)), (rank, i))
    for i, b in enumerate(bills):
        if i not in cause:
            out.append(Finding("no record for this line", b, b.amount, in_kind(b), "none"))
            continue
        r = want[b.key]
        if best[b.key][1] != i:
            out.append(Finding("billed twice", b, b.amount, in_kind(b), r.record))
            continue
        if b.month != r.month:
            out.append(Finding("wrong month", b, b.amount, 0.0, r.record))
        if cause[i]:
            out.append(Finding(cause[i], b, half_up(b.amount - r.amount), half_up(in_kind(b) - in_kind(r), 3), r.record))
    for r in right:
        if r.key not in best and r.quantity:
            out.append(Finding(MISSING.get(r.charge, "line is missing"), r, 0.0 - r.amount, 0.0 - in_kind(r), r.record))
    return out


def score(found: list[Finding], bills: list[Line]) -> dict:
    """Compare with the answer key. Only this function reads it."""
    key = {(k["charge"], k["reference"]): k for k in table("bills_key")}
    hit = [f for f in found if (k := key.get(f.line.key)) and k["cause"] == f.cause and abs(float(k["off_usd"]) - f.usd) < 0.005
           and abs(float(k["off_m3"] or 0) - f.m3) < 0.0005]
    return {"planted": len(key), "found_with_cause_and_amount": len(hit), "lines_on_the_bills": len(bills),
            "right_lines": len(bills) - sum(f.line in bills for f in hit), "right_lines_questioned": len(found) - len(hit)}


def settle(bills: list[Line], right: list[Line]) -> dict[str, dict[str, float]]:
    """Year-end statement: what each customer still owes (+) or gets back (-)."""
    out = {}
    for who in sorted({x.customer for x in right}):
        mine, due = [x for x in bills if x.customer == who], [x for x in right if x.customer == who]
        credited = lambda lines: sum(x.quantity for x in lines if x.charge == "LNG credited")
        a, b = sum(x.amount for x in mine), sum(x.amount for x in due)
        out[who] = {"billed_usd": half_up(a), "should_be_usd": half_up(b), "to_settle_usd": half_up(b - a),
                    "minimum_bill_inside_should_be_usd": sum(x.amount for x in due if x.charge == "minimum bill"),
                    "lng_to_give_back_m3": half_up(credited(due) - credited(mine), 3)}
    return out


def simple_methods(bills: list[Line], right: list[Line]) -> dict:
    """Two quicker ways to check, for comparison."""
    key = {(k["charge"], k["reference"]) for k in table("bills_key")}
    total = lambda lines, who, m: sum(x.amount for x in lines if (x.customer, x.month) == (who, m))
    each = [(who, m) for who in sorted({x.customer for x in right}) for m in range(1, YEAR_END + 1) if total(right, who, m) or total(bills, who, m)]
    off = [k for k in each if abs(total(bills, *k) - total(right, *k)) > 0.01 * abs(total(right, *k))]
    inside = {f.line.key for f in check(bills, right) if (f.line.customer, f.line.month) in off}
    by_berthing = check(bills, should_be("berthed"))
    return {"totals_1_percent": {"bills": len(each), "questioned": len(off), "mistakes_in_them": len(inside & key)},
            "by_berthing_day": {"mistakes_found": len({f.line.key for f in by_berthing} & key), "right_lines_questioned": len({f.line.key for f in by_berthing} - key)}}


def stock_account(bills: list[Line], right: list[Line]) -> dict[str, list[dict[str, float]]]:
    """Each customer's LNG by month: what the bills say and what the records say."""
    case, out = make_case(), {}
    for c in case.customers:
        rows, own, theirs, first = [], float(c.opening), float(c.opening), 0
        for m in range(1, 13):
            days = monthrange(YEAR, m)[1]
            into = lambda lines: sum(x.quantity for x in lines if (x.customer, x.month, x.charge) == (c.name, m, "LNG credited"))
            used = float(case.sendout[c.name][first : first + days].sum())
            row = {"opening": own, "credited": into(right), "sent_out": used, "closing": own + into(right) - used}
            own, theirs, first = row["closing"], theirs + into(bills) - used, first + days
            rows.append({**row, "closing_on_bills": theirs})
        out[c.name] = rows
    return out


def compute() -> dict:
    from . import credit
    bills, right = read_bills(), should_be()
    found = check(bills, right)
    return {"score": score(found, bills),
            "findings": [{"cause": f.cause, "customer": f.line.customer, "bill": f.line.month, "charge": f.line.charge, "reference": f.line.reference,
                          "off_usd": f.usd, "off_m3": f.m3, "record": f.record} for f in found],
            "simple_methods": simple_methods(bills, right), "year_end": settle(bills, right),
            "billed_usd": half_up(sum(x.amount for x in bills)), "should_be_usd": half_up(sum(x.amount for x in right)),
            "credit": credit.summary(right)}


def main() -> None:
    OUT.write_text(json.dumps(compute(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print("wrote", OUT.name)
