import { afterEach, beforeEach, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

/*
 * jsdom doesn't implement matchMedia. Tests can change what it reports with
 * `setPrefersDark()` from ./helpers.
 */
export const mediaQuery = {
  matches: true,
  listeners: [] as Array<(event: { matches: boolean }) => void>,
}

Object.defineProperty(window, 'matchMedia', {
  configurable: true,
  value: (query: string) => ({
    get matches() {
      return mediaQuery.matches
    },
    media: query,
    onchange: null,
    addEventListener: (_: string, listener: (event: { matches: boolean }) => void) => {
      mediaQuery.listeners.push(listener)
    },
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  }),
})

// jsdom doesn't implement scrollIntoView either (used by SelectInput).
Element.prototype.scrollIntoView = () => {}

beforeEach(() => {
  setActivePinia(createPinia())

  localStorage.clear()
  mediaQuery.matches = true
  mediaQuery.listeners = []

  document.documentElement.className = ''
  document.documentElement.style.colorScheme = ''
})

afterEach(() => {
  vi.useRealTimers()
})
