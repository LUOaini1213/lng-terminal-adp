import { useEffect, useMemo, useReducer, useState } from 'react'
import { answerFor, curves, dayOf, loadBoard, monthName, monthOf, monthStart, range, shortDate, type Board, type Change } from './board'
import { history, START } from './history'
import { Berths } from './Berths'
import { Panel } from './Panel'
import { ShipList } from './ShipList'
import { TankChart } from './TankChart'
import { useNarrow } from './hooks'

const URL = './board.json'

export function App() {
  const [board, setBoard] = useState<Board | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let live = true
    loadBoard(URL).then(
      (b) => live && setBoard(b),
      (e: unknown) => live && setError(e instanceof Error ? e.message : String(e)),
    )
    return () => {
      live = false
    }
  }, [attempt])

  return (
    <main>
      <header className="top">
        <h1>LNG berth schedule</h1>
        <p>
          Move one ship to another day. See the berths, the gas in the tanks, and the rule that stands in the way.{' '}
          <strong>The terminal, its customers and all ships are fictional.</strong>
        </p>
      </header>
      {board ? (
        <Schedule board={board} />
      ) : error ? (
        <div className="notice" role="alert">
          <h2>The schedule could not be loaded</h2>
          <p>{error} Check the connection and try again.</p>
          <button
            type="button"
            className="button primary"
            onClick={() => {
              setError(null)
              setAttempt((n) => n + 1)
            }}
          >
            Try again
          </button>
        </div>
      ) : (
        <div className="notice" role="status">
          Loading the schedule…
        </div>
      )}
      <footer>
        <p>
          Answers come from a Python planner and were worked out in advance. Only the tank curve is worked out on this page.
          LNG is liquefied natural gas. <a href="https://github.com/LUOaini1213/lng-terminal-adp">Code, rules and checks</a>
        </p>
      </footer>
    </main>
  )
}

/** The weeks in view, moved just enough to show every day this ship can be tried on, and on the board also its neighbours. */
function windowFor(b: Board, from: number, length: number, ship: string | null): number {
  const s = b.ships.find((x) => x.id === ship)
  let start = from
  if (s) {
    const [first, last] = range(b, s)
    const before = length > 28 ? b.flex + 2 : 1
    if (first - before < start) start = first - before
    else if (last + before + 3 > start + length) start = last + before + 3 - length
  }
  return Math.max(0, Math.min(start, b.days - length))
}

export function Schedule({ board: b }: { board: Board }) {
  const narrow = useNarrow()
  const length = narrow ? 28 : 42
  const [{ now, past }, act] = useReducer(history, START)
  const [picked, setSelected] = useState<string | null>(null)
  const [drag, setDrag] = useState<Change | null>(null)
  const selected = drag?.ship ?? picked // the ship in hand shows its answer before it is let go
  const [month, setMonth] = useState(monthOf(b, b.firstFree))
  const [from, setFrom] = useState(b.firstFree)
  const [note, setNote] = useState('')

  const shown = drag ? (drag.day === b.ships.find((s) => s.id === drag.ship)!.day ? null : drag) : now
  const planned = useMemo(() => curves(b, null), [b])
  const moved = useMemo(() => (shown ? curves(b, shown) : planned), [b, shown?.ship, shown?.day, planned])
  const ship = b.ships.find((s) => s.id === selected) ?? null
  const changed = shown ? b.ships.find((s) => s.id === shown.ship)! : null
  const answer = changed && shown ? answerFor(b, changed, shown.day) : null
  const start = windowFor(b, from, length, null)

  const goTo = (m: number) => {
    setMonth(m)
    setFrom(monthStart(b, m))
  }
  const select = (id: string) => {
    const s = b.ships.find((x) => x.id === id)!
    setSelected(id)
    setMonth(monthOf(b, s.day))
    setFrom((f) => windowFor(b, narrow ? s.day - 14 : f, length, id))
  }
  const move = (id: string, day: number) => {
    const s = b.ships.find((x) => x.id === id)!
    const [first, last] = range(b, s)
    const to = Math.max(first, Math.min(last, day))
    select(id)
    setNote(now && now.ship !== id && to !== s.day ? `${now.ship} is back on its planned day. The board tries one ship at a time.` : '')
    act({ type: 'move', ship: id, day: to, planned: s.day })
  }
  const undo = () => {
    const back = past.at(-1)
    act({ type: 'undo' })
    if (back) select(back.ship)
    setNote(back ? `Undone. ${back.ship} is on ${shortDate(b, back.day)}.` : 'Undone. Every ship is on its planned day.')
  }
  const reset = () => {
    act({ type: 'reset' })
    setNote('Every ship is on its planned day.')
  }

  const today = (
    <p className="today">
      Seen on {shortDate(b, b.today)} {b.year}. Ships before {shortDate(b, b.firstFree)} are locked.
    </p>
  )
  const panel = (
    <Panel b={b} ship={ship} day={ship ? dayOf(ship, shown) : null} other={shown && shown.ship !== selected ? shown : null} before={planned} after={moved} onMove={move} />
  )
  const chart = <TankChart b={b} from={start} length={length} planned={planned} moved={moved} changed={shown !== null} />

  return (
    <>
      {narrow && today}
      <div className="tools">
        <div className="months" role="group" aria-label="Weeks in view">
          <button type="button" className="button" onClick={() => goTo(month - 1)} disabled={month === 0} aria-label="Month before">
            ‹
          </button>
          <select aria-label="Month" value={month} onChange={(e) => goTo(Number(e.target.value))}>
            {Array.from({ length: 12 }, (_, m) => (
              <option key={m} value={m}>
                {monthName(m)}
                {!narrow && ` ${b.year}`}
              </option>
            ))}
          </select>
          <button type="button" className="button" onClick={() => goTo(month + 1)} disabled={month === 11} aria-label="Month after">
            ›
          </button>
        </div>
        {!narrow && today}
        <div className="steps">
          <button type="button" className="button" onClick={undo} disabled={!past.length}>
            Undo
          </button>
          <button type="button" className="button" onClick={reset} disabled={!now}>
            Reset
          </button>
        </div>
      </div>
      <p className="note" role="status">
        {drag ? '' : note}
      </p>
      {narrow ? (
        <ShipList b={b} month={month} selected={selected} change={shown} onSelect={select}>
          {panel}
          {chart}
        </ShipList>
      ) : (
        <div className="desk">
          <div className="board">
            <Berths b={b} from={start} length={length} selected={selected} change={shown} answer={answer} onSelect={select} onMove={move} onDrag={setDrag} />
            {chart}
          </div>
          <aside aria-label="Chosen ship">{panel}</aside>
        </div>
      )}
    </>
  )
}
