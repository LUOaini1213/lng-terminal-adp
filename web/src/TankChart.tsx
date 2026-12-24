import { useId, useState, type PointerEvent } from 'react'
import { cubic, longDate, shortDate, weekday, type Board, type Lines } from './board'
import { useWidth } from './hooks'

interface Props {
  b: Board
  from: number
  length: number
  planned: Lines<Float64Array>
  moved: Lines<Float64Array>
  changed: boolean
}

const H = 268
const PAD = { top: 22, bottom: 26 }
const MAX = 800_000

/** Gas in the tanks, hour by hour, between the two limits. */
export function TankChart({ b, from, length, planned, moved, changed }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>(700)
  const [hover, setHover] = useState<number | null>(null)
  const clip = useId()
  const hours = Array.from({ length: length * 24 }, (_, i) => from * 24 + i)
  const x = (h: number) => ((h + 1 - from * 24) / (length * 24)) * width
  const y = (v: number) => PAD.top + (1 - v / MAX) * (H - PAD.top - PAD.bottom)
  const path = (line: Float64Array, order = hours) => order.map((h) => `${x(h).toFixed(1)},${y(line[h]!).toFixed(1)}`).join('L')
  const band = `M${path(moved.high)}L${path(moved.low, [...hours].reverse())}Z`
  const days = Array.from({ length }, (_, i) => from + i).filter((d) => weekday(b, d) === 1)
  const low = hours.reduce((a, h) => (moved.low[h]! < moved.low[a]! ? h : a))
  const high = hours.reduce((a, h) => (moved.high[h]! > moved.high[a]! ? h : a))
  const left = x(low) > width / 2 // the name of the lowest level keeps clear of the lowest point
  const point = (e: PointerEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect()
    const h = from * 24 + Math.floor(((e.clientX - box.left) / box.width) * length * 24)
    setHover(Math.max(from * 24, Math.min(from * 24 + length * 24 - 1, h)))
  }
  const alt =
    `Gas in the tanks from ${shortDate(b, from)} to ${shortDate(b, from + length - 1)}. ` +
    `With ships early or late it stays between ${cubic(moved.low[low]!)} on ${shortDate(b, Math.floor(low / 24))} ` +
    `and ${cubic(moved.high[high]!)} on ${shortDate(b, Math.floor(high / 24))}. ` +
    `The limits are ${cubic(b.bottom)} and ${cubic(b.top)}.`
  return (
    <figure className="tank">
      <figcaption>
        <span>
          <b>Gas in the tanks</b>, thousand m³
        </span>
        <span className="keys">
          <span>
            <i className="line" /> On plan
          </span>
          <span>
            <i className="fill" /> Ships early or late, send-out off plan
          </span>
          {changed && (
            <span>
              <i className="dash" /> Before this change
            </span>
          )}
        </span>
      </figcaption>
      <div className="axis" aria-hidden="true">
        {[0, 200, 400, 600, 800].map((v) => (
          <span key={v} style={{ top: y(v * 1000) }}>
            {v}
          </span>
        ))}
      </div>
      <div className="plot" ref={ref}>
        <svg width="100%" height={H} viewBox={`0 0 ${width} ${H}`} role="img" aria-label={alt} onPointerMove={point} onPointerLeave={() => setHover(null)}>
          <defs>
            <clipPath id={clip}>
              <rect x="0" y="0" width={width} height={y(b.top)} />
              <rect x="0" y={y(b.bottom)} width={width} height={H} />
            </clipPath>
          </defs>
          {[0, 200, 400, 600, 800].map((v) => (
            <line key={v} className="grid" x1="0" x2={width} y1={y(v * 1000)} y2={y(v * 1000)} />
          ))}
          {days.map((d) => (
            <g key={d}>
              <line className="grid" x1={x(d * 24 - 1)} x2={x(d * 24 - 1)} y1={PAD.top} y2={H - PAD.bottom} />
              {d <= from + length - 3 && (width > 500 || (d - from) % 14 < 7) && (
                <text className="tick" x={x(d * 24 - 1)} y={H - 8}>
                  {shortDate(b, d)}
                </text>
              )}
            </g>
          ))}
          <path className="band" d={band} />
          <path className="band over" d={band} clipPath={`url(#${clip})`} />
          {changed && <path className="before" d={`M${path(planned.plan)}`} />}
          <path className="stock" d={`M${path(moved.plan)}`} />
          <line className="limit" x1="0" x2={width} y1={y(b.top)} y2={y(b.top)} />
          <line className="limit" x1="0" x2={width} y1={y(b.bottom)} y2={y(b.bottom)} />
          <text className="limit-name" x={width - 4} y={y(b.top) + 15}>
            Highest level {cubic(b.top)}
          </text>
          <text className={`limit-name ${left ? 'left' : ''}`} x={left ? 4 : width - 4} y={y(b.bottom) - 5}>
            Lowest level {cubic(b.bottom)}
          </text>
          {hover !== null && <line className="cross" x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={H - PAD.bottom} />}
        </svg>
        {hover !== null && (
          <div className="tip" style={x(hover) > width / 2 ? { right: width - x(hover) + 10 } : { left: x(hover) + 10 }}>
            <b>
              {longDate(b, Math.floor((hover + 1) / 24))}, {String((hover + 1) % 24).padStart(2, '0')}:00
            </b>
            <span>Highest {cubic(moved.high[hover]!)}</span>
            <span>On plan {cubic(moved.plan[hover]!)}</span>
            <span>Lowest {cubic(moved.low[hover]!)}</span>
          </div>
        )}
      </div>
    </figure>
  )
}
