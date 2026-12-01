import { useState } from 'react'
import { auth, type AuthSession, type Role } from './api'

// Sign in or create an account (patient, guardian or doctor). Used by /account, /guardian and the doctor dashboard.
const PAGE: Record<Role, string> = {
  patient: 'That is a patient account. Use the Patient account page (/account).',
  guardian: 'That is a guardian account. Use the Guardian alerts page (/guardian).',
  doctor: 'That is a doctor account. Use the doctor dashboard (/).',
}

export default function SignIn({ role, onSignedIn }: { role: Role; onSignedIn: (s: AuthSession) => void }) {
  const [mode, setMode] = useState<'signin' | 'register'>('signin')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [patientId, setPatientId] = useState('')
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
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

  return (
    <form className="surface stack" onSubmit={(e) => void submit(e)} aria-label="Sign in">
      <div className="segmented" role="group" aria-label="Sign in or create an account">
        <button type="button" aria-pressed={mode === 'signin'} onClick={() => setMode('signin')}>Sign in</button>
        <button type="button" aria-pressed={mode === 'register'} onClick={() => setMode('register')}>Create account</button>
      </div>
      <label>Email
        <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required />
      </label>
      <label>Password {mode === 'register' && <span className="muted">(at least 8 characters)</span>}
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required
          minLength={mode === 'register' ? 8 : 1} autoComplete={mode === 'register' ? 'new-password' : 'current-password'} />
      </label>
      {mode === 'register' && role === 'patient' && (
        <label>Patient ID <span className="muted">(the ID your phone app uses)</span>
          <input value={patientId} onChange={(e) => setPatientId(e.target.value)} required autoComplete="off" />
        </label>
      )}
      {mode === 'register' && role === 'doctor' && (
        <label>Your name and clinic <span className="muted">(patients see this when they share)</span>
          <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={80}
            placeholder="Dr A. Rao, City Clinic" autoComplete="name" />
        </label>
      )}
      {error && <p role="alert" className="error">{error}</p>}
      <button type="submit" disabled={busy}>{mode === 'signin' ? 'Sign in' : 'Create account'}</button>
    </form>
  )
}
