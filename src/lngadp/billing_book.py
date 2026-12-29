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
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as col

from . import billing as b
from . import credit
from .checker import stock
from .model import ROOT, make_case
from .study import OUT as STUDY
from .workbook import FIRST, HEAD, INPUT, STAMP, remove_names

PATH = ROOT / "results" / "billing.xlsx"
USD, ENERGY, VOLUME, RATE, DAY = "#,##0.00", "#,##0", "#,##0.000", "#,##0.00##", "yyyy-mm-dd"
RED = PatternFill("solid", fgColor="F8CBAD", bgColor="F8CBAD")  # a conditional format shows the background colour
CAUSES = ["wrong month", "cubic metres billed as MMBtu", "retainage taken twice", "old tariff", "rounded to 1,000", "billed twice",
          "no record for this line", "not explained"]


def stamp(day) -> dt.datetime:
    day = dt.date.fromisoformat(day) if isinstance(day, str) else day
    return dt.datetime(day.year, day.month, day.day)


def build() -> tuple[Workbook, dict[tuple[str, str], object]]:
    """The workbook, and the value every formula cell must show, worked out by billing.py and credit.py."""
    wb, want, t = Workbook(), {}, b.tariff()
    right, bills, case = b.should_be(), b.read_bills(), make_case()
    found = {id(f.line): f for f in b.check(bills, right)}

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

    summary = sheet("Summary", "Fictional terminal, customers, bills and prices. Yellow cells on the other sheets may be changed; everything here follows.",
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

    ws = sheet("Bookings", "Store-and-reload slots. They are charged in the month of booking.",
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
    ws = sheet("Expected", "Every line is a formula on the sheets Tariff, Ships, Surveyor and Bookings.",
               ["key", "customer", "month (13 = year end)", "charge", "reference", "quantity", "unit", "rate", "amount USD", "m3 behind it", "rate before the new tariff",
                "times on the bills", "flag"], [30, 11, 10, 15, 16, 16, 9, 12, 16, 15, 12, 10, 12])
    end, bill_end = FIRST + len(right) - 1, FIRST + len(bills) - 1
    E = lambda c: f"Expected!${c}${FIRST}:${c}${end}"
    B = lambda c: f"Bills!${c}${FIRST}:${c}${bill_end}"
    S = lambda c: f"Ships!${c}${FIRST}:${c}${FIRST + len(calls) - 1}"
    ship_energy = energy(f"ROUND({cargo:.0f}/(1-{ref['retainage']}),3)", ref["plan_heat"])
    ships_of = {c.name: c.ships for c in case.customers}
    on_bills = {}
    for x in bills:
        on_bills[x.key] = on_bills.get(x.key, 0) + 1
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
            month = f"MONTH(Bookings!{'E' if back else 'C'}{i})"
            q = f'-IF(Bookings!H{i}="yes",Bookings!F{i},0)' if back else f"Bookings!F{i}"
            rate, m3, old = new("reload", f"MONTH(Bookings!C{i})"), f"{'-' if back else ''}{cargo:.0f}", ref["reload"]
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
        put(ws, f"L{r}", f"=COUNTIF({B('A')},A{r})", on_bills.get(x.key, 0))
        put(ws, f"M{r}", f'=IF(AND(L{r}=0,F{r}<>0),"missing","ok")', "missing" if x.key not in on_bills and x.quantity else "ok")

    # Bills --------------------------------------------------------------------------------------------------------
    ws = sheet("Bills", "Columns B to I are the made-up bills. Columns J to R compare them with the sheet Expected.",
               ["key", "customer", "bill of month", "charge", "reference", "quantity", "unit", "rate", "amount USD", "line on Expected", "right month", "right quantity",
                "right rate", "right amount USD", "finding", "USD off", "m3 off", "source of the right figure"],
               [30, 11, 9, 15, 16, 16, 9, 12, 16, 10, 9, 16, 12, 16, 30, 16, 12, 70])
    row_of = {x.key: i for i, x in enumerate(right, 1)}
    for r, x in enumerate(bills, FIRST):
        f, n = found.get(id(x)), row_of.get(x.key, 0)
        n = n if n and right[n - 1].customer == x.customer else 0
        y = right[n - 1] if n else b.Line(x.customer, 0, x.charge, x.reference, 0.0, x.unit, 0.0, 0.0, record="none")
        given(ws, r, [None, x.customer, x.month, x.charge, x.reference, x.quantity, x.unit, x.rate, x.amount],
              [None] * 5 + [VOLUME if x.unit == "m3" else ENERGY, None, RATE, USD], yellow=range(2, 10))
        put(ws, f"A{r}", f'=D{r}&"|"&E{r}', f"{x.charge}|{x.reference}")
        put(ws, f"J{r}", f"=IFERROR(IF(INDEX({E('B')},MATCH(A{r},{E('A')},0))=B{r},MATCH(A{r},{E('A')},0),0),0)", n)
        for c, source, value, style in (("K", "C", y.month, None), ("L", "F", float(y.quantity), VOLUME if x.unit == "m3" else ENERGY), ("M", "H", float(y.rate), RATE), ("N", "I", y.amount, USD)):
            put(ws, f"{c}{r}", f'=IF(J{r}=0,0,INDEX({E(source)},J{r}))', value, style)
        m3, old = f"INDEX({E('J')},J{r})", f"INDEX({E('K')},J{r})"
        put(ws, f"O{r}", f'=IF(J{r}=0,"no record for this line",IF(COUNTIF(A${FIRST}:A{r},A{r})>1,"billed twice",IF(C{r}<>K{r},"wrong month",'
            f'IF(AND(ABS(F{r}-L{r})<0.0005,ABS(I{r}-N{r})<0.005),"ok",IF(AND(G{r}="MMBtu",{m3}<>0,ABS(F{r}-{m3})<0.0005),"cubic metres billed as MMBtu",'
            f'IF(AND(D{r}="LNG credited",ABS(F{r}-ROUND(L{r}*(1-{ref["retainage"]}),3))<0.0005),"retainage taken twice",'
            f'IF(AND(ABS(F{r}-L{r})<0.0005,{old}<>M{r},ABS(I{r}-ROUND(L{r}*{old},2))<0.005),"old tariff",'
            f'IF(AND(G{r}="MMBtu",F{r}=ROUND(L{r}/1000,0)*1000),"rounded to 1,000","not explained"))))))))', f.cause if f else "ok")
        put(ws, f"P{r}", f'=IF(O{r}="ok",0,IF(OR(O{r}="wrong month",O{r}="billed twice",J{r}=0),I{r},ROUND(I{r}-N{r},2)))', f.usd if f else 0.0, USD)
        put(ws, f"Q{r}", f'=IF(AND(D{r}="LNG credited",O{r}<>"ok",O{r}<>"billed twice",J{r}>0),ROUND(F{r}-L{r},3),0)', f.m3 if f else 0.0, VOLUME)
        ws.cell(r, 18, y.record)

    # Stock --------------------------------------------------------------------------------------------------------
    ws = sheet("Stock", "Each customer's LNG in the tanks. A cargo is credited when unloading is completed. One line on a bill, wrong once, stays in every later month.",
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
    ws, every = summary, b.check(bills, right)
    hits = lambda cause: [f for f in every if f.cause == cause]
    r = FIRST
    for cause in CAUSES:
        ws.cell(r, 1, cause)
        put(ws, f"B{r}", f"=COUNTIF({B('O')},A{r})", len(hits(cause)))
        put(ws, f"C{r}", f"=SUMIFS({B('P')},{B('O')},A{r})", b.half_up(sum(f.usd for f in hits(cause))), USD)
        put(ws, f"D{r}", f"=-SUMIFS({B('Q')},{B('O')},A{r})", -sum(f.m3 for f in hits(cause)) + 0.0, VOLUME)
        r += 1
    for charge, cause in b.MISSING.items():
        ws.cell(r, 1, cause)
        put(ws, f"B{r}", f'=COUNTIFS({E("D")},"{charge}",{E("M")},"missing")', len(hits(cause)))
        put(ws, f"C{r}", f'=-SUMIFS({E("I")},{E("D")},"{charge}",{E("M")},"missing")', b.half_up(sum(f.usd for f in hits(cause))), USD)
        r += 1
    ws.cell(r, 1, "another line is missing")
    put(ws, f"B{r}", f'=COUNTIF({E("M")},"missing")-B{r - 1}-B{r - 2}', len(hits("line is missing")))
    ws.cell(r + 1, 1, "lines on the bills"), ws.cell(r + 2, 1, "of these without a finding")
    put(ws, f"B{r + 1}", f"=COUNTA({B('E')})", len(bills))
    put(ws, f"B{r + 2}", f"=COUNTIF({B('O')},\"ok\")", len(bills) - sum(id(x) in found for x in bills))
    r += 4
    for i, name in enumerate(["Year-end statement", "billed USD", "should be USD", "still to pay (+) or to get back (-) USD", "of this minimum bill USD", "LNG to give back m3"], 1):
        c = ws.cell(r, i, name)
        c.font, c.fill, c.alignment = Font(bold=True), HEAD, Alignment(wrap_text=True, vertical="top")
    for r, (who, x) in enumerate(b.settle(bills, right).items(), r + 1):
        ws.cell(r, 1, who)
        put(ws, f"B{r}", f"=SUMIFS({B('I')},{B('B')},A{r})", x["billed_usd"], USD)
        put(ws, f"C{r}", f"=SUMIFS({E('I')},{E('B')},A{r})", x["should_be_usd"], USD)
        put(ws, f"D{r}", f"=ROUND(C{r}-B{r},2)", x["to_settle_usd"], USD)
        put(ws, f"E{r}", f'=SUMIFS({E("I")},{E("B")},A{r},{E("D")},"minimum bill")', x["of_this_minimum_bill_usd"], USD)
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

    red = lambda name, cells, rule: wb[name].conditional_formatting.add(cells, FormulaRule(formula=[rule], fill=RED))
    red("Bills", f"B{FIRST}:Q{bill_end}", f'$O{FIRST}<>"ok"'), red("Expected", f"B{FIRST}:M{end}", f'$M{FIRST}="missing"')
    red("Credit", f"J{FIRST}:L{FIRST + len(rows) - 1}", f'OR(J{FIRST}="OVERDUE",J{FIRST}="SHORT",J{FIRST}="LATE",J{FIRST}="EXPIRED")')
    red("Security", f"F{FIRST}:F{FIRST + 3}", f'F{FIRST}="NO"'), red("Stock", f"H{FIRST}:H{FIRST + 47}", f"ABS(H{FIRST})>0.0005")
    wb["Bills"].auto_filter.ref, wb["Credit"].auto_filter.ref = f"A3:R{bill_end}", f"A3:M{FIRST + len(rows) - 1}"
    wb.properties.creator, wb.properties.created, wb.properties.modified = "lngadp", STAMP, STAMP
    return wb, want


if __name__ == "__main__":
    if sys.argv[1:] == ["clean"]:
        remove_names(PATH)
    else:
        build()[0].save(PATH)
        print("wrote", PATH.name)
