import { useLayoutEffect, useState } from 'react'

type Theme = 'light' | 'dark' | 'system'

const storageKey = 'netstorage-theme'

function isTheme(value: string | null): value is Theme {
  return value === 'light' || value === 'dark' || value === 'system'
}

function readTheme(): Theme {
  try {
    const saved = window.localStorage.getItem(storageKey)
    return isTheme(saved) ? saved : 'system'
  } catch {
    return 'system'
  }
}

export function useTheme() {
  const [theme, setTheme] = useState(readTheme)

  useLayoutEffect(() => {
    const system = window.matchMedia('(prefers-color-scheme: dark)')
    const applyTheme = () => {
      document.documentElement.classList.toggle('dark', theme === 'dark' || (theme === 'system' && system.matches))
    }

    applyTheme()
    if (theme === 'system') {
      system.addEventListener('change', applyTheme)
      return () => system.removeEventListener('change', applyTheme)
    }
  }, [theme])

  function chooseTheme(value: string) {
    if (!isTheme(value)) return
    setTheme(value)
    try {
      window.localStorage.setItem(storageKey, value)
    } catch {
      // Theme selection still works when storage is disabled.
    }
  }

  return { theme, chooseTheme }
}
