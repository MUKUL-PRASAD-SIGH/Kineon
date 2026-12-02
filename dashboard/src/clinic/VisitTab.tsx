// The visit summary: what a neurologist reads before a visit, built by the backend (app/report/visit.py) so the
// screen and the exported files say the same. Caveats come first. Exports are signed; the page checks each one.
import { useEffect, useState } from 'react'
import { clinicApi, sha256Hex, verify, type VisitPeriod, type VisitSummary } from '../api'
import { Bars, DayBars } from './charts'

const pct = (x: number | null | undefined) => (x == null ? '–' : `${Math.round(100 * x)}%`)
const dur = (m: number | null | undefined) => {
  if (m == null) return '–'
  const r = Math.round(m)
  return r < 60 ? `${r} min` : `${Math.floor(r / 60)} h${r % 60 ? ` ${r % 60} min` : ''}`
}

type Signed = { name: string; digest: string; verified: boolean | null }

export default function VisitTab({ api, patientId, readingsCsv }: {
  api: ReturnType<typeof clinicApi>; patientId: string; readingsCsv: () => string
}) {
  const [days, setDays] = useState(28)
  const [change, setChange] = useState('')
  const [summary, setSummary] = useState<VisitSummary | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [signed, setSigned] = useState<Signed[]>([])
  const [checked, setChecked] = useState<string | null>(null)
  const [today] = useState(() => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10) })

  useEffect(() => {
    let live = true
    api.visitSummary(days, change || undefined)
      .then((s) => { if (live) { setSummary(s); setError(null) } })
      .catch((e: unknown) => { if (live) setError(e instanceof Error ? e.message : String(e)) })
    return () => { live = false }
  }, [api, days, change])

  const save = (blob: Blob, name: string) => {
    const url = URL.createObjectURL(blob)
    Object.assign(document.createElement('a'), { href: url, download: name }).click()
    URL.revokeObjectURL(url)
  }
  async function exportFile(format: 'pdf' | 'html' | 'csv') {
    setBusy(format)
    try {
      const f = await api.visitExport(format, days, change || undefined)
      save(f.blob, f.name)
      const entry: Signed = { name: f.name, digest: f.digest, verified: null }
      setSigned((s) => [entry, ...s].slice(0, 6))
      const v = await verify(f.digest).catch(() => null)
      setSigned((s) => s.map((x) => (x.digest === f.digest ? { ...x, verified: v?.valid ?? false } : x)))
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }
  async function checkFile(file: File) {
    const digest = await sha256Hex(await file.arrayBuffer())
    const v = await verify(digest).catch(() => null)
    setChecked(v?.valid ? `${file.name}: issued by Kineon${v.signed_at ? ` on ${new Date(v.signed_at).toLocaleString()}` : ''}, unchanged.`
      : `${file.name}: not issued by Kineon, or changed since. Do not rely on it.`)
  }

  const s = summary
  return (
    <div className="stack">
      <div className="row spread">
        <div className="row">
          <div className="segmented" role="group" aria-label="Period">
            {[14, 28, 90].map((d) => <button key={d} aria-pressed={days === d} onClick={() => setDays(d)}>Last {d} days</button>)}
          </div>
          <label className="change-date">Compare around a change on
            <input type="date" value={change} max={today} onChange={(e) => setChange(e.target.value)} />
          </label>
          {change && <button className="quiet" onClick={() => setChange('')}>Clear</button>}
        </div>
        {s && <span className="muted">{s.period.start} to {s.period.end} · {s.doses} doses logged</span>}
      </div>
      {error && <p role="alert" className="error">{error}</p>}
      {s && (
        <>
          <section className="surface caveat-card" aria-label="Read with care">
            <strong>Read with care.</strong> {s.caveats[1]} {s.caveats[2]}
            <details><summary>All notes on these numbers</summary><ul>{s.caveats.map((c) => <li key={c}>{c}</li>)}</ul></details>
          </section>
          <Kpis p={s.period} />
          {s.before && s.after && <Change s={s} />}
          <section className="surface">
            <div className="panel-heading"><h2>Tremor time per day</h2><span className="count-label">grey: possible tremor (model not sure), never added in</span></div>
            <DayBars days={s.days} change={s.change_date ?? null} />
          </section>
          <div className="grid-2">
            <section className="surface">
              <div className="panel-heading"><h2>By hour of day</h2><span className="count-label">share of judged time with tremor · hours with readings</span></div>
              <Bars items={s.by_hour.filter((b) => b.readings > 0).map((b) => ({ label: b.label, value: b.tremor_share == null ? null : 100 * b.tremor_share, note: `${b.readings}` }))} unit="%" digits={0} />
            </section>
            <section className="surface">
              <div className="panel-heading"><h2>After the most recent dose</h2><span className="count-label">{s.doses} doses</span></div>
              {s.doses ? <Bars items={s.after_dose.map((b) => ({ label: b.label, value: b.tremor_share == null ? null : 100 * b.tremor_share, note: `${b.readings}` }))} unit="%" digits={0} />
                : <p className="muted">No doses logged in this period.</p>}
            </section>
          </div>
          <section className="surface">
            <div className="panel-heading"><h2>Findings</h2><span className="count-label">observations from the numbers, never a diagnosis</span></div>
            <ul className="findings">{s.findings.map((f) => <li key={f}>{f}</li>)}</ul>
          </section>
          <section className="surface">
            <div className="panel-heading"><h2>Export</h2><span className="count-label">signed files can be checked any time</span></div>
            <div className="export-grid">
              <ExportButton title="Visit summary (PDF)" hint="One page for the patient's record. Signed." busy={busy === 'pdf'} onClick={() => void exportFile('pdf')} />
              <ExportButton title="Interactive report (HTML)" hint="Zoomable charts and every reading, opens in any browser. Signed." busy={busy === 'html'} onClick={() => void exportFile('html')} />
              <ExportButton title="Daily totals (CSV)" hint="One row a day, for a spreadsheet. Signed." busy={busy === 'csv'} onClick={() => void exportFile('csv')} />
              <ExportButton title="All readings (CSV)" hint="Every 10-second reading in the file. Not signed." busy={false}
                onClick={() => save(new Blob([readingsCsv()], { type: 'text/csv' }), `kineon-${patientId}-readings.csv`)} />
            </div>
            {signed.length > 0 && (
              <ul className="signed-list">
                {signed.map((f) => (
                  <li key={f.digest}><strong>{f.name}</strong> <code title={f.digest}>SHA-256 {f.digest.slice(0, 12)}…</code>{' '}
                    {f.verified == null ? <span className="muted">checking…</span>
                      : f.verified ? <span className="ok-text">✓ signature verified</span> : <span className="error">not verified</span>}</li>
                ))}
              </ul>
            )}
            <label className="check-file">Check a file someone sent you
              <input type="file" onChange={(e) => { const f = e.target.files?.[0]; if (f) void checkFile(f) }} />
            </label>
            {checked && <p className={checked.includes('unchanged') ? 'ok-text' : 'error'}>{checked}</p>}
          </section>
        </>
      )}
    </div>
  )
}

function Kpis({ p }: { p: VisitPeriod }) {
  const items: [string, string, string][] = [
    ['Tremor', pct(p.tremor_share), 'of judged time'],
    ['Tremor per day', dur(p.tremor_minutes_per_day), `+ ${dur(p.possible_minutes_per_day)} possible`],
    ['Watch worn', dur(p.worn_minutes_per_day), `a day, on ${p.days_with_readings} days`],
    ['Typical rhythm', p.median_hz != null ? `${p.median_hz.toFixed(1)} Hz` : '–', 'of tremor readings'],
    ['Emergencies', String(p.emergencies), `${p.false_alarms} false alarm${p.false_alarms === 1 ? '' : 's'}`],
  ]
  return (
    <div className="kpi-grid">
      {items.map(([label, value, note]) => (
        <div className="surface metric" key={label}><span>{label}</span><strong>{value}</strong><small>{note}</small></div>
      ))}
    </div>
  )
}

function Change({ s }: { s: VisitSummary }) {
  const c = s.change_in_tremor_share
  const rows: [string, VisitPeriod][] = [['Before', s.before!], ['After', s.after!]]
  return (
    <section className="surface">
      <div className="panel-heading">
        <h2>Before and after {s.change_date}</h2>
        {c != null && <span className={`status-chip ${c <= -0.15 ? 'alert-false_positive' : c >= 0.15 ? 'alert-open' : ''}`}>
          {Math.abs(c) < 0.15 ? 'Similar tremor time' : `${Math.abs(Math.round(100 * c))}% ${c < 0 ? 'less' : 'more'} tremor time`}</span>}
      </div>
      <table className="clinic-table">
        <thead><tr><th></th><th>Days with readings</th><th>Tremor share</th><th>Tremor per day</th><th>Possible per day</th><th>Hz</th><th>Emergencies</th></tr></thead>
        <tbody>{rows.map(([n, p]) => (
          <tr key={n}><td>{n} ({p.start} – {p.end})</td><td className="num">{p.days_with_readings}</td><td className="num">{pct(p.tremor_share)}</td>
            <td className="num">{dur(p.tremor_minutes_per_day)}</td><td className="num">{dur(p.possible_minutes_per_day)}</td>
            <td className="num">{p.median_hz?.toFixed(1) ?? '–'}</td><td className="num">{p.emergencies}</td></tr>
        ))}</tbody>
      </table>
      <p className="muted small">An observation: a change in tremor time after a date does not show that the change caused it.</p>
    </section>
  )
}

function ExportButton({ title, hint, busy, onClick }: { title: string; hint: string; busy: boolean; onClick: () => void }) {
  return (
    <button className="export-button" onClick={onClick} disabled={busy}>
      <strong>{busy ? 'Preparing…' : title}</strong><small>{hint}</small>
    </button>
  )
}
