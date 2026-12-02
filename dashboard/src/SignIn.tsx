import { useState } from 'react'
import { Icon } from './Workspace'
import { auth, type AuthSession, type Role } from './api'

// Sign in or create an account (patient, guardian or doctor). Used by /account, /guardian and the doctor dashboard.
const PAGE: Record<Role, string> = {
  patient: 'That is a patient account. Use the Patient account page (/account).',
  guardian: 'That is a guardian account. Use the Guardian alerts page (/guardian).',
  doctor: 'That is a doctor account. Use the doctor dashboard (/).',
}

const WHO: Record<Role, { title: string; welcome: string; create: string }> = {
  patient: { title: 'Patient account', welcome: 'Sign in to share your tremor data and manage who can see it.', create: 'Create your patient account and link it to your phone app.' },
  guardian: { title: 'Guardian account', welcome: 'Sign in to see alerts for the people you look after.', create: 'Create a guardian account to receive alerts and answer them.' },
  doctor: { title: 'Doctor account', welcome: 'Sign in to open the files of patients who share with you.', create: 'Create a doctor account. Patients choose to share with you with a code.' },
}

function strength(pw: string): [number, string] {
  let n = 0
  if (pw.length >= 8) n++
  if (pw.length >= 12) n++
  if (/[a-z]/.test(pw) && /[A-Z]/.test(pw)) n++
  if (/\d/.test(pw) && /[^A-Za-z0-9]/.test(pw)) n++
  return [n, ['Too short', 'Weak', 'Fair', 'Good', 'Strong'][pw.length < 8 ? 0 : Math.max(1, n)]]
}

export default function SignIn({ role, onSignedIn, initialMode = 'signin', onMode }: {
  role: Role; onSignedIn: (s: AuthSession) => void; initialMode?: 'signin' | 'register'; onMode?: (m: 'signin' | 'register') => void
}) {
  const [mode, setMode] = useState<'signin' | 'register'>(initialMode)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [patientId, setPatientId] = useState('')
  const [name, setName] = useState('')
  const [confirm, setConfirm] = useState('')
  const [show, setShow] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    if (mode === 'register' && password !== confirm) { setError('The two passwords do not match.'); return }
    setBusy(true)
    setError(null)
    try {
      const session = mode === 'signin'
        ? await auth.login(email.trim(), password)
        : await auth.register({
          email: email.trim(), password, role,
          ...(role === 'patient' ? { patient_id: patientId.trim() } : {}),
          ...(role === 'doctor' && name.trim() ? { display_name: name.trim() } : {}),
        })
      if (session.account.role !== role) {
        setError(PAGE[session.account.role])
        return
      }
      onSignedIn(session)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  const who = WHO[role]
  const register = mode === 'register'
  const [level, levelText] = strength(password)
  const mismatch = register && confirm.length > 0 && confirm !== password
  const switchMode = (m: 'signin' | 'register') => { setMode(m); onMode?.(m); setError(null); setConfirm('') }
  return (
    <form className="signin" onSubmit={(e) => void submit(e)} aria-label={register ? 'Create account' : 'Sign in'}>
      <div className="signin-head">
        <span className="metric-icon violet"><Icon name={role === 'doctor' ? 'record' : 'person'} /></span>
        <div>
          <h2>{who.title}</h2>
          <p className="muted">{register ? who.create : who.welcome}</p>
        </div>
      </div>
      <div className="signin-tabs" role="tablist" aria-label="Sign in or create an account" data-mode={mode}>
        <span className="signin-thumb" aria-hidden="true" />
        <button type="button" role="tab" aria-selected={!register} onClick={() => switchMode('signin')}>Sign in</button>
        <button type="button" role="tab" aria-selected={register} onClick={() => switchMode('register')}>Create account</button>
      </div>
      <div className="signin-fields" key={mode}>
        {register && role === 'doctor' && (
          <label>Your name and clinic
            <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={80}
              placeholder="Dr A. Rao, City Clinic" autoComplete="name" />
            <small>Patients see this when they share with you.</small>
          </label>
        )}
        <label>Email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username"
            placeholder="you@example.com" required />
        </label>
        <label>Password
          <span className="pw">
            <input type={show ? 'text' : 'password'} value={password} onChange={(e) => setPassword(e.target.value)} required
              minLength={register ? 8 : 1} autoComplete={register ? 'new-password' : 'current-password'}
              placeholder={register ? 'At least 8 characters' : 'Your password'} />
            <button type="button" className="quiet pw-toggle" onClick={() => setShow(!show)}
              aria-label={show ? 'Hide password' : 'Show password'} aria-pressed={show}>{show ? 'Hide' : 'Show'}</button>
          </span>
        </label>
        {register && password && (
          <div className="pw-meter" data-level={level} aria-live="polite">
            <span><i /><i /><i /><i /></span><small>{levelText}</small>
          </div>
        )}
        {register && (
          <label>Confirm password
            <input type={show ? 'text' : 'password'} value={confirm} onChange={(e) => setConfirm(e.target.value)} required
              autoComplete="new-password" aria-invalid={mismatch} placeholder="Type it again" />
            {mismatch && <small className="error">Passwords do not match yet.</small>}
          </label>
        )}
        {register && role === 'patient' && (
          <label>Patient ID
            <input value={patientId} onChange={(e) => setPatientId(e.target.value)} required autoComplete="off"
              placeholder="From your phone app" />
            <small>The ID your phone app uses, so your readings are linked to this account.</small>
          </label>
        )}
      </div>
      {error && <p role="alert" className="banner error">{error}</p>}
      <button type="submit" className="signin-submit" disabled={busy}>
        {busy ? <><span className="spinner" aria-hidden="true" />{register ? 'Creating account…' : 'Signing in…'}</>
          : <>{register ? 'Create account' : 'Sign in'}<Icon name="arrow" /></>}
      </button>
      <p className="signin-switch muted">
        {register ? 'Already have an account?' : 'New here?'}{' '}
        <button type="button" className="link" onClick={() => switchMode(register ? 'signin' : 'register')}>
          {register ? 'Sign in' : 'Create an account'}
        </button>
      </p>
    </form>
  )
}
