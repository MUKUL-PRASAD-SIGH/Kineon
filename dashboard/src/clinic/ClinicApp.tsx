// Kineon Clinic (/clinic): a demo doctor dashboard that runs on this computer. A doctor signs in, adds a patient by
// the share code the patient made (their consent, for the days they chose), and opens a live file with trends, the
// raw signal behind every reading, emergencies and the medical record. The original dashboard stays at /.
import { useState } from 'react'
import DoctorAccount from '../DoctorAccount'
import ClinicFile from './ClinicFile'
import './clinic.css'

const KEY = 'kineon.doctor-token'

export default function ClinicApp() {
  const [open, setOpen] = useState<{ patientId: string; token: string } | null>(null)
  const signedOut = () => {
    try { sessionStorage.removeItem(KEY) } catch { /* private window */ }
    setOpen(null)
  }
  return (
    <main className="clinic">
      <div className="clinic-brand">
        <strong>Kineon Clinic</strong>
        <span className="muted">Demo doctor dashboard · runs on this computer · tracking, not diagnosis</span>
      </div>
      {open
        ? <ClinicFile key={open.patientId} patientId={open.patientId} token={open.token} onBack={() => setOpen(null)} onSignedOut={signedOut} />
        : <DoctorAccount onOpen={(patientId, token) => { setOpen({ patientId, token }); window.scrollTo(0, 0) }} />}
    </main>
  )
}
