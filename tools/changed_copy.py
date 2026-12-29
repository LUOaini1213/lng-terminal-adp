"""Changes yellow cells in a copy of the bill workbook, as a user would, so that the formulas are tested on more than the stored bills.

    python tools/changed_copy.py      writes tests/changed_bills.xlsx; then recalculate with tools/recalculate.ps1 and run it again with "clean"
"""
from __future__ import annotations

import sys
from contextlib import contextmanager
from datetime import date, timedelta

import openpyxl

from lngadp import billing as b
from lngadp import billing_book as bb
from lngadp import credit
from lngadp.workbook import INPUT, remove_names

PATH = b.ROOT / "tests" / "changed_bills.xlsx"
REAL = b.table


def changed(name: str) -> list[dict[str, str]]:
    rows = [dict(x) for x in REAL(name)]
    pick = lambda **key: next(x for x in rows if all(x[k] == v for k, v in key.items()))
    if name == "bills":
        line = lambda charge, reference: pick(charge=charge, reference=reference)
        old = lambda x: x.update(rate="0.08", amount=f"{b.half_up(float(x['quantity']) * 0.08):.2f}")
        line("throughput", "A02")["rate"] = "0.80"  # wrong rate, right amount
        line("throughput", "B02")["unit"] = "m3"  # wrong unit, right amount
        line("port dues", "C02")["amount"] = "16122.46"  # one cent too much
        line("berth", "B03")["amount"] = "12500"
        line("berth", "A03")["reference"] = "A99"  # no such ship
        line("berth", "D02")["customer"] = "Alder"  # another customer's ship
        x = line("throughput", "D08")  # two mistakes in one line: a month early and at the old rate
        x["month"] = str(int(x["month"]) - 1)
        old(x)
        x = line("LNG credited", "C09")  # two mistakes in one line: a month late and retainage twice
        x.update(month=str(int(x["month"]) + 1), quantity="154840.000")
        x = line("surveyor", "SV050")  # the extra line stands in an earlier bill than the right one
        line("port dues", "B05").update(x, month=str(int(x["month"]) - 1))
        x = line("LNG credited", "D05")
        line("port dues", "D03").update(x, month=str(int(x["month"]) + 1))
        line("LNG credited", "A20").update(line("berth", "A04"))
    elif name == "bookings":
        pick(booking="SR1")["cancelled"] = "2027-04-23"  # 62 days of notice: credit
        pick(booking="SR2")["cancelled"] = ""
        pick(booking="SR3")["cancelled"] = "2027-10-20"  # 13 days: no credit
    elif name == "certificates":
        pick(call="A05")["mj_m3"] = "26000"
        pick(call="C12")["completed"] = "2027-10-02"
    elif name == "surveyor_invoices":
        pick(invoice="SV070")["fee"] = "5000.00"
    elif name == "tariff":
        pick(key="reload")["value"], pick(key="remind_days")["value"], pick(key="due_days")["value"] = "0.21", "120", "20"
    elif name == "credit_support":
        pick(customer="Birch")["expires"], pick(customer="Dogwood")["expires"], pick(customer="Cedar")["amount_usd"] = "2028-03-31", "2027-08-15", "5000000"
    elif name == "payments":
        for x in rows:
            x["due"] = str(date.fromisoformat(x["issued"]) + timedelta(days=20))
        pick(customer="Alder", month="3")["paid"], pick(customer="Birch", month="8")["paid"] = "2027-06-10", ""
    return rows


@contextmanager
def inputs(table):
    b.table = credit.table = table
    try:
        yield
    finally:
        b.table = credit.table = REAL


def build():
    with inputs(changed):
        return bb.build()


def changed_cells() -> dict[tuple[str, str], object]:
    """The cells a user would have to type. Fails if anything but a yellow cell has to be touched."""
    before, after, out = bb.build()[0], build()[0], {}
    for ws in after:
        for row in ws.iter_rows(min_row=3):
            for c in row:
                was = before[ws.title][c.coordinate]
                if c.value != was.value:
                    if c.fill.fgColor.rgb != INPUT.fgColor.rgb or (isinstance(c.value, str) and c.value.startswith("=")):
                        raise ValueError(f"{ws.title}!{c.coordinate} does not follow from the yellow cells: {was.value!r} should be {c.value!r}")
                    out[ws.title, c.coordinate] = c.value
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["clean"]:
        remove_names(PATH)
    else:
        book = openpyxl.load_workbook(bb.PATH)
        for (sheet, cell), value in changed_cells().items():
            book[sheet][cell] = value
        book.save(PATH)
        print("wrote", PATH.name, "with", len(changed_cells()), "changed cells")
