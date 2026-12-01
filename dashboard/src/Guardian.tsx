import { useCallback, useEffect, useState } from 'react'
import { ApiError, guardian, type Alert, type MonitorStatus } from './api'
import Workspace from './Workspace'

// The guardian's alert page (/guardian). Kineon raises an alert only after tremor-like movement has lasted
// several windows above the person's usual level. The guardian calls, finds out what happened, and answers here:
// real tremor, a false positive (and what it really was), or not sure, with optional notes for the doctor.
// Demo-grade: no sign-in yet, so use it only with test patients on a trusted network.

const CAUSES: { value: string; name: string }[] = [
  { value: 'brushing', name: 'Brushing teeth' },
  { value: 'electric_toothbrush', name: 'Electric toothbrush' },
  { value: 'eating_with_hand', name: 'Eating' },
  { value: 'cooking', name: 'Cooking or chopping' },
  { value: 'washing', name: 'Washing hands, dishes or clothes' },
  { value: 'writing', name: 'Writing or typing' },
  { value: 'walking', name: 'Walking or exercise' },
  { value: 'vehicle', name: 'In a vehicle (auto, bus, two-wheeler)' },
  { value: 'phone_or_device', name: 'Holding a vibrating phone or device' },
  { value: 'cold_or_shivering', name: 'Cold or shivering' },
  { value: 'loose_watch', name: 'Watch loose or off the wrist' },
  { value: 'other', name: 'Something else (say in the note)' },
]
const STATUS: Record<Alert['status'], string> = {
  open: 'Waiting for your answer', tremor_confirmed: 'Tremor confirmed', false_positive: 'False positive',
  unsure: 'Not sure',
}
const SAVED = 'kineon.guardian-patient'
const when = (iso: string) => new Date(iso).toLocaleString()

function loadPatient(): string {
  try { return localStorage.getItem(SAVED) ?? '' } catch { return '' }
}

function AlertCard({ alert, onDone }: { alert: Alert; onDone: () => void }) {
  const [cause, setCause] = useState('brushing')
  const [note, setNote] = useState('')
  const [medication, setMedication] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function answer(verdict: 'tremor_confirmed' | 'false_positive' | 'unsure') {
    setBusy(true)
    setError(null)
    try {
      await guardian.verdict(alert.id, {
        verdict, cause: verdict === 'false_positive' ? cause : null, reported_by: 'guardian',
        note: note.trim() || null, medication_note: medication.trim() || null,
      })
      onDone()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const minutes = Math.max(1, Math.round((Date.parse(alert.ended_at) - Date.parse(alert.started_at)) / 60000))
  return (
    <section className="surface alert-card" aria-label={`Alert from ${when(alert.started_at)}`}>
      <div className="panel-heading">
        <h2>Tremor-like movement for about {minutes} min</h2>
        <span className={`status-chip alert-${alert.status}`}>{STATUS[alert.status]}</span>
      </div>
      <p className="muted">Started {when(alert.started_at)} · {alert.tremor_windows} readings at or above the alert level
        of {alert.threshold} (score {alert.mean_score} on average).</p>
      {alert.status === 'open' ? (
        <>
          <p>Call them and ask what they were doing. Then answer below.</p>
          <label className="stack">If it was a false positive, what was it?
            <select value={cause} onChange={(e) => setCause(e.target.value)}>
              {CAUSES.map((c) => <option key={c.value} value={c.value}>{c.name}</option>)}
            </select>
          </label>
          <label className="stack">Note for the doctor (optional)
            <textarea value={note} maxLength={500} onChange={(e) => setNote(e.target.value)}
              placeholder="For example: shaking started after a stressful call, lasted 5 minutes" />
          </label>
          <label className="stack">Medication note (optional)
            <input value={medication} maxLength={300} onChange={(e) => setMedication(e.target.value)}
              placeholder="For example: evening dose taken 2 hours late" />
          </label>
          {error && <p role="alert" className="error">{error}</p>}
          <div className="row">
            <button disabled={busy} onClick={() => void answer('tremor_confirmed')}>It was tremor</button>
            <button className="quiet" disabled={busy} onClick={() => void answer('false_positive')}>False positive</button>
            <button className="quiet" disabled={busy} onClick={() => void answer('unsure')}>Not sure</button>
          </div>
        </>
      ) : (
        <p className="muted">
          {alert.cause && <>Cause: {CAUSES.find((c) => c.value === alert.cause)?.name ?? alert.cause}. </>}
          {alert.note && <>Note: {alert.note}. </>}
          {alert.medication_note && <>Medication: {alert.medication_note}.</>}
        </p>
      )}
    </section>
  )
}

export default function Guardian() {
  const [patientId, setPatientId] = useState(loadPatient)
  const [alerts, setAlerts] = useState<Alert[] | null>(null)
  const [status, setStatus] = useState<MonitorStatus | null>(null)
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    const id = patientId.trim()
    if (!id) return
    try {
      const [a, s] = await Promise.all([guardian.alerts(id), guardian.status(id)])
      setAlerts(a)
      setStatus(s)
      setError(null)
      try { localStorage.setItem(SAVED, id) } catch { /* private window */ }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Cannot reach the Kineon server.')
    }
  }, [patientId])

  useEffect(() => {
    const first = window.setTimeout(() => void refresh(), 0)
    const t = window.setInterval(() => void refresh(), 10000)
    return () => { window.clearTimeout(first); window.clearInterval(t) }
  }, [refresh])

  const open = alerts?.filter((a) => a.status === 'open') ?? []
  const done = alerts?.filter((a) => a.status !== 'open') ?? []
  return (
    <Workspace>
      <main className="access-workspace guardian">
        <header className="page-heading">
          <div>
            <h1>Guardian alerts</h1>
            <p className="muted">Kineon alerts you only when tremor-like movement lasts, above the person's usual level.
              Call them, then tell Kineon what it was. Your answer goes to their doctor.</p>
          </div>
        </header>
        <section className="surface stack" aria-label="Patient">
          <label>Patient ID
            <input value={patientId} onChange={(e) => setPatientId(e.target.value)} placeholder="the patient's ID"
              autoComplete="off" />
          </label>
          {status && (
            <p className={status.sustained ? 'error' : 'muted'}>
              {status.sustained ? 'Tremor-like movement is going on right now.' : 'Nothing sustained right now.'}
              {' '}Alert level: score {status.threshold}
              {status.baseline_score != null ? ` (their usual is ${status.baseline_score})` : ' (no personal baseline yet)'}.
              {status.calibrated_activities.length > 0 && ` Personal movements on file: ${status.calibrated_activities.join(', ')}.`}
            </p>
          )}
        </section>
        {error && <p role="alert" className="banner error">{error}</p>}
        {alerts && open.length === 0 && <p className="muted">No alerts waiting for an answer.</p>}
        {open.map((a) => <AlertCard key={a.id} alert={a} onDone={() => void refresh()} />)}
        {done.length > 0 && <h2>Answered</h2>}
        {done.map((a) => <AlertCard key={a.id} alert={a} onDone={() => void refresh()} />)}
        <p className="footnote muted">Demo: there is no sign-in yet, so use this page only with test patients on a
          trusted network. Kineon does not diagnose; the doctor decides.</p>
      </main>
    </Workspace>
  )
}
