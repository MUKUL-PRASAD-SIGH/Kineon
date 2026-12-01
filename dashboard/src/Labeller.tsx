import { useEffect, useRef, useState } from 'react'
import { ApiError, capture, type CaptureLabelName, type CaptureState } from './api'
import Workspace from './Workspace'

// The labeller for training recordings (Model_Training.md, docs/labeling.md). Open /capture while the
// backend runs with KINEON_CAPTURE_DIR set. One button press labels every window that patient id sends next.

const ACTIVITIES: { label: CaptureLabelName; name: string; hint: string; tremor?: boolean }[] = [
  { label: 'rest', name: 'Rest', hint: 'Forearm resting, still' },
  { label: 'tremor_mimic', name: 'Tremor (imitated)', hint: 'Steady 4–6 Hz shake at rest', tremor: true },
  { label: 'postural_bottle', name: 'Postural, bottle', hint: 'Bottle held out, fine shake', tremor: true },
  { label: 'brushing', name: 'Brushing', hint: 'Brush teeth normally' },
  { label: 'writing', name: 'Writing', hint: 'Pen or pencil on paper' },
  { label: 'stirring', name: 'Stirring', hint: 'Cup, then pot' },
  { label: 'walking', name: 'Walking', hint: 'Normal pace, arms free' },
  { label: 'waving', name: 'Waving', hint: 'Hello, different speeds' },
  { label: 'typing', name: 'Typing', hint: 'Laptop or phone' },
  { label: 'other', name: 'Other', hint: 'Note which in the log' },
]
const TARGET_SECONDS = 60
const CODE = /^[a-z0-9_-]{1,32}$/
const SAVED = 'kineon.capture-form'

type Form = { patientId: string; participant: string; session: string }

function loadForm(): Form {
  const empty = { patientId: '', participant: '', session: 's1' }
  try {
    return { ...empty, ...JSON.parse(localStorage.getItem(SAVED) ?? '{}') }
  } catch {
    return empty
  }
}

export default function Labeller() {
  const [form, setForm] = useState<Form>(loadForm)
  const [state, setState] = useState<CaptureState | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [now, setNow] = useState(() => Date.now())
  const poll = useRef<number | undefined>(undefined)

  const ready = form.patientId.trim() !== '' && CODE.test(form.participant) && CODE.test(form.session)
  const patientId = state?.patient_id
  const setAt = state?.set_at

  useEffect(() => {
    try {
      localStorage.setItem(SAVED, JSON.stringify(form))
    } catch {
      // private window: the form just is not remembered
    }
  }, [form])

  useEffect(() => {
    const tick = window.setInterval(() => setNow(Date.now()), 500)
    return () => window.clearInterval(tick)
  }, [])

  useEffect(() => {
    window.clearInterval(poll.current)
    if (!patientId || !setAt) return
    poll.current = window.setInterval(() => {
      capture.get(patientId).then(setState).catch(() => {
        // keep the last state; the next button press shows any error
      })
    }, 3000)
    return () => window.clearInterval(poll.current)
  }, [patientId, setAt])

  async function choose(label: CaptureLabelName) {
    setBusy(true)
    setError(null)
    try {
      setState(await capture.set({ patient_id: form.patientId.trim(), participant: form.participant,
        session: form.session, label }))
    } catch (e) {
      setError(e instanceof ApiError && e.status === 404
        ? 'Capture mode is off. Start the backend with KINEON_CAPTURE_DIR set (see Model_Training.md).'
        : e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const elapsed = state ? Math.max(0, Math.floor((now - Date.parse(state.set_at)) / 1000)) : 0
  const between = !state || state.label === 'none' || state.label === 'unsure'
  const current = ACTIVITIES.find((a) => a.label === state?.label)
  const currentName = !state ? 'Nothing yet' : current?.name ?? (state.label === 'none' ? 'Between activities' : 'Unsure')

  return (
    <Workspace>
      <main className="access-workspace labeller">
        <header className="page-heading">
          <div>
            <h1>Capture labeller</h1>
            <p className="muted">Labels the training windows a phone sends. Use pseudonymous codes, never names.</p>
          </div>
        </header>
        {error && <p role="alert" className="banner error">{error}</p>}

        <section className="surface stack labeller-form" aria-label="Who is recording">
          <label>Patient id in the app
            <input value={form.patientId} onChange={(e) => setForm({ ...form, patientId: e.target.value })}
              placeholder="the id the phone uploads with" autoComplete="off" />
          </label>
          <label>Participant code
            <input value={form.participant} placeholder="p01" autoComplete="off"
              onChange={(e) => setForm({ ...form, participant: e.target.value.toLowerCase() })}
              aria-invalid={form.participant !== '' && !CODE.test(form.participant)} />
          </label>
          <label>Session
            <input value={form.session} placeholder="s1" autoComplete="off"
              onChange={(e) => setForm({ ...form, session: e.target.value.toLowerCase() })}
              aria-invalid={!CODE.test(form.session)} />
          </label>
        </section>

        <section className={`surface labeller-now${between ? '' : ' recording'}`} aria-live="polite">
          <div>
            <p className="muted">Now labelling</p>
            <p className="labeller-current">{currentName}</p>
            {state && <p className="muted">{state.participant} · {state.session} · {state.windows_recorded} windows saved</p>}
          </div>
          {!between && (
            <div className="labeller-timer" aria-label={`${elapsed} seconds`}>
              {elapsed}s
              <span className={elapsed >= TARGET_SECONDS ? 'ok' : 'muted'}>
                {elapsed >= TARGET_SECONDS ? 'done: press Between' : `of ${TARGET_SECONDS}s`}
              </span>
            </div>
          )}
        </section>

        <div className="row">
          <button disabled={!ready || busy} onClick={() => choose('none')} aria-pressed={state?.label === 'none'}>
            Between activities
          </button>
          <button className="quiet" disabled={!ready || busy} onClick={() => choose('unsure')}
            aria-pressed={state?.label === 'unsure'}>Mark unsure</button>
        </div>

        <div className="label-grid" role="group" aria-label="Activity">
          {ACTIVITIES.map((a) => (
            <button key={a.label} className={`label-button${a.tremor ? ' tremor' : ''}`} disabled={!ready || busy}
              aria-pressed={state?.label === a.label} onClick={() => choose(a.label)}>
              <strong>{a.name}</strong>
              <span>{a.hint}</span>
            </button>
          ))}
        </div>
        <p className="footnote muted">
          Press Between before and after each activity, so the switch is not trained on. For each activity: settle in
          for about 5 s, press its button, keep going for 60 s, then press Between. Rules: docs/labeling.md.
        </p>
      </main>
    </Workspace>
  )
}
