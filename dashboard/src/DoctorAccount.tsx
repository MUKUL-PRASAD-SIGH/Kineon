import { useCallback, useEffect, useState, useSyncExternalStore } from 'react'
import { ApiError, auth, doctorAccount, type Account, type DoctorPatient } from './api'
import SignIn from './SignIn'
import { Icon } from './Workspace'

const subscribeHash = (cb: () => void) => { window.addEventListener('hashchange', cb); return () => window.removeEventListener('hashchange', cb) }
export const authHash = () => { const h = window.location.hash.slice(1); return h === 'login' || h === 'signup' ? h : '' }

// A doctor's own account on the dashboard's start page: sign in, enter a code a patient gave you (their consent to
// share, for the days they chose), and open the files of everyone sharing with you now. The token lasts for the tab.

const KEY = 'kineon.doctor-token'
const day = (iso: string) => new Date(iso).toLocaleDateString()

function load(): string | null {
  try { return sessionStorage.getItem(KEY) } catch { return null }
}

function ago(iso: string | null | undefined): string {
  if (!iso) return 'no readings yet'
  const s = (Date.now() - new Date(iso).getTime()) / 1000
  if (s < 90) return 'just now'
  if (s < 5400) return `${Math.round(s / 60)} min ago`
  if (s < 172800) return `${Math.round(s / 3600)} h ago`
  return `${Math.round(s / 86400)} days ago`
}

function state(p: DoctorPatient): [string, string] {
  if (p.sustained) return ['Sustained tremor now', 'alert-open']
  if (p.open_alerts > 0) return [`${p.open_alerts} alert${p.open_alerts > 1 ? 's' : ''} waiting for the guardian`, 'alert-open']
  if (p.concern) return ['Watching: tremor-like movement', 'alert-unsure']
  return ['Nothing sustained', 'alert-false_positive']
}

export default function DoctorAccount({ onOpen, onAuth }: { onOpen: (patientId: string, token: string) => void; onAuth?: (signedIn: boolean) => void }) {
  const [token, setToken] = useState<string | null>(load)
  const [account, setAccount] = useState<Account | null>(null)
  const [patients, setPatients] = useState<DoctorPatient[] | null>(null)
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const hash = useSyncExternalStore(subscribeHash, authHash)

  useEffect(() => { onAuth?.(token !== null) }, [token, onAuth])

  const signOut = useCallback(() => {
    if (token) void auth.logout(token).catch(() => undefined)
    try { sessionStorage.removeItem(KEY) } catch { /* private window */ }
    setToken(null); setAccount(null); setPatients(null)
  }, [token])

  const refresh = useCallback(async () => {
    if (!token) return
    try {
      const [a, list] = await Promise.all([auth.me(token), doctorAccount.patients(token)])
      setAccount(a)
      setPatients(list)
    } catch (e) {
      if (e instanceof ApiError && (e.status === 401 || e.status === 403)) signOut()
      else setError(e instanceof Error ? e.message : String(e))
    }
  }, [token, signOut])

  useEffect(() => {
    const first = window.setTimeout(() => void refresh(), 0)
    const t = window.setInterval(() => void refresh(), 15000)
    return () => { window.clearTimeout(first); window.clearInterval(t) }
  }, [refresh])

  async function link(e: React.FormEvent) {
    e.preventDefault()
    if (!token) return
    setBusy(true)
    setError(null)
    try {
      await doctorAccount.link(token, code)
      setCode('')
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  if (!token) {
    if (hash) {
      return (
        <section className="auth-page" aria-label="Doctor sign in">
          <a className="auth-back" href="#patient-access" onClick={() => window.history.replaceState(null, '', window.location.pathname)}>
            <Icon name="back" />Back
          </a>
          <SignIn key={hash} role="doctor" initialMode={hash === 'signup' ? 'register' : 'signin'}
            onMode={(m) => window.history.replaceState(null, '', m === 'register' ? '#signup' : '#login')}
            onSignedIn={(s) => {
              try { sessionStorage.setItem(KEY, s.token) } catch { /* private window */ }
              window.history.replaceState(null, '', window.location.pathname)
              setToken(s.token); setAccount(s.account)
            }} />
        </section>
      )
    }
    return (
      <section className="surface stack doctor-account auth-choice" aria-label="Doctor account">
        <h2>Your patients</h2>
        <p className="muted">Log in with a doctor account to see the patients who share with you. Patients share by giving
          you a code from their Kineon account, for the days they choose, and they can stop at any time.</p>
        <div className="row">
          <a className="text-action auth-cta" href="#login">Log in</a>
          <a className="text-action auth-cta alt" href="#signup">Sign up</a>
        </div>
      </section>
    )
  }

  return (
    <section className="surface stack doctor-account" aria-label="Your patients">
      <div className="row spread">
        <div>
          <h2>Your patients</h2>
          <p className="muted">{account ? `${account.display_name ?? account.email}. ` : ''}Patients who share their
            tremor data with you now.</p>
        </div>
        <button className="quiet" onClick={signOut}>Sign out</button>
      </div>
      <form className="row" onSubmit={(e) => void link(e)} aria-label="Add a patient">
        <label className="grow">Patient's share code
          <input value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder="ABCD-2345"
            maxLength={12} autoComplete="off" />
        </label>
        <button type="submit" disabled={busy || code.replace(/[^A-Z0-9]/g, '').length !== 8}>Add patient</button>
      </form>
      {error && <p role="alert" className="error">{error}</p>}
      {patients && patients.length === 0 && (
        <p className="muted">No patients yet. Ask a patient to create a code under Patient account → Share with a doctor.</p>
      )}
      {patients && patients.length > 0 && (
        <ul className="queue doctor-patients">
          {patients.map((p) => {
            const [label, cls] = state(p)
            return (
              <li key={p.patient_id}>
                <div>
                  <strong>{p.patient_id}</strong>
                  <span className={`status-chip ${cls}`}>{label}</span>
                  <small>
                    Last reading {ago(p.last_reading_at)}
                    {p.tremor_minutes_today != null && ` · ${Math.round(p.tremor_minutes_today)} min tremor today`}
                    {` · ${p.guardians} guardian${p.guardians === 1 ? '' : 's'}`}
                    {` · shared until ${day(p.expires_at)}`}{p.share_record ? ' · with medical record' : ''}
                  </small>
                </div>
                <button onClick={() => onOpen(p.patient_id, token)}>Open file</button>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
