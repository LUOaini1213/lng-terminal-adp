"""Plant one mistake at a time in the bill check and the credit table and confirm tests/test_billing.py notices each one."""
from mutation_check import main

B, K = "src/lngadp/billing.py", "src/lngadp/credit.py"
MUTANTS = [
    ("new tariff starts a month late", B, 'if month >= t["new_rate_month"]', 'if month > t["new_rate_month"]'),
    ("cargo counted on the day the ship berths", B, 'def should_be(by: str = "completed")', 'def should_be(by: str = "berthed")'),
    ("retainage not taken off", B, 'net = half_up(s.m3 * (1 - t["retainage"]), 3)', "net = half_up(s.m3, 3)"),
    ("energy not rounded to the nearest 10", B, 't["mj_per_mmbtu"] / t["round_mmbtu"], 0) * t["round_mmbtu"]', 't["mj_per_mmbtu"], 0)'),
    ("halves rounded to even", B, "return float(Decimal(repr(round(x, 7))).quantize(step, ROUND_HALF_UP))", "return round(x, digits)"),
    ("late cancellation still credited", B, 'notice >= t["cancel_days"]', "notice >= 0"),
    ("cancellation on the last day not credited", B, 'notice >= t["cancel_days"]', 'notice > t["cancel_days"]'),
    ("minimum bill at the old rate", B, 'rates(t, "throughput", 12)', 'rates(t, "throughput", 1)'),
    ("stored cargo counted towards the minimum", B, 'if c["call"].startswith("SR"):', 'if c["call"].endswith("-out"):'),
    ("every month has 30 days", B, "days, (r, old) = monthrange(YEAR, m)[1], rates(", "days, (r, old) = 30, rates("),
    ("same line billed twice not noticed", B, "if best[b.key][1] != i:", "if False:"),
    ("wrong month excused", B, "        if b.month != r.month:", "        if b.month < r.month - 1:"),
    ("missing lines not looked for", B, "if r.key not in best and r.quantity:", "if False:"),
    ("too much and too little swapped", B, "half_up(b.amount - r.amount)", "half_up(r.amount - b.amount)"),
    ("line of another customer accepted", B, "if r and r.customer == b.customer:", "if r:"),
    ("printed rate not compared", B, " and abs(billed.rate - rate) < 0.0000005", ""),
    ("printed unit not compared", B, " and billed.unit == right.unit", ""),
    ("a dollar too much let through", B, "abs(billed.amount - half_up(quantity * rate)) < 0.005", "abs(billed.amount - half_up(quantity * rate)) < 1"),
    ("first of two lines taken as the right one", B, "min(best.get(b.key, (rank, i)), (rank, i))", "best.get(b.key, (rank, i))"),
    ("second mistake hidden by a wrong month", B, "        if cause[i]:", "        if cause[i] and b.month == r.month:"),
    ("LNG of an extra line not counted", B, 'Finding("billed twice", b, b.amount, in_kind(b), r.record)', 'Finding("billed twice", b, b.amount, 0.0, r.record)'),
    ("settlement paid in the wrong direction", B, '"to_settle_usd": half_up(b - a)', '"to_settle_usd": half_up(a - b)'),
    ("bill paid today still open", K, "b.paid > day)", "b.paid >= day)"),
    ("bill overdue on its due date", K, "if b.due < day", "if b.due <= day"),
    ("bill counted before it is issued", K, "b.issued <= day and ", ""),
    ("expired security still counts", K, "days >= 0 else 0.0", "days >= -60 else 0.0"),
    ("services not billed yet left out", K, "half_up(held - billed - unbilled)", "half_up(held - billed)"),
    ("cover called short when it is exactly used up", K, '"SHORT" if room < 0', '"SHORT" if room <= 0'),
    ("replacement late one day too early", K, 'days < t["replace_days"]', 'days <= t["replace_days"]'),
    ("minimum bill left out of December", K, "if day.month == 12 else 0", "if day.month == 13 else 0"),
]

if __name__ == "__main__":
    main(MUTANTS, ("tests/test_billing.py",))
