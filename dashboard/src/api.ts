import type { components } from './api-types'

type S = components['schemas']
export type Timeline = S['Timeline']
export type TimelinePoint = S['TimelinePoint']
export type Baseline = S['Baseline']
export type Report = S['Report']
export type ReviewItem = S['ReviewItem']
export type VerifyResult = S['VerifyResult']
export type MedicalRecord = S['MedicalRecord']
export type LinkCreated = S['LinkCreated']
export type LinkStatus = S['LinkStatus']
export type Lang = NonNullable<S['Report']['lang']>
export type Verdict = S['ReviewVerdict']['label']
export type ExportFormat = 'pdf' | 'csv' | 'png'
export type CaptureLabel = S['CaptureLabel']
export type CaptureLabelName = CaptureLabel['label']
export type CaptureState = S['CaptureState']
export type TremorVariant = NonNullable<CaptureLabel['variant']>
export type Alert = S['Alert']
export type AlertVerdict = S['AlertVerdict']
export type MonitorStatus = S['MonitorStatus']
export type DailySummary = S['DailySummary']
export type DaySummary = S['DaySummary']
export type ClinicalReplay = S['ClinicalReplay']
export type DoctorReading = S['DoctorReading']
export type RawWindow = S['RawWindow']
export type Emergency = S['Emergency']
export type GuardianLive = S['GuardianLive']
export type VisitSummary = S['VisitSummary']
export type VisitPeriod = S['VisitPeriod']
export type VisitBin = S['VisitBin']

export type LiveLink = { token: string; linkId: string; claimSecret: string }
/** An open patient file: by clinic key, or by a signed-in doctor the patient shares with (doctorToken). */
export type Session = { patientId: string; clinicKey: string | null; doctorToken?: string; live?: LiveLink }

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

const enc = encodeURIComponent

async function check(res: Response): Promise<Response> {
  if (res.ok) return res
  const body = await res.json().catch(() => null)
  const detail = typeof body?.detail === 'string' ? body.detail : res.statusText
  throw new ApiError(res.status, detail)
}

const json = async <T>(res: Response): Promise<T> => (await check(res)).json()

function call(method: string, url: string, opts: { clinicKey?: string | null; token?: string; claim?: string; body?: unknown } = {}) {
  const headers: Record<string, string> = {}
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json'
  if (opts.token) headers.Authorization = `Bearer ${opts.token}`
  if (opts.clinicKey) headers['X-Clinic-Key'] = opts.clinicKey
  if (opts.claim) headers['X-Claim-Secret'] = opts.claim
  return fetch(url, { method, headers, cache: 'no-store', body: opts.body === undefined ? undefined : JSON.stringify(opts.body) })
}

/** Asking a patient for access. The doctor reads the code to the patient, who approves it in their app. */
export const link = {
  request: (patientId: string, doctorName: string, clinicKey: string) =>
    call('POST', '/v1/links', { clinicKey, body: { patient_id: patientId, doctor_name: doctorName } }).then(json<LinkCreated>),
  status: (linkId: string, claim: string) => call('GET', `/v1/links/${enc(linkId)}`, { claim }).then(json<LinkStatus>),
  confirm: (linkId: string, claim: string) =>
    call('POST', `/v1/links/${enc(linkId)}/confirm`, { claim }).then(json<{ token: string; expires_at: string }>),
  end: (linkId: string, claim: string) => call('DELETE', `/v1/links/${enc(linkId)}`, { claim }).then(check),
}

/** Capture mode: label the training windows a patient id sends. Works only when the backend has KINEON_CAPTURE_DIR set. */
/** The latest windows' decisions for one patient id: the model's answer and probability next to the rules. */
export type ModelDecision = S['ModelDecision']
export const model = {
  recent: (patientId: string, limit = 12) =>
    call('GET', `/v2/model/recent?patient_id=${enc(patientId)}&limit=${limit}`).then(json<ModelDecision[]>),
}

export const capture = {
  set: (body: CaptureLabel) => call('POST', '/v2/capture/label', { body }).then(json<CaptureState>),
  get: (patientId: string) => call('GET', '/v2/capture/label?patient_id=' + enc(patientId)).then(json<CaptureState>),
}

export type Account = S['Account']
export type AuthSession = S['AuthSession']
export type GuardianInvite = S['GuardianInvite']
export type GuardianInfo = S['GuardianInfo']
export type DoctorInvite = S['DoctorInvite']
export type DoctorShare = S['DoctorShare']
export type DoctorPatient = S['DoctorPatient']
export type Role = Account['role']

/** Patient and guardian sign-in (backend /v2/auth). The token lives for the browser tab only. */
export const auth = {
  register: (body: { email: string; password: string; role: Role; patient_id?: string; display_name?: string }) =>
    call('POST', '/v2/auth/register', { body }).then(json<AuthSession>),
  login: (email: string, password: string) =>
    call('POST', '/v2/auth/login', { body: { email, password } }).then(json<AuthSession>),
  me: (token: string) => call('GET', '/v2/auth/me', { token }).then(json<Account>),
  logout: (token: string) => call('POST', '/v2/auth/logout', { token }).then(check),
  invite: (token: string, patientId: string) =>
    call('POST', `/v2/patients/${enc(patientId)}/guardian-invites`, { token }).then(json<GuardianInvite>),
  guardians: (token: string, patientId: string) =>
    call('GET', `/v2/patients/${enc(patientId)}/guardians`, { token }).then(json<GuardianInfo[]>),
  removeGuardian: (token: string, patientId: string, guardianId: string) =>
    call('DELETE', `/v2/patients/${enc(patientId)}/guardians/${enc(guardianId)}`, { token }).then(check),
  link: (token: string, code: string) => call('POST', '/v2/guardian/links', { token, body: { code } }).then(json<Account>),
  /** The patient's consent to share with a doctor: a one-time code, for access_days, with or without the record. */
  inviteDoctor: (token: string, patientId: string, body: { access_days: number; share_record: boolean }) =>
    call('POST', `/v2/patients/${enc(patientId)}/doctor-invites`, { token, body }).then(json<DoctorInvite>),
  doctors: (token: string, patientId: string) =>
    call('GET', `/v2/patients/${enc(patientId)}/doctors`, { token }).then(json<DoctorShare[]>),
  stopSharing: (token: string, patientId: string, doctorId: string) =>
    call('DELETE', `/v2/patients/${enc(patientId)}/doctors/${enc(doctorId)}`, { token }).then(check),
}

/** A doctor's own account: patients who shared with them, and linking with a patient's code. */
export const doctorAccount = {
  patients: (token: string) => call('GET', '/v2/doctor/patients', { token }).then(json<DoctorPatient[]>),
  link: (token: string, code: string) => call('POST', '/v2/doctor/links', { token, body: { code } }).then(json<DoctorPatient>),
}

/** The guardian's view: sustained-tremor alerts to confirm or mark as false positives. Needs a guardian sign-in. */
export const guardian = {
  alerts: (token: string, patientId: string) =>
    call('GET', `/v2/patients/${enc(patientId)}/alerts`, { token }).then(json<Alert[]>),
  status: (token: string, patientId: string) =>
    call('GET', `/v2/patients/${enc(patientId)}/status`, { token }).then(json<MonitorStatus>),
  verdict: (token: string, alertId: string, body: AlertVerdict) =>
    call('POST', `/v2/alerts/${enc(alertId)}/verdict`, { token, body }).then(json<Alert>),
  /** The clinical replay playing into this patient (a real patient's recording), or null when there is none. */
  replay: (token: string, patientId: string) =>
    call('GET', `/v2/patients/${enc(patientId)}/clinical-replay`, { token }).then(json<ClinicalReplay>)
      .catch((e: unknown) => { if (e instanceof ApiError && e.status === 404) return null; throw e }),
  /** The one live poll: newest watch reading (real or simulated), quiet / watching / emergency. */
  live: (token: string, patientId: string) =>
    call('GET', `/v2/patients/${enc(patientId)}/live`, { token }).then(json<GuardianLive>),
}

/** Calm Mode voice: a fixed breathing guide, spoken by ElevenLabs on the server and cached there. No patient data. */
export const calm = {
  /** MP3 audio. 503: the server has no ElevenLabs key; 502: the voice provider failed. */
  voice: async (lang: Lang) => (await check(await call('GET', `/v1/calm/script?lang=${enc(lang)}`))).blob(),
}

export function doctorApi(patientId: string, clinicKey: string | null, doctorToken?: string) {
  // A doctor account uses the /v2 twins of the file routes with its sign-in token; the clinic key keeps /v1.
  const base = `/${doctorToken ? 'v2' : 'v1'}/doctor/patients/${enc(patientId)}`
  const access = doctorToken ? { token: doctorToken } : { clinicKey }
  return {
    guardians: () => call('GET', `/v2/doctor/patients/${enc(patientId)}/guardians`, access).then(json<GuardianInfo[]>),
    timeline: () => call('GET', `${base}/timeline`, access).then(json<Timeline>),
    baseline: () => call('GET', `${base}/baseline`, access).then(json<Baseline>),
    live: (token: string) => call('GET', `${base}/live`, { ...access, token }).then(json<TimelinePoint | null>),
    record: () =>
      call('GET', `${base}/record`, access).then(async (r) => {
        if (r.status === 404 || (doctorToken && r.status === 403)) return null  // none saved, or not shared
        return json<MedicalRecord>(r)
      }),
    report: (lang: Lang) => call('POST', `${base}/report?lang=${lang}`, access).then(json<Report>),
    queue: () => call('GET', `${base}/review-queue`, access).then(json<ReviewItem[]>),
    alerts: () => call('GET', `/v2/doctor/patients/${enc(patientId)}/alerts`, access).then(json<Alert[]>),
    // Local days in the browser's time zone (getTimezoneOffset is minutes behind UTC, so negate it).
    daily: (days = 14) =>
      call('GET', `/v2/doctor/patients/${enc(patientId)}/daily?days=${days}&tz_offset_minutes=${-new Date().getTimezoneOffset()}`, access)
        .then(json<DailySummary>),
    verdict: (id: string, label: Verdict) =>
      call('POST', `${base}/review-queue/${enc(id)}`, { ...access, body: { label } }).then(check),
    exportFile: async (format: ExportFormat) => {
      const res = await check(await call('POST', `${base}/export?format=${format}`, access))
      return { blob: await res.blob(), digest: res.headers.get('X-Report-Digest') ?? '' }
    },
  }
}

const visitQuery = (days: number, change?: string) =>
  `days=${days}&tz_offset_minutes=${-new Date().getTimezoneOffset()}${change ? `&change=${change}` : ''}`

/** The clinic dashboard (/clinic): a signed-in doctor's view of one patient who shares with them. */
export function clinicApi(patientId: string, token: string) {
  const base = `/v2/doctor/patients/${enc(patientId)}`
  return {
    /** Readings after `since` (all if omitted), oldest first. Poll with the last reading's `at`. */
    readings: (since?: string) =>
      call('GET', `${base}/readings${since ? `?since=${enc(since)}` : ''}`, { token }).then(json<DoctorReading[]>),
    raw: (id: number) => call('GET', `${base}/readings/${id}/raw`, { token }).then(json<RawWindow>),
    emergencies: () => call('GET', `${base}/emergencies`, { token }).then(json<Emergency[]>),
    status: () => call('GET', `${base}/status`, { token }).then(json<MonitorStatus>),
    timeline: () => call('GET', `${base}/timeline`, { token }).then(json<Timeline>),
    baseline: () => call('GET', `${base}/baseline`, { token }).then(json<Baseline>),
    alerts: () => call('GET', `${base}/alerts`, { token }).then(json<Alert[]>),
    guardians: () => call('GET', `${base}/guardians`, { token }).then(json<GuardianInfo[]>),
    daily: (days = 30) =>
      call('GET', `${base}/daily?days=${days}&tz_offset_minutes=${-new Date().getTimezoneOffset()}`, { token }).then(json<DailySummary>),
    /** The visit summary for the last `days` days; `change` (yyyy-mm-dd) adds before vs after that day. */
    visitSummary: (days: number, change?: string) =>
      call('GET', `${base}/visit-summary?${visitQuery(days, change)}`, { token }).then(json<VisitSummary>),
    /** The visit summary as a signed file: one-page PDF, interactive HTML report, or daily totals CSV. */
    visitExport: async (format: 'pdf' | 'html' | 'csv', days: number, change?: string) => {
      const res = await check(await call('POST', `${base}/visit-export?format=${format}&${visitQuery(days, change)}`, { token }))
      const name = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')?.[1] ?? `kineon-visit.${format}`
      return { blob: await res.blob(), digest: res.headers.get('X-Report-Digest') ?? '', name }
    },
    record: () => call('GET', `${base}/record`, { token }).then(async (r) => {
      if (r.status === 404 || r.status === 403) return null
      return json<MedicalRecord>(r)
    }),
  }
}

export const verify = (digest: string) => call('GET', `/v1/verify/${enc(digest)}`).then(json<VerifyResult>)

// Hashing happens in the browser, so the file itself is never uploaded to check it.
export async function sha256Hex(buf: ArrayBuffer): Promise<string> {
  const h = new Uint8Array(await crypto.subtle.digest('SHA-256', buf))
  return Array.from(h, (b) => b.toString(16).padStart(2, '0')).join('')
}
