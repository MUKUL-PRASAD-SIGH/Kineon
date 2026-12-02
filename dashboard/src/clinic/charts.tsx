// Small SVG charts for the clinic page, drawn by hand like Chart.tsx (no chart library).
import { useWidth } from './useWidth'

const M = { l: 38, r: 12, t: 10, b: 24 }

/** Day (rows) × hour (columns), darker for a higher average. */
export function Heatmap({ rows }: { rows: { label: string; cells: { avg: number | null; n: number }[] }[] }) {
  const max = Math.max(1, ...rows.flatMap((r) => r.cells.map((c) => c.avg ?? 0)))
  return (
    <div className="heatmap" role="table" aria-label="Average tremor score by day and hour">
      <div className="heat-row heat-head" role="row">
        <span />
        {Array.from({ length: 24 }, (_, h) => <span key={h} role="columnheader">{h % 6 === 0 ? `${h}h` : ''}</span>)}
      </div>
      {rows.map((r) => (
        <div className="heat-row" role="row" key={r.label}>
          <span role="rowheader">{r.label}</span>
          {r.cells.map((c, h) => (
            <span key={h} role="cell" className="heat-cell"
              title={c.n ? `${r.label} ${h}:00 · average ${c.avg?.toFixed(1) ?? '–'} · ${c.n} readings` : `${r.label} ${h}:00 · no scored readings`}
              style={{ background: c.avg == null ? 'var(--empty)' : `rgba(91, 66, 182, ${0.12 + 0.88 * (c.avg / max)})` }} />
          ))}
        </div>
      ))}
    </div>
  )
}

/** Horizontal bars, e.g. the average score in each half hour after a dose. */
export function Bars({ items, unit, digits = 1 }: {
  items: { label: string; value: number | null; note?: string; hot?: boolean }[]; unit: string; digits?: number
}) {
  const max = Math.max(1, ...items.map((i) => i.value ?? 0))
  return (
    <div className="bars">
      {items.map((i) => (
        <div className="bar-row" key={i.label}>
          <span className="bar-label">{i.label}</span>
          <span className="bar-track">
            {i.value != null && <span className={i.hot ? 'bar-fill hot' : 'bar-fill'} style={{ width: `${(i.value / max) * 100}%` }} />}
          </span>
          <span className="bar-value">{i.value == null ? '–' : `${i.value.toFixed(digits)}${unit}`}{i.note ? ` · ${i.note}` : ''}</span>
        </div>
      ))}
    </div>
  )
}

/** Three traces over a few seconds, each centred on its own mean. */
export function Waveform({ series, rate, unit, height = 180 }: {
  series: { name: string; values: number[]; className: string }[]; rate: number; unit: string; height?: number
}) {
  const [ref, width] = useWidth()
  const n = Math.max(1, ...series.map((s) => s.values.length))
  const centred = series.map((s) => {
    const mean = s.values.reduce((a, b) => a + b, 0) / Math.max(1, s.values.length)
    return { ...s, values: s.values.map((v) => v - mean) }
  })
  const peak = Math.max(1e-6, ...centred.flatMap((s) => s.values.map(Math.abs)))
  const x = (i: number) => M.l + (i / (n - 1 || 1)) * (width - M.l - M.r)
  const y = (v: number) => M.t + (0.5 - v / (2 * peak)) * (height - M.t - M.b)
  const seconds = n / rate
  return (
    <div ref={ref} className="clinic-chart">
      <svg width={width} height={height} role="img" aria-label={`Raw signal in ${unit}`}>
        <line x1={M.l} x2={width - M.r} y1={y(0)} y2={y(0)} className="grid" />
        <text x={M.l - 6} y={y(peak) + 4} textAnchor="end" className="axis">{peak.toFixed(peak < 0.1 ? 3 : 2)}</text>
        <text x={M.l - 6} y={y(-peak) + 4} textAnchor="end" className="axis">-{peak.toFixed(peak < 0.1 ? 3 : 2)}</text>
        {Array.from({ length: Math.floor(seconds) + 1 }, (_, s) => (
          <text key={s} x={x(s * rate)} y={height - 6} textAnchor="middle" className="axis">{s}s</text>
        ))}
        {centred.map((s) => (
          <polyline key={s.name} className={`trace ${s.className}`} fill="none"
            points={s.values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ')} />
        ))}
      </svg>
      <div className="legend">{series.map((s) => <span key={s.name} className={`key ${s.className}`}>{s.name}</span>)}<span>{unit}, each axis centred</span></div>
    </div>
  )
}

/** Power against frequency, the 3–12 Hz tremor band shaded and the peak marked. */
export function Spectrum({ points, height = 180 }: { points: [number, number][]; height?: number }) {
  const [ref, width] = useWidth()
  const fMax = 25
  const pMax = Math.max(1e-9, ...points.map((p) => p[1]))
  const x = (f: number) => M.l + (f / fMax) * (width - M.l - M.r)
  const y = (p: number) => M.t + (1 - p / pMax) * (height - M.t - M.b)
  const band = points.filter(([f]) => f >= 3 && f < 12)
  const peak = band.reduce<[number, number] | null>((b, p) => (!b || p[1] > b[1] ? p : b), null)
  return (
    <div ref={ref} className="clinic-chart">
      <svg width={width} height={height} role="img" aria-label="Frequency spectrum">
        <rect x={x(3)} y={M.t} width={x(12) - x(3)} height={height - M.t - M.b} className="span-band" />
        {[0, 3, 6, 9, 12, 15, 20, 25].map((f) => <text key={f} x={x(f)} y={height - 6} textAnchor="middle" className="axis">{f}</text>)}
        <polyline className="trace spectrum" fill="none" points={points.map(([f, p]) => `${x(f).toFixed(1)},${y(p).toFixed(1)}`).join(' ')} />
        {peak && (
          <g>
            <circle cx={x(peak[0])} cy={y(peak[1])} r={4} className="pt hot" />
            <text x={Math.min(x(peak[0]) + 8, width - 200)} y={y(peak[1]) + 4} className="tip">strongest in band: {peak[0].toFixed(2)} Hz</text>
          </g>
        )}
      </svg>
      <div className="legend"><span className="key band">Tremor band 3–12 Hz</span><span>Hz</span></div>
    </div>
  )
}

/** Tremor minutes per day as bars, possible tremor stacked in grey above, and an optional change date. */
export function DayBars({ days, change, height = 200 }: {
  days: { date: string; tremor_minutes: number; possible_minutes: number; worn_minutes: number }[]; change: string | null; height?: number
}) {
  const [ref, width] = useWidth()
  const max = Math.max(1, ...days.map((d) => d.tremor_minutes + d.possible_minutes))
  const plotW = width - M.l - M.r
  const bw = plotW / Math.max(1, days.length)
  const y = (v: number) => M.t + (1 - v / max) * (height - M.t - M.b)
  const every = Math.ceil(days.length / Math.max(2, Math.floor(plotW / 70)))
  const ci = change ? days.findIndex((d) => d.date === change) : -1
  return (
    <div ref={ref} className="clinic-chart">
      <svg width={width} height={height} role="img" aria-label="Tremor minutes per day">
        {[0, 0.5, 1].map((f) => (
          <g key={f}>
            <line x1={M.l} x2={width - M.r} y1={y(max * f)} y2={y(max * f)} className="grid" />
            <text x={M.l - 6} y={y(max * f) + 4} textAnchor="end" className="axis">{Math.round(max * f)}</text>
          </g>
        ))}
        {days.map((d, i) => {
          const x = M.l + i * bw + bw * 0.15
          return (
            <g key={d.date}>
              <title>{`${d.date}: ${Math.round(d.tremor_minutes)} min tremor, ${Math.round(d.possible_minutes)} min possible, ${Math.round(d.worn_minutes)} min worn`}</title>
              <rect x={x} width={bw * 0.7} y={y(d.tremor_minutes)} height={y(0) - y(d.tremor_minutes)} className="day-bar" />
              <rect x={x} width={bw * 0.7} y={y(d.tremor_minutes + d.possible_minutes)} height={y(0) - y(d.possible_minutes)} className="day-bar possible" />
              {d.worn_minutes === 0 && <text x={x + bw * 0.35} y={y(0) - 4} textAnchor="middle" className="axis">–</text>}
              {i % every === 0 && <text x={x + bw * 0.35} y={height - 6} textAnchor="middle" className="axis">
                {new Date(`${d.date}T12:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}</text>}
            </g>
          )
        })}
        {ci >= 0 && <g>
          <line x1={M.l + ci * bw} x2={M.l + ci * bw} y1={M.t} y2={height - M.b} className="dose-line" strokeDasharray="5 4" />
          <text x={M.l + ci * bw + 4} y={M.t + 10} className="dose-label">change</text>
        </g>}
      </svg>
    </div>
  )
}
