import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import DownloadFilters from '../../src/components/filters/DownloadFilters.vue'
import RecentImportFilters from '../../src/components/filters/RecentImportFilters.vue'
import SelectInput from '../../src/components/inputs/SelectInput.vue'
import type { DownloadFilterState, RecentImportFilterState } from '../../src/interfaces/filter'
import { makeDownload } from '../helpers'

function button(wrapper: ReturnType<typeof mount>, label: string) {
  return wrapper.findAll('button').find((b) => b.text() === label)
}

// --------------------------------------------------------------------------
// Dashboard filters
// --------------------------------------------------------------------------

const emptyDownloadFilters = (): DownloadFilterState => ({
  search: '',
  status: '',
  mediaType: '',
  protocol: '',
  downloadClient: '',
  indexer: '',
  requestedBy: '',
  progress: '',
  sortBy: 'title',
  sortDirection: 'asc',
})

const downloads = [
  makeDownload({
    id: '1',
    status: 'downloading',
    protocol: 'torrent',
    download_client: 'qBittorrent',
    requested_by_username: 'bob',
  }),
  makeDownload({
    id: '2',
    status: 'import_pending',
    media_type: 'episode',
    protocol: 'usenet',
    download_client: 'SABnzbd',
    indexer: null,
    requested_by_username: 'alice',
  }),
  makeDownload({ id: '3', status: 'downloading', requested_by_username: null }),
]

function renderDownloadFilters(modelValue: DownloadFilterState = emptyDownloadFilters()) {
  return mount(DownloadFilters, { props: { downloads, modelValue } })
}

describe('DownloadFilters', () => {
  it('starts collapsed with no active filters', () => {
    const wrapper = renderDownloadFilters()

    expect(wrapper.findAllComponents(SelectInput)).toHaveLength(0)
    expect(button(wrapper, 'Clear')).toBeUndefined()
  })

  it('builds the options from the downloads', async () => {
    const wrapper = renderDownloadFilters()

    await wrapper.find('button[aria-label="Toggle filters"]').trigger('click')

    const selects = wrapper.findAllComponents(SelectInput)
    const optionsOf = (index: number) =>
      selects[index]!.findAll('option').map((option) => option.text())

    // Unique, sorted, without blanks, with humanised labels where relevant.
    expect(optionsOf(0)).toEqual(['All statuses', 'Downloading', 'Import Pending'])
    expect(optionsOf(1)).toEqual(['All media', 'Episode', 'Movie'])
    expect(optionsOf(2)).toEqual(['All protocols', 'Torrent', 'Usenet'])
    expect(optionsOf(4)).toEqual(['All clients', 'qBittorrent', 'SABnzbd'])
    expect(optionsOf(5)).toEqual(['All indexers', 'Indexer'])
    expect(optionsOf(6)).toEqual(['Everyone', 'alice', 'bob'])
  })

  it('updates the search as you type', async () => {
    const filters = emptyDownloadFilters()
    const wrapper = renderDownloadFilters(filters)

    await wrapper.find('input[type="search"]').setValue('alpha')

    expect(filters.search).toBe('alpha')
  })

  it('counts and clears active filters', async () => {
    const wrapper = renderDownloadFilters({
      ...emptyDownloadFilters(),
      search: 'x',
      status: 'downloading',
      requestedBy: 'alice',
    })

    expect(wrapper.text()).toContain('3 filters')

    await button(wrapper, 'Clear')!.trigger('click')

    expect(wrapper.emitted('update:modelValue')).toEqual([[emptyDownloadFilters()]])
  })

  it('uses the singular for one filter', () => {
    const wrapper = renderDownloadFilters({ ...emptyDownloadFilters(), progress: '100' })

    expect(wrapper.text()).toContain('1 filter')
    expect(wrapper.text()).not.toContain('1 filters')
  })

  it('toggles the sort direction', async () => {
    const wrapper = renderDownloadFilters()

    await wrapper.find('button[aria-label="Toggle filters"]').trigger('click')
    await wrapper.find('button[title="Ascending"]').trigger('click')

    expect(wrapper.emitted('update:modelValue')?.[0]?.[0]).toMatchObject({
      sortDirection: 'desc',
    })
  })
})

// --------------------------------------------------------------------------
// History filters
// --------------------------------------------------------------------------

const emptyImportFilters = (): RecentImportFilterState => ({
  search: '',
  mediaType: '',
  source: '',
  quality: '',
  season: null,
  fromDate: '',
  toDate: '',
  sort: 'imported_at',
  sortDirection: 'desc',
})

function renderImportFilters(filters: RecentImportFilterState = emptyImportFilters()) {
  return mount(RecentImportFilters, { props: { filters } })
}

async function expand(wrapper: ReturnType<typeof mount>) {
  await wrapper.find('button[aria-label="Toggle filters"]').trigger('click')
}

function lastEmitted(wrapper: ReturnType<typeof mount>): RecentImportFilterState {
  const events = wrapper.emitted('update:filters') as RecentImportFilterState[][]

  return events[events.length - 1]![0]!
}

describe('RecentImportFilters', () => {
  it('emits a new filter object when searching', async () => {
    const filters = emptyImportFilters()
    const wrapper = renderImportFilters(filters)

    await wrapper.find('input[type="search"]').setValue('alpha')

    expect(lastEmitted(wrapper)).toEqual({ ...filters, search: 'alpha' })
    // The original isn't mutated, so the parent's watcher sees a change.
    expect(filters.search).toBe('')
  })

  it('emits quality, season and dates', async () => {
    const wrapper = renderImportFilters()
    await expand(wrapper)

    await wrapper.find('input[placeholder="All qualities"]').setValue('1080p')
    expect(lastEmitted(wrapper).quality).toBe('1080p')

    await wrapper.find('input[type="number"]').setValue('2')
    expect(lastEmitted(wrapper).season).toBe(2)

    await wrapper.find('input[type="number"]').setValue('')
    expect(lastEmitted(wrapper).season).toBeNull()

    const [from, to] = wrapper.findAll('input[type="datetime-local"]')
    await from!.setValue('2026-01-01T10:00')
    expect(lastEmitted(wrapper).fromDate).toBe('2026-01-01T10:00')
    await to!.setValue('2026-01-02T10:00')
    expect(lastEmitted(wrapper).toDate).toBe('2026-01-02T10:00')
  })

  it('emits media type, source and sort from the selects', async () => {
    const wrapper = renderImportFilters()
    await expand(wrapper)

    const [mediaType, source, sort] = wrapper.findAllComponents(SelectInput)

    mediaType!.vm.$emit('update:modelValue', 'episode')
    expect(lastEmitted(wrapper).mediaType).toBe('episode')

    source!.vm.$emit('update:modelValue', 'sonarr')
    expect(lastEmitted(wrapper).source).toBe('sonarr')

    sort!.vm.$emit('update:modelValue', 'title')
    expect(lastEmitted(wrapper).sort).toBe('title')
  })

  it('toggles the sort direction', async () => {
    const wrapper = renderImportFilters()
    await expand(wrapper)

    await wrapper.find('button[title="Descending"]').trigger('click')

    expect(lastEmitted(wrapper).sortDirection).toBe('asc')
  })

  it('counts non-default sorting as a filter', () => {
    const wrapper = renderImportFilters({
      ...emptyImportFilters(),
      season: 0,
      sort: 'title',
      sortDirection: 'asc',
    })

    expect(wrapper.text()).toContain('3 filters')
  })

  it('clears everything back to defaults', async () => {
    const wrapper = renderImportFilters({
      ...emptyImportFilters(),
      search: 'x',
      quality: 'y',
      fromDate: '2026-01-01T00:00',
    })

    await button(wrapper, 'Clear')!.trigger('click')

    expect(lastEmitted(wrapper)).toEqual(emptyImportFilters())
  })
})
