// What the clinic page works out from a patient's readings: the same views as the iPhone's HTML report
// (ios/TremorTrack/HTMLReport.swift), computed in the browser. Refused readings are counted, never treated as zero.
import type { DoctorReading, Emergency } from '../api'
import { SHORT_REASONS } from '../reasons'

export type Range = '24h' | '7d' | '30d' | 'all'
export const RANGES: { id: Range; label: string; ms: number }[] = [
  { id: '24h', label: '24 hours', ms: 864e5 },
  { id: '7d', label: '7 days', ms: 7 * 864e5 },
  { id: '30d', label: '30 days', ms: 30 * 864e5 },
  { id: 'all', label: 'All', ms: Infinity },
]

export const at = (r: { at: string }) => Date.parse(r.at)
export const scored = (r: DoctorReading) => r.result.status === 'ok' && r.result.tremor_score != null

export function inRange(rows: DoctorReading[], range: Range, now = Date.now()) {
  const ms = RANGES.find((r) => r.id === range)!.ms
  return rows.filter((r) => now - at(r) <= ms)
}

const median = (xs: number[]) => {
  if (!xs.length) return null
  const s = [...xs].sort((a, b) => a - b)
  return s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2
}
const mean = (xs: number[]) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null)

export function summary(rows: DoctorReading[]) {
  const ok = rows.filter(scored)
  const scores = ok.map((r) => r.result.tremor_score!)
  return {
    total: rows.length,
    scored: ok.length,
    median: median(scores),
    high: scores.length ? Math.max(...scores) : null,
    hz: median(ok.flatMap((r) => (r.result.dominant_hz ? [r.result.dominant_hz] : []))),
  }
}

/** Last `days` local days × 24 hours: the average score and how many scored readings. */
export function heatmap(rows: DoctorReading[], days = 14, now = new Date()) {
  const out: { label: string; cells: { avg: number | null; n: number }[] }[] = []
  for (let d = days - 1; d >= 0; d--) {
    const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() - d)
    const next = new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1)
    const sums = Array.from({ length: 24 }, () => ({ s: 0, n: 0 }))
    for (const r of rows) {
      const t = new Date(r.at)
      if (t >= day && t < next && scored(r)) { sums[t.getHours()].s += r.result.tremor_score!; sums[t.getHours()].n++ }
    }
    out.push({ label: day.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric' }), cells: sums.map((c) => ({ avg: c.n ? c.s / c.n : null, n: c.n })) })
  }
  return out
}

/** 0 → "0", 30 → "30 min", 90 → "1 h 30" */
const span = (m: number) => (m < 60 ? (m ? `${m} min` : '0') : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60}` : ''}`)

/** A reading counts as tremor when scored at 10 or more (the backend's floor, history.ABS_MIN_SCORE). */
export const TREMOR_FLOOR = 10
const isTremor = (r: DoctorReading) => scored(r) && r.result.tremor_score! >= TREMOR_FLOOR

/** For each half hour after a dose (up to 6 hours, every dose in the range): the share of readings that were tremor,
 *  and their average score. A rising share means the dose is wearing off. */
export function afterDose(rows: DoctorReading[], doses: number[]) {
  const bins = Array.from({ length: 12 }, (_, i) => ({ from: i * 30, total: 0, scores: [] as number[] }))
  const sorted = [...doses].sort((a, b) => a - b)
  for (const r of rows) {
    const t = at(r)
    const dose = sorted.filter((d) => d <= t).at(-1)  // the most recent dose before this reading
    if (dose == null) continue
    const minutes = (t - dose) / 6e4
    if (minutes >= 360) continue
    const b = bins[Math.floor(minutes / 30)]
    b.total++
    if (isTremor(r)) b.scores.push(r.result.tremor_score!)
  }
  const overall = bins.reduce((n, b) => n + b.scores.length, 0) / Math.max(1, bins.reduce((n, b) => n + b.total, 0))
  return bins.map((b) => {
    const share = b.total ? (100 * b.scores.length) / b.total : null
    const avg = mean(b.scores)
    return { label: `${span(b.from)}–${span(b.from + 30)}`,
      value: share, note: b.total ? `${b.total} readings${avg != null ? `, avg ${avg.toFixed(0)}` : ''}` : undefined,
      hot: share != null && share > 100 * overall + 10 }
  })
}

/** Why readings were not scored, most common first. */
export function refusals(rows: DoctorReading[]) {
  const counts = new Map<string, number>()
  for (const r of rows) if (r.result.status !== 'ok') counts.set(r.result.reason ?? 'unknown', (counts.get(r.result.reason ?? 'unknown') ?? 0) + 1)
  return [...counts.entries()].sort((a, b) => b[1] - a[1]).map(([reason, n]) => ({ label: SHORT_REASONS[reason] ?? reason, value: n }))
}

export function outcome(e: Emergency) {
  switch (e.state) {
    case 'open': return 'Open now'
    case 'false_alarm': return e.resolved_by === 'patient' ? `False alarm, said the patient${e.reason ? `: ${e.reason}` : ''}` : `False alarm${e.note ? `: ${e.note}` : ''}`
    case 'confirmed': return `Tremor confirmed by the guardian${e.note ? `: ${e.note}` : ''}`
    default: return 'Ended by itself after 10 quiet minutes'
  }
}

export function csv(rows: DoctorReading[]) {
  const head = 'time,source,status,reason,tremor_score,band_low,band_high,dominant_hz,activity'
  const cell = (v: unknown) => (v == null ? '' : String(v).includes(',') ? `"${v}"` : String(v))
  return [head, ...rows.map((r) => [r.at, r.source, r.result.status, r.result.reason, r.result.tremor_score, r.result.band_low,
    r.result.band_high, r.result.dominant_hz, r.result.activity].map(cell).join(','))].join('\n')
}
