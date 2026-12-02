import { useEffect, useState } from 'react'
import type { components } from './api-types'
import { Icon } from './Workspace'
import './observability.css'

type Snapshot = components['schemas']['ObservabilitySnapshot']

const REFRESH_MS = 2_000
const clock = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' })
const integer = new Intl.NumberFormat()
const percent = new Intl.NumberFormat(undefined, { style: 'percent', maximumFractionDigits: 1 })

function time(at: string) {
  return clock.format(new Date(at))
}

function latency(value: number | null) {
  return value === null ? '—' : `${value.toFixed(1)} ms`
}

function Traffic({ data }: { data: Snapshot }) {
  const peak = Math.max(1, ...data.traffic.map(({ requests }) => requests))
  return (
    <section className="surface obs-panel" aria-labelledby="traffic-title">
      <div className="obs-panel-heading">
        <div>
          <h2 id="traffic-title">Request traffic</h2>
          <p className="muted">Requests per {data.bucket_seconds}-second interval</p>
        </div>
        <div className="obs-legend"><span>Other responses</span><span>Errors</span></div>
      </div>
      <ol className="obs-bars" aria-label="Requests by interval, oldest to newest">
        {data.traffic.map(({ requests, errors }, index) => {
          const age = (data.traffic.length - index - 1) * data.bucket_seconds
          const label = `${age}–${age + data.bucket_seconds}s ago · ${requests} requests · ${errors} errors`
          return (
            <li key={age} title={label} aria-label={label}>
              <span className="obs-bar-error" style={{ height: `${100 * errors / peak}%` }} />
              <span className="obs-bar-other" style={{ height: `${100 * (requests - errors) / peak}%` }} />
            </li>
          )
        })}
      </ol>
      <div className="obs-axis"><span>{data.window_seconds}s ago</span><span>Now</span></div>
    </section>
  )
}

function Activity({ data }: { data: Snapshot }) {
  return (
    <section className="surface obs-panel" aria-labelledby="activity-title">
      <div className="obs-panel-heading">
        <div>
          <h2 id="activity-title">Recent requests</h2>
          <p className="muted">Newest first · Last {data.window_seconds} seconds</p>
        </div>
      </div>
      {data.recent.length === 0 ? <p className="obs-empty muted">No API requests in this window.</p> : (
        <div className="obs-table-scroll" tabIndex={0} role="region" aria-label="Recent requests table">
          <table className="obs-table">
            <thead><tr><th>Time</th><th>Request</th><th>Status</th><th>Latency</th></tr></thead>
            <tbody>
              {data.recent.map((request, index) => (
                <tr key={`${request.at}-${index}`}>
                  <td><time dateTime={request.at}>{time(request.at)}</time></td>
                  <td><span className="obs-method">{request.method}</span><code>{request.route}</code></td>
                  <td><span className={request.status >= 400 ? 'obs-http obs-http-error' : 'obs-http'}>{request.status}</span></td>
                  <td>{latency(request.latency_ms)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function Routes({ data }: { data: Snapshot }) {
  const by = new Map<string, { n: number; errors: number; ms: number }>()
  for (const r of data.recent) {
    const key = `${r.method} ${r.route}`
    const e = by.get(key) ?? { n: 0, errors: 0, ms: 0 }
    e.n += 1; e.ms += r.latency_ms ?? 0; if (r.status >= 400) e.errors += 1
    by.set(key, e)
  }
  const rows = [...by.entries()].sort((a, b) => b[1].n - a[1].n).slice(0, 6)
  const peak = Math.max(1, ...rows.map(([, v]) => v.n))
  return (
    <section className="surface obs-panel" aria-labelledby="routes-title">
      <div className="obs-panel-heading"><div><h2 id="routes-title">Busiest routes</h2><p className="muted">From the recent requests below</p></div></div>
      {rows.length === 0 ? <p className="obs-empty muted">Nothing yet.</p> : (
        <ul className="obs-routes">
          {rows.map(([key, v]) => (
            <li key={key} className={v.errors ? 'has-errors' : ''}>
              <div><code>{key}</code><span>{v.n}× · {(v.ms / v.n).toFixed(1)} ms{v.errors ? ` · ${v.errors} failed` : ''}</span></div>
              <i style={{ width: `${100 * v.n / peak}%` }} />
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export default function Observability() {
  const [entry, setEntry] = useState('')
  const [accessKey, setAccessKey] = useState('')
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!accessKey) return
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>

    async function poll() {
      try {
        const response = await fetch('/v2/observability/snapshot', {
          headers: { 'X-Observability-Key': accessKey },
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(5_000)]),
        })
        if (controller.signal.aborted) return
        if (response.status === 401) {
          setSnapshot(null)
          setAccessKey('')
          setError('Invalid observability access key.')
          return
        }
        if (!response.ok) {
          const body = await response.json().catch(() => null)
          throw new Error(typeof body?.detail === 'string' ? body.detail : 'The API could not provide metrics.')
        }
        const data: Snapshot = await response.json()
        if (controller.signal.aborted) return
        setSnapshot(data)
        setError('')
      } catch (cause) {
        if (controller.signal.aborted) return
        setError(cause instanceof Error ? cause.message : 'The API could not provide metrics.')
      }
      timer = setTimeout(() => { void poll() }, REFRESH_MS)
    }

    void poll()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [accessKey])

  return (
    <div className="obs-page">
      <header className="obs-topbar">
        <a href="/" className="brand"><img className="brand-mark" src="/logo.png" alt="" />TremorTrack<span className="brand-plus">+</span></a>
        {accessKey && <button className="quiet" onClick={() => { setAccessKey(''); setSnapshot(null); setError('') }}>Lock dashboard</button>}
      </header>
      <main className={accessKey ? 'obs-main' : 'obs-main obs-gate'}>
        {accessKey ? (
          <header className="obs-heading">
            <div>
              <h1>Application observability</h1>
              <p className="muted">Live activity from the TremorTrack API, refreshed every two seconds.</p>
            </div>
            <div className="obs-refresh" data-live={!!snapshot && !error}>
              <span role="status">{error ? 'Disconnected' : snapshot ? 'Live' : 'Connecting'}</span>
              {snapshot && <time dateTime={snapshot.at}>Updated {time(snapshot.at)}</time>}
            </div>
          </header>
        ) : null}
        {error && <p role="alert" className="banner error">{error}</p>}
        {!accessKey && (
          <section className="surface obs-panel obs-access">
            <span className="metric-icon violet obs-lock"><Icon name="lock" /></span>
            <h1>Observability</h1>
            <p className="muted">Live requests, errors and latency for the TremorTrack API. Enter the access key to continue.</p>
            <form className="stack" onSubmit={(event) => {
              event.preventDefault()
              setError('')
              setAccessKey(entry.trim())
              setEntry('')
            }}>
              <label>Observability access key
                <input type="password" value={entry} onChange={(event) => setEntry(event.target.value)}
                  autoComplete="current-password" maxLength={256} required autoFocus />
              </label>
              <button type="submit" disabled={!entry.trim()}>View dashboard</button>
            </form>
          </section>
        )}
        {snapshot && <>
          <dl className="obs-metrics" aria-label={`Metrics for the last ${snapshot.window_seconds} seconds`}>
            <div className="surface obs-card"><span className="metric-icon violet"><Icon name="pulse" /></span><dt>Requests / min</dt><dd>{integer.format(snapshot.requests)}</dd><dd>Completed in the last minute</dd></div>
            <div className={`surface obs-card ${snapshot.errors ? 'obs-bad' : 'obs-good'}`}><span className="metric-icon peach"><Icon name="info" /></span><dt>Failed requests</dt><dd>{integer.format(snapshot.errors)}</dd><dd>{percent.format(snapshot.error_rate)} error rate · HTTP 4xx/5xx</dd>
              <span className="obs-meter" aria-hidden="true"><i style={{ width: `${Math.min(100, snapshot.error_rate * 100)}%` }} /></span></div>
            <div className="surface obs-card"><span className="metric-icon mint"><Icon name="frequency" /></span><dt>Average latency</dt><dd>{latency(snapshot.average_ms)}</dd><dd>P95 {latency(snapshot.p95_ms)}</dd></div>
            <div className="surface obs-card"><span className="metric-icon blue"><Icon name="person" /></span><dt>Active users</dt><dd>{integer.format(snapshot.active_users)}</dd><dd>Distinct signed-in accounts in the last minute</dd></div>
          </dl>
          <Traffic data={snapshot} />
          <div className="obs-split">
            <Routes data={snapshot} />
            <Activity data={snapshot} />
          </div>
        </>}
      </main>
    </div>
  )
}
