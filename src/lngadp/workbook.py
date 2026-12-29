"""The plan as a workbook with live formulas: change a planned date and stock, berths and flags follow.

It checks the limits day by day, on plan, and rounds against you: a ship counts as full before the day's send-out when
looking at the top, and only from the next day when looking at the bottom. Early and late ships are left to the program.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import re
import zipfile

import numpy as np
from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as col
from openpyxl.worksheet.datavalidation import DataValidation

from .model import DAYS, ROOT, make_case
from .study import OUT

PATH = ROOT / "results" / "plan.xlsx"
FIRST, INPUT = 4, PatternFill("solid", fgColor="FFF2CC")
HEAD = PatternFill("solid", fgColor="D9E2F3")
BAD = PatternFill("solid", fgColor="F8CBAD", bgColor="F8CBAD")  # a conditional format shows the background colour
D0 = dt.date(2027, 1, 1)
STAMP = dt.datetime(2027, 1, 1)


def when(day: int) -> dt.date:
    return D0 + dt.timedelta(days=int(day))


def build() -> tuple[Workbook, dict[tuple[str, str], object]]:
    """The workbook, and the value every formula cell must show, worked out here without the formulas."""
    study = json.loads(OUT.read_text(encoding="utf-8"))
    case, plan, want = make_case(), study["plans"]["A"], {}
    p, wb = case.p, Workbook()

    def put(ws, cell, formula, value):
        ws[cell] = formula
        want[ws.title, cell] = value

    def header(ws, title, names, note=""):
        ws["A1"], ws["A2"] = title, note
        ws["A1"].font = Font(bold=True, size=13)
        for i, name in enumerate(names, 1):
            c = ws.cell(3, i, name)
            c.font, c.fill, c.alignment = Font(bold=True), HEAD, Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "B4"

    # Inputs -----------------------------------------------------------------------------------------------------
    ws = wb.active
    ws.title = "Inputs"
    header(ws, "Inputs", ["key", "value", "unit", "basis", "note"], "Fictional terminal. Yellow cells may be changed.")
    ref = {}
    with open(ROOT / "data" / "assumptions.csv", encoding="utf-8", newline="") as f:
        for r, row in enumerate(csv.DictReader(f), FIRST):
            for c, k in enumerate(("key", "value", "unit", "basis", "note"), 1):
                ws.cell(r, c, float(row[k]) if k == "value" else row[k])
            ws.cell(r, 2).fill = INPUT
            ref[row["key"]] = f"Inputs!$B${r}"
    top, bottom = float(case.top()[0]), case.bottom()

    # Plan -------------------------------------------------------------------------------------------------------
    ws = wb.create_sheet("Plan")
    header(ws, "Yearly plan (plan A)", ["ship", "customer", "requested", "planned", "days moved", "volume m3", "within window"],
           "Change a yellow date and look at Daily. Ship information (vessel, loading port, quality) is not modelled.")
    last = FIRST + len(case.ships) - 1
    span = lambda c: f"Plan!${c}${FIRST}:${c}${last}"
    for r, s in enumerate(case.ships, FIRST):
        ws.cell(r, 1, s.id), ws.cell(r, 2, s.customer), ws.cell(r, 3, when(s.requested)), ws.cell(r, 4, when(plan[s.id]))
        ws.cell(r, 4).fill = INPUT
        move = plan[s.id] - s.requested
        put(ws, f"E{r}", f"=D{r}-C{r}", move)
        put(ws, f"F{r}", f"={ref['cargo_m3']}", p["cargo_m3"])
        put(ws, f"G{r}", f'=IF(ABS(E{r})<={ref["flex_days"]},"ok","CHECK")', "ok" if abs(move) <= p["flex_days"] else "CHECK")
    for i, name in enumerate(["customer", "contract ships", "planned", "left", "ship-days moved"], 9):
        ws.cell(3, i, name).font = Font(bold=True)
    for r, c in enumerate(case.customers, FIRST):
        mine = [s for s in case.ships if s.customer == c.name]
        ws.cell(r, 9, c.name), ws.cell(r, 10, c.ships)
        put(ws, f"K{r}", f"=COUNTIFS({span('B')},I{r})", len(mine))
        put(ws, f"L{r}", f"=J{r}-K{r}", c.ships - len(mine))
        put(ws, f"M{r}", f"=SUMPRODUCT(({span('B')}=I{r})*ABS({span('E')}))", sum(abs(plan[s.id] - s.requested) for s in mine))
    for i, name in enumerate(["month", "ships", "flag"], 9):
        ws.cell(10, i, name).font = Font(bold=True)
    for m in range(1, 13):
        n = sum(when(d).month == m for d in plan.values())
        ws.cell(10 + m, 9, m)
        put(ws, f"J{10 + m}", f"=SUMPRODUCT((MONTH({span('D')})=I{10 + m})*1)", n)
        put(ws, f"K{10 + m}", f'=IF(J{10 + m}>{ref["month_max"]},"CHECK","ok")', "CHECK" if n > p["month_max"] else "ok")

    # Daily ------------------------------------------------------------------------------------------------------
    ex = study["change_request"]
    day = {f"{when(d):%d %b}": d for d in range(DAYS)}
    ship, old, new = ex["ship"], plan[ex["ship"]], day[ex["to"]]
    ws = wb.create_sheet("Daily")
    header(ws, "Stock and berths, day by day", ["date", "send-out m3", "send-out so far", "ships berthing", "highest stock", "lowest stock",
           "room below top", "room above bottom", "berths in use", "flag", "highest after change", "lowest after change",
           "berths after change", "flag after change"], "On plan. The last four columns apply the change entered on the sheet Change.")
    v, use, days = p["cargo_m3"], case.total_sendout, np.array(sorted(plan.values()))
    so_far, end = np.cumsum(use), FIRST + DAYS - 1
    for t in range(DAYS):
        r = FIRST + t
        ws.cell(r, 1, when(t)), ws.cell(r, 2, float(f"{use[t]:.12g}"))
        put(ws, f"C{r}", f"=B{r}" if t == 0 else f"=C{r - 1}+B{r}", so_far[t])
        put(ws, f"D{r}", f"=COUNTIFS({span('D')},A{r})", int((days == t).sum()))
        high = case.opening() + v * (days <= t).sum() - (so_far[t] - use[t])
        low = case.opening() + v * (days <= t - 1).sum() - so_far[t]
        berths = int(((days <= t) & (days >= t - 2)).sum())
        base = f"{ref['tanks']}*{ref['tank_m3']}"
        put(ws, f"E{r}", f'={base}*{ref["opening"]}+SUMIFS({span("F")},{span("D")},"<="&A{r})-(C{r}-B{r})', high)
        put(ws, f"F{r}", f'={base}*{ref["opening"]}+SUMIFS({span("F")},{span("D")},"<"&A{r})-C{r}', low)
        put(ws, f"G{r}", f"={base}*{ref['fill_max']}-E{r}", top - high)
        put(ws, f"H{r}", f"=F{r}-{base}*{ref['heel']}-{ref['reserve_m3']}", low - bottom)
        put(ws, f"I{r}", f'=COUNTIFS({span("D")},"<="&A{r},{span("D")},">="&(A{r}-2))', berths)
        flag = lambda h, l, b: "CHECK" if top - h < 0 or l - bottom < 0 or b > p["jetties"] else "ok"
        put(ws, f"J{r}", f'=IF(OR(G{r}<0,H{r}<0,I{r}>{ref["jetties"]}),"CHECK","ok")', flag(high, low, berths))
        h2 = high + v * ((t >= new) - (t >= old))
        l2 = low + v * ((t > new) - (t > old))
        b2 = berths + (new <= t <= new + 2) - (old <= t <= old + 2)
        put(ws, f"K{r}", f"=E{r}+Change!$B$7*((A{r}>=Change!$B$5)-(A{r}>=Change!$B$6))", h2)
        put(ws, f"L{r}", f"=F{r}+Change!$B$7*((A{r}>Change!$B$5)-(A{r}>Change!$B$6))", l2)
        put(ws, f"M{r}", f"=I{r}+(A{r}>=Change!$B$5)*(A{r}<=Change!$B$5+2)-(A{r}>=Change!$B$6)*(A{r}<=Change!$B$6+2)", b2)
        put(ws, f"N{r}", f'=IF(OR(K{r}>{base}*{ref["fill_max"]},L{r}<{base}*{ref["heel"]}+{ref["reserve_m3"]},M{r}>{ref["jetties"]}),"CHECK","ok")', flag(h2, l2, b2))
    rng = lambda c: f"Daily!${c}${FIRST}:${c}${end}"

    # Change -----------------------------------------------------------------------------------------------------
    ws = wb.create_sheet("Change")
    ws["A1"], ws["A2"] = "Try another day for one ship", "Enter a ship and a new day. This looks at the limits on plan only."
    ws["A1"].font = Font(bold=True, size=13)
    for r, (k, x) in enumerate([("ship", ship), ("new day", when(new))], FIRST):
        ws.cell(r, 1, k), ws.cell(r, 2, x)
        ws.cell(r, 2).fill = INPUT
    pick = DataValidation(type="list", formula1=f"={span('A')}", allow_blank=False)
    ws.add_data_validation(pick)
    pick.add("B4")
    values = {"K": [], "L": [], "M": [], "N": []}
    for c in values:
        values[c] = [want["Daily", f"{c}{FIRST + t}"] for t in range(DAYS)]
    rows = [("planned day now", f"=INDEX({span('D')},MATCH(B4,{span('A')},0))", STAMP + dt.timedelta(days=old)),
            ("volume m3", f"=INDEX({span('F')},MATCH(B4,{span('A')},0))", v),
            ("days with a broken limit now", f'=COUNTIFS({rng("J")},"CHECK")', sum(want["Daily", f"J{FIRST + t}"] == "CHECK" for t in range(DAYS))),
            ("days with a broken limit after the change", f'=COUNTIFS({rng("N")},"CHECK")', values["N"].count("CHECK")),
            ("least room below the top, m3", f"={base}*{ref['fill_max']}-MAX({rng('K')})", top - max(values["K"])),
            ("least room above the bottom, m3", f"=MIN({rng('L')})-{base}*{ref['heel']}-{ref['reserve_m3']}", min(values["L"]) - bottom),
            ("most berths in use", f"=MAX({rng('M')})", max(values["M"])),
            ("limits on plan", '=IF(B9=0,"hold","BROKEN")', "BROKEN" if "CHECK" in values["N"] else "hold")]
    for r, (k, f, x) in enumerate(rows, 6):
        ws.cell(r, 1, k)
        put(ws, f"B{r}", f, x)
    ws["A16"] = f"What the program answers for {ship} on {ex['today']}, with ships a day early or late and stock 30,000 m3 below plan"
    ws["A16"].font = Font(bold=True)
    for r, (d, s) in enumerate(ex["days"].items(), 17):
        ws.cell(r, 1, d), ws.cell(r, 2, s)

    # Spot -------------------------------------------------------------------------------------------------------
    ws = wb.create_sheet("Spot")
    ws["A1"] = "Room for spot business: figures from the program, not formulas"
    ws["A1"].font = Font(bold=True, size=13)
    mark = sum((when(plan[s.id]) - dt.date(1899, 12, 30)).days * r for r, s in enumerate(case.ships, FIRST))
    put(ws, "A2", f'=IF(SUMPRODUCT({span("D")}*ROW({span("D")}))={mark},"These figures belong to the plan on the sheet Plan.","OUT OF DATE: the plan has changed, run the program again.")',
        "These figures belong to the plan on the sheet Plan.")
    out = [("store-and-reload, plan A", study["which_first"]["A"]["store_windows_alone"])]
    out += [(f"store-and-reload, customers move {k[1:]} more ship-days", x["windows"]) for k, x in study["plan_b"].items() if k != "+0"]
    out += [(f"spot gas, {k} of it replacing contract gas", x["ships"]) for k, x in study["spot_gas"]["by_share_replacing_contract_gas"].items()]
    out += [(f"plan with 10 more ship-days, {k}", x["windows"] if x["plan"] else "no plan") for k, x in study["what_changes_the_answer"].items()]
    for r, (k, x) in enumerate([("kind", "ships that fit"), *out], 4):
        ws.cell(r, 1, k), ws.cell(r, 2, x)

    red = CellIsRule(operator="equal", formula=['"CHECK"'], fill=BAD)
    wb["Daily"].conditional_formatting.add(f"J{FIRST}:J{end}", red), wb["Daily"].conditional_formatting.add(f"N{FIRST}:N{end}", red)
    wb["Plan"].conditional_formatting.add(f"G{FIRST}:G{last}", red), wb["Plan"].conditional_formatting.add("K11:K22", red)
    wb["Change"].conditional_formatting.add("B13", CellIsRule(operator="equal", formula=['"BROKEN"'], fill=BAD))
    for ws in wb:
        for c in range(1, ws.max_column + 1):
            ws.column_dimensions[col(c)].width = {("Change", 1): 44, ("Spot", 1): 84, ("Inputs", 1): 20, ("Inputs", 4): 44, ("Inputs", 5): 60}.get((ws.title, c), 15)
        for row in ws.iter_rows(min_row=FIRST):
            for c in row:
                if isinstance(c.value, dt.date) or (ws.title, c.coordinate) == ("Change", "B6"):
                    c.number_format = "dd mmm yyyy"
                elif isinstance(c.value, float) or isinstance(want.get((ws.title, c.coordinate)), (float, np.floating)):
                    c.number_format = "#,##0" if ws.title != "Inputs" else "General"
    wb["Plan"]["B1"] = None
    wb.properties.creator, wb.properties.created, wb.properties.modified = "lngadp", STAMP, STAMP
    return wb, want


def remove_names(path=PATH) -> None:
    """Spreadsheet programs store the account name of whoever saved the file. Take it out."""
    with zipfile.ZipFile(path) as z:
        parts = {i: z.read(i) for i in z.infolist() if not i.is_dir() and i.filename != "docProps/custom.xml"}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in parts.items():
            if info.filename == "docProps/core.xml":
                data = re.sub(rb"(<cp:lastModifiedBy>).*?(</cp:lastModifiedBy>)", rb"\1lngadp\2", data, flags=re.S)
            if info.filename in ("[Content_Types].xml", "_rels/.rels"):
                data = re.sub(rb"<(Override|Relationship)\b[^>]*docProps/custom\.xml[^>]*/>", b"", data)
            z.writestr(info.filename, data)


def compare(shown, want, within: float = 0.5) -> list[str]:
    """Cells whose stored value differs from the expected one. `shown` is a workbook opened with data_only=True."""
    wrong = []
    for (sheet, cell), x in want.items():
        got = shown[sheet][cell].value
        if isinstance(x, (int, float, np.integer, np.floating)) and not isinstance(x, bool):
            ok = isinstance(got, (int, float)) and abs(got - float(x)) <= within + 1e-9 * abs(float(x)) if isinstance(x, (float, np.floating)) else got == x
        else:
            ok = got == x
        if not ok:
            wrong.append(f"{sheet}!{cell}: shows {got!r}, expected {x!r}")
    return wrong
