// node scripts/curves.ts board.json changes.json out.bin
// For every change: the three tank lines of the whole year as the page works them out, as 64-bit numbers.
import { readFileSync, writeFileSync } from 'node:fs'
import { curves, type Board, type Change } from '../src/board.ts'

const [board, changes, out] = process.argv.slice(2) as [string, string, string]
const b = JSON.parse(readFileSync(board, 'utf8')) as Board
const lines = (JSON.parse(readFileSync(changes, 'utf8')) as Change[]).flatMap((c) => {
  const { plan, high, low } = curves(b, c)
  return [plan, high, low].map((l) => Buffer.from(l.buffer))
})
writeFileSync(out, Buffer.concat(lines))
