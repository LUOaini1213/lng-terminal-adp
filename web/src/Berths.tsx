import { useRef, type CSSProperties, type KeyboardEvent, type PointerEvent } from 'react'
import { answerFor, dayOf, isLocked, longDate, range, rows, shortDate, STATUS, weekday, type Answer, type Board, type Change, type Ship } from './board'

interface Props {
  b: Board
  from: number
  length: number
  selected: string | null
  change: Change | null
  answer: Answer | null
  onSelect: (ship: string) => void
  onMove: (ship: string, day: number) => void
  onDrag: (c: Change | null) => void
}

/** Ships at the berths, one row per berth, and below them the answer for every day of the chosen ship. */
export function Berths({ b, from, length, selected, change, answer, onSelect, onMove, onDrag }: Props) {
  const area = useRef<HTMLDivElement>(null)
  const grip = useRef<{ x: number; day: number; moved: boolean } | null>(null)
  const row = rows(b, change)
  const at = (day: number): CSSProperties => ({ left: `${((day - from) / length) * 100}%` })
  const bar = (day: number): CSSProperties => ({ ...at(day + b.arriveHour / 24), width: `${(b.stayHours / 24 / length) * 100}%` })
  const inView = (day: number) => day + b.arriveHour / 24 >= from && day + (b.arriveHour + b.stayHours) / 24 <= from + length
  const chosen = b.ships.find((s) => s.id === selected) ?? null
  const clash = new Set(answer?.reasons?.flatMap((r) => r.ships ?? []))
  const days = Array.from({ length }, (_, i) => from + i)

  const dayUnder = (e: PointerEvent, s: Ship) => {
    const g = grip.current!
    const step = area.current!.getBoundingClientRect().width / length
    const [first, last] = range(b, s)
    return Math.max(first, Math.min(last, g.day + Math.round((e.clientX - g.x) / step)))
  }
  const press = (e: PointerEvent<HTMLButtonElement>, s: Ship) => {
    if (e.button !== 0 || isLocked(b, s)) return
    e.currentTarget.setPointerCapture(e.pointerId)
    grip.current = { x: e.clientX, day: dayOf(s, change), moved: false }
  }
  const pull = (e: PointerEvent<HTMLButtonElement>, s: Ship) => {
    const g = grip.current
    if (!g || (!g.moved && Math.abs(e.clientX - g.x) < 4)) return
    g.moved = true
    onDrag({ ship: s.id, day: dayUnder(e, s) })
  }
  const release = (e: PointerEvent<HTMLButtonElement>, s: Ship) => {
    if (grip.current?.moved) onMove(s.id, dayUnder(e, s))
    grip.current = null
    onDrag(null)
  }
  const cancel = () => {
    grip.current = null
    onDrag(null)
  }
  const keys = (e: KeyboardEvent, s: Ship) => {
    if (e.key === 'Escape') return cancel()
    const [first, last] = range(b, s)
    const day = dayOf(s, change)
    const to = { ArrowLeft: day - 1, ArrowDown: day - 1, ArrowRight: day + 1, ArrowUp: day + 1, Home: first, End: last }[e.key]
    if (to === undefined) return
    e.preventDefault()
    if (isLocked(b, s)) onSelect(s.id)
    else onMove(s.id, to)
  }

  return (
    <section aria-label="Berths" className="berths">
      <div className="scale" aria-hidden="true">
        {days.filter((d) => weekday(b, d) === 1 && d <= from + length - 3).map((d) => (
          <span key={d} style={at(d)}>
            {shortDate(b, d)}
          </span>
        ))}
      </div>
      <div className="labels" aria-hidden="true">
        <span>Berth 1</span>
        <span>Berth 2</span>
        <span className="quiet">No berth</span>
        <span>{chosen ? `Days for ${chosen.id}` : 'Days'}</span>
      </div>
      <div className="lanes" ref={area}>
        {days.filter((d) => weekday(b, d) === 1).map((d) => (
          <i key={d} className="week" style={at(d)} />
        ))}
        {[0, 1, 2].map((r) => (
          <i key={r} className={`lane r${r}`} />
        ))}
        {change && inView(b.ships.find((s) => s.id === change.ship)!.day) && (
          <i className={`ghost r${rows(b, null)[change.ship]}`} style={bar(b.ships.find((s) => s.id === change.ship)!.day)} />
        )}
        {answer?.others?.filter((o) => inView(o.to)).map((o) => (
          <span key={o.ship} className={`ask r${row[o.ship]}`} style={bar(o.to)} aria-hidden="true">
            {Math.abs(o.to - o.from) * 24 >= b.stayHours && o.ship}
          </span>
        ))}
        {b.ships.map((s) => {
          const day = dayOf(s, change)
          if (!inView(day)) return null
          const [first, last] = range(b, s)
          const locked = isLocked(b, s)
          return (
            <button
              key={s.id}
              type="button"
              role="slider"
              className={['ship', `r${row[s.id]}`, locked && 'locked', s.id === selected && 'chosen', clash.has(s.id) && 'clash'].filter(Boolean).join(' ')}
              style={bar(day)}
              aria-label={`Ship ${s.id}, ${s.customer}`}
              aria-valuemin={first}
              aria-valuemax={last}
              aria-valuenow={day}
              aria-valuetext={`${longDate(b, day)}${locked ? ', locked' : day === s.day ? ', planned day' : ''}`}
              aria-disabled={locked}
              onClick={() => onSelect(s.id)}
              onKeyDown={(e) => keys(e, s)}
              onPointerDown={(e) => press(e, s)}
              onPointerMove={(e) => pull(e, s)}
              onPointerUp={(e) => release(e, s)}
              onPointerCancel={cancel}
            >
              {s.id}
            </button>
          )
        })}
        {chosen && !isLocked(b, chosen) ? (
          days
            .filter((d) => d >= range(b, chosen)[0] && d <= range(b, chosen)[1])
            .map((d) => {
              const { status } = answerFor(b, chosen, d)
              return (
                <span
                  key={d}
                  className={`day ${status} ${d === dayOf(chosen, change) ? 'on' : ''}`}
                  style={{ ...at(d), width: `${100 / length}%` }}
                  title={`${longDate(b, d)}: ${d === chosen.day ? 'planned day' : STATUS[status].label.toLowerCase()}`}
                  aria-hidden="true"
                >
                  {d === chosen.day ? '•' : STATUS[status].icon}
                </span>
              )
            })
        ) : (
          <span className="hint">{chosen ? `${chosen.id} is locked.` : 'Choose a ship to see which days it can have.'}</span>
        )}
      </div>
      <ul className="key" aria-label="Signs">
        {(['free', 'consent', 'no'] as const).map((s) => (
          <li key={s}>
            <i className={`sign ${s}`}>{STATUS[s].icon}</i> {STATUS[s].label}
          </li>
        ))}
        <li>
          <i className="sign planned" /> Planned day
        </li>
        <li>
          <i className="sign asked" /> Other ship, on its new day
        </li>
        <li>
          <i className="sign wants" /> Ships that want the same berth
        </li>
        <li>{b.customers.map((c) => `${c[0]} ${c}`).join(' · ')}</li>
      </ul>
    </section>
  )
}
