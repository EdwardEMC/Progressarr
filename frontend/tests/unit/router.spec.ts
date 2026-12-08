import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { Router } from 'vue-router'

import { useSetupStore } from '../../src/stores/setup'
import { mockFetch, type Reply } from '../helpers'

type Session = 'none' | 'jellyfin' | 'local_admin'

function serverState(setupRequired: boolean, session: Session) {
  const state = { setupRequired, session }

  const api = mockFetch({
    'GET /api/setup/status': () => ({ body: { setup_required: state.setupRequired } }),
    'GET /api/auth/me': (): Reply =>
      state.session === 'none'
        ? { status: 401 }
        : {
            body: {
              auth_type: state.session,
              user:
                state.session === 'jellyfin' ? { id: 1, username: 'alice', is_admin: false } : null,
            },
          },
  })

  return { state, api }
}

async function loadRouter(): Promise<Router> {
  // A fresh router per test; the active Pinia is reset by tests/setup.ts.
  vi.resetModules()
  const module = await import('../../src/router')

  return module.default
}

async function visit(router: Router, path: string): Promise<string | undefined> {
  await router.push(path)

  return router.currentRoute.value.name?.toString()
}

beforeEach(() => {
  window.history.replaceState({}, '', '/')
})

describe('route guards', () => {
  it.each(['/', '/history', '/login', '/settings', '/settings/radarr'])(
    'sends %s to setup on a fresh install',
    async (path) => {
      serverState(true, 'none')
      const router = await loadRouter()

      expect(await visit(router, path)).toBe('setup')
    },
  )

  it('keeps setup reachable while setup is required', async () => {
    const { api } = serverState(true, 'none')
    const router = await loadRouter()

    expect(await visit(router, '/setup')).toBe('setup')

    // There can't be a session before setup, so it isn't checked.
    expect(api.callsTo('GET', '/api/auth/me')).toHaveLength(0)
  })

  it('sends setup to login once setup is done', async () => {
    serverState(false, 'none')
    const router = await loadRouter()

    expect(await visit(router, '/setup')).toBe('login')
  })

  it.each(['/', '/history', '/settings', '/settings/jellyfin'])(
    'requires a session for %s',
    async (path) => {
      serverState(false, 'none')
      const router = await loadRouter()

      expect(await visit(router, path)).toBe('login')
    },
  )

  it.each([
    ['/', 'dashboard'],
    ['/history', 'history'],
    ['/settings', 'settings'],
    ['/settings/sonarr', 'settings-sonarr'],
  ])('lets a signed-in user open %s', async (path, name) => {
    serverState(false, 'jellyfin')
    const router = await loadRouter()

    expect(await visit(router, path)).toBe(name)
  })

  it('sends signed-in users away from the login page', async () => {
    serverState(false, 'local_admin')
    const router = await loadRouter()

    expect(await visit(router, '/login')).toBe('dashboard')
  })

  it('shows the login page when signed out', async () => {
    serverState(false, 'none')
    const router = await loadRouter()

    expect(await visit(router, '/login')).toBe('login')
  })

  it('checks setup status and session only once', async () => {
    const { api } = serverState(false, 'jellyfin')
    const router = await loadRouter()

    await visit(router, '/')
    await visit(router, '/history')
    await visit(router, '/')

    expect(api.callsTo('GET', '/api/setup/status')).toHaveLength(1)
    expect(api.callsTo('GET', '/api/auth/me')).toHaveLength(1)
  })

  it('lands on the dashboard after completing setup', async () => {
    const { state } = serverState(true, 'none')
    const router = await loadRouter()

    expect(await visit(router, '/setup')).toBe('setup')

    // What SetupView does after POST /api/setup succeeds (which sets the
    // admin session cookie).
    state.setupRequired = false
    state.session = 'local_admin'
    useSetupStore().completeSetup()

    expect(await visit(router, '/')).toBe('dashboard')
  })
})
