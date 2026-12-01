// The interactive time chart, like the exported HTML report's: zoom with the scroll wheel or a pinch (or drag
// across a stretch), move with a sideways swipe, the arrow keys or the buttons, double-click to fit, hover for
// values. Draws the score as a line with its likely range shaded, the usual level dashed, doses as labelled lines and
// emergencies shaded. A header gives the visible stretch: period, readings, average, lowest, highest, doses.
import { useEffect, useMemo, useRef, useState } from 'react'
import { useWidth } from './useWidth'

export type ZoomPoint = { t: number; y: number; lo?: number | null; hi?: number | null; hz?: number | null }

const M = { l: 44, r: 14, t: 26, b: 44 }
const GAP_MS = 30 * 60e3  // the line breaks across a gap longer than this (watch off)
const MIN_SPAN = 2 * 60e3
const STEPS = [60e3, 5 * 60e3, 15 * 60e3, 30 * 60e3, 3600e3, 2 * 3600e3, 3 * 3600e3, 6 * 3600e3, 12 * 3600e3, 864e5, 2 * 864e5, 7 * 864e5]

function ticks(from: number, to: number, want: number) {
  const step = STEPS.find((s) => (to - from) / s <= want) ?? STEPS[STEPS.length - 1]
  const offset = new Date(from).getTimezoneOffset() * 60e3  // align to local midnight, not UTC
  const out: number[] = []
  for (let t = Math.ceil((from - offset) / step) * step + offset; t <= to; t += step) out.push(t)
  return { out, step }
}

function label(t: number, step: number) {
  const d = new Date(t)
  const midnight = d.getHours() === 0 && d.getMinutes() === 0
  if (step >= 864e5) return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
  const clock = d.toLocaleTimeString(undefined, { hour: 'numeric', ...(step < 3600e3 ? { minute: '2-digit' } : {}) })
  return midnight ? [clock, d.toLocaleDateString(undefined, { day: 'numeric', month: 'numeric', year: '2-digit' })] : clock
}

const fmtRange = (a: number, b: number) => {
  const o: Intl.DateTimeFormatOptions = { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }
  return `${new Date(a).toLocaleString(undefined, o)} – ${new Date(b).toLocaleString(undefined, o)}`
}
const fmtSpan = (ms: number) => (ms < 3600e3 ? `${Math.round(ms / 60e3)} min` : ms < 2 * 864e5 ? `${(ms / 3600e3).toFixed(1)} hours` : `${(ms / 864e5).toFixed(1)} days`)

export default function ZoomChart({ points, from, to, yMax, yTicks, unit, usual, doses = [], spans = [], line = true, height = 300, empty }: {
  points: ZoomPoint[]; from: number; to: number; yMax: number; yTicks: number[]; unit: string; usual?: number | null
  doses?: number[]; spans?: [number, number][]; line?: boolean; height?: number; empty: string
}) {
  const [ref, width] = useWidth(900)
  const svg = useRef<SVGSVGElement>(null)
  const [view, setView] = useState<[number, number]>([from, to])
  const [hover, setHover] = useState<ZoomPoint | null>(null)
  const [drag, setDrag] = useState<[number, number] | null>(null)
  // A new range from the range buttons resets the view.
  const [range, setRange] = useState<[number, number]>([from, to])
  if (range[0] !== from || range[1] !== to) { setRange([from, to]); setView([from, to]) }

  const [v0, v1] = view
  const plotW = Math.max(1, width - M.l - M.r)
  const x = (t: number) => M.l + ((t - v0) / (v1 - v0)) * plotW
  const tAt = (px: number) => v0 + ((px - M.l) / plotW) * (v1 - v0)
  const y = (v: number) => M.t + (1 - Math.max(0, Math.min(v, yMax)) / yMax) * (height - M.t - M.b)

  const fit = () => {
    if (!points.length) return setView([from, to])
    const a = points[0].t, b = points[points.length - 1].t
    const pad = Math.max(60e3, (b - a) * 0.03)
    setView([a - pad, b + pad])
  }
  const zoom = (factor: number, at = (v0 + v1) / 2) => {
    const span = Math.max(MIN_SPAN, (v1 - v0) * factor)
    const left = (at - v0) / (v1 - v0)
    setView([at - span * left, at + span * (1 - left)])
  }
  const pan = (fraction: number) => { const d = (v1 - v0) * fraction; setView([v0 + d, v1 + d]) }

  // Wheel and trackpad: pinch (ctrl) or vertical scroll zooms at the cursor, a sideways swipe moves.
  useEffect(() => {
    const el = svg.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      const box = el.getBoundingClientRect()
      const at = v0 + ((e.clientX - box.left - M.l) / plotW) * (v1 - v0)
      if (Math.abs(e.deltaX) > Math.abs(e.deltaY) && !e.ctrlKey) {
        const d = (e.deltaX / plotW) * (v1 - v0)
        setView([v0 + d, v1 + d])
      } else {
        const factor = Math.exp(e.deltaY * (e.ctrlKey ? 0.01 : 0.002))
        const span = Math.max(MIN_SPAN, (v1 - v0) * factor)
        const left = (at - v0) / (v1 - v0)
        setView([at - span * left, at + span * (1 - left)])
      }
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [v0, v1, plotW])

  const visible = useMemo(() => points.filter((p) => p.t >= v0 && p.t <= v1), [points, v0, v1])
  const stats = useMemo(() => {
    const ys = visible.map((p) => p.y)
    return ys.length ? { n: ys.length, avg: ys.reduce((a, b) => a + b, 0) / ys.length, lo: Math.min(...ys), hi: Math.max(...ys) } : null
  }, [visible])
  const visibleDoses = doses.filter((d) => d >= v0 && d <= v1)
  // Draw a little beyond the edges so lines run off the plot instead of stopping short.
  const drawn = useMemo(() => {
    const i0 = points.findIndex((p) => p.t >= v0)
    const lo = i0 < 0 ? points.length : Math.max(0, i0 - 1)
    let hi = points.findIndex((p) => p.t > v1)
    hi = hi < 0 ? points.length : Math.min(points.length, hi + 1)
    return points.slice(lo, hi)
  }, [points, v0, v1])
  const segments = useMemo(() => {
    const out: ZoomPoint[][] = []
    for (const p of drawn) {
      const s = out[out.length - 1]
      if (s && p.t - s[s.length - 1].t <= GAP_MS) s.push(p)
      else out.push([p])
    }
    return out
  }, [drawn])
  const { out: xt, step } = ticks(v0, v1, Math.max(3, Math.floor(plotW / 90)))

  if (!points.length) return <div ref={ref} className="clinic-chart"><p className="muted empty-state">{empty}</p></div>

  const px = (e: React.MouseEvent) => e.clientX - e.currentTarget.getBoundingClientRect().left
  return (
    <div ref={ref} className="clinic-chart zoom-chart" tabIndex={0} aria-label={`${unit} over time. Use + and − to zoom, arrows to move, 0 to fit.`}
      onKeyDown={(e) => {
        if (e.key === '+' || e.key === '=') zoom(0.6)
        else if (e.key === '-') zoom(1 / 0.6)
        else if (e.key === 'ArrowLeft') pan(-0.25)
        else if (e.key === 'ArrowRight') pan(0.25)
        else if (e.key === '0') fit()
        else return
        e.preventDefault()
      }}>
      <div className="zoom-head">
        <span><b>{fmtRange(v0, v1)}</b> ({fmtSpan(v1 - v0)})
          {stats ? <> · {stats.n} readings · average <b>{stats.avg.toFixed(1)}</b> · lowest {stats.lo.toFixed(1)} · highest {stats.hi.toFixed(stats.hi >= 20 ? 0 : 1)}</> : ' · no readings here'}
          {doses.length > 0 && ` · ${visibleDoses.length} dose${visibleDoses.length === 1 ? '' : 's'}`}</span>
        <span className="zoom-tools">
          <button className="quiet" onClick={() => pan(-0.25)} aria-label="Move earlier">←</button>
          <button className="quiet" onClick={() => zoom(1 / 0.6)} aria-label="Zoom out">−</button>
          <button className="quiet" onClick={() => zoom(0.6)} aria-label="Zoom in">+</button>
          <button className="quiet" onClick={() => pan(0.25)} aria-label="Move later">→</button>
          <button className="quiet" onClick={fit}>Fit</button>
        </span>
      </div>
      <svg ref={svg} width={width} height={height} className="zoom-svg" role="img"
        onDoubleClick={fit}
        onMouseDown={(e) => { const p = px(e); if (p > M.l) setDrag([p, p]) }}
        onMouseMove={(e) => {
          const p = px(e)
          if (drag) { setDrag([drag[0], p]); return }
          const t = tAt(p)
          let best: ZoomPoint | null = null
          for (const q of visible) if (!best || Math.abs(q.t - t) < Math.abs(best.t - t)) best = q
          setHover(best && Math.abs(x(best.t) - p) < 40 ? best : null)
        }}
        onMouseUp={() => {
          if (drag && Math.abs(drag[1] - drag[0]) > 8) {
            const [a, b] = [tAt(Math.min(...drag)), tAt(Math.max(...drag))]
            if (b - a >= MIN_SPAN) setView([a, b])
          }
          setDrag(null)
        }}
        onMouseLeave={() => { setHover(null); setDrag(null) }}>
        <defs><clipPath id={`plot-${unit}`}><rect x={M.l} y={0} width={plotW} height={height - M.b + 1} /></clipPath></defs>
        {yTicks.map((v) => (
          <g key={v}>
            <line x1={M.l} x2={width - M.r} y1={y(v)} y2={y(v)} className="grid" />
            <text x={M.l - 8} y={y(v) + 4} textAnchor="end" className="axis">{v}</text>
          </g>
        ))}
        {xt.map((t) => {
          const l = label(t, step)
          return (
            <g key={t}>
              <line x1={x(t)} x2={x(t)} y1={M.t} y2={height - M.b} className="grid" />
              <text x={x(t)} y={height - M.b + 17} textAnchor="middle" className="axis">{Array.isArray(l) ? l[0] : l}</text>
              {Array.isArray(l) && <text x={x(t)} y={height - M.b + 33} textAnchor="middle" className="axis">{l[1]}</text>}
            </g>
          )
        })}
        <g clipPath={`url(#plot-${unit})`}>
          {spans.map(([a, b], i) => (
            <rect key={i} x={x(a)} y={M.t} width={Math.max(3, x(b) - x(a))} height={height - M.t - M.b} className="span-emergency" />
          ))}
          {usual != null && <line x1={M.l} x2={width - M.r} y1={y(usual)} y2={y(usual)} className="usual" />}
          {segments.map((s, i) => s.some((p) => p.lo != null) && (
            <polygon key={`band${i}`} className="band-area"
              points={[...s.map((p) => `${x(p.t)},${y(p.hi ?? p.y)}`), ...s.slice().reverse().map((p) => `${x(p.t)},${y(p.lo ?? p.y)}`)].join(' ')} />
          ))}
          {line ? segments.map((s, i) => s.length > 1
            ? <polyline key={i} className="trace score" fill="none" points={s.map((p) => `${x(p.t).toFixed(1)},${y(p.y).toFixed(1)}`).join(' ')} />
            : <circle key={i} cx={x(s[0].t)} cy={y(s[0].y)} r={2.5} className="pt" />)
            : drawn.map((p) => <circle key={p.t} cx={x(p.t)} cy={y(p.y)} r={2.4} className="pt" />)}
          {visibleDoses.map((d, i) => {
            // Label a dose only with room for it; zooming in brings the labels back.
            const room = i === 0 || x(d) - x(visibleDoses[i - 1]) > 44
            return (
              <g key={d}>
                <line x1={x(d)} x2={x(d)} y1={M.t} y2={height - M.b} className={visibleDoses.length > 8 ? 'dose-line faint' : 'dose-line'} />
                {room && (x(d) - M.l > 36
                  ? <text x={x(d) - 4} y={M.t + 12} textAnchor="end" className="dose-label">Dose</text>
                  : <text x={x(d) + 4} y={M.t + 12} className="dose-label">Dose</text>)}
              </g>
            )
          })}
          {drag && <rect x={Math.min(...drag)} y={M.t} width={Math.abs(drag[1] - drag[0])} height={height - M.t - M.b} className="drag-box" />}
        </g>
        {hover && !drag && (() => {
          const hx = x(hover.t)
          const left = hx > width - 230
          const lines = [new Date(hover.t).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', second: '2-digit' }),
            `${hover.y.toFixed(1)} ${unit}${hover.lo != null && hover.hi != null ? ` (likely ${hover.lo.toFixed(0)}–${hover.hi.toFixed(0)})` : ''}`,
            ...(hover.hz ? [`${hover.hz.toFixed(1)} Hz`] : [])]
          return (
            <g pointerEvents="none">
              <line x1={hx} x2={hx} y1={M.t} y2={height - M.b} className="cursor" />
              <circle cx={hx} cy={y(hover.y)} r={4.5} className="pt hover" />
              <rect x={left ? hx - 212 : hx + 10} y={M.t + 4} width={202} height={14 + lines.length * 16} rx={6} className="tip-box" />
              {lines.map((l, i) => <text key={i} x={(left ? hx - 202 : hx + 20)} y={M.t + 22 + i * 16} className={i ? 'tip' : 'tip strong'}>{l}</text>)}
            </g>
          )
        })()}
      </svg>
      <p className="muted small">Zoom: scroll or pinch on the chart, drag across a stretch, or use + and −. Move: swipe sideways, ← and →.
        Double-click fits the readings. {usual != null ? 'Dashed: the usual level. ' : ''}{doses.length ? 'Purple: doses. ' : ''}{spans.length ? 'Red: emergencies.' : ''}</p>
    </div>
  )
}
