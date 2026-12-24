"""Work out every answer the web board can show and store them in web/public/board.json.

    python tools/build_web_data.py            # 1,318 answers; took 74 minutes on a busy laptop, can be stopped
    python tools/build_web_data.py --workers 2

One file per ship is kept in build/web/. A ship is worked out again only if the code or the inputs have changed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict

from lngadp import changes as ch
from lngadp import checker
from lngadp.model import DAYS, ROOT, Case, day_name, make_case

SPAN = 10  # days either way
TODAY = 0  # 1 January
PARTS, BOARD, SUMMARY = ROOT / "build" / "web", ROOT / "web" / "public" / "board.json", ROOT / "results" / "web_board.json"
INPUTS = [ROOT / "data" / "assumptions.csv", *(ROOT / "src" / "lngadp" / f"{n}.py" for n in ("model", "checker", "planner", "changes"))]
CODE = {ch.FREE: "free", ch.CONSENT: "consent", ch.NO: "no"}


def plan_in_force() -> dict[str, int]:
    return json.loads((ROOT / "results" / "study.json").read_text(encoding="utf-8"))["plans"]["A"]


def fingerprint() -> str:
    """Changes when the code, the inputs or the plan change. Line endings do not matter."""
    h = hashlib.sha256(json.dumps([plan_in_force(), SPAN, TODAY], sort_keys=True).encode())
    for f in INPUTS:
        h.update(f.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def days_to_try(day: int) -> list[int]:
    return [d for d in range(day - SPAN, day + SPAN + 1) if ch.locked_until(TODAY) <= d <= DAYS - 3 and d != day]


def movable(plan: dict[str, int]) -> list[str]:
    return [i for i, d in plan.items() if d >= ch.locked_until(TODAY)]


def day(d: int) -> str:
    return day_name(d).lstrip("0")


def names(who: str) -> str:
    ids = who.split(", ")
    return ids[0] if len(ids) == 1 else ", ".join(ids[:-1]) + " and " + ids[-1]


def rules(case: Case) -> dict[str, dict[str, str]]:
    """Name, limit and origin of every rule that can stand in the way."""
    p = case.p
    own = "assumption"
    early = "Room for ships one day early or late"
    use = f" and send-out {p['sendout_dev']:.0%} off plan for {p['dev_days']:.0f} days"
    return {
        "berth": {"title": "Two berths", "limit": f"{p['jetties']:.0f} ships at a time, {p['berth_h']:.0f} hours each",
                  "source": "Sungai Udang access arrangement (2019), cl. 8.5, for the hours; the number of berths is an assumption"},
        "berth with margin": {"title": early, "limit": f"{p['jetties']:.0f} berths must still be enough", "source": own},
        "tank bottom": {"title": "Lowest tank level", "limit": f"{case.bottom():,.0f} m³", "source": own},
        "tank bottom with margin": {"title": early + use, "limit": f"tanks must stay above {case.bottom():,.0f} m³",
                                    "source": "Inkoo terminal rules v5.0, cl. 9.1.4, for the 10%; the days are an assumption"},
        "tank top": {"title": "Highest tank level", "limit": f"{case.top()[0]:,.0f} m³", "source": own},
        "tank top with margin": {"title": early + use, "limit": f"tanks must stay below {case.top()[0]:,.0f} m³",
                                 "source": "Inkoo terminal rules v5.0, cl. 9.1.4, for the 10%; the days are an assumption"},
        "borrowing limit": {"title": "Borrowing limit", "limit": f"{p['borrow_m3']:,.0f} m³ per customer", "source": own},
        "customer stock limit": {"title": "Stock limit of one customer", "limit": f"{case.customers[0].cap:,.0f} m³", "source": own},
        "ships per month": {"title": "Ships per month", "limit": f"{p['month_max']:.0f} at most",
                            "source": "Sabine Pass / Total agreement (2004), cl. 5.1(b)"},
    }


def sentence(r: checker.Problem) -> str:
    """What this change alone would break, in one sentence."""
    m3 = f"{max(round(r.amount), 1):,} m³"
    return {
        "berth": f"{names(r.who)} would need three berths at once on {day(r.day)}; there are two.",
        "berth with margin": f"If ships come a day early or late, {names(r.who)} could need three berths at once on {day(r.day)}.",
        "tank bottom": f"The tanks would fall below their lowest level from {day(r.day)}, by up to {m3}.",
        "tank bottom with margin": f"If ships come late and send-out is high, the tanks could fall below their lowest level from {day(r.day)}, by up to {m3}.",
        "tank top": f"The tanks would pass their highest level from {day(r.day)}, by up to {m3}.",
        "tank top with margin": f"If ships come early and send-out is low, the tanks could pass their highest level from {day(r.day)}, by up to {m3}.",
        "borrowing limit": f"{r.who} would borrow {m3} more gas than allowed, from {day(r.day)}.",
        "customer stock limit": f"{r.who} would hold {m3} more gas in the tanks than allowed, from {day(r.day)}.",
        "ships per month": f"{day_name(r.day)[3:]} would have {r.amount:.0f} ship more than the monthly limit.",
    }[r.rule]


def as_json(a: ch.Answer) -> dict:
    out = {"status": CODE[a.status]}
    if a.reasons:
        out["reasons"] = [{"rule": r.rule, "day": r.day, "text": sentence(r), **({"ships": r.who.split(", ")} if "berth" in r.rule else {})}
                          for r in a.reasons]
    if a.others:
        out["others"] = [{"ship": i, "from": f, "to": t} for i, f, t in a.others]
    if not a.proven:
        out["unproven"] = True
    return out


def one_ship(ship: str) -> str:
    """Every answer for one ship, saved at once so that a stopped run can go on later."""
    case, plan = make_case(), plan_in_force()
    got = ch.change_date(case, plan, ship, days_to_try(plan[ship]), TODAY, seconds=600)
    PARTS.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"fingerprint": fingerprint(), "ship": ship, "answers": [asdict(a) for a in got]})
    (PARTS / f"{ship}.tmp").write_text(text, encoding="utf-8")
    (PARTS / f"{ship}.tmp").replace(PARTS / f"{ship}.json")
    return ship


def stored(ship: str, mark: str) -> dict | None:
    f = PARTS / f"{ship}.json"
    part = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    if part.get("fingerprint") != mark:
        return None
    return {str(a["day"]): as_json(ch.Answer(a["day"], a["status"], tuple(checker.Problem(**r) for r in a["reasons"]),
                                             tuple(map(tuple, a["others"])), a["proven"])) for a in part["answers"]}


def without_ships(case: Case) -> dict[str, list[float]]:
    """The three tank lines without any ship, at the start of every day. In between they are straight."""
    at_edges = lambda line: [round(case.opening(), 1)] + [round(float(v), 1) for v in line[23::24]]
    high, low = checker.lines(case, {})
    return {"plan": at_edges(checker.stock(case, {})), "high": at_edges(high), "low": at_edges(low)}


def board(answers: dict[str, dict]) -> dict:
    case, plan = make_case(), plan_in_force()
    p, need = case.p, {r["rule"] for a in answers.values() for x in a.values() for r in x.get("reasons", [])}
    return {
        "fingerprint": fingerprint(), "year": int(p["year"]), "days": DAYS, "today": TODAY,
        "firstFree": ch.locked_until(TODAY), "lastDay": DAYS - 3, "span": SPAN, "flex": int(p["flex_days"]),
        "berths": int(p["jetties"]), "arriveHour": p["arrive_hour"], "stayHours": p["berth_h"],
        "marginHours": p["early_late_days"] * 24, "firstGasHour": p["arrive_hour"] + p["first_gas_h"], "unloadPerHour": p["unload_m3h"],
        "top": round(float(case.top()[0]), 1), "bottom": round(case.bottom(), 1), "withoutShips": without_ships(case),
        "customers": [c.name for c in case.customers],
        "ships": [{"id": s.id, "customer": s.customer, "day": plan[s.id], "volume": s.volume}
                  for s in sorted(case.ships, key=lambda s: (plan[s.id], s.id))],
        "rules": {k: v for k, v in rules(case).items() if k in need}, "answers": answers}


def summary(b: dict) -> dict:
    """The figures quoted in the README, with the simple method next to the planner."""
    all_ = [x for a in b["answers"].values() for x in a.values()]
    simple_yes = lambda x: all("with margin" in r["rule"] for r in x.get("reasons", []))
    by = Counter(x["status"] for x in all_)
    return {
        "ships_that_can_move": len(b["answers"]), "ships_locked": len(b["ships"]) - len(b["answers"]), "answers": len(all_),
        "by_status": {k: by[k] for k in ("free", "consent", "no")},
        "no_without_a_rule": sum(x["status"] == "no" and not x.get("reasons") for x in all_),
        "no_not_proven": sum("unproven" in x for x in all_),
        "days_blocked_by_rule": dict(Counter(r["rule"] for x in all_ for r in x.get("reasons", [])).most_common()),
        "limits_only_method": {"says_yes": sum(map(simple_yes, all_)),
                               "of_these_need_consent": sum(simple_yes(x) and x["status"] == "consent" for x in all_),
                               "of_these_not_possible": sum(simple_yes(x) and x["status"] == "no" for x in all_)},
        "most_ships_of_others_to_move": max(len(x.get("others", [])) for x in all_)}


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--workers", type=int, default=2)
    n = a.parse_args().workers
    mark, ships = fingerprint(), movable(plan_in_force())
    todo = [s for s in ships if stored(s, mark) is None]
    print(f"{len(ships) - len(todo)} of {len(ships)} ships are already done", flush=True)
    if todo:
        with ProcessPoolExecutor(n) as pool:
            for k, f in enumerate(as_completed([pool.submit(one_ship, s) for s in todo]), 1):
                print(f"{k}/{len(todo)} {f.result()}", flush=True)
    b = board({s: stored(s, mark) for s in ships})
    BOARD.parent.mkdir(parents=True, exist_ok=True)
    BOARD.write_text(json.dumps(b, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    SUMMARY.write_text(json.dumps(summary(b), indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary(b), indent=1))


if __name__ == "__main__":
    main()
