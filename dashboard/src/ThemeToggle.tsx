import { useEffect, useState } from 'react'

type Theme = 'light' | 'dark'
const KEY = 'kineon.theme'

function current(): Theme {
  return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light'
}

// Floating light/dark switch, shown on every dashboard page. The choice is remembered in this browser;
// until one is made the page follows the system setting (index.html sets it before first paint).
export default function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>(current)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

  useEffect(() => {
    const media = matchMedia('(prefers-color-scheme: dark)')
    const follow = (e: MediaQueryListEvent) => { if (!localStorage.getItem(KEY)) setTheme(e.matches ? 'dark' : 'light') }
    media.addEventListener('change', follow)
    return () => media.removeEventListener('change', follow)
  }, [])

  const next = theme === 'dark' ? 'light' : 'dark'
  return (
    <button type="button" className="theme-toggle" aria-label={`Switch to ${next} mode`} title={`Switch to ${next} mode`}
      onClick={() => { localStorage.setItem(KEY, next); setTheme(next) }}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {theme === 'dark'
          ? <><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4M2 12h2m16 0h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></>
          : <path d="M21 12.8A9 9 0 1 1 11.2 3 7 7 0 0 0 21 12.8z" />}
      </svg>
    </button>
  )
}
