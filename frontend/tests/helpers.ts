import { vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'

import type { Download, RecentImport } from '../src/api/downloads'

// --------------------------------------------------------------------------
// fetch
// --------------------------------------------------------------------------

export interface FetchCall {
  method: string
  path: string
  params: URLSearchParams
  body: unknown
  init: RequestInit | undefined
}

export interface Reply {
  status?: number
  body?: unknown
}

type Route = Reply | ((call: FetchCall) => Reply | Promise<Reply>)

/**
 * Replace `fetch` with a fake that answers from `routes`, keyed by
 * "METHOD /path" (query string excluded). Unknown routes answer 404.
 */
export function mockFetch(routes: Record<string, Route> = {}) {
  const calls: FetchCall[] = []
  const held: Array<Promise<Response>> = []

  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost')
    const method = (init?.method ?? 'GET').toUpperCase()

    const call: FetchCall = {
      method,
      path: url.pathname,
      params: url.searchParams,
      body: typeof init?.body === 'string' ? JSON.parse(init.body) : undefined,
      init,
    }

    calls.push(call)

    const pending = held.shift()

    if (pending) {
      return pending
    }

    const route = routes[`${method} ${url.pathname}`]
    const reply = typeof route === 'function' ? await route(call) : (route ?? { status: 404 })

    return jsonResponse(reply.body ?? {}, reply.status ?? 200)
  })

  vi.stubGlobal('fetch', fetchMock)

  return {
    fetch: fetchMock,
    calls,
    /**
     * Hold the next request open until the returned deferred is resolved
     * (with a Response), e.g. to test loading states or slow responses.
     */
    hold() {
      const response = deferred<Response>()
      held.push(response.promise)

      return response
    },
    callsTo(method: string, path: string): FetchCall[] {
      return calls.filter((call) => call.method === method && call.path === path)
    },
  }
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

/** A promise you resolve later, for controlling the order of responses. */
export function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void

  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })

  return { promise, resolve, reject }
}

// --------------------------------------------------------------------------
// Router
// --------------------------------------------------------------------------

const Stub = (name: string) => defineComponent({ name, render: () => h('div', name) })

/** An in-memory router with the app's route names, rendering stubs. */
export function makeRouter(): Router {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'dashboard', component: Stub('Dashboard') },
      { path: '/history', name: 'history', component: Stub('History') },
      { path: '/login', name: 'login', component: Stub('Login') },
      { path: '/setup', name: 'setup', component: Stub('Setup') },
      { path: '/settings', name: 'settings', component: Stub('Settings') },
      { path: '/settings/radarr', name: 'settings-radarr', component: Stub('Radarr') },
      { path: '/settings/sonarr', name: 'settings-sonarr', component: Stub('Sonarr') },
      { path: '/settings/seerr', name: 'settings-seerr', component: Stub('Seerr') },
      { path: '/settings/jellyfin', name: 'settings-jellyfin', component: Stub('Jellyfin') },
    ],
  })
}

// --------------------------------------------------------------------------
// Data
// --------------------------------------------------------------------------

export function makeDownload(overrides: Partial<Download> = {}): Download {
  return {
    id: 'radarr-1',
    media_type: 'movie',
    service_item_id: 1,
    requested_by_id: null,
    requested_by_username: null,
    title: 'Alpha',
    release: 'Alpha.2026.1080p',
    artwork: {
      poster_url: '/api/artwork/radarr/poster/1',
      backdrop_url: '/api/artwork/radarr/fanart/1',
    },
    season: null,
    episode: null,
    status: 'downloading',
    progress: 50,
    size: 1024 ** 3,
    size_remaining: 512 * 1024 ** 2,
    time_left: '00:10:00',
    estimated_completion_time: null,
    download_client: 'qBittorrent',
    protocol: 'torrent',
    indexer: 'Indexer',
    error_message: null,
    ...overrides,
  }
}

export function makeImport(overrides: Partial<RecentImport> = {}): RecentImport {
  return {
    id: 'radarr-1',
    media_type: 'movie',
    service_item_id: 1,
    title: 'Alpha',
    release: 'Alpha.2026.1080p',
    artwork: { poster_url: '/api/artwork/radarr/poster/1', backdrop_url: null },
    season: null,
    episode: null,
    quality: 'Bluray-1080p',
    size: 2 * 1024 ** 3,
    imported_at: '2026-01-01T12:00:00Z',
    source: 'radarr',
    ...overrides,
  }
}
