# Monthly bill check and credit exposure: rules, sources, pass marks

Written and committed before any code for these two parts, and before any bill was made.

## Who it is for and what it answers

The person at the terminal who checks the monthly bills and watches what customers owe.

1. **Bill check.** Does each line of a bill follow from the ship and stock records and the tariff? If not: how much is it
   off, why, and which record shows it? What is still owed, or owed back, at year end?
2. **Credit exposure.** At each month end, how much does a customer owe, billed or not, against the security the terminal
   holds? What has to be done, and by when?

The terminal, its customers, the bills, the prices and the payments are **fictional**. The ships are plan A of
`results/study.json`. The structure of the charges follows public documents, listed below by clause.

## Charges

| Charge | How it is worked out | Public source |
|---|---|---|
| Reservation | tariff × days in the month × daily entitlement | [R] 5.2 |
| Throughput | tariff × energy unloaded, one line per ship | [G] Annex 1, item 3, simplified: [G] charges the higher of scheduled and unloaded energy for each ship; here only the unloaded energy counts, and the minimum bill covers the rest |
| Minimum bill for the year | the contract quantity is paid for whether used or not; what is missing on 31 December is charged at the rate then in force | [T] 3.1(a) and 3.1(c) for the year; [G] Annex 1, item 2 for each slot. Charging the missing part once, on 31 December, is an assumption |
| Berth charge | fixed amount for each ship call | [G] Annex 1, item 7 |
| Port dues | port's fee per cubic metre × volume, passed on at cost | [G] 2.2 |
| Independent surveyor | the surveyor's invoice, passed on at cost | [T] Annex I, 3(c): the customer bears it directly. Passing it through the terminal's bill is an assumption |
| Store-and-reload | tariff × energy booked, charged in the month of booking | [G] Annex 1, item 4 for a charge per unit of energy; charging at booking is an assumption |
| Credit for a cancelled reload slot | full credit if cancelled at least 21 days before the slot | [I] 4.2.6 for the 21 days; the credit is an assumption |
| Retainage, in kind | 2 % of the LNG received; the rest is credited to the customer's stock | [T] 4.2 |

No single document here has both a reservation and a throughput charge: [T] and [R] charge for reserved capacity, [G] for
each cargo. Putting the two together is an assumption.

## Rules for quantity, month and rate

| Rule | Value | Public source |
|---|---|---|
| Energy of a cargo | cubic metres × MJ per cubic metre ÷ 1055.12, rounded to the nearest 10 MMBtu | [T] Annex I, 12 and 12.4 |
| Heat value for planning | 25,300 MJ per cubic metre | [R] Schedule 14, item 3 |
| Month of a cargo | the day unloading is **completed**, not the day the ship berths | assumption. [G] Annex 1, item 12 only counts the 14 days to pay from that day |
| New tariff | 2.4 % more from 1 July, rounded to 4 decimals; the rate on the day of completion counts | [T] 4.1(a)(ii) and [R] 5.4 for the idea; date and size are assumptions |
| Money | each line is rounded to the cent | assumption |
| Bill date | the 5th of the next month | [T] 11.1 says between the 1st and the 10th |
| Due date | 30 days after the bill date | [R] 17.2 counts from the day the bill is received; receipt on the bill date is an assumption |
| Disputed bill | is paid first and corrected by a note afterwards | [R] 17.3 and 17.5; [T] 11.7, except for an obvious error in computation: then the right amount is paid at once |
| Year-end settlement | one statement for each customer | assumption. [T] 11.8 and [R] 17.4 settle once, at the end of the contract term; [T] 11.3 corrects errors found within 90 days of a statement and allows a yearly audit |

The plan's 158,000 m³ per ship is the volume *after* retainage. The ship therefore delivers 158,000 ÷ 0.98 =
161,224.490 m³. One MMBtu is a million British thermal units, the usual unit of energy in gas contracts.

## Credit rules

| Rule | Public source |
|---|---|
| A customer without the required rating gives a parent guarantee, a bank guarantee or an equivalent cash deposit | [I] 6.2.1.1 to 6.2.1.3 |
| If more is needed, the customer tops up within 14 days | [I] 6.2.5 to 6.2.7 (printed as one block) |
| Security stays valid at least one month after the last service | [I] 6.2.8 |
| A guarantee is replaced at least 30 days before it expires | [R] Schedule 10, 2.4 |
| If that is not done, 5 days to cure after a notice; then services may be suspended | [R] Schedule 10, 2.6 |
| An unpaid bill: 14 days to cure after a notice; then services may be suspended | [R] 19.1 and 19.2 |
| The terminal may draw on the security for an unpaid bill or a missing top-up | [I] 6.2.13.2 and 6.2.13.3 |

These clauses speak of guarantees. Treating a letter of credit in the same way is an assumption.

**Exposure at a month end** = bills issued and not yet paid + services of the month that are not billed yet. It uses the
corrected amounts, so the bill check comes first. Security counts only up to its expiry date. Reminders go out 90 days
before expiry, and headroom below 10 % of the security is marked "watch"; both numbers are assumptions.

*Changed after the first run:* the reminder was 60 days. With one look a month, Birch had 61 days left on 31 July, so the
first reminder came on 31 August, the last day for the replacement. It has to be more than 30 + 31 days.

A stricter way exists: [A] row 2 asks for security for the whole part of the year that is not yet used and paid. This
example only covers services already given.

## Planted mistakes

A separate script, which shares no code with the checker, makes the bills. It plants eight mistakes. The checker never
reads the answer key; only the scoring does.

| # | Mistake | Where |
|---|---|---|
| 1 | wrong month | ship A08 berths on 31 March and finishes on 1 April, but is billed in March |
| 2 | wrong unit: cubic metres billed as MMBtu | throughput of ship C06 |
| 3 | retainage taken twice | LNG credited for ship B09 |
| 4 | old tariff after 1 July | throughput of ship D07 |
| 5 | missing credit for a cancelled reload slot | Cedar |
| 6 | quantity rounded to the nearest 1,000, not 10 | throughput of ship B20 |
| 7 | surveyor's invoice billed twice | ship A15, in two bills |
| 8 | minimum bill left out at year end | the first customer, by name, who has a shortfall |

Some correct lines look wrong on purpose: ship B13 berths on 30 June and finishes on 1 July, so July and the new tariff
are right; ship C03 had a second, separate visit by the surveyor.

## How it is judged

Fixed now, before any result is known.

1. **Found.** All 8 mistakes, each with the right cause and the right amount to the cent (or to the cubic metre).
2. **No false alarm.** No correct line is questioned.
3. **Not only these eight.** Each kind of mistake is planted alone on every line where it changes something. Pass: every
   one is found with the right cause.
4. **Two calculations.** Every formula cell of the workbook, recalculated by a spreadsheet program, shows the value the
   Python module works out.
5. **By hand.** One ship, one month of reservation and one month-end exposure are worked out by hand in the tests.
6. **The tests can fail.** At least 10 mistakes are planted in the new code, one at a time; the tests notice every one.

It has failed if 1, 2, 3 or 4 fails.

**Two simpler methods to compare with:** (a) look only at the total of each bill and question it if it is more than 1 %
off; (b) check every line, but by the day the ship berths. Reported: what each finds and what it questions wrongly.

What this cannot show: how often real bills are wrong, or that mistakes of a kind not listed here would be explained. Such
a line is still questioned, with the cause "not explained".

## Changed after a review

A separate recalculation confirmed all figures. These points were changed afterwards; no reported figure moved.

- The check compared only quantity and amount. A wrong rate or unit next to a right amount passed. Now all four printed
  values and the month must match.
- A wrong month hid a second mistake in the same line. Now both are reported.
- An extra line in an earlier bill was reported as wrong month and the right line as billed twice. Now the line that fits
  the record best counts, and only the extra one is reported.
- A line billed to the wrong customer is also reported as missing for the right one.
- Every booking has a credit line, so entering a cancellation in the workbook changes the result.
- The sources above now say where a clause covers less than the rule used here.

## Left out on purpose

Tax, interest on late payment, extra berth time, reductions for terminal outages, amounts from before 1 January, the peak
between two month ends, exchange rates.

## Documents

Read on 29 December 2026. None of them is the contract of the fictional terminal.

| | Document | Size |
|---|---|---|
| [T] | [Sabine Pass and Total, LNG terminal use agreement, 2 September 2004](https://lngir.cheniere.com/sec-filings/all-sec-filings/content/0001104659-04-035692/a04-13178_1ex10d1.htm) (later amendments not read) | 1.2 MB |
| [R] | [Sungai Udang regasification terminal, access arrangement, version 01.2019](https://www.petronas.com/pgb/sites/default/files/Access-Arrangement.pdf) | 2.6 MB |
| [I] | [Inkoo terminal rules, version 5.0, April 2026](https://gasgrid.fi/wp-content/uploads/2026/07/Terminal-rules-2027.pdf) | 1.1 MB |
| [G] | [Inkoo general terms and conditions, version 5.0](https://gasgrid.fi/wp-content/uploads/2026/07/General-Terms-and-Conditions-2027.pdf) | 0.4 MB |
| [A] | [Inkoo Annex 6, calculation of guarantees, 4 April 2025](https://gasgrid.fi/wp-content/uploads/Annex-6-Calculation-of-Guarantees-and-Penalties-2025.pdf) | 0.6 MB |
