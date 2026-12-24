// Data from the Python planner, and the only arithmetic the page does itself: volumes in, volumes out.

export type Status = 'free' | 'consent' | 'no'

export interface Reason {
  rule: string
  day: number
  text: string
  ships?: string[]
}

export interface Answer {
  status: Status
  reasons?: Reason[]
  others?: { ship: string; from: number; to: number }[]
  /** The planner had a way, but the checker did not accept it. */
  unproven?: boolean
}

export interface Ship {
  id: string
  customer: string
  day: number
  volume: number
}

export interface Lines<T> {
  plan: T
  high: T
  low: T
}

export interface Board {
  year: number
  days: number
  today: number
  firstFree: number
  lastDay: number
  span: number
  flex: number
  berths: number
  arriveHour: number
  stayHours: number
  marginHours: number
  firstGasHour: number
  unloadPerHour: number
  top: number
  bottom: number
  withoutShips: Lines<number[]>
  customers: string[]
  ships: Ship[]
  rules: Record<string, { title: string; limit: string; source: string }>
  answers: Record<string, Record<string, Answer>>
}

/** One ship on another day. The board never holds more than one. */
export interface Change {
  ship: string
  day: number
}

export async function loadBoard(url: string): Promise<Board> {
  const reply = await fetch(url)
  if (!reply.ok) throw new Error(`The server answered ${reply.status}.`)
  const data = (await reply.json()) as Partial<Board>
  if (!Array.isArray(data.ships) || !data.answers || !data.withoutShips) throw new Error('The file is not complete.')
  return data as Board
}

export const isLocked = (b: Board, s: Ship) => s.day < b.firstFree

/** First and last day a ship can be tried on. */
export function range(b: Board, s: Ship): [number, number] {
  return isLocked(b, s) ? [s.day, s.day] : [Math.max(b.firstFree, s.day - b.span), Math.min(b.lastDay, s.day + b.span)]
}

/** Looked up, never worked out here. The planned day itself has no entry: nothing changes. */
export function answerFor(b: Board, s: Ship, day: number): Answer {
  if (day === s.day) return { status: 'free' }
  const a = b.answers[s.id]?.[day]
  if (!a) throw new Error(`No stored answer for ${s.id} on day ${day}`)
  return a
}

export const dayOf = (s: Ship, c: Change | null) => (c?.ship === s.id ? c.day : s.day)

/** Gas in the tanks at the end of every hour: on plan, and the highest and lowest it could get. */
export function curves(b: Board, change: Change | null): Lines<Float64Array> {
  const line = (without: number[], shift: number) => {
    const hours = b.days * 24
    const flow = new Float64Array(hours)
    for (const s of b.ships) {
      const day = dayOf(s, change)
      let hour = day * 24 + b.firstGasHour + (day < b.today ? 0 : shift)
      for (let left = s.volume; left > 0; left -= b.unloadPerHour, hour++)
        if (hour < hours) flow[Math.max(hour, 0)]! += Math.min(left, b.unloadPerHour)
    }
    const out = new Float64Array(hours)
    for (let h = 0, landed = 0; h < hours; h++) {
      landed += flow[h]!
      const d = Math.floor(h / 24)
      const part = ((h % 24) + 1) / 24
      out[h] = without[d]! + (without[d + 1]! - without[d]!) * part + landed
    }
    return out
  }
  return {
    plan: line(b.withoutShips.plan, 0),
    high: line(b.withoutShips.high, -b.marginHours),
    low: line(b.withoutShips.low, b.marginHours),
  }
}

export interface Room {
  room: number
  day: number
}

/** Least room left in the year, with early and late ships and off-plan send-out counted in. */
export function leastRoom(b: Board, c: Lines<Float64Array>): { top: Room; bottom: Room } {
  const least = (gap: (h: number) => number): Room => {
    let at = 0
    for (let h = 1; h < b.days * 24; h++) if (gap(h) < gap(at)) at = h
    return { room: Math.round(gap(at)), day: Math.floor(at / 24) }
  }
  return { top: least((h) => b.top - c.high[h]!), bottom: least((h) => c.low[h]! - b.bottom) }
}

/**
 * Which row each ship is drawn in: 0 and 1 are berths, 2 means none is free. The planner only counts berths.
 * Taken in order of arrival, a ship finds a free berth whenever no more than two are alongside at once.
 */
export function rows(b: Board, change: Change | null): Record<string, number> {
  const place = (days: Map<string, number>, usual?: Record<string, number>) => {
    const until = Array<number>(b.berths).fill(-Infinity)
    const out: Record<string, number> = {}
    for (const [id, day] of [...days].sort((x, y) => x[1] - y[1] || (x[0] < y[0] ? -1 : 1))) {
      const start = day * 24
      const free = until.map((u) => u <= start)
      const kept = usual?.[id]
      const row = kept !== undefined && free[kept] ? kept : free.indexOf(true)
      out[id] = row < 0 ? b.berths : row
      if (row >= 0) until[row] = start + b.stayHours
    }
    return out
  }
  const usual = place(new Map(b.ships.map((s) => [s.id, s.day])))
  return change ? place(new Map(b.ships.map((s) => [s.id, dayOf(s, change)])), usual) : usual
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const dateOf = (year: number, day: number) => new Date(Date.UTC(year, 0, 1 + day))

export const shortDate = (b: { year: number }, day: number) => {
  const d = dateOf(b.year, day)
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`
}
export const longDate = (b: { year: number }, day: number) => `${WEEKDAYS[weekday(b, day)]} ${shortDate(b, day)}`
export const weekday = (b: { year: number }, day: number) => dateOf(b.year, day).getUTCDay()
export const monthOf = (b: { year: number }, day: number) => dateOf(b.year, day).getUTCMonth()
export const monthStart = (b: { year: number }, month: number) => Math.round((Date.UTC(b.year, month, 1) - Date.UTC(b.year, 0, 1)) / 864e5)
export const monthName = (month: number) => MONTHS[month]!
export const cubic = (v: number) => `${Math.round(v).toLocaleString('en-US').replace('-', '−')} m³`

export const STATUS: Record<Status, { label: string; icon: string }> = {
  free: { label: 'Can be given', icon: '✓' },
  consent: { label: 'Needs consent', icon: '?' },
  no: { label: 'Not possible', icon: '✕' },
}
