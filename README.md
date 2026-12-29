# lng-terminal-adp

**A second check before an LNG (liquefied natural gas) terminal says yes.** A customer wants another arrival day, or a spot ship asks for
room. This tool says which days work, which rule blocks the others, and who else would have to agree. It also
[checks the monthly bills and what customers owe](#are-the-bills-right-and-is-what-customers-owe-covered).

The terminal, its customers and all ships are **fictional**. The rules follow three published documents, listed by
clause in [docs/rules.md](docs/rules.md). Large terminals run commercial systems for this work; this is a small,
open, independent check, not a replacement.

## Move a ship yourself

**[Open the berth schedule](https://luoaini1213.github.io/lng-terminal-adp/)** (React and TypeScript, no sign-in). Drag one
ship, press the arrow keys, or pick a date on a phone. The page shows the answer, the rule in the way, who else would have
to move, and the gas in the tanks.

![A ship is dragged from 29 July to 3 August; the page says that another customer has to agree](docs/board.gif)

| What was worked out in advance | Number | Source |
|---|---|---|
| Changes tried: 67 ships, each up to ten days earlier or later | 1,318 | `results/web_board.json#answers` |
| can be given | 597 | `results/web_board.json#by_status.free` |
| need another customer's consent | 593 | `results/web_board.json#by_status.consent` |
| not possible, each with its rule | 128 | `results/web_board.json#by_status.no` |
| Yes if only the limits themselves (tanks, berths, borrowing, ships per month) are checked, on plan | 996 | `results/web_board.json#limits_only_method.says_yes` |
| of these, need consent once early or late ships and off-plan send-out count | 396 | `results/web_board.json#limits_only_method.of_these_need_consent` |
| of these, not possible | 3 | `results/web_board.json#limits_only_method.of_these_not_possible` |

**Why the page and the planner agree:** the rules are not written a second time. Python works out every answer and the page
looks it up. The page itself only adds and subtracts volumes for the tank curve. On 100 changes drawn at random, the text on
the page and a fresh run of the planner were identical 100 times, and the curves differ by at most 0.05 m³.

The board shows the plan as it stands on 1 January. The question, the pass marks and what is left out were fixed
beforehand in [docs/design.md](docs/design.md), after a trial of 18 answers to see how long the work takes.

## One request, answered

On 16 May customer Birch asks to move ship B15 from 29 July to 3 August. The tanks hold 30,000 m³ less than planned.

| Day | Answer |
|---|---|
| 22 to 31 July | Can be given |
| 1 to 5 August | Needs consent |

**Why 3 August needs consent:** if ships run a day early or late, three of them could want two berths on 4 August.
It works if ship C10 moves from 5 to 6 August, so its owner has to agree. The reply is due in three working days, and
the draft letter names no other customer. The tool also reports what was wrong *before* the request: with the lower
stock, the safety margin at the bottom of the tanks is already missed on 12 June. That is not blamed on Birch.

The board shows the same request as seen from January. There the solver names A18 instead of C10; both moves cost one day.

**The same plan as a workbook:** [results/plan.xlsx](results/plan.xlsx). Change a planned date, or enter a ship and a new day
on the sheet *Change*, and stock, berths and flags follow. It checks the limits on plan; early and late ships are left to
the program. A one-page summary is in [docs/one_page.md](docs/one_page.md).

## How much room is there for spot business?

A store-and-reload ship leaves 158,000 m³ in the tanks for 30 days. How many fit depends on how far customers move:

| Extra ship-days that customers agree to move, whole year | Ships that fit | Source |
|---|---|---|
| 0 | 4 | `results/study.json#plan_b.+0.windows` |
| 10 | 8 | `results/study.json#plan_b.+10.windows` |
| 20 | 10 | `results/study.json#plan_b.+20.windows` |
| 40 | 13 | `results/study.json#plan_b.+40.windows` |

For spot gas the first question is whether it is **new demand or replaces contract gas**:

| Share that replaces contract gas | Ships that fit | Source |
|---|---|---|
| none | 15 | `results/study.json#spot_gas.by_share_replacing_contract_gas.0%.ships` |
| 5 % | 2 | `results/study.json#spot_gas.by_share_replacing_contract_gas.5%.ships` |
| all | 0 | `results/study.json#spot_gas.by_share_replacing_contract_gas.100%.ships` |
| all, and two contract ships are dropped for it | 2 | `results/study.json#spot_gas.all_replacing_with_contract_ships_dropped.2.ships` |

The example commercial rule sells at most 6 spot cargoes a year, so with new demand the rule is reached before the
tanks are. Where the count drops to zero depends on an assumption: spot business may leave at most 20,000 m³ extra in
the tanks at year end.

## What changes the answer

Ships that fit when customers move 10 ship-days more than the least possible, under other assumptions:

| Change | Ships that fit | Source |
|---|---|---|
| none | 8 | `results/study.json#what_changes_the_answer.base.windows` |
| one of four tanks belongs to one customer | 5 | `results/study.json#what_changes_the_answer.one tank dedicated to one customer.windows` |
| send-out 5 % lower for 61 days | 5 | `results/study.json#what_changes_the_answer.send-out 5 % lower, days 150 to 210.windows` |
| send-out 10 % lower for 61 days | 4 | `results/study.json#what_changes_the_answer.send-out 10 % lower, days 150 to 210.windows` |
| tanks 60 % full on 1 January, not 45 % | 2 | `results/study.json#what_changes_the_answer.opening stock 60 %.windows` |
| no room kept for early, late or off-plan | 16 | `results/study.json#what_changes_the_answer.no safety margins.windows` |

With tanks 30 % full on 1 January, or a strategic reserve of 100,000 m³, there is no plan at all within a week's moves.

"Fit" means what the terminal can hold, not what somebody would buy. The counts for different kinds of business share
the same tanks and berths and must not be added.

## Are the bills right, and is what customers owe covered?

Two more questions from the same desk, for the same year. [results/billing.xlsx](results/billing.xlsx) answers both with
live formulas, and a Python module works everything out a second time.

**Bill check.** Every line of a made-up bill is worked out again from the ship's certificate, the bookings and the tariff.
Eight mistakes were planted. The largest: Cedar cancelled a slot in time but got no credit, USD 775,899.14. One cargo was
billed in cubic metres instead of MMBtu, the usual energy unit: USD 293,378.84 too little. At year end, after the minimum
bill, Cedar gets back USD 482,520.30, and Birch gets back 3,160 m³ of LNG that had been taken twice.

| Bill check | Number | Source |
|---|---|---|
| Lines on the bills | 467 | `results/billing.json#score.lines_on_the_bills` |
| Mistakes planted | 8 | `results/billing.json#score.planted` |
| found, with the right cause and amount | 8 | `results/billing.json#score.found_with_cause_and_amount` |
| Right lines questioned by mistake | 0 | `results/billing.json#score.right_lines_questioned` |
| Mistakes in the bills you would question if you only compared totals (1 % off) | 4 | `results/billing.json#simple_methods.totals_1_percent.mistakes_in_them` |
| Right lines questioned if the day a ship berths decided the month, not the day it finishes | 9 | `results/billing.json#simple_methods.by_berthing_day.right_lines_questioned` |

**Credit exposure.** At each month end: bills not paid yet plus services not billed yet, against the security held.

| Customer | Security, USD million | Most owed at a month end | First thing to do |
|---|---|---|---|
| Alder | parent guarantee, 8.50 | 7.87 on 30 April | nothing |
| Birch | letter of credit, 7.00, valid until 30 September | 6.06 on 31 May | 31 July: remind; a new one is due by 31 August |
| Cedar | cash deposit, 4.50 | 4.84 on 31 August | 31 August: ask for more within 14 days |
| Dogwood | letter of credit, 3.50 | 4.32 on 31 July | 31 July: notice for the unpaid May bill, and ask for more |

**The largest gap is Birch.** Its letter of credit runs out on 30 September and no new one is on file, so the
USD 5.84 million it owes on 31 October has no cover at all. Cedar is short by 0.34 million on 31 August, Dogwood by up to
0.82 million from 31 July to 30 September.

**What is assumed:** all prices, bills, payments and securities are made up. The kinds of charges and the deadlines follow
public terminal documents, clause by clause with links in [docs/billing.md](docs/billing.md); where a clause says less or
something else, the table there says so. The same author made the bills and the check, so this shows that the check does
what it says, not how often real bills are wrong.

## How it works

1. **Checker** ([checker.py](src/lngadp/checker.py)): one function per rule, hour by hour. Tanks, berths, customer
   accounts and borrowing, ships per month, contract slots, send-out. It also draws the highest and lowest stock if
   ships are a day early or late and send-out is 10 % off for two weeks.
2. **Planner** ([planner.py](src/lngadp/planner.py)): integer programming. Plan A moves customers as little as possible,
   small contracts first. Plan B spends a set number of extra ship-days on room for spot business. Every plan goes
   back through the checker.
3. **Change requests** ([changes.py](src/lngadp/changes.py)): starts from today's real stock, locks this month and the
   next, and separates new problems from old ones.

All inputs are in [data/assumptions.csv](data/assumptions.csv), each with its source or the word "assumption".

## How it was checked

- On 8 small cases the planner's answer equals the best of all 625 plans, tried one by one.
- Physical stock and the sum of the customer accounts agree in every hour.
- The workbook was recalculated in WPS Spreadsheets; all 4,665 formula cells show the value the program works out.
- 20 mistakes were planted one at a time, such as swapping early and late or ignoring a tank outage. The tests notice
  every one. The same was done with 25 mistakes in the board and its data; all were noticed.
- The board: one change of date by keyboard alone and one by touch at 375 pixels are tested in a browser. Lighthouse
  gives 100 for accessibility and 99 for performance (phone setting, page served from the same computer).
- Bills: a second script, which shares no code with the check, works out the same 468 right lines. Each kind of mistake was
  also planted alone on every line it can change: 1,299 single mistakes, all found with the right cause. Another
  1,872 small ones are questioned too: a wrong rate or unit next to a right amount, and one cent too much or too little.
- After recalculation in WPS Spreadsheets, all 12,487 formula cells of the bill workbook show the value of the Python
  module. They still do after 45 yellow cells were changed in a copy, among them bills, bookings and expiry dates.
- 30 mistakes in the bill check and the credit table themselves were planted too; the tests notice every one.
- The solver may run out of time on a slow computer. That is now an error; it used to be read as
  "not possible" or "no plan".

## Limits

- The board changes one ship at a time and always starts from the same plan.
- "Not possible" means: with the other ships of the customer who asks left where they are. In 125 of the 128 cases that
  customer would pass its own borrowing limit, which nobody else's move can change.
- Exposure is looked at on month ends only; between two of them it can be higher. No tax, no interest on late payment.
- One ship size, two equal berths, no weather, no gas quality, no hourly nominations.
- Rules marked "assumption" are mine. A real terminal's contracts would replace them.
- Plan A moves 39 ship-days because the made-up requests clash often. Real requests may clash less.

## Run it

```bash
python -m pip install -e ".[dev]"
python -m pytest -q               # tests, about a minute
python -m lngadp check            # re-check every stored plan and figure
python -m lngadp                  # recompute the study, about 80 seconds; a busy computer may stop with an error
python tools/mutation_check.py    # plant 20 mistakes, about 2 minutes
python tools/mutation_check_billing.py        # plant 30 mistakes in the bill check, about two minutes

python tools/make_bills.py        # make the records and the bills again, with the eight mistakes
python -m lngadp bills            # check them; writes results/billing.json
python -m lngadp.billing_book     # write the bill workbook; then tools/recalculate.ps1, then the same command with "clean"
python tools/changed_copy.py      # the same for the copy with changed cells

python tools/build_web_data.py    # all answers for the board; took 74 minutes on a busy laptop, can be stopped
cd web && npm ci && npm run dev   # the board on this computer (Node 24)
npm test && npm run build && npm run e2e
cd .. && python tools/check_web.py            # page against planner, 100 random changes
python tools/mutation_check_web.py            # plant 25 mistakes in the board
```

Code: MIT licence.

## 中文摘要

1. 虚构的液化天然气接收站：客户想改船期，工具回答哪天行、哪天不行、卡在哪条规则、还要谁同意。
2. 网页船期板：拖动、按左右键或在手机上选日期，马上看到泊位、罐存和答案。
3. 67 条船前后十天共 1,318 个答案由 Python 事先算好，网页只查表；罐存曲线在网页里做加减法。
4. 随机抽 100 个改期，网页文字和 Python 重算结果全部一致；曲线最大相差 0.05 立方米。
5. 核对每月账单（故意放进 8 个错，全部找到，没有误报），并逐月比较客户欠款和担保；价格和账单都是编的。
6. 码头、客户、船期和储罐全部虚构；标了 assumption 的规则是作者自己定的。
