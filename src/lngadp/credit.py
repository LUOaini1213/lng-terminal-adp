"""What each customer owes at a month end against the security held. Rules and sources: docs/billing.md."""
from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta

from .billing import YEAR, YEAR_END, Line, half_up, table, tariff


@dataclass(frozen=True)
class Security:
    customer: str
    kind: str
    amount: float
    expires: date | None  # None for cash


    @property
    def long_enough(self) -> bool:
        """Valid for at least one month after the last service of the year."""
        return self.expires is None or self.expires >= date(YEAR + 1, 1, 31)


@dataclass(frozen=True)
class Bill:
    customer: str
    month: int
    issued: date
    due: date
    paid: date | None


@dataclass(frozen=True)
class Row:
    customer: str
    day: date
    billed: float  # issued, not paid
    unbilled: float  # services of this month, bill not issued yet
    held: float  # security still valid on this day
    overdue: float
    days_left: int | None
    payment: str
    cover: str
    expiry: str
    action: str

    @property
    def exposure(self) -> float:
        return half_up(self.billed + self.unbilled)

    @property
    def headroom(self) -> float:
        return half_up(self.held - self.exposure)


def read_security() -> list[Security]:
    return [Security(x["customer"], x["kind"], float(x["amount_usd"]), date.fromisoformat(x["expires"]) if x["expires"] else None) for x in table("credit_support")]


def read_payments() -> list[Bill]:
    day = lambda s: date.fromisoformat(s) if s else None
    return [Bill(x["customer"], int(x["month"]), day(x["issued"]), day(x["due"]), day(x["paid"])) for x in table("payments")]


def at(day: date, s: Security, bills: list[Bill], charges: dict[tuple[str, int], float], t: dict[str, float]) -> Row:
    """One customer on the last day of a month."""
    open_ = [b for b in bills if b.customer == s.customer and b.issued <= day and (b.paid is None or b.paid > day)]
    billed = half_up(sum(charges[s.customer, b.month] for b in open_))
    overdue = half_up(sum(charges[s.customer, b.month] for b in open_ if b.due < day))
    unbilled = half_up(charges[s.customer, day.month] + (charges[s.customer, YEAR_END] if day.month == 12 else 0))
    days = (s.expires - day).days if s.expires else None
    held = s.amount if days is None or days >= 0 else 0.0
    room = half_up(held - billed - unbilled)
    payment = "OVERDUE" if overdue else "ok"
    cover = "SHORT" if room < 0 else "watch" if room < t["watch_share"] * held else "ok"
    expiry = "no expiry" if days is None else "EXPIRED" if days < 0 else "LATE" if days < t["replace_days"] else "remind" if days <= t["remind_days"] else "ok"
    todo = [f"notice: pay within {t['pay_notice_days']:.0f} days"] * (payment == "OVERDUE")
    todo += [f"ask for top-up within {t['top_up_days']:.0f} days"] * (cover == "SHORT")
    todo += [f"notice: replace security within {t['cure_days']:.0f} days"] * (expiry in ("LATE", "EXPIRED"))
    if expiry == "remind":
        todo.append(f"remind: replace by {s.expires - timedelta(days=t['replace_days']):%Y-%m-%d}")
    return Row(s.customer, day, billed, unbilled, held, overdue, days, payment, cover, expiry, "; ".join(todo) or "none")


def by_bill(right: list[Line]) -> dict[tuple[str, int], float]:
    who = {x.customer for x in right}
    return {(c, m): half_up(sum(x.amount for x in right if (x.customer, x.month) == (c, m))) for c in who for m in range(1, YEAR_END + 1)}


def year(right: list[Line]) -> list[Row]:
    charges, bills, t = by_bill(right), read_payments(), tariff()
    return [at(date(YEAR, m, monthrange(YEAR, m)[1]), s, bills, charges, t) for s in read_security() for m in range(1, 13)]


def summary(right: list[Line]) -> dict:
    rows = year(right)
    out = {"month_ends": len(rows), "need_action": sum(r.action != "none" for r in rows), "customers": {}}
    for s in read_security():
        mine = [r for r in rows if r.customer == s.customer]
        top = max(mine, key=lambda r: r.exposure)
        out["customers"][s.customer] = {
            "security": s.kind, "held_usd": s.amount, "valid_long_enough": s.long_enough, "highest_exposure_usd": top.exposure, "on": f"{top.day}",
            "least_headroom_usd": min(r.headroom for r in mine), "month_ends_short": sum(r.cover == "SHORT" for r in mine),
            "first_action": next(({"on": f"{r.day}", "what": r.action} for r in mine if r.action != "none"), None)}
    return out
