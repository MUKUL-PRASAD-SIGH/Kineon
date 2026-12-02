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
        <a href="/" className="brand"><span className="brand-mark"><Icon name="pulse" /></span>TremorTrack+</a>
        {accessKey && <button className="quiet" onClick={() => { setAccessKey(''); setSnapshot(null); setError('') }}>Lock dashboard</button>}
      </header>
      <main className="obs-main">
        <header className="obs-heading">
          <div>
            <h1>Application observability</h1>
            <p className="muted">Live activity from the TremorTrack API</p>
          </div>
          {accessKey && <div className="obs-refresh" data-live={!!snapshot && !error}>
            <span role="status">{error ? 'Disconnected' : snapshot ? 'Live' : 'Connecting'}</span>
            {snapshot && <time dateTime={snapshot.at}>Updated {time(snapshot.at)}</time>}
          </div>}
        </header>
        {error && <p role="alert" className="banner error">{error}</p>}
        {!accessKey && (
          <section className="surface obs-panel obs-access">
            <h2>Dashboard access</h2>
            <form className="stack" onSubmit={(event) => {
              event.preventDefault()
              setError('')
              setAccessKey(entry.trim())
              setEntry('')
            }}>
              <label>Observability access key
                <input type="password" value={entry} onChange={(event) => setEntry(event.target.value)}
                  autoComplete="current-password" maxLength={256} required />
              </label>
              <button type="submit" disabled={!entry.trim()}>View dashboard</button>
            </form>
          </section>
        )}
        {snapshot && <>
          <dl className="obs-metrics" aria-label={`Metrics for the last ${snapshot.window_seconds} seconds`}>
            <div className="surface"><dt>Requests / min</dt><dd>{integer.format(snapshot.requests)}</dd><dd>Completed in the last minute</dd></div>
            <div className="surface"><dt>Failed requests</dt><dd>{integer.format(snapshot.errors)}</dd><dd>{percent.format(snapshot.error_rate)} error rate · HTTP 4xx/5xx</dd></div>
            <div className="surface"><dt>Average latency</dt><dd>{latency(snapshot.average_ms)}</dd><dd>P95 {latency(snapshot.p95_ms)}</dd></div>
            <div className="surface"><dt>Active users</dt><dd>{integer.format(snapshot.active_users)}</dd><dd>Distinct signed-in accounts in the last minute</dd></div>
          </dl>
          <Traffic data={snapshot} />
          <Activity data={snapshot} />
        </>}
      </main>
    </div>
  )
}
