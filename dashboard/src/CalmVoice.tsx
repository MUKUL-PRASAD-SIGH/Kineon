import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, calm, guardian, type GuardianLive, type Lang } from './api'

// Calm Mode voice: the breathing guide spoken by ElevenLabs on the server (GET /v1/calm/script), in English, Hindi or
// Kannada. Play it by hand, or let it play by itself when the watch's tremor opens an emergency, including one
// opened by the watch's Simulate page. Only the fixed guide is spoken: no patient data goes to ElevenLabs.

const LANGS: { value: Lang; label: string }[] = [
  { value: 'en', label: 'English' },
  { value: 'hi', label: 'हिन्दी (Hindi)' },
  { value: 'kn', label: 'ಕನ್ನಡ (Kannada)' },
]
const POLL_MS = 3000
const LANG_KEY = 'kineon.calm-lang'
const AUTO_KEY = 'kineon.calm-auto'
const PLAYED_KEY = 'kineon.calm-played'  // emergency id already voiced, so a reload does not play it again

function read(key: string): string | null {
  try { return localStorage.getItem(key) } catch { return null }
}
function write(key: string, value: string) {
  try { localStorage.setItem(key, value) } catch { /* private window: not remembered */ }
}

function voiceError(e: unknown): string {
  if (e instanceof ApiError && e.status === 503)
    return 'The calm voice is not set up on the server (no ElevenLabs key). The watch still guides breathing with taps.'
  if (e instanceof ApiError && e.status === 502) return 'The voice service did not answer. Try again in a moment.'
  if (e instanceof DOMException && e.name === 'NotAllowedError')
    return 'The browser blocked sound until you click on this page. Press Play.'
  return 'Cannot reach the Kineon server.'
}

function startAudio(a: HTMLAudioElement, src: string): Promise<void> {
  if (a.src !== src) a.src = src
  a.currentTime = 0
  return a.play()
}

function liveLine(live: GuardianLive): string {
  const sim = live.reading_simulated ? ' (simulated)' : ''
  if (live.state === 'emergency')
    return `Tremor-like movement for about a minute${live.emergency?.simulated ? ', SIMULATED' : ''}: the calm voice plays.`
  if (live.state === 'watching') return `Watching: some tremor-like readings${sim}, not a minute yet.`
  return live.reading ? `Quiet. Newest watch reading${sim} is in.` : 'Quiet. No watch reading yet.'
}

export default function CalmVoice({ token, patientId }: { token: string; patientId: string }) {
  const [lang, setLang] = useState<Lang>(() => (read(LANG_KEY) as Lang | null) ?? 'en')
  const [auto, setAuto] = useState(() => read(AUTO_KEY) === '1')
  const [playing, setPlaying] = useState(false)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const [live, setLive] = useState<GuardianLive | null>(null)
  const audio = useRef<HTMLAudioElement | null>(null)
  const urls = useRef(new Map<Lang, string>())

  useEffect(() => {
    const a = new Audio()
    const off = () => setPlaying(false)
    a.addEventListener('ended', off)
    a.addEventListener('pause', off)
    audio.current = a
    const made = urls.current
    return () => {
      a.pause()
      for (const u of made.values()) URL.revokeObjectURL(u)
      made.clear()
    }
  }, [])

  const urlFor = useCallback(async (l: Lang) => {
    const have = urls.current.get(l)
    if (have) return have
    const u = URL.createObjectURL(await calm.voice(l))
    urls.current.set(l, u)
    return u
  }, [])

  const play = useCallback(async (l: Lang) => {
    setBusy(true)
    try {
      const src = await urlFor(l)
      if (!audio.current) return
      await startAudio(audio.current, src)
      setPlaying(true)
      setNote(null)
    } catch (e) {
      setPlaying(false)
      setNote(voiceError(e))
    } finally {
      setBusy(false)
    }
  }, [urlFor])

  const stop = () => { audio.current?.pause() }

  // Auto mode: poll the live state and play once for each newly opened emergency.
  useEffect(() => {
    if (!auto || !patientId) return
    let gone = false
    const tick = async () => {
      try {
        const l = await guardian.live(token, patientId)
        if (gone) return
        setLive(l)
        const id = l.state === 'emergency' ? l.emergency?.id : undefined
        if (id && read(PLAYED_KEY) !== id) {
          write(PLAYED_KEY, id)
          void play(lang)
        }
      } catch (e) {
        if (!gone) setNote(e instanceof ApiError ? e.message : 'Cannot reach the Kineon server.')
      }
    }
    void tick()
    const t = window.setInterval(() => void tick(), POLL_MS)
    return () => { gone = true; window.clearInterval(t) }
  }, [auto, token, patientId, lang, play])

  function chooseLang(l: Lang) {
    setLang(l)
    write(LANG_KEY, l)
    void urlFor(l).catch(() => undefined)  // fetch ahead, so the first auto play starts at once
  }

  function toggleAuto(on: boolean) {
    setAuto(on)
    write(AUTO_KEY, on ? '1' : '0')
    if (!on) setLive(null)
    else void urlFor(lang).catch((e: unknown) => setNote(voiceError(e)))
  }

  return (
    <section className="surface stack calm-voice" aria-label="Calm voice">
      <h2>Calm voice</h2>
      <p className="muted">A one-minute breathing guide, spoken by ElevenLabs, with the watch tapping in and out.
        It never mentions medicine and sends no patient data.</p>
      <div className="calm-voice-row">
        <label>Language
          <select value={lang} onChange={(e) => chooseLang(e.target.value as Lang)}>
            {LANGS.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
          </select>
        </label>
        {playing
          ? <button onClick={stop}>Stop</button>
          : <button onClick={() => void play(lang)} disabled={busy}>{busy ? 'Loading…' : 'Play calm voice'}</button>}
      </div>
      <label className="check">
        <input type="checkbox" checked={auto} onChange={(e) => toggleAuto(e.target.checked)} />
        Play automatically when the watch sees about a minute of tremor (also during the watch's Simulate page)
      </label>
      {auto && live && <p className={live.state === 'emergency' ? 'concern' : 'muted'}>{liveLine(live)}</p>}
      {note && <p role="status" className="error">{note}</p>}
    </section>
  )
}
