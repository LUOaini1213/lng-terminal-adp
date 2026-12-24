# Design of the web board

Written and committed before the answers were computed and before the page was built. Only 18 answers, for three ships,
had been tried by then, to see how long the work would take. (This sentence was added later.)

## Who it is for and what it answers

The person who keeps the ship schedule of an LNG (liquefied natural gas) terminal. A customer asks for another day.
Two questions, in this order:

1. Can this ship have that day: yes, only if another customer agrees, or no?
2. If not a plain yes: which rule is in the way, on which day, and who else would have to move?

The terminal, the customers and the ships are fictional. The page says so at the top.

## What is shown

- The starting point is plan A of `results/study.json`, seen on 1 January 2027. Ships in January and February are locked.
- Every other ship can be tried on each day from ten days earlier to ten days later, inside the year.
- One ship at a time. Trying a second ship puts the first one back. Every step can be undone.
- Above: the ships at the two berths. Below: gas in the tanks, the two limits, and the band that early or late ships
  and off-plan send-out could cause.

## Where each number comes from

| Shown | Worked out by | Why |
|---|---|---|
| Yes, needs consent, or no; the rule; who must move | the Python planner, in advance, stored in one file | It solves an integer program each time. A second version in the browser could disagree with the first. |
| The tank curve and the band | the browser | It is only adding and taking away volumes. |
| Which of the two berths a ship is drawn in | the browser | Drawing only. The planner counts berths, it does not name them. |

## How it is judged

Fixed now, before any result is known.

1. **Same answers.** 100 ship-and-day pairs are drawn with seed 20261224. Python works each one out again from
   scratch. The text on the page must be identical: answer, rules, ships to move. Pass: 100 of 100.
2. **Same curve.** For the same 100 changes, every hour of the year and all three lines (on plan, highest, lowest):
   browser against `checker.py`. Pass: largest gap below 1 m³.
3. **Every "no" has a rule.** Pass: no stored "no" without at least one named rule.
4. **No guess from a slow computer.** The solver may stop when its time is up. Such an answer is an error, not a "no".
   Pass: every stored answer was solved to the end.
5. **Keyboard only.** One change of date from page load to answer, no mouse. Same at 375 pixels wide by touch.
6. **Lighthouse** accessibility score of at least 95. The performance score is reported as it is.

It has failed if 1, 2, 3 or 4 fails. Then the page is not published.

## A simple method to compare with

A person without the tool would look only at the limits themselves: is a berth free, are the tanks inside their
limits? That ignores early and late ships. For every stored answer the simple method says yes if no limit is
broken on plan. Reported: how often it says yes where the planner says that somebody else must agree, or no.

## Left out on purpose

Prices, weather, spot ships, several changes at once, saving, sign-in.
