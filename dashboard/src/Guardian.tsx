import { useCallback, useEffect, useState } from 'react'
import { ApiError, auth, guardian, type Account, type Alert, type ClinicalReplay, type DoctorShare, type MonitorStatus } from './api'
import CalmVoice from './CalmVoice'
import SignIn from './SignIn'
import Workspace from './Workspace'

// The guardian's alert page (/guardian). Kineon raises an alert only after tremor-like movement has lasted
// several windows above the person's usual level. The guardian calls, finds out what happened, and answers here:
// real tremor, a false positive (and what it really was), or not sure, with optional notes for the doctor.
// The guardian signs in, links to a patient with the patient's one-time invite code, then sees their alerts.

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
const KEY = 'kineon.guardian-token'
const when = (iso: string) => new Date(iso).toLocaleString()
const GRADES: Record<number, string> = { 0: 'no tremor', 1: 'slight tremor', 2: 'mild tremor' }

/** Shown wherever a clinical replay's readings appear: they are a real patient's recording, not this watch's. */
function ReplayBanner({ replay }: { replay: ClinicalReplay }) {
  const grade = replay.current_clinician_grade != null ? GRADES[replay.current_clinician_grade] : undefined
  const src = replay.case.source
  return (
    <div className="replay-banner" role="status">
      <strong>{replay.running ? 'Clinical replay playing' : 'Clinical replay'}</strong>
      <span>{replay.label}</span>
      <span className="muted">{replay.case.title}: {replay.case.person}</span>
      <span className="muted">
        {replay.played} of {replay.total} windows
        {replay.current_exercise ? ` · ${replay.current_exercise}` : ''}
        {grade ? ` · clinician: ${grade}` : ''}
      </span>
      <small className="muted">Source: <a href={src.url} target="_blank" rel="noreferrer">{src.dataset}</a>, {src.citation}, {src.licence}</small>
    </div>
  )
}

function loadToken(): string | null {
  try { return sessionStorage.getItem(KEY) } catch { return null }
}

function AlertCard({ token, alert, onDone }: { token: string; alert: Alert; onDone: () => void }) {
  const [cause, setCause] = useState('brushing')
  const [note, setNote] = useState('')
  const [medication, setMedication] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function answer(verdict: 'tremor_confirmed' | 'false_positive' | 'unsure') {
    setBusy(true)
    setError(null)
    try {
      await guardian.verdict(token, alert.id, {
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

function LinkPatient({ token, onLinked }: { token: string; onLinked: (a: Account) => void }) {
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  async function link(e: React.FormEvent) {
    e.preventDefault()
    setError(null)
    try { onLinked(await auth.link(token, code)) } catch (err) { setError(err instanceof Error ? err.message : String(err)) }
  }
  return (
    <form className="surface stack" onSubmit={(e) => void link(e)} aria-label="Link a patient">
      <label>Patient's invite code <span className="muted">(they create it on their account page or in the app)</span>
        <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="ABCD-EFGH" autoComplete="off" required />
      </label>
      {error && <p role="alert" className="error">{error}</p>}
      <button type="submit">Link patient</button>
    </form>
  )
}

export default function Guardian() {
  const [token, setToken] = useState<string | null>(loadToken)
  const [account, setAccount] = useState<Account | null>(null)
  const [patientId, setPatientId] = useState('')
  const [alerts, setAlerts] = useState<Alert[] | null>(null)
  const [status, setStatus] = useState<MonitorStatus | null>(null)
  const [replay, setReplay] = useState<ClinicalReplay | null>(null)
  const [doctors, setDoctors] = useState<DoctorShare[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const signOut = useCallback(() => {
    if (token) void auth.logout(token).catch(() => undefined)
    try { sessionStorage.removeItem(KEY) } catch { /* private window */ }
    setToken(null); setAccount(null); setAlerts(null); setStatus(null); setReplay(null); setPatientId('')
  }, [token])

  const refresh = useCallback(async () => {
    if (!token) return
    try {
      const a = await auth.me(token)
      setAccount(a)
      const id = patientId || a.patients[0] || ''
      if (id !== patientId) setPatientId(id)
      if (!id) return
      const [al, s, r] = await Promise.all([guardian.alerts(token, id), guardian.status(token, id),
        guardian.replay(token, id).catch(() => null)])  // an older server without replay: no banner
      setAlerts(al)
      setStatus(s)
      setReplay(r)
      auth.doctors(token, id).then(setDoctors).catch(() => setDoctors(null))
      setError(null)
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) signOut()
      else setError(e instanceof ApiError ? e.message : 'Cannot reach the Kineon server.')
    }
  }, [token, patientId, signOut])

  useEffect(() => {
    const first = window.setTimeout(() => void refresh(), 0)
    const t = window.setInterval(() => void refresh(), replay?.running ? 3000 : 10000)  // quicker during a replay
    return () => { window.clearTimeout(first); window.clearInterval(t) }
  }, [refresh, replay?.running])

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
          {account && <button className="quiet" onClick={signOut}>Sign out</button>}
        </header>
        {!token && <SignIn role="guardian" onSignedIn={(s) => {
          try { sessionStorage.setItem(KEY, s.token) } catch { /* private window */ }
          setToken(s.token); setAccount(s.account)
        }} />}
        {token && account && account.patients.length === 0 && (
          <LinkPatient token={token} onLinked={(a) => { setAccount(a); setPatientId(a.patients[0] ?? '') }} />
        )}
        {token && account && account.patients.length > 0 && (
          <section className="surface stack" aria-label="Patient">
            <label>Patient
              <select value={patientId} onChange={(e) => { setPatientId(e.target.value); setAlerts(null); setStatus(null); setReplay(null) }}>
                {account.patients.map((p) => <option key={p} value={p}>{p}</option>)}
              </select>
            </label>
            {replay && <ReplayBanner replay={replay} />}
            {doctors && (
              <p className="muted">{doctors.length === 0 ? 'Your answers are saved for their doctor; the patient has not shared with a doctor yet.'
                : `Your answers go to ${doctors.map((d) => d.display_name ?? d.email).join(', ')} (shared by the patient).`}</p>
            )}
            {status && (
              <p className={status.sustained ? 'error' : status.concern ? 'concern' : 'muted'}>
                {status.sustained
                  ? 'Tremor has kept a steady rhythm for several minutes. An alert is open.'
                  : status.concern
                    ? 'Watching: tremor-like movement for about a minute. Not confirmed yet, so no alert.'
                    : 'Nothing sustained right now.'}
                {' '}Alert level: score {status.threshold}
                {status.baseline_score != null ? ` (their usual is ${status.baseline_score})` : ' (no personal baseline yet)'}.
                {status.calibrated_activities.length > 0 && ` Personal movements on file: ${status.calibrated_activities.join(', ')}.`}
              </p>
            )}
            <details><summary>Link another patient</summary>
              <LinkPatient token={token} onLinked={(a) => setAccount(a)} />
            </details>
          </section>
        )}
        {token && patientId && <CalmVoice token={token} patientId={patientId} />}
        {error && <p role="alert" className="banner error">{error}</p>}
        {token && alerts && open.length === 0 && <p className="muted">No alerts waiting for an answer.</p>}
        {token && open.map((a) => <AlertCard key={a.id} token={token} alert={a} onDone={() => void refresh()} />)}
        {token && done.length > 0 && <h2>Answered</h2>}
        {token && done.map((a) => <AlertCard key={a.id} token={token} alert={a} onDone={() => void refresh()} />)}
        <p className="footnote muted">Kineon does not diagnose; the doctor decides.</p>
      </main>
    </Workspace>
  )
}
