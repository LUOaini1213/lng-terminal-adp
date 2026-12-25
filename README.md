# lng-terminal-adp

**A second check before an LNG (liquefied natural gas) terminal says yes.** A customer wants another arrival day, or a spot ship asks for
room. This tool says which days work, which rule blocks the others, and who else would have to agree.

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
- The solver may run out of time on a slow computer. That is now an error; it used to be read as
  "not possible" or "no plan".

## Limits

- The board changes one ship at a time and always starts from the same plan.
- "Not possible" means: with the other ships of the customer who asks left where they are. In 125 of the 128 cases that
  customer would pass its own borrowing limit, which nobody else's move can change.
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
5. 码头、客户、船期和储罐全部虚构；标了 assumption 的规则是作者自己定的。
