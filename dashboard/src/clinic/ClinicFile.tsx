// One patient's file on the clinic page: Overview (live), Trends, Raw data and Record. New readings arrive every
// 5 s (only those after the last one); daily totals, alerts and doses every 30 s. Every view says what it shows and
// never turns a refused reading into a zero. Kineon tracks tremor; it never diagnoses.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  ApiError, clinicApi, type Alert, type Baseline, type DailySummary, type DoctorReading, type Emergency, type GuardianInfo,
  type MedicalRecord, type MonitorStatus, type RawWindow,
} from '../api'
import Records from '../Records'
import { REASONS, SHORT_REASONS } from '../reasons'
import { afterDose, at, csv, heatmap, inRange, outcome, RANGES, refusals, scored, summary, TREMOR_FLOOR, type Range } from './analysis'
import { Bars, Heatmap, Spectrum, Waveform } from './charts'
import VisitTab from './VisitTab'
import ZoomChart from './ZoomChart'

const LIVE_MS = 5000
const SLOW_MS = 30000
type Tab = 'overview' | 'visit' | 'trends' | 'raw' | 'record'

const time = (iso: string) => new Date(iso).toLocaleTimeString()
const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'medium' })
function ago(iso: string | undefined) {
  if (!iso) return 'no readings yet'
  const s = (Date.now() - Date.parse(iso)) / 1000
  if (s < 60) return `${Math.max(1, Math.round(s))} s ago`
  if (s < 5400) return `${Math.round(s / 60)} min ago`
  if (s < 172800) return `${Math.round(s / 3600)} h ago`
  return `${Math.round(s / 86400)} days ago`
}
const resultText = (r: DoctorReading['result']) =>
  r.status === 'ok' && r.tremor_score != null ? `${r.tremor_score.toFixed(1)}${r.dominant_hz ? ` · ${r.dominant_hz.toFixed(1)} Hz` : ''}`
    : `Not counted: ${SHORT_REASONS[r.reason ?? ''] ?? r.reason ?? 'unknown'}`

export default function ClinicFile({ patientId, token, onBack, onSignedOut }: {
  patientId: string; token: string; onBack: () => void; onSignedOut: () => void
}) {
  const api = useMemo(() => clinicApi(patientId, token), [patientId, token])
  const [tab, setTab] = useState<Tab>('overview')
  const [readings, setReadings] = useState<DoctorReading[]>([])
  const [fresh, setFresh] = useState<Set<number>>(new Set())
  const [status, setStatus] = useState<MonitorStatus | null>(null)
  const [emergencies, setEmergencies] = useState<Emergency[]>([])
  const [alerts, setAlerts] = useState<Alert[]>([])
  const [daily, setDaily] = useState<DailySummary | null>(null)
  const [baseline, setBaseline] = useState<Baseline | null>(null)
  const [doses, setDoses] = useState<number[]>([])
  const [illustrative, setIllustrative] = useState(false)
  const [record, setRecord] = useState<MedicalRecord | null>(null)
  const [guardians, setGuardians] = useState<GuardianInfo[]>([])
  const [updated, setUpdated] = useState<Date | null>(null)
  const [offline, setOffline] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<number | null>(null)
  const last = useRef<string | undefined>(undefined)
  const loaded = useRef(false)  // after the first load, new readings are highlighted as they arrive

  const fail = useCallback((e: unknown) => {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) { onSignedOut(); return }
    setOffline(true)
    setError(e instanceof Error ? e.message : String(e))
  }, [onSignedOut])

  const live = useCallback(async () => {
    try {
      const [rows, s, ems] = await Promise.all([api.readings(last.current), api.status(), api.emergencies()])
      if (rows.length) {
        last.current = rows[rows.length - 1].at
        setReadings((old) => {
          const seen = new Set(old.map((r) => r.id))
          return [...old, ...rows.filter((r) => !seen.has(r.id))]
        })
        if (loaded.current) setFresh(new Set(rows.map((r) => r.id)))
      }
      loaded.current = true
      setStatus(s); setEmergencies(ems); setUpdated(new Date()); setOffline(false); setError(null)
    } catch (e) { fail(e) }
  }, [api, fail])

  const slow = useCallback(async () => {
    try {
      const [d, a, b, t] = await Promise.all([api.daily(30), api.alerts(), api.baseline(), api.timeline()])
      setDaily(d); setAlerts(a); setBaseline(b); setDoses(t.doses.map((x) => Date.parse(x.taken_at))); setIllustrative(t.illustrative)
    } catch (e) { fail(e) }
  }, [api, fail])

  useEffect(() => {
    void api.record().then(setRecord).catch(() => setRecord(null))
    void api.guardians().then(setGuardians).catch(() => setGuardians([]))
  }, [api])
  useEffect(() => {
    const first = window.setTimeout(() => { void live(); void slow() }, 0)
    const a = window.setInterval(() => void live(), LIVE_MS)
    const b = window.setInterval(() => void slow(), SLOW_MS)
    return () => { window.clearTimeout(first); window.clearInterval(a); window.clearInterval(b) }
  }, [live, slow])

  const open = emergencies.find((e) => e.state === 'open')
  const state: [string, string] = open ? [open.simulated ? 'SIMULATED emergency' : 'Emergency open', 'alert-open']
    : status?.sustained ? ['Sustained tremor', 'alert-open']
      : status?.concern ? ['Watching: tremor-like movement', 'alert-unsure'] : ['All quiet', 'alert-false_positive']

  return (
    <div className="clinic-file">
      <header className="clinic-head">
        <div>
          <button className="quiet" onClick={onBack}>← All patients</button>
          <h1>{patientId}</h1>
          <div className="row">
            <span className={`status-chip ${state[1]}`}>{state[0]}</span>
            <span className={offline ? 'live-dot off' : 'live-dot'}>{offline ? 'Offline: showing the last update'
              : updated ? `Live · updated ${updated.toLocaleTimeString()}` : 'Connecting…'}</span>
            <span className="muted">Last reading {ago(readings.at(-1)?.at)}</span>
          </div>
        </div>
        <nav className="segmented" aria-label="Sections">
          {(['overview', 'visit', 'trends', 'raw', 'record'] as Tab[]).map((t) => (
            <button key={t} aria-pressed={tab === t} onClick={() => setTab(t)}>
              {{ overview: 'Overview', visit: 'Visit summary', trends: 'Trends', raw: 'Raw data', record: 'Record' }[t]}
            </button>
          ))}
        </nav>
      </header>
      {illustrative && <p className="illustrative-banner">Illustrative data: an invented demo patient with synthetic readings.</p>}
      {error && offline && <p role="alert" className="error">{error}</p>}
      {tab === 'overview' && <Overview readings={readings} fresh={fresh} daily={daily} baseline={baseline} emergencies={emergencies}
        alerts={alerts} open={open} onOpen={(id) => { setSelected(id); setTab('raw') }} />}
      {tab === 'visit' && <VisitTab api={api} patientId={patientId} readingsCsv={() => csv(readings)} />}
      {tab === 'trends' && <Trends now={updated?.getTime() ?? 0} readings={readings} doses={doses} emergencies={emergencies} daily={daily} usual={baseline?.median_score ?? null} />}
      {tab === 'raw' && <Raw readings={readings} fresh={fresh} selected={selected} onSelect={setSelected} api={api} patientId={patientId} />}
      {tab === 'record' && <RecordTab record={record} guardians={guardians} />}
      <p className="footnote">Kineon tracks tremor and never diagnoses. Scores are on a 0–100 scale that is not yet calibrated
        against clinician ratings. Demo: this page runs on this computer only.</p>
    </div>
  )
}

function Overview({ readings, fresh, daily, baseline, emergencies, alerts, open, onOpen }: {
  readings: DoctorReading[]; fresh: Set<number>; daily: DailySummary | null; baseline: Baseline | null
  emergencies: Emergency[]; alerts: Alert[]; open: Emergency | undefined; onOpen: (id: number) => void
}) {
  const latest = readings.at(-1)
  const today = daily?.days[0]?.worn_minutes ? daily.days[0] : undefined
  const recent = readings.slice(-12).reverse()
  return (
    <div className="stack">
      {open && (
        <section className="surface emergency-card" aria-label="Open emergency">
          <h2>{open.simulated ? 'SIMULATED · ' : ''}Emergency since {time(open.started_at)}</h2>
          <p>{open.tremor_windows} tremor-like readings{open.peak_score != null ? `, peak ${Math.round(open.peak_score)}` : ''}
            {open.dominant_hz != null ? `, ${open.dominant_hz.toFixed(1)} Hz` : ''}. Last at {time(open.last_seen_at)}.
            The guardians have been notified{open.location ? ' with the patient\'s location' : ''}.</p>
        </section>
      )}
      <div className="metric-grid">
        <div className="surface metric"><span>Latest reading</span>
          <strong>{latest ? (scored(latest) ? latest.result.tremor_score!.toFixed(1) : 'Not counted') : '–'}</strong>
          <small>{latest ? (scored(latest) ? `${latest.result.dominant_hz?.toFixed(1) ?? '–'} Hz · ${ago(latest.at)}` : `${REASONS[latest.result.reason ?? ''] ?? ''} ${ago(latest.at)}`) : 'No readings yet'}</small></div>
        <div className="surface metric"><span>Tremor today</span>
          <strong>{today ? `${Math.round(today.tremor_minutes)} min` : '–'}</strong>
          <small>{today ? `of ${Math.round(today.worn_minutes)} min worn · ${Math.round(today.possible_tremor_minutes)} min possible` : 'No readings today yet'}</small></div>
        <div className="surface metric"><span>Usual score</span>
          <strong>{baseline?.median_score != null ? baseline.median_score.toFixed(1) : '–'}</strong>
          <small>{baseline ? `median of ${baseline.windows_seen} readings` : 'Not enough readings yet'}</small></div>
        <div className="surface metric"><span>Emergencies</span>
          <strong>{emergencies.length}</strong>
          <small>{emergencies.filter((e) => e.state === 'false_alarm').length} false alarms · {alerts.filter((a) => a.status === 'open').length} alerts open</small></div>
      </div>
      <section className="surface">
        <div className="panel-heading"><h2>Latest readings</h2><span className="count-label">every ~10 s while worn · click to see the signal</span></div>
        <ReadingTable rows={recent} fresh={fresh} onSelect={onOpen} />
      </section>
      <section className="surface">
        <div className="panel-heading"><h2>Emergencies</h2><span className="count-label">{emergencies.length}</span></div>
        {emergencies.length === 0 ? <p className="muted">None so far.</p> : (
          <ul className="queue">
            {emergencies.slice(0, 10).map((e) => (
              <li key={e.id}><div>
                <strong>{when(e.started_at)}</strong> {e.simulated && <span className="status-chip alert-unsure">SIMULATED</span>}
                <small>{outcome(e)} · {e.tremor_windows} readings{e.peak_score != null ? ` · peak ${Math.round(e.peak_score)}` : ''}
                  {e.dominant_hz != null ? ` · ${e.dominant_hz.toFixed(1)} Hz` : ''}</small>
              </div></li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}

function ReadingTable({ rows, fresh, onSelect, selected }: {
  rows: DoctorReading[]; fresh: Set<number>; onSelect: (id: number) => void; selected?: number | null
}) {
  if (!rows.length) return <p className="muted">No readings.</p>
  return (
    <div className="table-scroll" role="region" aria-label="Readings" tabIndex={0}>
      <table className="clinic-table">
        <thead><tr><th>Time</th><th>Source</th><th>Result</th><th>Range</th><th>Activity</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} className={[fresh.has(r.id) ? 'fresh' : '', selected === r.id ? 'selected' : '', r.has_raw ? 'clickable' : ''].join(' ')}
              onClick={() => r.has_raw && onSelect(r.id)}>
              <td>{when(r.at)}</td>
              <td>{r.source ?? '–'}</td>
              <td className={scored(r) ? 'num' : 'muted'}>{resultText(r.result)}</td>
              <td className="num">{r.result.band_low != null ? `${r.result.band_low.toFixed(0)}–${r.result.band_high?.toFixed(0)}` : ''}</td>
              <td>{r.result.activity ?? ''}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Trends({ now, readings, doses, emergencies, daily, usual }: {
  now: number; readings: DoctorReading[]; doses: number[]; emergencies: Emergency[]; daily: DailySummary | null; usual: number | null
}) {
  const [range, setRange] = useState<Range>('7d')
  const rows = inRange(readings, range, now)
  const s = summary(rows)
  const to = now
  const from = range === 'all' ? Math.min(to - 864e5, ...rows.map(at)) : to - RANGES.find((r) => r.id === range)!.ms
  const ok = rows.filter(scored)
  const spans = emergencies.filter((e) => !e.simulated).map((e) => [Date.parse(e.started_at), Date.parse(e.last_seen_at)] as [number, number])
  const rangeDoses = doses.filter((d) => d >= from)
  return (
    <div className="stack">
      <p className="caveat-line">Tremor counts are a lower bound (the model misses much slight tremor) and the 0–100 score is not
        calibrated against clinical ratings: compare this patient with themselves over time. Details in Visit summary.</p>
      <div className="row spread">
        <div className="segmented" role="group" aria-label="Range">
          {RANGES.map((r) => <button key={r.id} aria-pressed={range === r.id} onClick={() => setRange(r.id)}>{r.label}</button>)}
        </div>
        <span className="muted">{s.total} readings · {s.scored} scored · median {s.median?.toFixed(1) ?? '–'} · highest {s.high?.toFixed(1) ?? '–'} · typical {s.hz?.toFixed(1) ?? '–'} Hz</span>
      </div>
      <section className="surface">
        <div className="panel-heading"><h2>Tremor over time</h2><span className="count-label">scored readings · shaded: likely range</span></div>
        <ZoomChart points={ok.map((r) => ({ t: at(r), y: r.result.tremor_score!, lo: r.result.band_low, hi: r.result.band_high, hz: r.result.dominant_hz }))}
          from={from} to={to} yMax={100} yTicks={[0, 20, 40, 60, 80, 100]} unit="score" usual={usual} doses={doses} spans={spans}
          empty="No scored readings in this range." />
      </section>
      <section className="surface">
        <div className="panel-heading"><h2>Dominant frequency</h2><span className="count-label">rest tremor is usually 4–6 Hz, essential tremor 4–12 Hz</span></div>
        <ZoomChart points={ok.filter((r) => r.result.dominant_hz).map((r) => ({ t: at(r), y: r.result.dominant_hz! }))}
          from={from} to={to} yMax={12} yTicks={[0, 3, 6, 9, 12]} unit="Hz" line={false} height={200} empty="No frequency in this range." />
      </section>
      <div className="grid-2">
        <section className="surface">
          <div className="panel-heading"><h2>When tremor is high</h2><span className="count-label">average score, last 14 days × hour</span></div>
          <Heatmap rows={heatmap(readings, 14, new Date(now))} />
        </section>
        <section className="surface">
          <div className="panel-heading"><h2>Tremor after a dose</h2><span className="count-label">{rangeDoses.length} doses</span></div>
          {rangeDoses.length ? <>
            <Bars items={afterDose(rows, rangeDoses)} unit="%" digits={0} />
            <p className="muted small">Share of readings with tremor (score {TREMOR_FLOOR} or more) in each half hour after the most
              recent dose. Orange: clearly more than over the whole range. Observational, not a dose recommendation.</p>
          </> : <p className="muted">No doses logged in this range.</p>}
        </section>
      </div>
      <section className="surface">
        <div className="panel-heading"><h2>Day by day</h2><span className="count-label">local days</span></div>
        <DayTable daily={daily} />
      </section>
      <section className="surface">
        <div className="panel-heading"><h2>Why readings were not scored</h2><span className="count-label">{s.total - s.scored} of {s.total}</span></div>
        {s.total > s.scored ? <Bars items={refusals(rows)} unit=" readings" digits={0} /> : <p className="muted">Every reading in this range was scored.</p>}
      </section>
    </div>
  )
}

function DayTable({ daily }: { daily: DailySummary | null }) {
  const days = (daily?.days ?? []).filter((d) => d.worn_minutes > 0)
  if (!days.length) return <p className="muted">No days with readings yet.</p>
  return (
    <div className="table-scroll" role="region" aria-label="Day by day" tabIndex={0}>
      <table className="clinic-table">
        <thead><tr><th>Day</th><th>Worn</th><th>Tremor</th><th>Possible</th><th>Share</th><th>Hz</th><th>Highest</th><th>Worst hour</th><th>Alerts</th></tr></thead>
        <tbody>{days.map((d) => (
          <tr key={d.date}>
            <td>{new Date(`${d.date}T12:00:00`).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })}</td>
            <td className="num">{Math.round(d.worn_minutes)} min</td><td className="num">{Math.round(d.tremor_minutes)} min</td>
            <td className="num">{Math.round(d.possible_tremor_minutes)} min</td>
            <td className="num">{d.tremor_share != null ? `${Math.round(d.tremor_share * 100)}%` : '–'}</td>
            <td className="num">{d.median_hz?.toFixed(1) ?? '–'}</td><td className="num">{d.high_score?.toFixed(0) ?? '–'}</td>
            <td className="num">{d.worst_hour != null ? `${d.worst_hour}:00` : '–'}</td><td className="num">{d.alerts}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  )
}

type Filter = 'all' | 'scored' | 'refused'

function Raw({ readings, fresh, selected, onSelect, api, patientId }: {
  readings: DoctorReading[]; fresh: Set<number>; selected: number | null; onSelect: (id: number) => void
  api: ReturnType<typeof clinicApi>; patientId: string
}) {
  const [filter, setFilter] = useState<Filter>('all')
  const [shown, setShown] = useState(100)
  const rows = readings.filter((r) => filter === 'all' || (filter === 'scored') === scored(r)).slice().reverse()
  const download = () => {
    const url = URL.createObjectURL(new Blob([csv(rows.slice().reverse())], { type: 'text/csv' }))
    const a = Object.assign(document.createElement('a'), { href: url, download: `${patientId}-readings.csv` })
    a.click()
    URL.revokeObjectURL(url)
  }
  return (
    <div className="stack">
      {selected != null && <RawView key={selected} id={selected} api={api} reading={readings.find((r) => r.id === selected)} />}
      <section className="surface">
        <div className="panel-heading">
          <h2>All readings</h2>
          <div className="row">
            <div className="segmented" role="group" aria-label="Filter">
              {(['all', 'scored', 'refused'] as Filter[]).map((f) => (
                <button key={f} aria-pressed={filter === f} onClick={() => setFilter(f)}>{{ all: 'All', scored: 'Scored', refused: 'Not counted' }[f]}</button>
              ))}
            </div>
            <button className="quiet" onClick={download} disabled={!rows.length}>Download CSV ({rows.length})</button>
          </div>
        </div>
        <p className="muted">Click a reading to see its raw 10-second signal, its frequency spectrum and what the model makes of it.</p>
        <ReadingTable rows={rows.slice(0, shown)} fresh={fresh} onSelect={(id) => { onSelect(id); window.scrollTo({ top: 0, behavior: 'smooth' }) }} selected={selected} />
        {rows.length > shown && <button className="quiet" onClick={() => setShown(shown + 200)}>Show 200 more of {rows.length - shown}</button>}
      </section>
    </div>
  )
}

function RawView({ id, api, reading }: { id: number; api: ReturnType<typeof clinicApi>; reading?: DoctorReading }) {
  const [raw, setRaw] = useState<RawWindow | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    api.raw(id).then((w) => { if (live) setRaw(w) }).catch((e: unknown) => { if (live) setError(e instanceof Error ? e.message : String(e)) })
    return () => { live = false }
  }, [api, id])
  const axis = (k: 0 | 1 | 2, rows: [number, number, number][]) => rows.map((r) => r[k])
  return (
    <section className="surface" aria-label="Raw signal">
      <div className="panel-heading">
        <h2>Raw signal · {reading ? when(reading.at) : `reading ${id}`}</h2>
        {raw && <span className="count-label">{raw.source} · {raw.sample_rate_hz.toFixed(1)} Hz · {raw.accel.length} samples · {(raw.accel.length / raw.sample_rate_hz).toFixed(1)} s{raw.heart_rate_bpm ? ` · ${Math.round(raw.heart_rate_bpm)} bpm` : ''}</span>}
      </div>
      {error && <p className="error">{error}</p>}
      {!raw && !error && <p className="muted">Loading…</p>}
      {raw && (
        <>
          <div className="row raw-facts">
            <span><b>Result</b> {resultText(raw.result)}</span>
            {raw.result.status !== 'ok' && <span className="muted">{REASONS[raw.result.reason ?? '']}</span>}
            {raw.model_decision && <span><b>Model</b> {{ tremor: 'Tremor', not_tremor: 'Not tremor', not_sure: 'Not sure', quality: 'Bad signal' }[raw.model_decision]}
              {raw.model_probability != null ? ` · ${(raw.model_probability * 100).toFixed(1)}% tremor-like` : ''} <span className="muted">({raw.model_version})</span></span>}
          </div>
          <h3>Acceleration (g, gravity included)</h3>
          <Waveform rate={raw.sample_rate_hz} unit="g" series={[
            { name: 'x', values: axis(0, raw.accel), className: 'ax' }, { name: 'y', values: axis(1, raw.accel), className: 'ay' },
            { name: 'z', values: axis(2, raw.accel), className: 'az' }]} />
          {raw.gyro && <>
            <h3>Rotation (rad/s)</h3>
            <Waveform rate={raw.sample_rate_hz} unit="rad/s" height={150} series={[
              { name: 'x', values: axis(0, raw.gyro), className: 'ax' }, { name: 'y', values: axis(1, raw.gyro), className: 'ay' },
              { name: 'z', values: axis(2, raw.gyro), className: 'az' }]} />
          </>}
          <h3>Frequency spectrum (acceleration, all axes)</h3>
          <Spectrum points={raw.spectrum} />
        </>
      )}
    </section>
  )
}

function RecordTab({ record, guardians }: { record: MedicalRecord | null; guardians: GuardianInfo[] }) {
  return (
    <div className="stack">
      <section className="surface">
        <div className="panel-heading"><h2>Medical record</h2></div>
        {record ? <Records record={record} /> : <p className="muted">The patient did not share their medical record, or has not saved one.</p>}
      </section>
      <section className="surface">
        <div className="panel-heading"><h2>Guardians</h2><span className="count-label">{guardians.length}</span></div>
        {guardians.length ? <ul className="queue">{guardians.map((g) => <li key={g.id}><div><strong>{g.email}</strong><small>Linked {new Date(g.linked_at).toLocaleDateString()}</small></div></li>)}</ul>
          : <p className="muted">No guardians linked.</p>}
      </section>
    </div>
  )
}
