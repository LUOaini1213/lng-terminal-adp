import type { Answer, Board } from '../src/board'

const flat = (v: number, days: number) => Array<number>(days + 1).fill(v)

/** Three customers, 60 days, numbers that can be worked out by hand. Every answer not listed is "free". */
export function smallBoard(): Board {
  const ships = [
    { id: 'A01', customer: 'Ash', day: 4, volume: 25000 },
    { id: 'A02', customer: 'Ash', day: 20, volume: 25000 },
    { id: 'B01', customer: 'Beech', day: 21, volume: 25000 },
    { id: 'C01', customer: 'Cherry', day: 30, volume: 25000 },
    { id: 'A03', customer: 'Ash', day: 54, volume: 25000 },
  ]
  const answers: Record<string, Record<string, Answer>> = {}
  for (const s of ships.slice(1))
    answers[s.id] = Object.fromEntries(
      Array.from({ length: 21 }, (_, i) => s.day - 10 + i).filter((d) => d >= 10 && d <= 57 && d !== s.day).map((d) => [d, { status: 'free' }]),
    )
  answers.C01![22] = {
    status: 'consent',
    reasons: [{ rule: 'berth', day: 22, text: 'A02, B01 and C01 would need three berths at once on 23 Jan; there are two.', ships: ['A02', 'B01', 'C01'] }],
    others: [{ ship: 'B01', from: 21, to: 18 }],
  }
  answers.C01![29] = { status: 'no', reasons: [{ rule: 'tank bottom', day: 29, text: 'The tanks would fall below their lowest level.' }] }
  answers.C01![28] = { ...answers.C01![29]!, unproven: true }
  return {
    year: 2027, days: 60, today: 0, firstFree: 10, lastDay: 57, span: 10, flex: 7,
    berths: 2, arriveHour: 6, stayHours: 55, marginHours: 24, firstGasHour: 16, unloadPerHour: 10000,
    top: 300000, bottom: 1000,
    withoutShips: { plan: flat(100000, 60), high: flat(110000, 60), low: flat(90000, 60) },
    customers: ['Ash', 'Beech', 'Cherry'], ships, answers,
    rules: {
      berth: { title: 'Two berths', limit: '2 ships at a time', source: 'assumption' },
      'tank bottom': { title: 'Lowest tank level', limit: '1,000 m³', source: 'assumption' },
    },
  }
}
