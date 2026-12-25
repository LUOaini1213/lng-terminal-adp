import type { Change } from './board'

export interface History {
  now: Change | null
  past: (Change | null)[]
}

export type Action = { type: 'move'; ship: string; day: number; planned: number } | { type: 'undo' } | { type: 'reset' }

export const START: History = { now: null, past: [] }

const same = (a: Change | null, b: Change | null) => a?.ship === b?.ship && a?.day === b?.day

/** Moving a second ship replaces the first change. Reset is a step too, so it can be undone. */
export function history(h: History, a: Action): History {
  if (a.type === 'undo') return h.past.length ? { now: h.past.at(-1)!, past: h.past.slice(0, -1) } : h
  const next = a.type === 'reset' || a.day === a.planned ? null : { ship: a.ship, day: a.day }
  return same(next, h.now) ? h : { now: next, past: [...h.past, h.now] }
}
