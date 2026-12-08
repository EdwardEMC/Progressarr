import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'

import HistoryView from '../../src/views/HistoryView.vue'
import RecentImportFilters from '../../src/components/filters/RecentImportFilters.vue'
import RecentImportListItem from '../../src/components/RecentImportListItem.vue'
import type { RecentImport } from '../../src/api/downloads'
import type { RecentImportFilterState } from '../../src/interfaces/filter'
import { jsonResponse, makeImport, mockFetch, type FetchCall } from '../helpers'

beforeEach(() => {
  vi.useFakeTimers()
})

function page(items: RecentImport[], hasMore = false, number = 1) {
  return { items, page: number, page_size: 25, has_more: hasMore }
}

function api(respond: (call: FetchCall) => ReturnType<typeof page> = () => page([makeImport()])) {
  const fake = mockFetch({ 'GET /api/downloads/recent': (call) => ({ body: respond(call) }) })

  return {
    ...fake,
    requests: () => fake.callsTo('GET', '/api/downloads/recent'),
    lastParams: () => fake.calls[fake.calls.length - 1]!.params,
  }
}

async function render() {
  const wrapper = mount(HistoryView)
  await flushPromises()

  return wrapper
}

function titles(wrapper: VueWrapper): string[] {
  return wrapper
    .findAllComponents(RecentImportListItem)
    .map((item) => (item.props('importItem') as RecentImport).title)
}

async function changeFilters(wrapper: VueWrapper, changes: Partial<RecentImportFilterState>) {
  const filters = wrapper.findComponent(RecentImportFilters)

  filters.vm.$emit('update:filters', {
    ...(filters.props('filters') as RecentImportFilterState),
    ...changes,
  })
  await flushPromises()
}

function button(wrapper: VueWrapper, label: string) {
  return wrapper.findAll('button').find((b) => b.text().includes(label))!
}

describe('HistoryView', () => {
  it('loads the first page on open', async () => {
    const fake = api(() =>
      page([makeImport({ title: 'Alpha' }), makeImport({ id: 'x', title: 'Bravo' })]),
    )

    const wrapper = await render()

    expect(fake.requests()).toHaveLength(1)
    expect(fake.lastParams().get('page')).toBe('1')
    expect(fake.lastParams().get('page_size')).toBe('25')
    expect(titles(wrapper)).toEqual(['Alpha', 'Bravo'])
    expect(wrapper.text()).toContain('Page 1')
  })

  it('shows skeletons while loading', async () => {
    const fake = api()
    const response = fake.hold()

    const wrapper = mount(HistoryView)

    expect(wrapper.findAll('.animate-pulse').length).toBeGreaterThan(0)

    response.resolve(jsonResponse(page([makeImport()])))
    await flushPromises()

    expect(wrapper.findAll('.animate-pulse')).toHaveLength(0)
  })

  it('shows an empty state', async () => {
    api(() => page([]))

    const wrapper = await render()

    expect(wrapper.text()).toContain('No imports found')
    expect(wrapper.text()).not.toContain('Page 1')
  })

  it('shows errors', async () => {
    const fake = api()
    fake.fetch.mockResolvedValueOnce(jsonResponse({}, 502))

    const wrapper = await render()

    expect(wrapper.text()).toContain('Failed to fetch import history: 502')
  })

  it('debounces typing in search', async () => {
    const fake = api()
    const wrapper = await render()

    await changeFilters(wrapper, { search: 'a' })
    await vi.advanceTimersByTimeAsync(100)
    await changeFilters(wrapper, { search: 'al' })
    await vi.advanceTimersByTimeAsync(100)
    await changeFilters(wrapper, { search: 'alp' })
    await vi.advanceTimersByTimeAsync(299)

    expect(fake.requests()).toHaveLength(1)

    await vi.advanceTimersByTimeAsync(1)
    await flushPromises()

    expect(fake.requests()).toHaveLength(2)
    expect(fake.lastParams().get('search')).toBe('alp')
  })

  it.each<Partial<RecentImportFilterState>>([{ quality: 'Bluray' }, { season: 2 }])(
    'debounces %o',
    async (changes) => {
      const fake = api()
      const wrapper = await render()

      await changeFilters(wrapper, changes)
      expect(fake.requests()).toHaveLength(1)

      await vi.advanceTimersByTimeAsync(300)
      await flushPromises()
      expect(fake.requests()).toHaveLength(2)
    },
  )

  it.each<Partial<RecentImportFilterState>>([
    { mediaType: 'movie' },
    { source: 'sonarr' },
    { fromDate: '2026-01-01T00:00' },
    { sort: 'title' },
    { sortDirection: 'asc' },
  ])('reloads straight away for %o', async (changes) => {
    const fake = api()
    const wrapper = await render()

    await changeFilters(wrapper, changes)

    expect(fake.requests()).toHaveLength(2)
  })

  it('cancels a pending search when another filter changes', async () => {
    const fake = api()
    const wrapper = await render()

    await changeFilters(wrapper, { search: 'alp' })
    await changeFilters(wrapper, { mediaType: 'movie' })
    await vi.advanceTimersByTimeAsync(1000)
    await flushPromises()

    expect(fake.requests()).toHaveLength(2)
    expect(fake.lastParams().get('search')).toBe('alp')
    expect(fake.lastParams().get('media_type')).toBe('movie')
  })

  it('does nothing if the filters did not change', async () => {
    const fake = api()
    const wrapper = await render()

    await changeFilters(wrapper, {})
    await vi.advanceTimersByTimeAsync(1000)

    expect(fake.requests()).toHaveLength(1)
  })

  it('pages through results', async () => {
    const fake = api((call) => {
      const number = Number(call.params.get('page'))
      return page(
        [makeImport({ id: `p${number}`, title: `Page ${number} item` })],
        number < 3,
        number,
      )
    })
    const wrapper = await render()

    expect(button(wrapper, 'Previous').attributes()).toHaveProperty('disabled')

    await button(wrapper, 'Next').trigger('click')
    await flushPromises()
    expect(titles(wrapper)).toEqual(['Page 2 item'])
    expect(wrapper.text()).toContain('Page 2')

    await button(wrapper, 'Next').trigger('click')
    await flushPromises()
    expect(titles(wrapper)).toEqual(['Page 3 item'])
    expect(button(wrapper, 'Next').attributes()).toHaveProperty('disabled')

    // Disabled buttons can't go further.
    await button(wrapper, 'Next').trigger('click')
    await flushPromises()
    expect(fake.lastParams().get('page')).toBe('3')

    await button(wrapper, 'Previous').trigger('click')
    await flushPromises()
    expect(fake.lastParams().get('page')).toBe('2')
  })

  it('returns to the first page when filters change', async () => {
    const fake = api((call) => page([makeImport()], true, Number(call.params.get('page'))))
    const wrapper = await render()

    await button(wrapper, 'Next').trigger('click')
    await flushPromises()
    expect(fake.lastParams().get('page')).toBe('2')

    await changeFilters(wrapper, { source: 'radarr' })

    expect(fake.lastParams().get('page')).toBe('1')
    expect(wrapper.text()).toContain('Page 1')
  })

  it('refreshes the current page', async () => {
    const fake = api((call) => page([makeImport()], true, Number(call.params.get('page'))))
    const wrapper = await render()

    await button(wrapper, 'Next').trigger('click')
    await flushPromises()
    await button(wrapper, 'Refresh').trigger('click')
    await flushPromises()

    expect(fake.requests()).toHaveLength(3)
    expect(fake.lastParams().get('page')).toBe('2')
  })

  it('ignores an older response that arrives last', async () => {
    const fake = api(() => page([makeImport({ title: 'Initial' })]))
    const wrapper = await render()

    const slow = fake.hold()
    const fast = fake.hold()

    await changeFilters(wrapper, { mediaType: 'movie' })
    await changeFilters(wrapper, { mediaType: 'episode' })

    fast.resolve(jsonResponse(page([makeImport({ title: 'Episodes' })])))
    await flushPromises()
    slow.resolve(jsonResponse(page([makeImport({ title: 'Movies' })])))
    await flushPromises()

    expect(titles(wrapper)).toEqual(['Episodes'])
  })

  it('stops a pending search when leaving the page', async () => {
    const fake = api()
    const wrapper = await render()

    await changeFilters(wrapper, { search: 'alp' })
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(1000)

    expect(fake.requests()).toHaveLength(1)
  })
})
