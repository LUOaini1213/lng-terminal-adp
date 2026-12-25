import { afterEach, expect, test, vi } from 'vitest'
import { answerFor, curves, isLocked, leastRoom, loadBoard, longDate, monthOf, monthStart, range, rows, shortDate } from '../src/board'
import { history, START } from '../src/history'
import { smallBoard } from './fixture'

const b = smallBoard()
const ship = (id: string) => b.ships.find((s) => s.id === id)!
afterEach(() => vi.unstubAllGlobals())

test('gas arrives hour by hour from the sixteenth hour of the day, the last hour with what is left', () => {
  const { plan } = curves(b, null)
  expect([15, 16, 17, 18, 19].map((h) => plan[4 * 24 + h])).toEqual([100000, 110000, 120000, 125000, 125000])
  expect(plan.at(-1)).toBe(100000 + 5 * 25000)
})

test('between two days the line without ships is straight', () => {
  const plan = Array.from({ length: 61 }, (_, d) => 240000 - 2400 * d)
  const c = curves({ ...b, ships: [], withoutShips: { ...b.withoutShips, plan } }, null)
  expect(c.plan[0]).toBeCloseTo(239900)
  expect(c.plan[23]).toBeCloseTo(237600)
  expect(c.plan[24 * 10 + 11]).toBeCloseTo(240000 - 2400 * 10.5)
})

test('highest: ships a day early; lowest: ships a day late; ships already in do not move', () => {
  const { high, low } = curves(b, null)
  expect([15, 16].map((h) => high[3 * 24 + h])).toEqual([110000, 120000])
  expect([15, 16].map((h) => low[5 * 24 + h])).toEqual([90000, 100000])
  const later = curves({ ...b, today: 10 }, null)
  expect(later.high[3 * 24 + 16]).toBe(110000)
  expect(later.low[4 * 24 + 16]).toBe(100000)
  expect(later.high[19 * 24 + 16]).toBe(110000 + 25000 + 10000)
})

test('gas of a ship that could come before the first hour is not lost', () => {
  const first = { ...b, ships: [{ ...ship('A01'), day: 0 }] }
  expect(curves(first, null).high[0]).toBe(110000 + 25000)
})

test('a change moves one ship and nothing else', () => {
  const [was, is] = [curves(b, null).plan, curves(b, { ship: 'C01', day: 27 }).plan]
  const gap = was.map((v, h) => is[h]! - v)
  expect(gap[27 * 24 + 15]).toBe(0)
  expect(gap[27 * 24 + 18]).toBe(25000)
  expect(gap[30 * 24 + 15]).toBe(25000)
  expect(gap[30 * 24 + 18]).toBe(0)
})

test('least room counts early and late ships', () => {
  expect(leastRoom(b, curves(b, null))).toEqual({ top: { room: 300000 - 235000, day: 53 }, bottom: { room: 89000, day: 0 } })
})

test('a third ship at once has no berth; a ship may come the hour another leaves', () => {
  expect(rows(b, null)).toEqual({ A01: 0, A02: 0, B01: 1, C01: 0, A03: 0 })
  expect(rows(b, { ship: 'C01', day: 22 }).C01).toBe(2)
  const exact = { ...b, stayHours: 48 }
  expect(rows(exact, { ship: 'C01', day: 22 })).toMatchObject({ A02: 0, B01: 1, C01: 0 })
})

test('ships stay in their usual berth when it is free', () => {
  expect(rows(b, { ship: 'A02', day: 11 })).toMatchObject({ A02: 0, B01: 1 })
})

test('days a ship can be tried on end at the locked months and at the end of the year', () => {
  expect(range(b, ship('A02'))).toEqual([10, 30])
  expect(range(b, { ...ship('A02'), day: 15 })).toEqual([10, 25])
  expect(range(b, ship('A03'))).toEqual([44, 57])
  expect(isLocked(b, ship('A01')) && !isLocked(b, ship('A02'))).toBe(true)
  expect(range(b, ship('A01'))).toEqual([4, 4])
})

test('answers are looked up; a missing one is an error, not a yes', () => {
  expect(answerFor(b, ship('C01'), 22).status).toBe('consent')
  expect(answerFor(b, ship('C01'), 30).status).toBe('free')
  expect(() => answerFor(b, ship('C01'), 45)).toThrow('No stored answer')
})

test('dates', () => {
  expect(longDate(b, 0)).toBe('Fri 1 Jan')
  expect(shortDate(b, 211)).toBe('31 Jul')
  expect([monthStart(b, 2), monthOf(b, 58), monthOf(b, 59)]).toEqual([59, 1, 2])
})

test('one ship at a time, and every step can be undone', () => {
  const move = (ship: string, day: number, planned: number) => ({ type: 'move', ship, day, planned }) as const
  let h = history(START, move('A', 5, 4))
  h = history(h, move('A', 5, 4)) // no step without a change
  h = history(h, move('B', 9, 7))
  expect(h).toEqual({ now: { ship: 'B', day: 9 }, past: [null, { ship: 'A', day: 5 }] })
  h = history(h, { type: 'reset' })
  expect(h.now).toBeNull()
  h = history(h, { type: 'undo' })
  expect(h.now).toEqual({ ship: 'B', day: 9 })
  h = history(history(h, { type: 'undo' }), { type: 'undo' })
  expect(history(h, { type: 'undo' })).toEqual(START)
  expect(history(history(START, move('A', 5, 4)), move('A', 4, 4)).now).toBeNull()
})

test('a bad reply is an error', async () => {
  vi.stubGlobal('fetch', async () => new Response('', { status: 404 }))
  await expect(loadBoard('x')).rejects.toThrow('404')
  vi.stubGlobal('fetch', async () => Response.json({ ships: [] }))
  await expect(loadBoard('x')).rejects.toThrow('not complete')
  vi.stubGlobal('fetch', async () => Response.json(b))
  expect((await loadBoard('x')).ships).toHaveLength(5)
})
