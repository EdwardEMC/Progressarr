import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'

import DashboardView from '../../src/views/DashboardView.vue'
import DownloadCard from '../../src/components/DownloadCard.vue'
import DownloadFilters from '../../src/components/filters/DownloadFilters.vue'
import RecentImportListItem from '../../src/components/RecentImportListItem.vue'
import type { Download, RecentImport } from '../../src/api/downloads'
import type { DownloadFilterState } from '../../src/interfaces/filter'
import { jsonResponse, makeDownload, makeImport, makeRouter, mockFetch } from '../helpers'

let visibility: DocumentVisibilityState = 'visible'

beforeEach(() => {
  vi.useFakeTimers()
  visibility = 'visible'

  Object.defineProperty(document, 'visibilityState', {
    configurable: true,
    get: () => visibility,
  })
})

let mounted: VueWrapper | null = null

afterEach(() => {
  mounted?.unmount()
  mounted = null
})

function api(queue: Download[] = [], recent: RecentImport[] = []) {
  const state = { queue, recent }

  const fake = mockFetch({
    'GET /api/downloads': () => ({ body: state.queue }),
    'GET /api/downloads/recent': () => ({
      body: { items: state.recent, page: 1, page_size: 6, has_more: false },
    }),
  })

  return { ...fake, state }
}

async function render() {
  const router = makeRouter()
  await router.push('/')

  const wrapper = mount(DashboardView, { global: { plugins: [router] } })
  mounted = wrapper
  await flushPromises()

  return { wrapper, router }
}

function titles(wrapper: VueWrapper): string[] {
  return wrapper
    .findAllComponents(DownloadCard)
    .map((card) => (card.props('download') as Download).title)
}

async function setFilters(wrapper: VueWrapper, changes: Partial<DownloadFilterState>) {
  const filters = wrapper.findComponent(DownloadFilters)

  filters.vm.$emit('update:modelValue', {
    ...(filters.props('modelValue') as DownloadFilterState),
    ...changes,
  })
  await flushPromises()
}

async function tick(ms: number) {
  await vi.advanceTimersByTimeAsync(ms)
  await flushPromises()
}

const queue = [
  makeDownload({ id: '1', title: 'Charlie', status: 'downloading', progress: 10 }),
  makeDownload({ id: '2', title: 'alpha', status: 'import_pending', progress: 100 }),
  makeDownload({ id: '3', title: 'Bravo', status: 'completed', progress: 100 }),
  makeDownload({ id: '4', title: 'Delta', status: 'downloading', progress: 60 }),
]

describe('DashboardView', () => {
  it('shows a loading state, then the queue split into sections', async () => {
    const fake = api(queue, [makeImport()])
    const response = fake.hold()

    const router = makeRouter()
    await router.push('/')
    const wrapper = mount(DashboardView, { global: { plugins: [router] } })
    mounted = wrapper

    expect(wrapper.text()).toContain('Loading downloads...')

    response.resolve(jsonResponse(queue))
    await flushPromises()

    expect(wrapper.text()).not.toContain('Loading downloads...')
    expect(wrapper.text()).toContain('In progress')
    expect(wrapper.text()).toContain('3 items')
    expect(wrapper.text()).toContain('Recently completed')
    expect(titles(wrapper)).toEqual(['alpha', 'Charlie', 'Delta', 'Bravo'])
    expect(wrapper.findAllComponents(RecentImportListItem)).toHaveLength(1)
  })

  it('shows an empty state', async () => {
    api([])
    const { wrapper } = await render()

    expect(wrapper.text()).toContain('Nothing downloading')
    expect(wrapper.text()).toContain('0 items')
    expect(wrapper.text()).not.toContain('Recently completed')
    expect(wrapper.text()).not.toContain('Recent imports')
  })

  it('uses the singular for a single item', async () => {
    api([makeDownload()])
    const { wrapper } = await render()

    expect(wrapper.text()).toContain('1 item')
    expect(wrapper.text()).not.toContain('1 items')
  })

  it('shows an error and can retry', async () => {
    const fake = api(queue)
    fake.fetch.mockResolvedValueOnce(jsonResponse({}, 502))

    const { wrapper } = await render()

    expect(wrapper.text()).toContain('Unable to connect')
    expect(wrapper.text()).toContain('Failed to fetch downloads: 502')

    await wrapper
      .findAll('button')
      .find((b) => b.text() === 'Try again')!
      .trigger('click')
    await flushPromises()

    expect(wrapper.text()).not.toContain('Unable to connect')
    expect(titles(wrapper)).toHaveLength(4)
  })

  it('still shows the queue if recent imports fail', async () => {
    const fake = mockFetch({
      'GET /api/downloads': { body: queue },
      'GET /api/downloads/recent': { status: 500 },
    })

    const { wrapper } = await render()

    expect(fake.calls).toHaveLength(2)
    expect(titles(wrapper)).toHaveLength(4)
    expect(wrapper.text()).not.toContain('Unable to connect')
  })

  it('shows at most six recent imports and links to history', async () => {
    const recent = Array.from({ length: 8 }, (_, n) => makeImport({ id: `r${n}` }))
    api(queue, recent)

    const { wrapper, router } = await render()

    expect(wrapper.findAllComponents(RecentImportListItem)).toHaveLength(6)

    await wrapper
      .findAll('button')
      .find((b) => b.text().includes('View all'))!
      .trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.name).toBe('history')
  })

  it('shows failed and waiting downloads with the in-progress ones', async () => {
    api([
      makeDownload({ id: '1', title: 'Broken', status: 'failed', error_message: 'Blocked' }),
      makeDownload({ id: '2', title: 'Paused', status: 'unknown' }),
      makeDownload({ id: '3', title: 'Done', status: 'completed' }),
    ])

    const { wrapper } = await render()

    expect(titles(wrapper)).toEqual(['Broken', 'Paused', 'Done'])
    expect(wrapper.text()).toContain('2 items')
    expect(wrapper.text()).toContain('Failed')
    expect(wrapper.text()).toContain('Waiting')
  })

  it('can filter down to failed downloads', async () => {
    api([...queue, makeDownload({ id: '9', title: 'Broken', status: 'failed' })])
    const { wrapper } = await render()

    await setFilters(wrapper, { status: 'failed' })

    expect(titles(wrapper)).toEqual(['Broken'])
  })

  describe('filters', () => {
    it('searches titles only, case-insensitively', async () => {
      api([
        ...queue,
        makeDownload({ id: '5', title: 'Echo', release: 'Charlie.Release', status: 'downloading' }),
      ])
      const { wrapper } = await render()

      await setFilters(wrapper, { search: '  CHAR ' })

      expect(titles(wrapper)).toEqual(['Charlie'])
    })

    it('explains when filters hide everything', async () => {
      api(queue)
      const { wrapper } = await render()

      await setFilters(wrapper, { search: 'nothing' })

      expect(wrapper.text()).toContain('No downloads match your filters')
    })

    it.each<[Partial<DownloadFilterState>, string[]]>([
      [{ status: 'completed' }, ['Bravo']],
      [{ mediaType: 'episode' }, ['Echo']],
      [{ protocol: 'usenet' }, ['Echo']],
      [{ downloadClient: 'SABnzbd' }, ['Echo']],
      [{ indexer: 'Other' }, ['Echo']],
      [{ requestedBy: 'alice' }, ['Echo']],
      [{ progress: '0-25' }, ['Charlie']],
      [{ progress: '25-50' }, ['Echo']],
      [{ progress: '50-75' }, ['Delta']],
      [{ progress: '75-99' }, []],
      [{ progress: '100' }, ['alpha', 'Bravo']],
    ])('filters by %o', async (changes, expected) => {
      api([
        ...queue,
        makeDownload({
          id: '5',
          title: 'Echo',
          media_type: 'episode',
          protocol: 'usenet',
          download_client: 'SABnzbd',
          indexer: 'Other',
          requested_by_username: 'alice',
          progress: 50,
        }),
      ])
      const { wrapper } = await render()

      await setFilters(wrapper, changes)

      expect(titles(wrapper).sort()).toEqual([...expected].sort())
    })

    it.each<[Partial<DownloadFilterState>, string[]]>([
      [{ sortBy: 'title', sortDirection: 'desc' }, ['Delta', 'Charlie', 'alpha', 'Bravo']],
      [{ sortBy: 'progress', sortDirection: 'asc' }, ['Charlie', 'Delta', 'alpha', 'Bravo']],
      [{ sortBy: 'status', sortDirection: 'asc' }, ['Charlie', 'Delta', 'alpha', 'Bravo']],
    ])('sorts by %o', async (changes, expected) => {
      api(queue)
      const { wrapper } = await render()

      await setFilters(wrapper, changes)

      expect(titles(wrapper)).toEqual(expected)
    })
  })

  describe('view switcher', () => {
    it.each(['grid', 'row', 'card'] as const)('switches to %s and remembers it', async (view) => {
      api(queue)
      const { wrapper } = await render()

      await wrapper
        .find(`button[aria-label="${view[0]!.toUpperCase()}${view.slice(1)} view"]`)
        .trigger('click')

      expect(wrapper.findComponent(DownloadCard).props('view')).toBe(view)
      expect(localStorage.getItem('progressarr-download-view')).toBe(view)
    })

    it('restores the saved view', async () => {
      localStorage.setItem('progressarr-download-view', 'row')
      api(queue)

      const { wrapper } = await render()

      expect(wrapper.findComponent(DownloadCard).props('view')).toBe('row')
    })
  })

  describe('polling', () => {
    it('refreshes the queue every five seconds', async () => {
      const fake = api(queue)
      const { wrapper } = await render()

      fake.state.queue = [makeDownload({ title: 'New arrival' })]
      await tick(5000)

      expect(fake.callsTo('GET', '/api/downloads')).toHaveLength(2)
      expect(titles(wrapper)).toEqual(['New arrival'])

      await tick(5000)

      expect(fake.callsTo('GET', '/api/downloads')).toHaveLength(3)
    })

    it('refreshes recent imports only every thirty seconds', async () => {
      const fake = api(queue, [makeImport()])
      await render()

      await tick(25_000)
      expect(fake.callsTo('GET', '/api/downloads/recent')).toHaveLength(1)

      await tick(5000)
      expect(fake.callsTo('GET', '/api/downloads/recent')).toHaveLength(2)
    })

    it('does not stack requests while one is still running', async () => {
      const fake = api(queue)
      await render()

      const slow = fake.hold()

      await tick(5000)
      await tick(5000)
      await tick(5000)

      expect(fake.callsTo('GET', '/api/downloads')).toHaveLength(2)

      slow.resolve(jsonResponse(queue))
      await tick(5000)

      expect(fake.callsTo('GET', '/api/downloads')).toHaveLength(3)
    })

    it('pauses in the background and catches up when visible', async () => {
      const fake = api(queue)
      await render()

      visibility = 'hidden'
      document.dispatchEvent(new Event('visibilitychange'))
      await tick(20_000)

      expect(fake.callsTo('GET', '/api/downloads')).toHaveLength(1)

      visibility = 'visible'
      document.dispatchEvent(new Event('visibilitychange'))
      await flushPromises()

      expect(fake.callsTo('GET', '/api/downloads')).toHaveLength(2)

      await tick(5000)

      expect(fake.callsTo('GET', '/api/downloads')).toHaveLength(3)
    })

    it('ignores a slow response that arrives after a newer one', async () => {
      const fake = api(queue)
      const { wrapper } = await render()

      // A poll starts and hangs...
      const slow = fake.hold()
      await tick(5000)

      // ...then the tab is shown again, which loads straight away.
      fake.state.queue = [makeDownload({ title: 'Newest' })]
      document.dispatchEvent(new Event('visibilitychange'))
      await flushPromises()

      expect(titles(wrapper)).toEqual(['Newest'])

      slow.resolve(jsonResponse([makeDownload({ title: 'Stale' })]))
      await flushPromises()

      expect(titles(wrapper)).toEqual(['Newest'])
    })

    it('stops polling when leaving the page', async () => {
      const fake = api(queue)
      const { wrapper } = await render()

      wrapper.unmount()
      mounted = null
      await tick(30_000)
      document.dispatchEvent(new Event('visibilitychange'))

      expect(fake.callsTo('GET', '/api/downloads')).toHaveLength(1)
    })
  })
})
