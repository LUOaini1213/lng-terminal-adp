"""Plant one mistake at a time in a copy of the code and confirm the tests notice each one."""
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
C, P, A, M = ("src/lngadp/" + n for n in ("checker.py", "planner.py", "changes.py", "model.py"))
MUTANTS = [
    ("early and late swapped for unloadings", C, "ship_flows(case, plan, -e).values()) + extra_flow(case, extras, -e, e)", "ship_flows(case, plan, e).values()) + extra_flow(case, extras, -e, e)"),
    ("reload assumed early when stock is highest", C, "extra_flow(case, extras, -e, e)", "extra_flow(case, extras, -e, -e)"),
    ("send-out margin left out", C, '+ p["sendout_dev"] * recent', "+ 0 * recent"),
    ("tank out of service ignored", M, 't[a : b + 1] -= self.p["tank_m3"]', 't[a : b + 1] -= 0 * self.p["tank_m3"]'),
    ("berth outage ends a day early", M, "n[a : b + 1] -= 1", "n[a : b] -= 1"),
    ("unloading one day off", C, 'start = day * 24 + int(', 'start = (day + 1) * 24 + int('),
    ("hourly rate used as daily", C, 'np.repeat(case.sendout[c.name], 24) / 24)', "np.repeat(case.sendout[c.name], 24))"),
    ("berth counted free too soon", C, 'd * 24 + first + stay + slack_h', 'd * 24 + first + stay // 2 + slack_h'),
    ("spot gas counted towards the lowest level", P, "self.add(x_in(1 + e), None, floor + pad - low, np.inf)  # nobody comes", "pass"),
    ("gas that replaces contract gas forgotten", C, "(1 - e.replaces) * e.volume / (e.regas * 24)", "e.volume / (e.regas * 24)"),
    ("year-end stock not limited", P, 'np.array([self.case.p["yearend_extra_m3"] + kept])', "np.array([1e12])"),
    ("planner allows one ship too many at the berths", P, "berths.astype(float))", "berths + 1.0)"),
    ("planner forgets late ships", P, "x_in(1 + e), None, floor", "x_in(1), None, floor"),
    ("old problems blamed on the customer", A, "margins(case, plan, extras, before)", "margins(case, plan, extras)"),
    ("worst old problem hides a new one", C, "over - np.maximum(before[rule], 0) if before", "over - np.maximum(before[rule].max(), 0) if before"),
    ("real stock ignored", A, "opening=c.opening + gap[c.name]", "opening=c.opening"),
    ("next month not locked", A, "first.month - 1 + 2", "first.month - 1 + 1"),
    ("weekends count as working days", A, "left -= d.weekday() < 5", "left -= 1"),
    ("borrowing limit ignored", C, 'x in _limits(case, "borrowing limit"', 'x in 0 * _limits(case, "borrowing limit"'),
    ("one rule missing from the list", C, "HARD = (tank_top, tank_bottom, berth,", "HARD = (tank_top, tank_bottom,"),
]
TESTS = ("tests/test_rules.py", "tests/test_plans.py")


def run(job, tests=TESTS) -> tuple[str, int]:
    folder, what, name, old, new = job
    shutil.copytree(ROOT, folder, ignore=shutil.ignore_patterns(".venv", ".git", "__pycache__", "node_modules", "dist", "build", "*.egg-info"))
    if name:
        code = (folder / name).read_text(encoding="utf-8")
        if code.count(old) != 1:
            raise SystemExit(f"cannot plant {what!r}: pattern found {code.count(old)} times")
        (folder / name).write_text(code.replace(old, new), encoding="utf-8", newline="\n")
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *tests],
                          cwd=folder, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env={**os.environ, "PYTHONPATH": str(folder / "src")})
    return what, done.returncode


def main(mutants=MUTANTS, tests=TESTS) -> None:
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [(Path(t) / "control", "control", None, None, None)] + [(Path(t) / str(i), *m) for i, m in enumerate(mutants)]
        results = list(pool.map(partial(run, tests=tests), jobs))
    if results[0][1] != 0:
        raise SystemExit("the unchanged copy does not pass its own tests, so nothing below would mean anything")
    # exit code 1 means tests ran and failed; any other code is not evidence that the mistake was noticed
    missed = [f"{what} (exit {code})" for what, code in results[1:] if code != 1]
    if missed:
        raise SystemExit("not noticed:\n  " + "\n  ".join(missed))
    print(f"unchanged copy passes; all {len(mutants)} planted mistakes were noticed")


if __name__ == "__main__":
    main()
