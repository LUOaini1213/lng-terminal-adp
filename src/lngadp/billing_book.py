"""The bill check and the credit exposure as a workbook with live formulas: change a tariff, a bill line, a payment date or an expiry date.

    python -m lngadp.billing_book      writes results/billing.xlsx; then recalculate with tools/recalculate.ps1 and run it again with "clean"
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from calendar import monthrange

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter as col

from . import billing as b
from . import credit
from .checker import stock
from .model import ROOT, make_case
from .study import OUT as STUDY
from .workbook import BAD, FIRST, HEAD, INPUT, STAMP, remove_names

PATH = ROOT / "results" / "billing.xlsx"
USD, ENERGY, VOLUME, RATE, DAY = "#,##0.00", "#,##0", "#,##0.000", "#,##0.00##", "yyyy-mm-dd"
CAUSES = ["cubic metres billed as MMBtu", "retainage taken twice", "old tariff", "rounded to 1,000", "billed twice", "wrong rate or unit shown",
          "no record for this line", "not explained"]


def stamp(day) -> dt.datetime:
    day = dt.date.fromisoformat(day) if isinstance(day, str) else day
    return dt.datetime(day.year, day.month, day.day)


def build() -> tuple[Workbook, dict[tuple[str, str], object]]:
    """The workbook, and the value every formula cell must show, worked out by billing.py and credit.py."""
    wb, want, t = Workbook(), {}, b.tariff()
    right, bills, case = b.should_be(), b.read_bills(), make_case()
    every, found = b.check(bills, right), {}
    for f in every:
        found.setdefault(id(f.line), {})["month" if f.cause == "wrong month" else "line"] = f

    def sheet(title, note, names, widths, first=False):
        ws = wb.active if first else wb.create_sheet()
        ws.title = title
        ws["A1"], ws["A2"] = {"Bills": "Monthly bills, checked line by line", "Expected": "What the bills should say, from the records"}.get(title, title), note
        ws["A1"].font = Font(bold=True, size=13)
        for i, (name, width) in enumerate(zip(names, widths, strict=True), 1):
            c = ws.cell(3, i, name)
            c.font, c.fill, c.alignment = Font(bold=True), HEAD, Alignment(wrap_text=True, vertical="top")
            ws.column_dimensions[col(i)].width = width
        ws.freeze_panes = "A4"
        return ws

    def put(ws, cell, formula, value, style=None):
        ws[cell], want[ws.title, cell] = formula, value
        if style:
            ws[cell].number_format = style

    def given(ws, r, values, styles=(), yellow=()):
        for i, x in enumerate(values, 1):
            if x is not None:
                c = ws.cell(r, i, x)
                c.number_format = styles[i - 1] if i <= len(styles) and styles[i - 1] else "General"
            if i in yellow:
                ws.cell(r, i).fill = INPUT

    summary = sheet("Summary", "Fictional terminal, customers, bills and prices. Yellow cells on the other sheets may be changed; this sheet is worked out from them again. Added rows are not picked up.",
                    ["finding", "lines", "USD too much (+) or too little (-)", "LNG m3 too little"], [42, 16, 24, 20], first=True)
    # Tariff and records -------------------------------------------------------------------------------------------
    ws = sheet("Tariff", "Sources and clauses with links: docs/billing.md", ["key", "value", "unit", "basis", "note"], [18, 12, 18, 60, 70])
    ref = {}
    for r, x in enumerate(b.table("tariff"), FIRST):
        given(ws, r, [x["key"], float(x["value"]), x["unit"], x["basis"], x["note"]], yellow=(2,))
        ref[x["key"]] = f"Tariff!$B${r}"
    new = lambda name, month: f"IF({month}>={ref['new_rate_month']},ROUND({ref[name]}*(1+{ref['new_rate_share']}),4),{ref[name]})"
    energy = lambda m3, heat: f"ROUND({m3}*{heat}/{ref['mj_per_mmbtu']}/{ref['round_mmbtu']},0)*{ref['round_mmbtu']}"

    ws = sheet("Ships", "Simulated certificates, one for each ship call. A cargo belongs to the month in which unloading is completed.",
               ["call", "customer", "berthed", "completed", "m3", "MJ per m3", "month", "MMBtu"], [12, 12, 13, 13, 15, 12, 9, 14])
    calls = b.table("certificates")
    call_row = {x["call"]: r for r, x in enumerate(calls, FIRST)}
    for r, x in enumerate(calls, FIRST):
        given(ws, r, [x["call"], x["customer"], stamp(x["berthed"]), stamp(x["completed"]), float(x["m3"]), float(x["mj_m3"])],
              [None, None, DAY, DAY, VOLUME, ENERGY], yellow=(4, 5, 6))
        put(ws, f"G{r}", f"=MONTH(D{r})", int(x["completed"][5:7]))
        put(ws, f"H{r}", "=" + energy(f"E{r}", f"F{r}"), b.energy(t, float(x["m3"]), float(x["mj_m3"])), ENERGY)

    ws = sheet("Surveyor", "Simulated invoices of the independent surveyor.", ["invoice", "call", "visit", "fee USD", "month"], [12, 12, 26, 12, 9])
    invoices = b.table("surveyor_invoices")
    invoice_row = {x["invoice"]: r for r, x in enumerate(invoices, FIRST)}
    for r, x in enumerate(invoices, FIRST):
        given(ws, r, [x["invoice"], x["call"], x["visit"], float(x["fee"])], [None, None, None, USD], yellow=(4,))
        put(ws, f"E{r}", f"=Ships!G{call_row[x['call']]}", int(calls[call_row[x["call"]] - FIRST]["completed"][5:7]))

    ws = sheet("Bookings", "Store-and-reload slots, charged in the month of booking. Enter a date under cancelled and a credit appears on Expected if the notice is long enough. Ship calls that took place stay on Ships.",
               ["booking", "customer", "booked", "slot", "cancelled", "MMBtu", "days of notice", "credit due"], [12, 12, 13, 13, 13, 14, 12, 12])
    booking_row, cargo = {}, case.p["cargo_m3"]
    for r, x in enumerate(b.table("bookings"), FIRST):
        off = x["cancelled"]
        given(ws, r, [x["booking"], x["customer"], stamp(x["booked"]), stamp(x["slot"]), stamp(off) if off else None], [None, None, DAY, DAY, DAY], yellow=(3, 4, 5))
        ws.cell(r, 5).number_format = DAY
        booking_row[x["booking"]] = r
        notice = (dt.date.fromisoformat(x["slot"]) - dt.date.fromisoformat(off)).days if off else "none"
        put(ws, f"F{r}", "=" + energy(f"{cargo:.0f}", ref["plan_heat"]), b.energy(t, cargo, t["plan_heat"]), ENERGY)
        put(ws, f"G{r}", f'=IF(E{r}="","none",D{r}-E{r})', notice)
        put(ws, f"H{r}", f'=IF(E{r}="","no",IF(G{r}>={ref["cancel_days"]},"yes","no"))', "yes" if off and notice >= t["cancel_days"] else "no")

    # Expected -----------------------------------------------------------------------------------------------------
    ws = sheet("Expected", "Every line is worked out from Tariff, Ships, Surveyor and Bookings. Red: this line is missing from the bills. Month 0: nothing is due.",
               ["key", "customer", "month (13 = year end)", "charge", "reference", "quantity", "unit", "rate", "amount USD", "m3 behind it", "rate before the new tariff",
                "times on the bills", "flag", "where it comes from"], [30, 11, 10, 15, 16, 16, 9, 12, 16, 15, 12, 10, 12, 26])
    end, bill_end = FIRST + len(right) - 1, FIRST + len(bills) - 1
    E = lambda c: f"Expected!${c}${FIRST}:${c}${end}"
    B = lambda c: f"Bills!${c}${FIRST}:${c}${bill_end}"
    S = lambda c: f"Ships!${c}${FIRST}:${c}${FIRST + len(calls) - 1}"
    ship_energy = energy(f"ROUND({cargo:.0f}/(1-{ref['retainage']}),3)", ref["plan_heat"])
    ships_of = {c.name: c.ships for c in case.customers}
    look = {"surveyor": lambda x: f"Surveyor row {invoice_row[x.reference]}", "reservation": lambda x: "Tariff and contract", "minimum bill": lambda x: "Ships, all contract ships"}
    look |= dict.fromkeys(("reload", "reload credit"), lambda x: f"Bookings row {booking_row[x.reference]}")
    source_of = lambda x: look.get(x.charge, lambda x: f"Ships row {call_row[x.reference]}")(x)
    on_bills = {}
    for x in bills:
        on_bills[x.key, x.customer] = on_bills.get((x.key, x.customer), 0) + 1
    for r, x in enumerate(right, FIRST):
        given(ws, r, [None, x.customer, None, x.charge, x.reference, None, x.unit])
        put(ws, f"A{r}", f'=D{r}&"|"&E{r}', f"{x.charge}|{x.reference}")
        s = call_row.get(x.reference)
        zero = ("0", "0")
        if x.charge == "throughput":
            month, q, (m3, old) = f"Ships!G{s}", f"Ships!H{s}", (f"Ships!E{s}", ref["throughput"])
            rate = new("throughput", f"C{r}")
        elif x.charge == "LNG credited":
            month, q, rate, (m3, old) = f"Ships!G{s}", f"ROUND(Ships!E{s}*(1-{ref['retainage']}),3)", "0", (f"Ships!E{s}", "0")
        elif x.charge == "berth":
            month, q, rate, (m3, old) = f"Ships!G{s}", "1", ref["berth"], zero
        elif x.charge == "port dues":
            month, q, rate, (m3, old) = f"Ships!G{s}", f"Ships!E{s}", ref["port"], zero
        elif x.charge == "surveyor":
            i = invoice_row[x.reference]
            month, q, rate, (m3, old) = f"Surveyor!E{i}", "1", f"Surveyor!D{i}", zero
        elif x.charge in ("reload", "reload credit"):
            i, back = booking_row[x.reference], x.charge == "reload credit"
            only = lambda x, none="0": f'IF(Bookings!H{i}="yes",{x},{none})' if back else x
            month, q = only(f"MONTH(Bookings!{'E' if back else 'C'}{i})"), only(f"{'-' if back else ''}Bookings!F{i}")
            rate, m3, old = new("reload", f"MONTH(Bookings!C{i})"), only(f"{'-' if back else ''}{cargo:.0f}"), ref["reload"]
        elif x.charge == "reservation":
            month, rate, (m3, old) = f"{x.month}", new("reservation", f"C{r}"), ("0", ref["reservation"])
            q = f"ROUND({ships_of[x.customer]}*{ship_energy}/365*{monthrange(b.YEAR, x.month)[1]}/{ref['round_mmbtu']},0)*{ref['round_mmbtu']}"
        else:  # minimum bill
            month, rate, (m3, old) = f"{x.month}", new("throughput", "12"), ("0", ref["throughput"])
            q = f'MAX(0,{ships_of[x.customer]}*{ship_energy}-SUMIFS({S("H")},{S("B")},B{r},{S("A")},"<>SR*"))'  # ships of the contract only
        put(ws, f"C{r}", "=" + month, x.month)
        put(ws, f"F{r}", "=" + q, float(x.quantity), VOLUME if x.unit == "m3" else ENERGY)
        put(ws, f"H{r}", "=" + rate, float(x.rate), RATE)
        put(ws, f"I{r}", f"=ROUND(F{r}*H{r},2)", x.amount, USD)
        put(ws, f"J{r}", "=" + m3, float(x.m3), VOLUME)
        put(ws, f"K{r}", "=" + old, float(x.old_rate), RATE)
        put(ws, f"L{r}", f"=COUNTIFS({B('A')},A{r},{B('B')},B{r})", on_bills.get((x.key, x.customer), 0))
        ws.cell(r, 14, source_of(x))
        put(ws, f"M{r}", f'=IF(AND(L{r}=0,F{r}<>0),"missing","ok")', "missing" if (x.key, x.customer) not in on_bills and x.quantity else "ok")

    # Bills --------------------------------------------------------------------------------------------------------
    missing = sum(f.line not in bills for f in every)
    ws = sheet("Bills", "Columns B to I are the made-up bills, the rest compares them with Expected. Red: the line is wrong. A line that is missing from the bills is red on Expected instead. "
               f"As stored: {len(found) - missing} red lines here, {missing} on Expected.",
               ["key", "customer", "bill of month", "charge", "reference", "quantity", "unit", "rate", "amount USD", "line on Expected", "right month", "right quantity", "right unit",
                "right rate", "right amount USD", "month", "finding", "USD in the wrong month", "USD off", "m3 off", "where the right figure comes from", "helper: against the record",
                "helper: order among lines for one record"],
               [30, 11, 9, 15, 16, 16, 9, 12, 16, 10, 9, 16, 9, 12, 16, 13, 30, 16, 16, 12, 34, 28, 14])
    row_of = {x.key: i for i, x in enumerate(right, 1) if x.month}
    for r, x in enumerate(bills, FIRST):
        mine, n = found.get(id(x), {}), row_of.get(x.key, 0)
        f, late = mine.get("line"), mine.get("month")
        n = n if n and right[n - 1].customer == x.customer else 0
        y = right[n - 1] if n else b.Line(x.customer, 0, x.charge, x.reference, 0.0, "none", 0.0, 0.0)
        style = VOLUME if x.unit == "m3" else ENERGY
        given(ws, r, [None, x.customer, x.month, x.charge, x.reference, x.quantity, x.unit, x.rate, x.amount], [None] * 5 + [style, None, RATE, USD], yellow=range(2, 10))
        put(ws, f"A{r}", f'=D{r}&"|"&E{r}', f"{x.charge}|{x.reference}")
        at = f"MATCH(A{r},{E('A')},0)"
        put(ws, f"J{r}", f"=IFERROR(IF(AND(INDEX({E('B')},{at})=B{r},INDEX({E('C')},{at})>0),{at},0),0)", n)
        for c, source, value, form in (("K", "C", y.month, None), ("L", "F", float(y.quantity), style), ("N", "H", float(y.rate), RATE), ("O", "I", y.amount, USD)):
            put(ws, f"{c}{r}", f"=IF(J{r}=0,0,INDEX({E(source)},J{r}))", value, form)
        put(ws, f"M{r}", f'=IF(J{r}=0,"none",INDEX({E("G")},J{r}))', y.unit)
        m3, old = f"INDEX({E('J')},J{r})", f"INDEX({E('K')},J{r})"
        shows = lambda q, rate: f"ABS(F{r}-{q})<0.0005,EXACT(G{r},M{r}),ABS(H{r}-{rate})<0.0000005,ABS(I{r}-ROUND({q}*{rate},2))<0.005"
        against = b.cause_of(x, y, t) or "ok" if n else "none"
        put(ws, f"V{r}", f'=IF(J{r}=0,"none",IF(AND({shows(f"L{r}", f"N{r}")}),"ok",IF(AND(M{r}="MMBtu",{m3}<>0,{shows(m3, f"N{r}")}),"cubic metres billed as MMBtu",'
            f'IF(AND(D{r}="LNG credited",{shows(f"ROUND(L{r}*(1-{ref["retainage"]}),3)", f"N{r}")}),"retainage taken twice",'
            f'IF(AND({old}<>0,{old}<>N{r},{shows(f"L{r}", old)}),"old tariff",IF(AND(M{r}="MMBtu",{shows(f"(ROUND(L{r}/1000,0)*1000)", f"N{r}")}),"rounded to 1,000",'
            f'IF(AND(ABS(F{r}-L{r})<0.0005,ABS(I{r}-O{r})<0.005),"wrong rate or unit shown","not explained")))))))', against)
        rank = 0 if not n else 2 if x.month != y.month else 0 if against == "ok" else 1
        put(ws, f"W{r}", f'=IF(J{r}=0,0,IF(C{r}<>K{r},2,IF(V{r}="ok",0,1))*10000+ROW())', rank * 10000 + r if n else 0)
        put(ws, f"Q{r}", f'=IF(J{r}=0,"no record for this line",IF(COUNTIFS({B("A")},A{r},{B("B")},B{r},{B("W")},"<"&W{r})>0,"billed twice",V{r}))', f.cause if f else "ok")
        put(ws, f"P{r}", f'=IF(OR(J{r}=0,Q{r}="billed twice",C{r}=K{r}),"ok","wrong month")', "wrong month" if late else "ok")
        put(ws, f"R{r}", f'=IF(P{r}="ok",0,I{r})', late.usd if late else 0.0, USD)
        put(ws, f"S{r}", f'=IF(Q{r}="ok",0,IF(OR(Q{r}="billed twice",J{r}=0),I{r},ROUND(I{r}-O{r},2)))', f.usd if f else 0.0, USD)
        put(ws, f"T{r}", f'=IF(OR(D{r}<>"LNG credited",Q{r}="ok"),0,IF(OR(Q{r}="billed twice",J{r}=0),F{r},ROUND(F{r}-L{r},3)))', f.m3 if f else 0.0, VOLUME)
        put(ws, f"U{r}", f'=IF(J{r}=0,"no record",INDEX({E("N")},J{r}))', source_of(y) if n else "no record")

    # Stock --------------------------------------------------------------------------------------------------------
    ws = sheet("Stock", "Each customer's LNG in the tanks. A cargo is credited when unloading is completed. A line that is wrong once stays wrong in every later month. Sent-out volumes change this sheet only.",
               ["customer", "month", "opening m3", "credited m3", "sent out m3", "closing m3", "closing on the bills m3", "difference m3"], [12, 8, 16, 16, 16, 16, 18, 16])
    r, account = FIRST, b.stock_account(bills, right)
    for c in case.customers:
        for m, x in enumerate(account[c.name], 1):
            given(ws, r, [c.name, m], yellow=(5,))
            if m == 1:
                ws.cell(r, 3, x["opening"]).number_format = VOLUME
            else:
                put(ws, f"C{r}", f"=F{r - 1}", x["opening"], VOLUME)
            put(ws, f"D{r}", f'=SUMIFS({E("F")},{E("B")},A{r},{E("C")},B{r},{E("D")},"LNG credited")', x["credited"], VOLUME)
            ws.cell(r, 5, float(f"{x['sent_out']:.12g}")).number_format = VOLUME
            put(ws, f"F{r}", f"=C{r}+D{r}-E{r}", x["closing"], VOLUME)
            before = f"C{r}" if m == 1 else f"G{r - 1}"
            put(ws, f"G{r}", f'={before}+SUMIFS({B("F")},{B("B")},A{r},{B("C")},B{r},{B("D")},"LNG credited")-E{r}', x["closing_on_bills"], VOLUME)
            put(ws, f"H{r}", f"=G{r}-F{r}", x["closing_on_bills"] - x["closing"], VOLUME)
            r += 1
    tanks = float(stock(case, json.loads(STUDY.read_text(encoding="utf-8"))["plans"]["A"])[-1])
    december, own = [FIRST + 11 + 12 * i for i in range(4)], sum(x[-1]["closing"] for x in account.values())
    for i, (name, formula, value) in enumerate([
            ("customers' stock on 31 December", "=" + "+".join(f"F{k}" for k in december), own),
            ("lowest working level, belongs to the terminal", None, case.bottom()), ("LNG in the tanks by the hourly ledger of the plan", None, tanks),
            ("difference", f"=D{r + 1}+D{r + 2}-D{r + 3}", own + case.bottom() - tanks)], r + 1):
        ws.cell(i, 1, name)
        if formula:
            put(ws, f"D{i}", formula, value, VOLUME)
        else:
            ws.cell(i, 4, float(f"{value:.12g}")).number_format = VOLUME

    # Credit -------------------------------------------------------------------------------------------------------
    ws = sheet("Security", "What the terminal holds. Enter a new amount or expiry date and look at Credit.",
               ["customer", "kind", "amount USD", "expires", "replace by", "valid one month after year end"], [12, 20, 16, 13, 13, 18])
    held = credit.read_security()
    for r, s in enumerate(held, FIRST):
        given(ws, r, [s.customer, s.kind, s.amount, stamp(s.expires) if s.expires else None], [None, None, USD, DAY], yellow=(3, 4))
        ws.cell(r, 4).number_format = DAY
        put(ws, f"E{r}", f'=IF(D{r}="","no expiry",D{r}-{ref["replace_days"]})', stamp(s.expires - dt.timedelta(days=t["replace_days"])) if s.expires else "no expiry", DAY)
        put(ws, f"F{r}", f'=IF(D{r}="","yes",IF(D{r}>=DATE({b.YEAR + 1},1,31),"yes","NO"))', "yes" if s.long_enough else "NO")
    ws = sheet("Payments", "One row for each monthly bill, at the corrected amount. Empty: not paid by 31 December.",
               ["customer", "bill of month", "issued", "due", "paid", "amount USD"], [12, 10, 13, 13, 13, 16])
    paid, charges = credit.read_payments(), credit.by_bill(right)
    for r, x in enumerate(paid, FIRST):
        given(ws, r, [x.customer, x.month, None, None, stamp(x.paid) if x.paid else None], [None, None, None, None, DAY], yellow=(5,))
        ws.cell(r, 5).number_format = DAY
        put(ws, f"C{r}", f"=DATE({b.YEAR},B{r}+1,{ref['bill_day']})", stamp(x.issued), DAY)
        put(ws, f"D{r}", f"=C{r}+{ref['due_days']}", stamp(x.due), DAY)
        put(ws, f"F{r}", f"=ROUND(SUMIFS({E('I')},{E('B')},A{r},{E('C')},B{r}),2)", charges[x.customer, x.month], USD)
    P = lambda c: f"Payments!${c}${FIRST}:${c}${FIRST + len(paid) - 1}"
    ws = sheet("Credit", "What each customer owes at a month end against the security held. The peak between two month ends can be higher.",
               ["customer", "month end", "billed, not paid USD", "not billed yet USD", "exposure USD", "security valid USD", "headroom USD", "overdue USD", "days until expiry",
                "payment", "cover", "expiry", "action"], [12, 13, 17, 17, 17, 17, 17, 16, 10, 11, 9, 11, 90])
    rows = credit.year(right)
    for r, x in enumerate(rows, FIRST):
        s = FIRST + [y.customer for y in held].index(x.customer)
        given(ws, r, [x.customer, stamp(x.day)], [None, DAY])
        open_ = f'({P("A")}=A{r})*({P("C")}<=B{r})*((({P("E")}="")+({P("E")}>B{r}))>0)'
        put(ws, f"C{r}", f"=ROUND(SUMPRODUCT({open_}*{P('F')}),2)", x.billed, USD)
        month = lambda m: f"SUMIFS({E('I')},{E('B')},A{r},{E('C')},{m})"
        put(ws, f"D{r}", f"=ROUND({month(f'MONTH(B{r})')}+IF(MONTH(B{r})=12,{month(b.YEAR_END)},0),2)", x.unbilled, USD)
        put(ws, f"E{r}", f"=C{r}+D{r}", x.exposure, USD)
        put(ws, f"F{r}", f'=IF(Security!D{s}="",Security!C{s},IF(Security!D{s}>=B{r},Security!C{s},0))', x.held, USD)
        put(ws, f"G{r}", f"=F{r}-E{r}", x.headroom, USD)
        put(ws, f"H{r}", f"=ROUND(SUMPRODUCT({open_}*({P('D')}<B{r})*{P('F')}),2)", x.overdue, USD)
        put(ws, f"I{r}", f'=IF(Security!D{s}="","none",Security!D{s}-B{r})', "none" if x.days_left is None else x.days_left)
        put(ws, f"J{r}", f'=IF(H{r}>0,"OVERDUE","ok")', x.payment)
        put(ws, f"K{r}", f'=IF(G{r}<0,"SHORT",IF(G{r}<{ref["watch_share"]}*F{r},"watch","ok"))', x.cover)
        put(ws, f"L{r}", f'=IF(I{r}="none","no expiry",IF(I{r}<0,"EXPIRED",IF(I{r}<{ref["replace_days"]},"LATE",IF(I{r}<={ref["remind_days"]},"remind","ok"))))', x.expiry)
        put(ws, f"M{r}", f'=IF(AND(J{r}="ok",K{r}<>"SHORT",OR(L{r}="ok",L{r}="no expiry")),"none",MID(IF(J{r}="OVERDUE","; notice: pay within "&{ref["pay_notice_days"]}&" days","")'
            f'&IF(K{r}="SHORT","; ask for top-up within "&{ref["top_up_days"]}&" days","")&IF(OR(L{r}="LATE",L{r}="EXPIRED"),"; notice: replace security within "&{ref["cure_days"]}&" days","")'
            f'&IF(L{r}="remind","; remind: replace by "&TEXT(Security!E{s},"yyyy-mm-dd"),""),3,300))', x.action)

    # Summary ------------------------------------------------------------------------------------------------------
    ws, r = summary, FIRST + 1
    hits = lambda cause: [f for f in every if f.cause == cause]
    ws.cell(FIRST, 1, "wrong month")
    put(ws, f"B{FIRST}", f"=COUNTIF({B('P')},A{FIRST})", len(hits("wrong month")))
    put(ws, f"C{FIRST}", f"=SUM({B('R')})", b.half_up(sum(f.usd for f in hits("wrong month"))), USD)
    for cause in CAUSES:
        ws.cell(r, 1, cause)
        put(ws, f"B{r}", f"=COUNTIF({B('Q')},A{r})", len(hits(cause)))
        put(ws, f"C{r}", f"=SUMIFS({B('S')},{B('Q')},A{r})", b.half_up(sum(f.usd for f in hits(cause))), USD)
        put(ws, f"D{r}", f"=-SUMIFS({B('T')},{B('Q')},A{r})", -sum(f.m3 for f in hits(cause)) + 0.0, VOLUME)
        r += 1
    for charge, cause in b.MISSING.items():
        ws.cell(r, 1, cause)
        put(ws, f"B{r}", f'=COUNTIFS({E("D")},"{charge}",{E("M")},"missing")', len(hits(cause)))
        put(ws, f"C{r}", f'=-SUMIFS({E("I")},{E("D")},"{charge}",{E("M")},"missing")', b.half_up(sum(f.usd for f in hits(cause))), USD)
        r += 1
    ws.cell(r, 1, "another line is missing")
    put(ws, f"B{r}", f'=COUNTIF({E("M")},"missing")-B{r - 1}-B{r - 2}', len(hits("line is missing")))
    put(ws, f"C{r}", f'=-SUMIFS({E("I")},{E("M")},"missing")-C{r - 1}-C{r - 2}', b.half_up(sum(f.usd for f in hits("line is missing"))), USD)
    put(ws, f"D{r}", f'=SUMIFS({E("F")},{E("D")},"LNG credited",{E("M")},"missing")', -sum(f.m3 for f in hits("line is missing")) + 0.0, VOLUME)
    ws.cell(r + 1, 1, "lines on the bills"), ws.cell(r + 2, 1, "of these without a finding")
    put(ws, f"B{r + 1}", f"=COUNTA({B('E')})", len(bills))
    put(ws, f"B{r + 2}", f'=COUNTIFS({B("P")},"ok",{B("Q")},"ok")', len(bills) - sum(id(x) in found for x in bills))
    r += 4
    for i, name in enumerate(["Year-end statement", "billed USD", "should be USD", "still to pay (+) or to get back (-) USD", "minimum bill inside 'should be' USD", "LNG to give back m3"], 1):
        c = ws.cell(r, i, name)
        c.font, c.fill, c.alignment = Font(bold=True), HEAD, Alignment(wrap_text=True, vertical="top")
    for r, (who, x) in enumerate(b.settle(bills, right).items(), r + 1):
        ws.cell(r, 1, who)
        put(ws, f"B{r}", f"=SUMIFS({B('I')},{B('B')},A{r})", x["billed_usd"], USD)
        put(ws, f"C{r}", f"=SUMIFS({E('I')},{E('B')},A{r})", x["should_be_usd"], USD)
        put(ws, f"D{r}", f"=ROUND(C{r}-B{r},2)", x["to_settle_usd"], USD)
        put(ws, f"E{r}", f'=SUMIFS({E("I")},{E("B")},A{r},{E("D")},"minimum bill")', x["minimum_bill_inside_should_be_usd"], USD)
        put(ws, f"F{r}", f'=SUMIFS({E("F")},{E("B")},A{r},{E("D")},"LNG credited")-SUMIFS({B("F")},{B("B")},A{r},{B("D")},"LNG credited")', x["lng_to_give_back_m3"], VOLUME)
    r += 2
    for i, name in enumerate(["Credit exposure", "security held USD", "highest exposure USD", "least headroom USD", "month ends short", "month ends with an action"], 1):
        c = ws.cell(r, i, name)
        c.font, c.fill, c.alignment = Font(bold=True), HEAD, Alignment(wrap_text=True, vertical="top")
    C = lambda c: f"Credit!${c}${FIRST}:${c}${FIRST + len(rows) - 1}"
    for i, s in enumerate(held):
        r, mine, a = r + 1, [x for x in rows if x.customer == s.customer], FIRST + 12 * i
        ws.cell(r, 1, s.customer)
        put(ws, f"B{r}", f"=Security!C{FIRST + i}", s.amount, USD)
        put(ws, f"C{r}", f"=MAX(Credit!E{a}:E{a + 11})", max(x.exposure for x in mine), USD)
        put(ws, f"D{r}", f"=MIN(Credit!G{a}:G{a + 11})", min(x.headroom for x in mine), USD)
        put(ws, f"E{r}", f'=COUNTIFS({C("A")},A{r},{C("K")},"SHORT")', sum(x.cover == "SHORT" for x in mine))
        put(ws, f"F{r}", f'=COUNTIFS({C("A")},A{r},{C("M")},"<>none")', sum(x.action != "none" for x in mine))
    ws.column_dimensions["E"].width, ws.column_dimensions["F"].width = 20, 22

    red = lambda name, cells, rule: wb[name].conditional_formatting.add(cells, FormulaRule(formula=[rule], fill=BAD))
    red("Bills", f"B{FIRST}:T{bill_end}", f'OR($P{FIRST}<>"ok",$Q{FIRST}<>"ok")'), red("Expected", f"B{FIRST}:M{end}", f'$M{FIRST}="missing"')
    red("Credit", f"J{FIRST}:L{FIRST + len(rows) - 1}", f'OR(J{FIRST}="OVERDUE",J{FIRST}="SHORT",J{FIRST}="LATE",J{FIRST}="EXPIRED")')
    red("Security", f"F{FIRST}:F{FIRST + 3}", f'F{FIRST}="NO"'), red("Stock", f"H{FIRST}:H{FIRST + 47}", f"ABS(H{FIRST})>0.0005")
    wb["Bills"].auto_filter.ref, wb["Credit"].auto_filter.ref = f"A3:W{bill_end}", f"A3:M{FIRST + len(rows) - 1}"
    wb.properties.creator, wb.properties.created, wb.properties.modified = "lngadp", STAMP, STAMP
    return wb, want


if __name__ == "__main__":
    if sys.argv[1:] == ["clean"]:
        remove_names(PATH)
    else:
        build()[0].save(PATH)
        print("wrote", PATH.name)
