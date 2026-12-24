"""Plant one mistake at a time in a copy of the web board and its builder. The tests must notice each one.

    python tools/mutation_check_web.py        # one after the other, a few minutes; writes results/web_mutations.json
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "web_mutations.json"
B, P, H, A, W, C = "web/src/board.ts", "web/src/Berths.tsx", "web/src/history.ts", "web/src/App.tsx", "tools/build_web_data.py", "src/lngadp/changes.py"
MUTANTS = [
    ("early and late ships swapped", B, "line(b.withoutShips.high, -b.marginHours)", "line(b.withoutShips.high, b.marginHours)"),
    ("gas counted an hour late", B, "((h % 24) + 1) / 24", "(h % 24) / 24"),
    ("last hour unloads a full hour", B, "Math.min(left, b.unloadPerHour)", "b.unloadPerHour"),
    ("ships already in move with the margin", B, "(day < b.today ? 0 : shift)", "shift"),
    ("gas before the first hour is lost", B, "flow[Math.max(hour, 0)]!", "flow[hour]!"),
    ("change applied to every ship", B, "(c?.ship === s.id ? c.day : s.day)", "(c ? c.day : s.day)"),
    ("a missing answer reads as yes", B, "if (!a) throw new Error(`No stored answer for ${s.id} on day ${day}`)", "if (!a) return { status: 'free' }"),
    ("a berth is free too late", B, "until.map((u) => u <= start)", "until.map((u) => u < start)"),
    ("a third ship drawn at berth 1", B, "row < 0 ? b.berths : row", "row < 0 ? 0 : row"),
    ("locked months can be chosen", B, "Math.max(b.firstFree, s.day - b.span)", "s.day - b.span"),
    ("a failed download is not noticed", B, "if (!reply.ok)", "if (false)"),
    ("least room looks at the plan, not at the margin", B, "b.top - c.high[h]!", "b.top - c.plan[h]!"),
    ("reset cannot be undone", H, "return same(next, h.now) ? h : { now: next, past: [...h.past, h.now] }",
     "return same(next, h.now) ? h : { now: next, past: a.type === 'reset' ? [] : [...h.past, h.now] }"),
    ("undo goes back to the start", H, "now: h.past.at(-1)!", "now: h.past[0]!"),
    ("right arrow goes left", P, "ArrowRight: day + 1", "ArrowRight: day - 1"),
    ("locked ship moves by keyboard", P, "if (isLocked(b, s)) onSelect(s.id)", "if (false) onSelect(s.id)"),
    ("nobody is told that the first ship went back", A, "now && now.ship !== id", "now && now.ship === id"),
    ("no answer while an unchosen ship is dragged", A, "drag?.ship ?? picked", "picked"),
    ("a no without proof looks proven", W, "if not a.proven:", "if False:"),
    ("results of older code are used", W, 'if part.get("fingerprint") != mark:', "if not part:"),
    ("days before the lock are tried", W, "if ch.locked_until(TODAY) <= d <= DAYS - 3", "if 0 <= d <= DAYS - 3"),
    ("lines without ships a day off", W, "line[23::24]", "line[22::24]"),
    ("simple method counts margins too", W, 'all("with margin" in r["rule"]', 'not any("with margin" in r["rule"]'),
    ("running out of time becomes a no", C, "        except OutOfTime:\n            raise\n", ""),
    ("an unfinished search is called the fewest moves", C, "if r.status != 0:", "if False:"),
]


def tests_fail(folder: Path, name: str) -> bool:
    if name.startswith("web/"):
        cmd = ["node", str(ROOT / "web" / "node_modules" / "vitest" / "vitest.mjs"), "run", "--bail", "1"]
        cwd = folder / "web"
    else:
        cmd = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "tests/test_web_data.py",
               "--deselect", "tests/test_web_data.py::test_the_stored_file_belongs_to_this_code_and_these_inputs"]
        cwd = folder
    done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env={**os.environ, "PYTHONPATH": str(folder / "src")})
    if done.returncode not in (0, 1):
        raise SystemExit(f"{name}: the tests did not run\n{done.stdout[-1500:]}{done.stderr[-1500:]}")
    return done.returncode == 1


def main() -> None:
    noticed = {}
    with tempfile.TemporaryDirectory() as t:
        folder = Path(t) / "copy"
        shutil.copytree(ROOT, folder, ignore=shutil.ignore_patterns(".venv", ".git", "__pycache__", "node_modules", "dist", "build", "*.egg-info"))
        link(folder / "web" / "node_modules", ROOT / "web" / "node_modules")
        try:
            if tests_fail(folder, B) or tests_fail(folder, W):
                raise SystemExit("the unchanged copy does not pass its own tests, so nothing below would mean anything")
            for what, name, old, new in MUTANTS:
                code = (folder / name).read_text(encoding="utf-8")
                if code.count(old) != 1:
                    raise SystemExit(f"cannot plant {what!r}: pattern found {code.count(old)} times")
                (folder / name).write_text(code.replace(old, new), encoding="utf-8", newline="\n")
                noticed[what] = tests_fail(folder, name)
                (folder / name).write_text(code, encoding="utf-8", newline="\n")
                print("noticed   " if noticed[what] else "NOT NOTICED", what, flush=True)
        finally:
            unlink(folder / "web" / "node_modules")
    OUT.write_text(json.dumps({"planted": len(noticed), "noticed": sum(noticed.values()), "each": noticed}, indent=1) + "\n",
                   encoding="utf-8", newline="\n")
    if not all(noticed.values()):
        raise SystemExit("some planted mistakes were not noticed")


def link(at: Path, to: Path) -> None:
    """A folder link that needs no administrator rights on Windows."""
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(to)], check=True, capture_output=True)
    else:
        at.symlink_to(to, target_is_directory=True)


def unlink(at: Path) -> None:
    """Removes the link only, never what it points to."""
    os.rmdir(at) if os.name == "nt" else at.unlink()


if __name__ == "__main__":
    main()
