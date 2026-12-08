import { describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

import { useAuthStore } from '../../src/stores/auth'
import { useSetupStore } from '../../src/stores/setup'
import { useThemeStore } from '../../src/stores/theme'
import { deferred, jsonResponse, mockFetch } from '../helpers'
import { mediaQuery } from '../setup'

const alice = { id: 1, username: 'alice', is_admin: false }

describe('auth store', () => {
  it('starts signed out', () => {
    const auth = useAuthStore()

    expect(auth.isAuthenticated).toBe(false)
    expect(auth.isAdmin).toBe(false)
    expect(auth.initialized).toBe(false)
  })

  it('restores a Jellyfin session', async () => {
    mockFetch({ 'GET /api/auth/me': { body: { auth_type: 'jellyfin', user: alice } } })
    const auth = useAuthStore()

    await auth.checkSession()

    expect(auth.isAuthenticated).toBe(true)
    expect(auth.user).toEqual(alice)
    expect(auth.isAdmin).toBe(false)
    expect(auth.initialized).toBe(true)
  })

  it('treats Jellyfin administrators as admins', async () => {
    mockFetch({
      'GET /api/auth/me': {
        body: { auth_type: 'jellyfin', user: { ...alice, is_admin: true } },
      },
    })
    const auth = useAuthStore()

    await auth.checkSession()

    expect(auth.isAdmin).toBe(true)
  })

  it('restores a local admin session', async () => {
    mockFetch({ 'GET /api/auth/me': { body: { auth_type: 'local_admin', user: null } } })
    const auth = useAuthStore()

    await auth.checkSession()

    expect(auth.isAdmin).toBe(true)
    expect(auth.user).toBeNull()
  })

  it('stays signed out when there is no session', async () => {
    mockFetch({ 'GET /api/auth/me': { status: 401 } })
    const auth = useAuthStore()

    await auth.checkSession()

    expect(auth.isAuthenticated).toBe(false)
    expect(auth.initialized).toBe(true)
    expect(auth.loading).toBe(false)
  })

  it('stays signed out when the server is unreachable', async () => {
    const api = mockFetch()
    api.fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    const auth = useAuthStore()

    await auth.checkSession()

    expect(auth.isAuthenticated).toBe(false)
    expect(auth.initialized).toBe(true)
  })

  it('only checks the session once', async () => {
    const api = mockFetch({ 'GET /api/auth/me': { status: 401 } })
    const auth = useAuthStore()

    await auth.checkSession()
    await auth.checkSession()

    expect(api.calls).toHaveLength(1)
  })

  it('reports loading while checking', async () => {
    const response = deferred<Response>()
    const api = mockFetch()
    api.fetch.mockReturnValueOnce(response.promise)
    const auth = useAuthStore()

    const pending = auth.checkSession()
    expect(auth.loading).toBe(true)

    response.resolve(jsonResponse({}, 401))
    await pending

    expect(auth.loading).toBe(false)
  })

  it('logs in with Jellyfin', async () => {
    const api = mockFetch({ 'POST /api/auth/login': { body: { user: alice } } })
    const auth = useAuthStore()

    await auth.login('alice', 'pw')

    expect(api.calls[0]!.body).toEqual({ username: 'alice', password: 'pw' })
    expect(auth.authType).toBe('jellyfin')
    expect(auth.user).toEqual(alice)
    expect(auth.loading).toBe(false)
  })

  it.each([
    [401, { detail: 'Invalid Jellyfin username or password.' }, 'Invalid username or password.'],
    [502, { detail: 'Unable to reach Jellyfin.' }, 'Unable to reach Jellyfin.'],
    [500, 'not json', 'Login failed. Please try again.'],
  ])('reports login failure %i', async (status, body, message) => {
    mockFetch({ 'POST /api/auth/login': { status, body } })
    const auth = useAuthStore()

    await expect(auth.login('alice', 'pw')).rejects.toThrow(message)
    expect(auth.isAuthenticated).toBe(false)
    expect(auth.loading).toBe(false)
  })

  it('logs in as the local administrator', async () => {
    const api = mockFetch({ 'POST /api/auth/admin-login': { body: { message: 'ok' } } })
    const auth = useAuthStore()

    await auth.adminLogin('secret')

    expect(api.calls[0]!.body).toEqual({ password: 'secret' })
    expect(auth.authType).toBe('local_admin')
    expect(auth.isAdmin).toBe(true)
  })

  it('reports admin login failures', async () => {
    mockFetch({
      'POST /api/auth/admin-login': {
        status: 401,
        body: { detail: 'Invalid administrator password.' },
      },
    })
    const auth = useAuthStore()

    await expect(auth.adminLogin('wrong')).rejects.toThrow('Invalid administrator password.')

    mockFetch({ 'POST /api/auth/admin-login': { status: 500, body: 'oops' } })

    await expect(auth.adminLogin('wrong')).rejects.toThrow('Administrator login failed.')
  })

  it('logs out', async () => {
    const api = mockFetch({
      'POST /api/auth/login': { body: { user: alice } },
      'POST /api/auth/logout': { body: {} },
    })
    const auth = useAuthStore()
    await auth.login('alice', 'pw')

    await auth.logout()

    expect(api.callsTo('POST', '/api/auth/logout')).toHaveLength(1)
    expect(auth.isAuthenticated).toBe(false)
    expect(auth.user).toBeNull()
    // No need to ask the server again after logging out.
    expect(auth.initialized).toBe(true)
  })

  it('clears the local session even if logout fails', async () => {
    const api = mockFetch({ 'POST /api/auth/login': { body: { user: alice } } })
    const auth = useAuthStore()
    await auth.login('alice', 'pw')

    api.fetch.mockRejectedValueOnce(new TypeError('offline'))

    await expect(auth.logout()).rejects.toThrow('offline')
    expect(auth.isAuthenticated).toBe(false)
  })
})

describe('setup store', () => {
  it.each([true, false])('reads setup_required = %s', async (required) => {
    mockFetch({ 'GET /api/setup/status': { body: { setup_required: required } } })
    const setup = useSetupStore()

    expect(setup.setupRequired).toBeNull()

    await setup.checkSetup()

    expect(setup.setupRequired).toBe(required)
    expect(setup.loading).toBe(false)
  })

  it('throws if the status cannot be read', async () => {
    mockFetch({ 'GET /api/setup/status': { status: 500 } })
    const setup = useSetupStore()

    await expect(setup.checkSetup()).rejects.toThrow('Unable to determine setup status.')
    expect(setup.setupRequired).toBeNull()
    expect(setup.loading).toBe(false)
  })

  it('can be marked complete', () => {
    const setup = useSetupStore()

    setup.completeSetup()

    expect(setup.setupRequired).toBe(false)
  })
})

describe('theme store', () => {
  const html = document.documentElement

  it('defaults to dark', () => {
    const theme = useThemeStore()
    theme.initialise()

    expect(theme.theme).toBe('dark')
    expect(theme.isDark).toBe(true)
    expect(html.classList.contains('dark')).toBe(true)
    expect(html.style.colorScheme).toBe('dark')
  })

  it.each(['light', 'dark', 'system'] as const)('restores a saved %s preference', (saved) => {
    localStorage.setItem('progressarr-theme', saved)

    expect(useThemeStore().theme).toBe(saved)
  })

  it('ignores an unknown saved value', () => {
    localStorage.setItem('progressarr-theme', 'purple')

    expect(useThemeStore().theme).toBe('dark')
  })

  it('toggles and remembers the choice', () => {
    const theme = useThemeStore()
    theme.initialise()

    theme.toggleTheme()

    expect(theme.theme).toBe('light')
    expect(html.classList.contains('dark')).toBe(false)
    expect(html.style.colorScheme).toBe('light')
    expect(localStorage.getItem('progressarr-theme')).toBe('light')

    theme.toggleTheme()

    expect(theme.theme).toBe('dark')
    expect(html.classList.contains('dark')).toBe(true)
  })

  it('follows the system preference in system mode', () => {
    mediaQuery.matches = false
    localStorage.setItem('progressarr-theme', 'system')
    const theme = useThemeStore()
    theme.initialise()

    expect(theme.isDark).toBe(false)
    expect(html.classList.contains('dark')).toBe(false)

    // The OS switches to dark mode.
    mediaQuery.matches = true
    mediaQuery.listeners.forEach((listener) => listener({ matches: true }))

    expect(theme.isDark).toBe(true)
    expect(html.classList.contains('dark')).toBe(true)
  })

  it('ignores system changes when a theme is chosen explicitly', () => {
    const theme = useThemeStore()
    theme.initialise()
    theme.setTheme('light')

    mediaQuery.listeners.forEach((listener) => listener({ matches: true }))

    expect(html.classList.contains('dark')).toBe(false)
  })

  it('is independent per app instance', () => {
    localStorage.setItem('progressarr-theme', 'light')
    const first = useThemeStore()

    setActivePinia(createPinia())
    localStorage.setItem('progressarr-theme', 'dark')

    expect(first.theme).toBe('light')
    expect(useThemeStore().theme).toBe('dark')
  })
})
