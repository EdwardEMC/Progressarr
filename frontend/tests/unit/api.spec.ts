import { describe, expect, it } from 'vitest'

import { getDownloads, getImportHistory, getRecentDownloads } from '../../src/api/downloads'
import {
  getSettings,
  testJellyfinConnection,
  testRadarrConnection,
  testSeerrConnection,
  testSonarrConnection,
  updateSettings,
} from '../../src/api/settings'
import type { RecentImportFilterState } from '../../src/interfaces/filter'
import { makeDownload, makeImport, mockFetch } from '../helpers'

const noFilters: RecentImportFilterState = {
  search: '',
  mediaType: '',
  source: '',
  quality: '',
  season: null,
  fromDate: '',
  toDate: '',
  sort: 'imported_at',
  sortDirection: 'desc',
}

describe('downloads API', () => {
  it('fetches the download queue', async () => {
    const download = makeDownload()
    mockFetch({ 'GET /api/downloads': { body: [download] } })

    await expect(getDownloads()).resolves.toEqual([download])
  })

  it('throws with the status code on failure', async () => {
    mockFetch({ 'GET /api/downloads': { status: 502 } })

    await expect(getDownloads()).rejects.toThrow('Failed to fetch downloads: 502')
  })

  it('fetches the six most recent imports', async () => {
    const item = makeImport()
    const api = mockFetch({
      'GET /api/downloads/recent': {
        body: { items: [item], page: 1, page_size: 6, has_more: false },
      },
    })

    await expect(getRecentDownloads()).resolves.toEqual([item])
    expect(api.calls[0]?.params.get('page_size')).toBe('6')
  })

  it('throws when recent imports fail', async () => {
    mockFetch({ 'GET /api/downloads/recent': { status: 500 } })

    await expect(getRecentDownloads()).rejects.toThrow('500')
  })
})

describe('getImportHistory', () => {
  function historyApi() {
    return mockFetch({
      'GET /api/downloads/recent': {
        body: { items: [], page: 1, page_size: 25, has_more: false },
      },
    })
  }

  it('only sends filters that are set', async () => {
    const api = historyApi()

    await getImportHistory(noFilters)

    expect(Object.fromEntries(api.calls[0]!.params)).toEqual({
      page: '1',
      page_size: '25',
      sort: 'imported_at',
      sort_direction: 'desc',
    })
  })

  it('sends every filter', async () => {
    const api = historyApi()

    await getImportHistory(
      {
        search: '  alpha  ',
        mediaType: 'episode',
        source: 'sonarr',
        quality: 'WEBDL-1080p',
        season: 0,
        fromDate: '',
        toDate: '',
        sort: 'title',
        sortDirection: 'asc',
      },
      3,
      10,
    )

    expect(Object.fromEntries(api.calls[0]!.params)).toEqual({
      page: '3',
      page_size: '10',
      search: 'alpha',
      media_type: 'episode',
      source: 'sonarr',
      quality: 'WEBDL-1080p',
      // Season 0 (specials) is a real season, not "no filter".
      season: '0',
      sort: 'title',
      sort_direction: 'asc',
    })
  })

  it('skips a blank search', async () => {
    const api = historyApi()

    await getImportHistory({ ...noFilters, search: '   ' })

    expect(api.calls[0]!.params.has('search')).toBe(false)
  })

  it('converts local datetime inputs to UTC', async () => {
    const api = historyApi()
    const fromDate = '2026-01-15T09:30'
    const toDate = '2026-01-16T18:00'

    await getImportHistory({ ...noFilters, fromDate, toDate })

    const params = api.calls[0]!.params
    expect(params.get('from_date')).toBe(new Date(fromDate).toISOString())
    expect(params.get('to_date')).toBe(new Date(toDate).toISOString())
    expect(params.get('from_date')).toMatch(/Z$/)
  })

  it('ignores invalid dates', async () => {
    const api = historyApi()

    await getImportHistory({ ...noFilters, fromDate: 'not a date' })

    expect(api.calls[0]!.params.has('from_date')).toBe(false)
  })

  it('throws on failure', async () => {
    mockFetch({ 'GET /api/downloads/recent': { status: 422 } })

    await expect(getImportHistory(noFilters)).rejects.toThrow('Failed to fetch import history: 422')
  })
})

describe('settings API', () => {
  const settings = {
    radarr: { url: 'http://radarr', configured: true },
    sonarr: { url: null, configured: false },
    seerr: { url: null, configured: false },
    jellyfin: { url: 'http://jellyfin', configured: true },
  }

  it('loads settings with credentials', async () => {
    const api = mockFetch({ 'GET /api/settings': { body: settings } })

    await expect(getSettings()).resolves.toEqual(settings)
    expect(api.calls[0]!.init?.credentials).toBe('include')
  })

  it('throws a friendly error when loading fails', async () => {
    mockFetch({ 'GET /api/settings': { status: 403 } })

    await expect(getSettings()).rejects.toThrow('Unable to load settings.')
  })

  it('saves settings as JSON', async () => {
    const api = mockFetch({ 'PUT /api/settings': { body: settings } })

    await updateSettings({ radarr: { url: 'http://radarr', api_key: 'key' } })

    const call = api.calls[0]!
    expect(call.body).toEqual({ radarr: { url: 'http://radarr', api_key: 'key' } })
    expect(call.init?.headers).toEqual({ 'Content-Type': 'application/json' })
    expect(call.init?.credentials).toBe('include')
  })

  it('throws when saving fails', async () => {
    mockFetch({ 'PUT /api/settings': { status: 500 } })

    await expect(updateSettings({})).rejects.toThrow('Unable to save settings.')
  })

  it.each([
    ['radarr', testRadarrConnection, 'Radarr'],
    ['sonarr', testSonarrConnection, 'Sonarr'],
    ['seerr', testSeerrConnection, 'Seerr'],
    ['jellyfin', testJellyfinConnection, 'Jellyfin'],
  ])('tests the %s connection', async (service, testConnection, name) => {
    const result = { success: true, message: 'ok' }
    const api = mockFetch({ [`POST /api/settings/${service}/test`]: { body: result } })

    await expect(testConnection('http://host', 'key')).resolves.toEqual(result)
    expect(api.calls[0]!.body).toEqual({ url: 'http://host', api_key: 'key' })

    mockFetch({ [`POST /api/settings/${service}/test`]: { status: 401 } })

    await expect(testConnection('http://host', 'key')).rejects.toThrow(
      `Unable to test ${name} connection.`,
    )
  })
})
