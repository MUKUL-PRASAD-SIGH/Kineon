import { useEffect, useRef, useState } from 'react'
import { ApiError, capture, model, type CaptureLabelName, type CaptureState, type ModelDecision, type TremorVariant } from './api'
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
// Everyday look-alikes (docs/false-positives.md). Each is saved under a NOT-tremor label with a detail tag, so it is
// analysed on its own but can never be counted as tremor. The backend refuses a detail on tremor labels.
type LookAlike = { label: CaptureLabelName; detail: string; name: string }
const LOOK_ALIKES: { group: string; items: LookAlike[] }[] = [
  { group: 'Rides and vibration', items: [
    { label: 'other', detail: 'auto_rickshaw', name: 'Auto-rickshaw ride' },
    { label: 'other', detail: 'bus', name: 'Bus ride' },
    { label: 'other', detail: 'car_passenger', name: 'Car, passenger' },
    { label: 'other', detail: 'two_wheeler', name: 'Two-wheeler, pillion' },
    { label: 'other', detail: 'train_metro', name: 'Train or metro' },
    { label: 'brushing', detail: 'electric_toothbrush', name: 'Electric toothbrush' },
    { label: 'other', detail: 'phone_vibrating', name: 'Phone vibrating in hand' },
    { label: 'other', detail: 'mixer_grinder', name: 'Holding a running mixer' },
    { label: 'other', detail: 'hair_dryer', name: 'Hair dryer' },
  ] },
  { group: 'Hands at work', items: [
    { label: 'other', detail: 'washing_hands', name: 'Washing hands' },
    { label: 'other', detail: 'washing_dishes', name: 'Washing dishes' },
    { label: 'other', detail: 'washing_clothes', name: 'Washing clothes by hand' },
    { label: 'other', detail: 'chopping', name: 'Chopping vegetables' },
    { label: 'other', detail: 'kneading_dough', name: 'Kneading dough' },
    { label: 'other', detail: 'rolling_roti', name: 'Rolling rotis' },
    { label: 'other', detail: 'grinding', name: 'Grinding (sil-batta)' },
    { label: 'other', detail: 'eating_with_hand', name: 'Eating with the hand' },
    { label: 'other', detail: 'combing_hair', name: 'Combing hair' },
    { label: 'other', detail: 'shaving_makeup', name: 'Shaving or make-up' },
    { label: 'other', detail: 'knitting_sewing', name: 'Knitting or sewing' },
    { label: 'other', detail: 'scratching', name: 'Scratching' },
    { label: 'other', detail: 'wiping_sweeping', name: 'Wiping or sweeping' },
    { label: 'other', detail: 'instrument', name: 'Playing an instrument' },
    { label: 'other', detail: 'phone_gaming', name: 'Phone gaming' },
  ] },
  { group: 'Body and gestures', items: [
    { label: 'other', detail: 'talking_gestures', name: 'Talking with gestures' },
    { label: 'other', detail: 'clapping', name: 'Clapping' },
    { label: 'other', detail: 'tapping_watch', name: 'Tapping the watch' },
    { label: 'rest', detail: 'after_exercise', name: 'Resting after exercise' },
  ] },
]
const TARGET_SECONDS = 60
const CODE = /^[a-z0-9_-]{1,32}$/
const SAVED = 'kineon.capture-form'

type Form = {
  patientId: string; participant: string; session: string
  wrist: '' | 'left' | 'right'; dominant: '' | 'yes' | 'no'; strap: '' | 'snug' | 'loose'
}
const TREMOR_LABELS: CaptureLabelName[] = ['tremor_mimic', 'postural_bottle']
// Vary the imitation so the model learns tremor, not one person's way of shaking.
const VARIANTS: { value: TremorVariant; name: string }[] = [
  { value: 'slow_fine', name: 'Slow, fine' },
  { value: 'slow_large', name: 'Slow, large' },
  { value: 'fast_fine', name: 'Fast, fine' },
  { value: 'fast_large', name: 'Fast, large' },
  { value: 'during_movement', name: 'During movement' },
]

function loadForm(): Form {
  const empty: Form = { patientId: '', participant: '', session: 's1', wrist: '', dominant: '', strap: '' }
  try {
    return { ...empty, ...JSON.parse(localStorage.getItem(SAVED) ?? '{}') }
  } catch {
    return empty
  }
}

const DECISION_NAME: Record<ModelDecision['decision'], string> = {
  tremor: 'Tremor', not_tremor: 'Not tremor', not_sure: 'Not sure', quality: 'Bad signal', rules_only: 'Rules only',
}
const labelName = (l: string | null | undefined) =>
  !l ? '—' : l === 'none' ? 'Between' : ACTIVITIES.find((a) => a.label === l)?.name ?? l
const rulesText = (d: ModelDecision) =>
  d.rules_status === 'ok' ? `score ${Math.round(d.rules_score ?? 0)}` : `refused (${(d.rules_reason ?? '').replace(/_/g, ' ')})`

/** Live check of the model: the latest windows from this patient id, the model's answer next to the rules. */
function ModelPanel({ patientId }: { patientId: string }) {
  const [rows, setRows] = useState<ModelDecision[]>([])
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    if (!patientId) return
    const load = () => model.recent(patientId).then((r) => { setRows(r); setFailed(false) }).catch(() => setFailed(true))
    load()
    const t = window.setInterval(load, 3000)
    return () => window.clearInterval(t)
  }, [patientId])
  const version = rows.find((r) => r.model_version)?.model_version
  return (
    <section className="surface model-panel" aria-label="Model decisions" aria-live="polite">
      <h2>Model decisions</h2>
      <p className="muted">{version ? `Model ${version}. ` : 'No model on watch windows yet: the rules decide. '}
        Latest windows from {patientId}, newest first. Probability is the model's tremor probability.</p>
      {failed && <p className="muted">Can't reach the backend.</p>}
      {rows.length === 0 ? <p className="muted">No windows yet. Start live on the watch.</p> : (
        <table className="model-table">
          <thead><tr><th>Time</th><th>Labelled</th><th>Model</th><th>Probability</th><th>Rules</th><th>App shows</th></tr></thead>
          <tbody>
            {rows.map((d) => (
              <tr key={d.started_at + d.source}>
                <td>{new Date(d.started_at).toLocaleTimeString()}</td>
                <td>{labelName(d.label)}</td>
                <td><span className={`decision decision-${d.decision}`}>{DECISION_NAME[d.decision]}</span></td>
                <td>{d.probability == null ? '—' : d.probability.toFixed(3)}</td>
                <td>{rulesText(d)}</td>
                <td>{d.final_status === 'ok' ? `score ${Math.round(d.final_score ?? 0)}` : 'Not enough data'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

export default function Labeller() {
  const [form, setForm] = useState<Form>(loadForm)
  const [variant, setVariant] = useState<TremorVariant>('slow_fine')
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

  async function choose(label: CaptureLabelName, detail?: string) {
    setBusy(true)
    setError(null)
    try {
      setState(await capture.set({
        patient_id: form.patientId.trim(), participant: form.participant, session: form.session, label,
        detail: detail ?? null, variant: TREMOR_LABELS.includes(label) ? variant : null,
        wrist: form.wrist || null, strap: form.strap || null,
        dominant_hand: form.dominant === '' ? null : form.dominant === 'yes',
      }))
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
  const lookAlike = LOOK_ALIKES.flatMap((g) => g.items).find((a) => a.detail === state?.detail)
  const current = ACTIVITIES.find((a) => a.label === state?.label)
  const currentName = !state ? 'Nothing yet'
    : lookAlike ? `${lookAlike.name} (look-alike, not tremor)`
    : current?.name ?? (state.label === 'none' ? 'Between activities' : 'Unsure')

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

        <section className="surface labeller-conditions" aria-label="Recording conditions">
          <label>Wrist
            <select value={form.wrist} onChange={(e) => setForm({ ...form, wrist: e.target.value as Form['wrist'] })}>
              <option value="">not set</option><option value="left">Left</option><option value="right">Right</option>
            </select>
          </label>
          <label>Dominant hand
            <select value={form.dominant} onChange={(e) => setForm({ ...form, dominant: e.target.value as Form['dominant'] })}>
              <option value="">not set</option><option value="yes">Yes</option><option value="no">No</option>
            </select>
          </label>
          <label>Strap
            <select value={form.strap} onChange={(e) => setForm({ ...form, strap: e.target.value as Form['strap'] })}>
              <option value="">not set</option><option value="snug">Snug</option><option value="loose">Loose</option>
            </select>
          </label>
          <label>Tremor style (for the two tremor buttons)
            <select value={variant} onChange={(e) => setVariant(e.target.value as TremorVariant)}>
              {VARIANTS.map((v) => <option key={v.value} value={v.value}>{v.name}</option>)}
            </select>
          </label>
        </section>

        <section className={`surface labeller-now${between ? '' : ' recording'}`} aria-live="polite">
          <div>
            <p className="muted">Now labelling</p>
            <p className="labeller-current">{currentName}</p>
            {state && <p className="muted">{state.participant} · {state.session}
              {state.variant ? ` · ${VARIANTS.find((v) => v.value === state.variant)?.name}` : ''}
              {state.wrist ? ` · ${state.wrist} wrist` : ''}{state.strap ? ` · ${state.strap}` : ''}
              {' '}· {state.windows_recorded} windows saved</p>}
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

        {form.patientId.trim() && <ModelPanel patientId={form.patientId.trim()} />}

        <div className="label-grid" role="group" aria-label="Activity">
          {ACTIVITIES.map((a) => (
            <button key={a.label} className={`label-button${a.tremor ? ' tremor' : ''}`} disabled={!ready || busy}
              aria-pressed={state?.label === a.label && !state?.detail} onClick={() => choose(a.label)}>
              <strong>{a.name}</strong>
              <span>{a.hint}</span>
            </button>
          ))}
        </div>
        <section className="look-alikes" aria-label="Look-alikes">
          <h2>Look-alikes</h2>
          <p className="muted">Everyday movements that can look like tremor on a wrist. Each is saved as not tremor, with its
            name kept, so the comparison can report how often each one fools a model.</p>
          {LOOK_ALIKES.map((g) => (
            <div key={g.group}>
              <h3>{g.group}</h3>
              <div className="label-grid look-alike-grid" role="group" aria-label={g.group}>
                {g.items.map((a) => (
                  <button key={a.detail} className="label-button look-alike" disabled={!ready || busy}
                    aria-pressed={state?.detail === a.detail} onClick={() => choose(a.label, a.detail)}>
                    <strong>{a.name}</strong>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </section>
        <p className="footnote muted">
          Press Between before and after each activity, so the switch is not trained on. For each activity: settle in
          for about 5 s, press its button, keep going for 60 s, then press Between. Rules: docs/labeling.md.
        </p>
      </main>
    </Workspace>
  )
}
