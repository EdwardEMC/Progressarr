import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

import RecentImportListItem from '../../src/components/RecentImportListItem.vue'
import type { RecentImport } from '../../src/api/downloads'
import { makeImport } from '../helpers'

const NOW = new Date('2026-01-10T12:00:00Z')

function render(overrides: Partial<RecentImport> = {}) {
  return mount(RecentImportListItem, { props: { importItem: makeImport(overrides) } })
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(NOW)
})

describe('RecentImportListItem', () => {
  it('shows the title, quality, size and source', () => {
    const text = render().text()

    expect(text).toContain('Alpha')
    expect(text).toContain('Imported')
    expect(text).toContain('Movie')
    expect(text).toContain('Bluray-1080p')
    expect(text).toContain('2.0 GB')
    expect(text).toContain('radarr')
  })

  it('shows the poster when there is one', () => {
    const img = render().find('img')

    expect(img.attributes('src')).toBe('/api/artwork/radarr/poster/1')
    expect(img.attributes('alt')).toBe('Alpha')
  })

  it('shows a placeholder without a poster', () => {
    expect(render({ artwork: null }).find('img').exists()).toBe(false)
  })

  it('hides quality when unknown', () => {
    const wrapper = render({ quality: null })

    expect(wrapper.text()).not.toContain('Bluray')
    expect(wrapper.text().match(/•/g)).toHaveLength(2)
  })

  it.each([
    [{ media_type: 'episode', season: 1, episode: 2 }, 'S01E02'],
    [{ media_type: 'episode', season: 12, episode: 103 }, 'S12E103'],
    [{ media_type: 'episode', season: 0, episode: 1 }, 'S00E01'],
    [{ media_type: 'episode', season: null, episode: null }, 'Episode'],
  ])('labels episodes %o as %s', (overrides, label) => {
    expect(render(overrides as Partial<RecentImport>).text()).toContain(label)
  })

  it.each([
    [null, '—'],
    [500 * 1024, '500 KB'],
    [1.5 * 1024 ** 2, '1.5 MB'],
    [3.25 * 1024 ** 3, '3.3 GB'],
  ])('formats size %s as %s', (size, label) => {
    expect(render({ size }).text()).toContain(label)
  })

  it.each([
    ['2026-01-10T11:59:30Z', 'Just now'],
    ['2026-01-10T11:15:00Z', '45m ago'],
    ['2026-01-10T07:00:00Z', '5h ago'],
    ['2026-01-07T12:00:00Z', '3d ago'],
    // Clock skew: an import "in the future" is still just now.
    ['2026-01-10T12:05:00Z', 'Just now'],
  ])('shows %s as "%s"', (importedAt, label) => {
    expect(render({ imported_at: importedAt }).text()).toContain(label)
  })

  it('shows a date for older imports', () => {
    const importedAt = '2025-12-25T12:00:00Z'
    const expected = new Date(importedAt).toLocaleDateString([], {
      day: 'numeric',
      month: 'short',
    })

    expect(render({ imported_at: importedAt }).text()).toContain(expected)
  })
})
