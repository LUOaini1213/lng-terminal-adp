import type { ReactNode } from 'react'
import { dayOf, isLocked, longDate, monthName, monthOf, type Board, type Change } from './board'

interface Props {
  b: Board
  month: number
  selected: string | null
  change: Change | null
  onSelect: (ship: string) => void
  children: ReactNode
}

/** For phones: the ships planned in one month. The chosen one opens in place. */
export function ShipList({ b, month, selected, change, onSelect, children }: Props) {
  const ships = b.ships.filter((s) => monthOf(b, s.day) === month)
  if (!ships.length) return <p className="notice">No ship is planned in {monthName(month)}.</p>
  return (
    <ul className="list" aria-label={`Ships planned in ${monthName(month)}`}>
      {ships.map((s) => {
        const day = dayOf(s, change)
        return (
          <li key={s.id}>
            <button type="button" aria-expanded={s.id === selected} onClick={() => onSelect(s.id)}>
              <b>{s.id}</b> {s.customer}
              <span>
                {isLocked(b, s) ? 'Locked · ' : day !== s.day ? 'Moved · ' : ''}
                {longDate(b, day)}
              </span>
            </button>
            {s.id === selected && children}
          </li>
        )
      })}
    </ul>
  )
}
