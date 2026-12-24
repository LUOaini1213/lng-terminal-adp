"""Answers one question: this ship wants another day, which days can it have, and if not, why not?"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta

from .checker import Problem, balances, check_limits, margin_excess, margins
from .model import DAYS, Case, day_name
from .planner import NoPlan, OutOfTime, Program

FREE, CONSENT, NO = "can be given", "needs consent", "not possible"


@dataclass(frozen=True)
class Answer:
    day: int
    status: str
    reasons: tuple[Problem, ...]  # what this change alone would break
    others: tuple[tuple[str, int, int], ...] = ()  # ships of others that would have to move: id, from, to
    proven: bool = True  # False: a "no" where the planner had a way but the checker did not accept it


def at_date(case: Case, plan: dict[str, int], today: int, stocks: dict[str, float]) -> Case:
    """The same year seen from `today`, with the stock each customer really has at the start of that day."""
    planned = {c.name: (balances(case, plan)[c.name][today * 24 - 1] if today else c.opening) for c in case.customers}
    gap = {c.name: stocks.get(c.name, planned[c.name]) - planned[c.name] for c in case.customers}
    size = case.p["tanks"] * case.p["tank_m3"]
    return replace(case, since=today, customers=tuple(replace(c, opening=c.opening + gap[c.name]) for c in case.customers),
                   p={**case.p, "opening": case.p["opening"] + sum(gap.values()) / size})


def locked_until(today: int, year: int = 2027) -> int:
    """Ships in this month and the next one no longer move. Returns the first day that is free."""
    first = date(year, 1, 1) + timedelta(days=today)
    k = first.year * 12 + first.month - 1 + 2
    return (date(k // 12, k % 12 + 1, 1) - date(year, 1, 1)).days


def judge(case: Case, before_plan: dict[str, int], plan: dict[str, int], extras=(), before_extras=()) -> tuple[Problem, ...]:
    """Limits themselves must hold; safety margins must be no worse at any hour than in the plan in force.

    What the plan in force already misses is not this customer's doing and is reported separately.
    """
    before = margin_excess(case, before_plan, before_extras)
    return tuple(check_limits(case, plan, extras) + margins(case, plan, extras, before))


def _with_others(case: Case, plan: dict[str, int], ship: str, day: int, free_from: int, seconds: float):
    """Could it work if ships of others that are not locked moved by up to a week? The fewest such moves."""
    owner = {s.id: s.customer for s in case.ships}
    flex = int(case.p["flex_days"])
    allowed = {i: [d] if d < free_from or owner[i] == owner[ship] else
               [x for x in range(d - flex, d + flex + 1) if free_from <= x <= DAYS - 3] for i, d in plan.items()}
    allowed[ship] = [day]
    q = Program(replace(case, ships=tuple(s for s in case.ships if s.id in plan)), allowed=allowed,
                base={**plan, ship: day}, slack=margin_excess(case, plan))
    x, r = q.solve(q.pad_y(q.move + 0.0), seconds=seconds)
    if r.status != 0:
        raise OutOfTime(f"{ship} on {day_name(day)}: {r.message}")  # a way, but maybe not the fewest moves
    new = q.read(x, None, True).plan
    return new, tuple((i, plan[i], d) for i, d in sorted(new.items()) if i != ship and d != plan[i])


def change_date(case: Case, plan: dict[str, int], ship: str, days, today: int = 0, seconds: float = 300) -> list[Answer]:
    """`case` must already be the year seen from `today` (see `at_date`).

    Raises OutOfTime if the solver needs more than `seconds` for one day: a slow computer must not turn into a "no".
    """
    free_from, out = locked_until(today), []
    if plan[ship] < free_from:
        raise ValueError(f"{ship} on {day_name(plan[ship])} is locked: only ships from {day_name(free_from)} on can move")
    for day in days:
        if not free_from <= day <= DAYS - 3:
            continue
        new = {**plan, ship: day}
        reasons = judge(case, plan, new)
        if not reasons:
            out.append(Answer(day, FREE, ()))
            continue
        try:
            moved, others = _with_others(case, plan, ship, day, free_from, seconds)
            ok = others and not judge(case, plan, moved)
        except OutOfTime:
            raise
        except NoPlan:
            ok, others = False, None
        out.append(Answer(day, CONSENT if ok else NO, reasons, others if ok else (), ok or others is None))
    return out


def reply_by(case: Case, received: date, status: str) -> date:
    """Working days are Monday to Friday; public holidays are not considered."""
    left = int(case.p["reply_free_wd" if status == FREE else "reply_conflict_wd"])
    d = received
    while left:
        d += timedelta(days=1)
        left -= d.weekday() < 5
    return d


WORDS = {"tank top": "the tanks would be too full", "tank bottom": "the tanks would run too low",
         "tank top with margin": "the tanks would be too full if ships came early or send-out was low",
         "tank bottom with margin": "the tanks would run too low if ships came late or send-out was high",
         "berth": "both berths would be taken", "berth with margin": "both berths could be taken if ships came early or late",
         "customer stock limit": "a stock limit would be passed", "borrowing limit": "a borrowing limit would be passed",
         "ships per month": "too many ships in that month", "contract slots": "more ships than the contract allows",
         "send-out capacity": "send-out capacity would be passed", "lowest send-out": "send-out would be too low"}


def letter(case: Case, ship: str, old: int, asked: int, answers: list[Answer], received: date) -> str:
    """Draft reply. Never names another customer or gives any stock figure."""
    got = next(a for a in answers if a.day == asked)
    free = [day_name(a.day) for a in answers if a.status == FREE]
    other = "Days we can confirm now: " + (", ".join(free) if free else "none in the period you asked about") + "."
    head = f"Dear customer,\n\nYour request: move {ship} from {day_name(old)} to {day_name(asked)}.\n\n"
    if got.status == FREE:
        body = f"We can confirm {day_name(asked)} as the new arrival day, subject to our written confirmation."
    elif got.status == CONSENT:
        body = (f"We have received it and are checking it. {day_name(asked)} would affect other terminal users, so we need "
                f"their agreement first. We will reply by {reply_by(case, received, CONSENT):%d %b %Y}.\n\n{other}")
    else:
        body = f"We cannot offer {day_name(asked)}: {WORDS[got.reasons[0].rule]}.\n\n{other}"
    return head + body + "\n\nTerminal scheduling\n"
