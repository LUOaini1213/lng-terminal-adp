"""Is the page telling the same story as the planner? 100 changes drawn at random, with a fixed seed.

    cd web && npm ci && npm run build && cd ..
    python tools/check_web.py                 # a few minutes; writes results/web_check.json

1. Python works out each answer again from scratch. The text read from the page in a browser must be identical.
2. The tank lines of the page are compared with checker.py for every hour of the year.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import build_web_data as w  # noqa: E402

from lngadp import changes as ch  # noqa: E402
from lngadp import checker  # noqa: E402
from lngadp.model import HOURS, ROOT, make_case  # noqa: E402

SEED, DRAWN, OUT, WEB = 20261224, 100, ROOT / "results" / "web_check.json", ROOT / "web"


def draw() -> list[tuple[str, int]]:
    plan = w.plan_in_force()
    pairs = [(s, d) for s in w.movable(plan) for d in w.days_to_try(plan[s])]
    return [pairs[i] for i in np.random.default_rng(SEED).choice(len(pairs), DRAWN, replace=False)]


def expected(pair: tuple[str, int]) -> dict:
    """What the page should say, from a fresh run of the planner. Does not read board.json."""
    case, plan = make_case(), w.plan_in_force()
    a = ch.change_date(case, plan, pair[0], [pair[1]], w.TODAY, seconds=600)[0]
    owner = {s.id: s.customer for s in case.ships}
    return {"answer": a.status.capitalize(), "reasons": [w.sentence(r) for r in a.reasons],
            "others": [f"{owner[i]} agrees to move {i} from {w.day(f)} to {w.day(t)}" for i, f, t in a.others]}


def node(script: str, *args: Path) -> None:
    subprocess.run(["node", f"scripts/{script}", *map(str, args)], cwd=WEB, check=True)


def largest_gap(pairs: list[tuple[str, int]], raw: np.ndarray) -> float:
    case, plan = make_case(), w.plan_in_force()
    worst = 0.0
    for (ship, day), page in zip(pairs, raw.reshape(len(pairs), 3, HOURS), strict=True):
        new = {**plan, ship: day}
        worst = max(worst, float(np.abs(page - np.stack([checker.stock(case, new), *checker.lines(case, new)])).max()))
    return worst


def main() -> None:
    pairs, plan = draw(), w.plan_in_force()
    from datetime import date, timedelta
    month = lambda d: (date(2027, 1, 1) + timedelta(days=d)).month - 1
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "changes.json").write_text(json.dumps([{"ship": s, "day": d, "month": month(plan[s])} for s, d in pairs]))
        node("curves.ts", w.BOARD, t / "changes.json", t / "lines.bin")
        gap = largest_gap(pairs, np.fromfile(t / "lines.bin"))
        node("read_page.ts", t / "changes.json", t / "page.json")
        page = json.loads((t / "page.json").read_text(encoding="utf-8"))
    with ProcessPoolExecutor(2) as pool:
        want = list(pool.map(expected, pairs))
    different = [{"ship": s, "day": w.day(d), "python": a, "page": b} for (s, d), a, b in zip(pairs, want, page, strict=True) if a != b]
    of = lambda status: sum(a["answer"] == status.capitalize() for a in want)
    out = {"fingerprint": w.fingerprint(), "seed": SEED, "drawn": DRAWN, "identical": DRAWN - len(different), "different": different,
           "drawn_by_status": {"free": of(ch.FREE), "consent": of(ch.CONSENT), "no": of(ch.NO)},
           "curve_points_compared": DRAWN * 3 * HOURS, "largest_curve_gap_m3": round(gap, 3)}
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=1, ensure_ascii=False))
    if different or gap >= 1:
        raise SystemExit("the page and the planner do not agree")


if __name__ == "__main__":
    main()
