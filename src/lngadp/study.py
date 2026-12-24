"""Every number the README quotes. `python -m lngadp` writes results/study.json; `python -m lngadp check` re-checks it."""
from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import date, timedelta

import numpy as np

from . import changes as ch
from . import planner as pl
from .checker import balances, check, lines, three_ledgers_agree
from .model import DAYS, ROOT, Case, Customer, day_name, make_case, with_params

OUT = ROOT / "results" / "study.json"
EXTRA_DAYS = (0, 10, 20, 40)
CHANGE = {"ship": "B15", "today": 135, "later_by": 5, "stock_below_plan_m3": 30000}


def _p(x) -> dict:
    return {"rule": x.rule, "first_day": day_name(x.day), "amount": round(x.amount, 1), "who": x.who}


def _stores(r: pl.Result) -> int:
    return sum(e.stay > 0 for e in r.extras)


def room(case: Case, plan: dict[str, int]) -> dict:
    """Smallest room left once ships may be early or late and send-out may be off."""
    high, low = lines(case, plan)
    top, bottom = np.repeat(case.top(), 24) - high, low - case.bottom()
    use = case.total_sendout.mean()
    return {"below_tank_top_m3": round(float(top.min())), "on": day_name(top.argmin() // 24),
            "above_tank_bottom_m3": round(float(bottom.min())), "on_": day_name(bottom.argmin() // 24),
            "below_tank_top_days_of_send_out": round(float(top.min() / use), 2),
            "above_tank_bottom_days_of_send_out": round(float(bottom.min() / use), 2)}


def moves(case: Case, plan: dict[str, int]) -> dict:
    out = {c.name: 0 for c in case.customers}
    for s in case.ships:
        out[s.customer] += abs(plan[s.id] - s.requested)
    return out


def by_hand(case: Case) -> dict:
    """What a person would do: largest contract first, each ship on the nearest day that still works."""
    order = sorted(case.ships, key=lambda s: (-next(c.ships for c in case.customers if c.name == s.customer), s.requested))
    plan, flex = {s.id: s.requested for s in case.ships}, int(case.p["flex_days"])
    size = lambda q: sum(p.amount if "berth" in p.rule else p.amount / 1e5 for p in check(case, q))
    now = size(plan)
    for s in order:
        for d in sorted(range(max(0, s.requested - flex), min(DAYS - 3, s.requested + flex) + 1), key=lambda d: (abs(d - s.requested), d)):
            new = size({**plan, s.id: d})
            if new < now - 1e-9:
                plan, now = {**plan, s.id: d}, new
                break
    left = check(case, plan)
    return {"moved": sum(moves(case, plan).values()), "rules_still_broken": len(left), "first": _p(left[0]) if left else None}


def dedicated(case: Case) -> Case:
    """One tank belongs to a fifth customer with six ships of its own; the other four share three tanks and 74 ships."""
    shared = make_case({**case.p, "tanks": 3}, ships=74)
    own = [int(d) for d in (np.arange(6) + 0.5) * DAYS / 6]
    regas = case.p["regas_max_m3d"] - 6 * case.p["cargo_m3"] / DAYS
    return replace(with_params(shared, regas_max_m3d=regas), jetty_out=tuple((d - 1, d + 3) for d in own))


def less_send_out(case: Case, share: float) -> Case:
    cut = np.ones(DAYS)
    cut[150:211] -= share
    return replace(case, sendout={k: v * cut for k, v in case.sendout.items()})


def variants() -> dict[str, Case]:
    base = make_case()
    v = {"base": base, "one tank dedicated to one customer": dedicated(base)}
    v |= {f"send-out {int(s * 100)} % lower, days 150 to 210": less_send_out(base, s) for s in (0.02, 0.05, 0.10)}
    v |= {"one shared tank out for 45 days": replace(base, tanks_out=((150, 194),)),
          "strategic reserve 100,000 m3": make_case({**base.p, "reserve_m3": 100000}),
          "opening stock 30 %": make_case({**base.p, "opening": 0.30}), "opening stock 60 %": make_case({**base.p, "opening": 0.60}),
          "no safety margins": with_params(base, early_late_days=0, sendout_dev=0, dev_days=0),
          "send-out off plan for 30 days, not 14": with_params(base, dev_days=30), "65 ships": make_case(ships=65)}
    return v


def one_variant(name: str) -> tuple[str, dict]:
    case = variants()[name]
    try:
        a = pl.plan_a(case)
    except pl.OutOfTime:  # a slow computer must not turn into "no plan"
        raise
    except pl.NoPlan:
        try:
            return name, {"plan": False, "ships_to_drop": pl.fewest_cuts(case)[0]}
        except pl.OutOfTime:
            raise
        except pl.NoPlan:  # short of gas, not of room: fewer ships cannot help
            return name, {"plan": False, "ships_to_drop": None}
    b = pl.plan_b(case, a.moved + 10, seconds=15)
    return name, {"plan": True, "moved": a.moved, "windows": _stores(b), "upper_bound": b.bound}


def one_budget(more: int) -> tuple[int, dict, dict[str, int]]:
    case = make_case()
    r = pl.plan_b(case, pl.plan_a(case).moved + more, seconds=15)
    return more, {"moved": r.moved, "windows": _stores(r), "upper_bound": r.bound, "days": [day_name(e.day) for e in r.extras]}, r.plan


def change_example(case: Case, plan: dict[str, int]) -> dict:
    today, ship = CHANGE["today"], CHANGE["ship"]
    planned = {c.name: balances(case, plan)[c.name][today * 24 - 1] for c in case.customers}
    total = sum(planned.values())
    now = ch.at_date(case, plan, today, {k: v - CHANGE["stock_below_plan_m3"] * v / total for k, v in planned.items()})
    old, asked = plan[ship], plan[ship] + CHANGE["later_by"]
    answers = ch.change_date(now, plan, ship, range(old - 7, old + 8), today)
    got, received = next(a for a in answers if a.day == asked), date(int(case.p["year"]), 1, 1) + timedelta(days=today)
    owner = {s.id: s.customer for s in case.ships}
    return {"today": day_name(today), "ship": ship, "from": day_name(old), "to": day_name(asked), "status": got.status,
            "first_free_day": day_name(ch.locked_until(today)), "already_wrong_before": [_p(x) for x in check(now, plan)],
            "reasons": [_p(x) for x in got.reasons],
            "others": [{"ship": i, "customer": owner[i], "from": day_name(a), "to": day_name(b)} for i, a, b in got.others],
            "reply_by": f"{ch.reply_by(case, received, got.status):%d %b %Y}",
            "days": {day_name(a.day): a.status for a in answers}, "letter": ch.letter(case, ship, old, asked, answers, received)}


def compute() -> dict:
    case = make_case()
    with ProcessPoolExecutor(3) as pool:
        v, b = pool.map(one_variant, list(variants())), pool.map(one_budget, EXTRA_DAYS)
        a = pl.plan_a(case)
        requested = {s.id: s.requested for s in case.ships}
        lead, quota = int(case.p["spot_lead_days"]), int(case.p["spot_per_year"])
        spot = {f"{r:.0%}": pl.windows(case, a.plan, pl.spot_regas(case, r), lead) for r in (0, 0.02, 0.05, 0.10, 0.5, 1.0)}
        cuts = {n: pl.replacing_with_cuts(case, a.plan, n, lead) for n in (1, 2, 4)}
        alone, budgets = _stores(pl.windows(case, a.plan, pl.store_and_reload(case))), list(b)
        plans = {"A": a.plan, "B+10": next(p for n, _, p in budgets if n == 10)}
        both = {k: _stores(pl.both_kinds(case, p, quota, lead)) for k, p in plans.items()}
        single = {"A": alone, "B+10": next(r["windows"] for n, r, _ in budgets if n == 10)}
        return {
            "as_requested": {"problems": [_p(x) for x in check(case, requested)]},
            "plan_a": {"moved": a.moved, "by_customer": moves(case, a.plan), "room": room(case, a.plan),
                       "ledger_gap_m3": round(three_ledgers_agree(case, a.plan), 6)},
            "by_hand": by_hand(case),
            "plan_b": {f"+{n}": r for n, r, _ in budgets},
            "spot_gas": {"by_share_replacing_contract_gas": {k: {"ships": len(r.extras), "sellable": min(quota, len(r.extras))} for k, r in spot.items()},
                         "all_replacing_with_contract_ships_dropped": {str(n): {"ships": k, "dropped": list(d)} for n, (k, d) in cuts.items()}},
            "which_first": {k: {"store_windows_alone": single[k], "after_spot_ships": both[k], "given_up": single[k] - both[k],
                                "break_even": None if single[k] == both[k] else round(quota / (single[k] - both[k]), 2)} for k in plans},
            "what_changes_the_answer": dict(v), "change_request": change_example(case, a.plan),
            "plans": {"A": a.plan, **{f"B+{n}": p for n, _, p in budgets}}}


def recheck(saved: dict) -> list[str]:
    """Fast check of the saved file: every stored plan must pass the rule checker again, and the totals must match."""
    case, wrong = make_case(), []
    ids = {s.id for s in case.ships}
    for name, plan in saved["plans"].items():
        if set(plan) != ids or check(case, plan):
            wrong.append(f"plan {name} breaks {[x.rule for x in check(case, plan)]}")
    if sum(moves(case, saved["plans"]["A"]).values()) != saved["plan_a"]["moved"]:
        wrong.append("plan A: moves do not add up")
    if json.loads(json.dumps(change_example(case, saved["plans"]["A"]))) != saved["change_request"]:
        wrong.append("the change request example has a different answer now")
    if saved["plan_a"]["room"] != room(case, saved["plans"]["A"]):
        wrong.append("room left has changed")
    return wrong


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["check"]:
        wrong = recheck(json.loads(OUT.read_text(encoding="utf-8")))
        if wrong:
            raise SystemExit("\n".join(wrong))
        print("stored plans pass every rule and the stored figures agree")
        return
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(compute(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print("wrote", OUT.name)
