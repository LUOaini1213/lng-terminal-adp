"""Makes the simulated records and the made-up bills, and plants mistakes in them. Shares no code with lngadp.billing.

    python tools/make_bills.py      writes data/certificates.csv, surveyor_invoices.csv, payments.csv, bills.csv, bills_key.csv
"""
from __future__ import annotations

import csv
import json
import sys
from calendar import monthrange
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA, SEED = ROOT / "data", 2027
D, CENT = Decimal, Decimal("0.01")
CUSTOMER = {"A": "Alder", "B": "Birch", "C": "Cedar", "D": "Dogwood"}
FIELDS = ["customer", "month", "charge", "reference", "quantity", "unit", "rate", "amount"]


def rows(name: str) -> list[dict]:
    with open(DATA / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


T = {r["key"]: D(r["value"]) for r in rows("tariff.csv")}


def near(x: Decimal, step: str) -> Decimal:
    return (x / D(step)).quantize(D(1), ROUND_HALF_UP) * D(step)


def rate(name: str, day: date, old: bool = False) -> Decimal:
    r = T[name]
    return r if old or day.month < T["new_rate_month"] else (r * (1 + T["new_rate_share"])).quantize(D("0.0001"), ROUND_HALF_UP)


def energy(m3: Decimal, heat: Decimal) -> Decimal:
    return near(m3 * heat / T["mj_per_mmbtu"], "10")


def write(name: str, fields: list[str], lines: list[dict]) -> None:
    with open(DATA / name, "w", encoding="utf-8", newline="") as f:
        out = csv.DictWriter(f, fields, lineterminator="\n")
        out.writeheader()
        out.writerows(lines)


def bookings() -> list[dict]:
    return rows("bookings.csv")


@lru_cache
def records() -> tuple[list[dict], list[dict]]:
    """One certificate for each ship call, with a simulated heat value, and the surveyor's invoices."""
    plan = json.loads((ROOT / "results" / "study.json").read_text(encoding="utf-8"))["plans"]["A"]
    rng, start = np.random.default_rng(SEED), date(2027, 1, 1)
    calls = [(s, CUSTOMER[s[0]], start + timedelta(days=d)) for s, d in plan.items()]
    for b in bookings():
        if not b["cancelled"]:
            first = date.fromisoformat(b["slot"])
            calls += [(b["booking"] + "-in", b["customer"], first), (b["booking"] + "-out", b["customer"], first + timedelta(days=30))]
    certificates, invoices = [], []
    for call, customer, berthed in calls:
        heat = round(25300 * (1 + float(np.clip(rng.normal(0, 0.012), -0.03, 0.03))))
        m3 = "158000.000" if call.endswith("-out") else str((D(158000) / (1 - T["retainage"])).quantize(D("0.001")))
        # berthing at 06:00, first gas ten hours later, then 14.4 hours at 11,000 m3 an hour: done the next morning
        certificates.append({"call": call, "customer": customer, "berthed": berthed, "completed": berthed + timedelta(days=1), "m3": m3, "mj_m3": heat})
        invoices.append({"invoice": f"SV{len(invoices) + 1:03d}", "call": call, "visit": "unloading or loading", "fee": "4500.00"})
        if call == "C03":
            invoices.append({"invoice": f"SV{len(invoices) + 1:03d}", "call": call, "visit": "second visit, new sample", "fee": "1800.00"})
    return certificates, invoices


def right_bills() -> list[dict]:
    certificates, invoices = records()
    lines, unloaded, ships = [], {}, {}

    def add(customer, month, charge, reference, quantity, unit, price, amount=None):
        amount = (quantity * price).quantize(CENT, ROUND_HALF_UP) if amount is None else amount
        lines.append(dict(zip(FIELDS, (customer, month, charge, reference, quantity, unit, price, amount))))

    done = {c["call"]: c["completed"] for c in certificates}
    for c in certificates:
        who, day, m3 = c["customer"], c["completed"], D(c["m3"])
        if not c["call"].startswith("SR"):
            q = energy(m3, D(c["mj_m3"]))
            unloaded[who], ships[who] = unloaded.get(who, 0) + q, ships.get(who, 0) + 1
            add(who, day.month, "throughput", c["call"], q, "MMBtu", rate("throughput", day))
            add(who, day.month, "LNG credited", c["call"], (m3 * (1 - T["retainage"])).quantize(D("0.001"), ROUND_HALF_UP), "m3", D(0))
        add(who, day.month, "berth", c["call"], D(1), "call", T["berth"])
        add(who, day.month, "port dues", c["call"], m3, "m3", T["port"])
    for i in invoices:
        add(CUSTOMER.get(i["call"][0], next((b["customer"] for b in bookings() if i["call"].startswith(b["booking"])), None)),
            done[i["call"]].month, "surveyor", i["invoice"], D(1), "invoice", D(i["fee"]))
    for b in bookings():
        booked, q = date.fromisoformat(b["booked"]), energy(D(158000), T["plan_heat"])
        add(b["customer"], booked.month, "reload", b["booking"], q, "MMBtu", rate("reload", booked))
        if b["cancelled"]:
            add(b["customer"], date.fromisoformat(b["cancelled"]).month, "reload credit", b["booking"], -q, "MMBtu", rate("reload", booked))
    per_ship = energy((D(158000) / (1 - T["retainage"])).quantize(D("0.001")), T["plan_heat"])
    for who, n in ships.items():
        for m in range(1, 13):
            q = near(per_ship * n / 365 * monthrange(2027, m)[1], "10")
            add(who, m, "reservation", f"2027-{m:02d} {who}", q, "MMBtu", rate("reservation", date(2027, m, 1)))
        short = per_ship * n - unloaded[who]
        if short > 0:
            add(who, 13, "minimum bill", f"2027 {who}", short, "MMBtu", rate("throughput", date(2027, 12, 31)))
    return sorted(lines, key=lambda x: (x["month"], x["customer"]))  # stable: keeps the order of charges


def plant(kind: str, line: dict) -> list[dict] | None:
    """What stands on the bill instead of the right line. None if this mistake would change nothing."""
    x = dict(line)
    if kind == "wrong month":
        x["month"] = line["month"] - 1 if line["month"] > 1 else 2
        return None if line["month"] == 13 else [x]
    if kind == "billed twice":
        return [line, {**x, "month": line["month"] % 12 + 1}]
    if kind in ("missing credit", "minimum bill left out"):
        return [] if line["charge"] == {"missing credit": "reload credit", "minimum bill left out": "minimum bill"}[kind] else None
    certificate = {c["call"]: c for c in records()[0]}.get(line["reference"]) if kind != "old tariff" else None
    if kind == "retainage taken twice":
        if line["charge"] != "LNG credited":
            return None
        x["quantity"] = (line["quantity"] * (1 - T["retainage"])).quantize(D("0.001"), ROUND_HALF_UP)
    elif kind == "old tariff":
        if line["charge"] not in ("throughput", "reservation", "reload", "minimum bill"):
            return None
        x["rate"] = T[{"minimum bill": "throughput"}.get(line["charge"], line["charge"])]
    elif kind == "cubic metres billed as MMBtu":
        if line["charge"] not in ("throughput", "reload"):
            return None
        x["quantity"] = D(certificate["m3"]) if certificate else D(158000)
    elif kind == "rounded to 1,000":
        if line["charge"] not in ("throughput", "reservation", "reload"):
            return None
        x["quantity"] = near(line["quantity"], "1000")
    x["amount"] = (x["quantity"] * x["rate"]).quantize(CENT, ROUND_HALF_UP)
    return None if x == line else [x]


KINDS = ("wrong month", "cubic metres billed as MMBtu", "retainage taken twice", "old tariff", "missing credit", "rounded to 1,000",
         "billed twice", "minimum bill left out")


def planted(right: list[dict]) -> tuple[list[dict], list[dict]]:
    """The eight mistakes fixed in docs/billing.md, and the answer key."""
    invoice = next(i["invoice"] for i in records()[1] if i["call"] == "A15")
    where = [("throughput", "A08"), ("throughput", "C06"), ("LNG credited", "B09"), ("throughput", "D07"), ("reload credit", "SR2"),
             ("throughput", "B20"), ("surveyor", invoice), ("minimum bill", next(x["reference"] for x in right if x["charge"] == "minimum bill"))]
    bills, key = list(right), []
    for kind, (charge, reference) in zip(KINDS, where, strict=True):
        i = next(i for i, x in enumerate(bills) if (x["charge"], x["reference"]) == (charge, reference))
        line, wrong = bills[i], plant(kind, bills[i])
        bills[i : i + 1] = wrong
        off = {"wrong month": line["amount"], "billed twice": line["amount"]}.get(kind, sum(x["amount"] for x in wrong) - line["amount"])
        key.append({"cause": kind, "customer": line["customer"], "charge": charge, "reference": reference, "off_usd": off,
                    "off_m3": wrong[0]["quantity"] - line["quantity"] if charge == "LNG credited" else ""})
    return sorted(bills, key=lambda x: (x["month"], x["customer"])), key


def payments() -> list[dict]:
    """Every bill is paid on its due date except one."""
    out = []
    for m in range(1, 12):
        issued = date(2027, m + 1, int(T["bill_day"]))
        due = issued + timedelta(days=int(T["due_days"]))
        for who in CUSTOMER.values():
            paid = date(2027, 8, 11) if (who, m) == ("Dogwood", 5) else due
            out.append({"customer": who, "month": m, "issued": issued, "due": due, "paid": paid if paid.year == 2027 else ""})
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    certificates, invoices = records()
    write("certificates.csv", list(certificates[0]), certificates)
    write("surveyor_invoices.csv", list(invoices[0]), invoices)
    write("payments.csv", ["customer", "month", "issued", "due", "paid"], payments())
    bills, key = planted(right_bills())
    write("bills.csv", FIELDS, bills)
    write("bills_key.csv", list(key[0]), key)
    print(len(right_bills()), "right lines;", len(bills), "lines on the bills;", len(key), "mistakes planted")


if __name__ == "__main__":
    main()
