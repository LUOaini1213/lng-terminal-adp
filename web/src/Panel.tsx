import { answerFor, cubic, isLocked, leastRoom, longDate, range, shortDate, STATUS, type Board, type Change, type Lines, type Ship } from './board'

interface Props {
  b: Board
  ship: Ship | null
  day: number | null
  /** A different ship that is being tried at the moment. */
  other: Change | null
  before: Lines<Float64Array>
  after: Lines<Float64Array>
  onMove: (ship: string, day: number) => void
}

export function Panel({ b, ship, day, other, before, after, onMove }: Props) {
  if (!ship || day === null)
    return (
      <div className="panel empty">
        <h2>No ship chosen</h2>
        <p>Choose a ship on the board. Then drag it, or press the left and right arrow keys, one day at a time.</p>
      </div>
    )
  if (isLocked(b, ship))
    return (
      <div className="panel">
        <h2>
          {ship.id} <small>{ship.customer}</small>
        </h2>
        <p className="answer locked">Locked on {longDate(b, ship.day)}</p>
        <p>Ships in this month and the next one no longer move. The first day that is free is {shortDate(b, b.firstFree)}.</p>
      </div>
    )
  const a = answerFor(b, ship, day)
  const [first, last] = range(b, ship)
  const planned = day === ship.day
  const owner = (id: string) => b.ships.find((s) => s.id === id)!.customer
  const [was, is] = [leastRoom(b, before), leastRoom(b, after)]
  return (
    <div className="panel">
      <h2>
        {ship.id} <small>{ship.customer}</small>
      </h2>
      <p className="plan">Planned for {longDate(b, ship.day)}</p>
      <label>
        New day
        <select value={day} onChange={(e) => onMove(ship.id, Number(e.target.value))}>
          {Array.from({ length: last - first + 1 }, (_, i) => first + i).map((d) => (
            <option key={d} value={d}>
              {longDate(b, d)}: {d === ship.day ? 'planned day' : STATUS[answerFor(b, ship, d).status].label.toLowerCase()}
            </option>
          ))}
        </select>
      </label>
      <div aria-live="polite">
        {planned ? (
          <p className="answer planned">On its planned day</p>
        ) : (
          <p className={`answer ${a.status}`} data-testid="answer">
            <i aria-hidden="true">{STATUS[a.status].icon}</i> {STATUS[a.status].label}
          </p>
        )}
        {a.status === 'consent' && (
          <>
            <h3>It works if</h3>
            <ul data-testid="others">
              {a.others!.map((o) => (
                <li key={o.ship}>
                  {owner(o.ship)} agrees to move {o.ship} from {shortDate(b, o.from)} to {shortDate(b, o.to)}
                </li>
              ))}
            </ul>
            <p className="fine">No other way moves ships by fewer days. Another may do it with the same number.</p>
          </>
        )}
        {a.status === 'no' && (
          <p>
            {a.unproven ? 'No way was found' : 'There is no way'}, even if ships of other customers moved by up to {b.flex} days. The
            other ships of {ship.customer} stay on their planned days.
          </p>
        )}
        {a.reasons && (
          <>
            <h3>{a.status === 'no' ? 'What stands in the way' : a.others!.length > 1 ? 'Without those moves' : 'Without that move'}</h3>
            <ul className="reasons" data-testid="reasons">
              {a.reasons.map((r) => (
                <li key={r.rule}>
                  <p>{r.text}</p>
                  <details>
                    <summary>Rule: {b.rules[r.rule]!.title}</summary>
                    Limit: {b.rules[r.rule]!.limit}. Source: {b.rules[r.rule]!.source}.
                  </details>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
      {other && (
        <p className="aside">
          {other.ship} is being tried on {shortDate(b, other.day)}. Moving {ship.id} puts it back.
        </p>
      )}
      <h3>Least room in the tanks this year</h3>
      <table>
        <thead>
          <tr>
            <th scope="col">
              <span className="unseen">Where</span>
            </th>
            <th scope="col">Plan</th>
            <th scope="col">Now</th>
          </tr>
        </thead>
        <tbody>
          {(['top', 'bottom'] as const).map((k) => (
            <tr key={k}>
              <th scope="row">{k === 'top' ? 'Below highest level' : 'Above lowest level'}</th>
              {[was[k], is[k]].map((r, i) => (
                <td key={i} className={r.room < 0 ? 'over' : ''}>
                  {cubic(r.room)}
                  <small>{shortDate(b, r.day)}</small>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="fine">Ships a day early or late and off-plan send-out are counted in. Below zero, a limit would be passed.</p>
    </div>
  )
}
