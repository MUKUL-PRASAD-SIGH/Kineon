import { useCallback, useEffect, useState } from 'react'
import { auth, type Account, type DoctorInvite, type DoctorShare, type GuardianInfo, type GuardianInvite } from './api'
import CalmVoice from './CalmVoice'
import SignIn from './SignIn'
import Workspace from './Workspace'

// The patient's account page (/account): sign in, invite a guardian with a one-time code, see and remove guardians,
// and share with a doctor (consent: a one-time code, for the days chosen, with or without the medical record).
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
  const [doctors, setDoctors] = useState<DoctorShare[]>([])
  const [days, setDays] = useState(90)
  const [shareRecord, setShareRecord] = useState(true)
  const [agreed, setAgreed] = useState(false)
  const [doctorInvite, setDoctorInvite] = useState<DoctorInvite | null>(null)
  const [error, setError] = useState<string | null>(null)

  const signOut = useCallback(() => {
    if (token) void auth.logout(token).catch(() => undefined)
    try { sessionStorage.removeItem(KEY) } catch { /* private window */ }
    setToken(null); setAccount(null); setInvite(null); setGuardians([]); setDoctors([]); setDoctorInvite(null)
  }, [token])

  const refresh = useCallback(async () => {
    if (!token) return
    try {
      const a = await auth.me(token)
      setAccount(a)
      if (a.patient_id) {
        const [g, d] = await Promise.all([auth.guardians(token, a.patient_id), auth.doctors(token, a.patient_id)])
        setGuardians(g)
        setDoctors(d)
      }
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

  async function shareWithDoctor() {
    if (!token || !account?.patient_id) return
    setError(null)
    try {
      setDoctorInvite(await auth.inviteDoctor(token, account.patient_id, { access_days: days, share_record: shareRecord }))
      setAgreed(false)
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
  }

  async function stopSharing(d: DoctorShare) {
    if (!token || !account?.patient_id) return
    await auth.stopSharing(token, account.patient_id, d.doctor_id)
    await refresh()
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
            {token && account.patient_id && <CalmVoice token={token} patientId={account.patient_id} />}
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
            <section className="surface stack" aria-label="Share with a doctor">
              <h2>Share with a doctor</h2>
              <p className="muted">Your doctor creates a doctor account on the Kineon dashboard. Create a code here and
                give it to them. It works once, for 24 hours.</p>
              <div className="row">
                <label>Share for
                  <select value={days} onChange={(e) => { setDays(Number(e.target.value)); setAgreed(false) }}>
                    {[[7, '1 week'], [30, '1 month'], [90, '3 months'], [180, '6 months'], [365, '1 year']].map(([d, t]) =>
                      <option key={d} value={d}>{t}</option>)}
                  </select>
                </label>
                <label className="check">
                  <input type="checkbox" checked={shareRecord} onChange={(e) => { setShareRecord(e.target.checked); setAgreed(false) }} />
                  Include my medical record (diagnosis, medicines, emergency contacts)
                </label>
              </div>
              <p className="consent-text">I let the doctor who enters this code see my tremor history, daily summaries,
                alerts with my guardians' answers, and who my guardians are{shareRecord ? ', and my medical record' : ''},
                for {days} days. Kineon does not diagnose. I can stop sharing at any time here.</p>
              <label className="check">
                <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
                I agree
              </label>
              <button onClick={() => void shareWithDoctor()} disabled={!agreed}>Create doctor code</button>
              {doctorInvite && <p className="invite-code" aria-live="polite">{doctorInvite.code.slice(0, 4)}-{doctorInvite.code.slice(4)}
                <span className="muted"> valid until {when(doctorInvite.expires_at)}; access for {doctorInvite.access_days} days
                  {doctorInvite.share_record ? ', with your medical record' : ', without your medical record'}</span></p>}
            </section>
            <section className="surface" aria-label="Doctors you share with">
              <h2>Doctors you share with</h2>
              {doctors.length === 0 ? <p className="muted">You are not sharing with a doctor.</p> : (
                <ul className="queue">
                  {doctors.map((d) => (
                    <li key={d.doctor_id}>
                      <div><strong>{d.display_name ?? d.email}</strong>
                        <small>{d.email} · since {when(d.granted_at)} · until {when(d.expires_at)}
                          {d.share_record ? ' · with medical record' : ''}</small></div>
                      <button className="quiet" onClick={() => void stopSharing(d)}>Stop sharing</button>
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
