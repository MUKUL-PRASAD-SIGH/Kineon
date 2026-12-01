import { useCallback, useEffect, useState } from 'react'
import { auth, type Account, type GuardianInfo, type GuardianInvite } from './api'
import SignIn from './SignIn'
import Workspace from './Workspace'

// The patient's account page (/account): sign in, invite a guardian with a one-time code, see and remove guardians.
// A web stand-in until the phone apps have these screens.

const KEY = 'kineon.patient-token'
const when = (iso: string) => new Date(iso).toLocaleString()

function load(): string | null {
  try { return sessionStorage.getItem(KEY) } catch { return null }
}

export default function PatientAccount() {
  const [token, setToken] = useState<string | null>(load)
  const [account, setAccount] = useState<Account | null>(null)
  const [invite, setInvite] = useState<GuardianInvite | null>(null)
  const [guardians, setGuardians] = useState<GuardianInfo[]>([])
  const [error, setError] = useState<string | null>(null)

  const signOut = useCallback(() => {
    if (token) void auth.logout(token).catch(() => undefined)
    try { sessionStorage.removeItem(KEY) } catch { /* private window */ }
    setToken(null); setAccount(null); setInvite(null); setGuardians([])
  }, [token])

  const refresh = useCallback(async () => {
    if (!token) return
    try {
      const a = await auth.me(token)
      setAccount(a)
      if (a.patient_id) setGuardians(await auth.guardians(token, a.patient_id))
    } catch {
      signOut()
    }
  }, [token, signOut])

  useEffect(() => {
    const first = window.setTimeout(() => void refresh(), 0)
    return () => window.clearTimeout(first)
  }, [refresh])

  async function makeInvite() {
    if (!token || !account?.patient_id) return
    setError(null)
    try { setInvite(await auth.invite(token, account.patient_id)) } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
  }

  async function remove(g: GuardianInfo) {
    if (!token || !account?.patient_id) return
    await auth.removeGuardian(token, account.patient_id, g.id)
    await refresh()
  }

  return (
    <Workspace>
      <main className="access-workspace guardian">
        <header className="page-heading">
          <div>
            <h1>Patient account</h1>
            <p className="muted">Sign in with the patient ID your phone uses, then invite a family member as your guardian.
              They get your tremor alerts and can tell your doctor what happened.</p>
          </div>
          {account && <button className="quiet" onClick={signOut}>Sign out</button>}
        </header>
        {!token && <SignIn role="patient" onSignedIn={(s) => {
          try { sessionStorage.setItem(KEY, s.token) } catch { /* private window */ }
          setToken(s.token); setAccount(s.account)
        }} />}
        {account && (
          <>
            <section className="surface stack" aria-label="Invite a guardian">
              <h2>Invite a guardian</h2>
              <p className="muted">Signed in as {account.email}, patient ID {account.patient_id}. Create a code and give it to
                your guardian. It works once, for 24 hours.</p>
              <button onClick={() => void makeInvite()}>Create invite code</button>
              {invite && <p className="invite-code" aria-live="polite">{invite.code.slice(0, 4)}-{invite.code.slice(4)}
                <span className="muted"> valid until {when(invite.expires_at)}</span></p>}
              {error && <p role="alert" className="error">{error}</p>}
            </section>
            <section className="surface" aria-label="Your guardians">
              <h2>Your guardians</h2>
              {guardians.length === 0 ? <p className="muted">No guardians yet.</p> : (
                <ul className="queue">
                  {guardians.map((g) => (
                    <li key={g.id}>
                      <div><strong>{g.email}</strong><small>linked {when(g.linked_at)}</small></div>
                      <button className="quiet" onClick={() => void remove(g)}>Remove</button>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </>
        )}
      </main>
    </Workspace>
  )
}
