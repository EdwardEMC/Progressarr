import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import DownloadCard from '../../src/components/DownloadCard.vue'
import DownloadCardLayout from '../../src/components/downloads/DownloadCardLayout.vue'
import DownloadGridItem from '../../src/components/downloads/DownloadGridItem.vue'
import DownloadRowItem from '../../src/components/downloads/DownloadRowItem.vue'
import type { DownloadView } from '../../src/types/download'
import { makeDownload } from '../helpers'

describe('DownloadCard', () => {
  it.each<[DownloadView | undefined, unknown]>([
    [undefined, DownloadCardLayout],
    ['card', DownloadCardLayout],
    ['grid', DownloadGridItem],
    ['row', DownloadRowItem],
  ])('uses the right layout for view=%s', (view, layout) => {
    const wrapper = mount(DownloadCard, {
      props: { download: makeDownload(), ...(view ? { view } : {}) },
    })

    expect(wrapper.findComponent(layout as never).exists()).toBe(true)
  })

  it('passes formatted display data to the layout', () => {
    const wrapper = mount(DownloadCard, {
      props: {
        download: makeDownload({
          status: 'import_pending',
          requested_by_username: 'alice',
          media_type: 'episode',
          season: 2,
          episode: 5,
        }),
      },
    })

    expect(wrapper.findComponent(DownloadCardLayout).props('download')).toEqual({
      id: 'radarr-1',
      title: 'Alpha',
      status: 'Import Pending',
      statusClass: 'bg-yellow-500/15 text-yellow-400',
      progress: 50,
      posterUrl: '/api/artwork/radarr/poster/1',
      backdropUrl: '/api/artwork/radarr/fanart/1',
      protocol: 'torrent',
      requestedBy: 'alice',
      mediaType: 'episode',
      season: 2,
      episode: 5,
      size: '1.0 GB',
      sizeRemaining: '512.0 MB',
      downloadClient: 'qBittorrent',
      indexer: 'Indexer',
      timeLeft: '00:10:00',
      release: 'Alpha.2026.1080p',
    })
  })

  it('handles missing artwork and optional fields', () => {
    const wrapper = mount(DownloadCard, {
      props: {
        download: makeDownload({
          artwork: null,
          download_client: null,
          indexer: null,
          time_left: null,
          release: null,
        }),
      },
    })

    const data = wrapper.findComponent(DownloadCardLayout).props('download')
    expect(data.posterUrl).toBeNull()
    expect(data.backdropUrl).toBeNull()
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('qBittorrent')
  })

  describe.each<DownloadView>(['card', 'grid', 'row'])('%s layout', (view) => {
    it('shows title, status, requester, episode and progress', () => {
      const wrapper = mount(DownloadCard, {
        props: {
          view,
          download: makeDownload({
            title: 'Show Ten',
            status: 'downloading',
            requested_by_username: 'alice',
            media_type: 'episode',
            season: 1,
            episode: 3,
            progress: 42.4,
          }),
        },
      })

      const text = wrapper.text()
      expect(text).toContain('Show Ten')
      expect(text).toContain('Downloading')
      expect(text).toContain('Requested by alice')
      expect(text).toContain('Season 1')
      expect(text).toContain('Episode 3')
      expect(text).toMatch(/42(\.4)?%/)
      expect(wrapper.find('img').attributes('alt')).toBe('Show Ten')
    })

    it('omits the requester and episode for an unrequested movie', () => {
      const wrapper = mount(DownloadCard, {
        props: { view, download: makeDownload() },
      })

      expect(wrapper.text()).not.toContain('Requested by')
      expect(wrapper.text()).not.toContain('Season')
    })

    it('sizes the progress bar from the progress', () => {
      const wrapper = mount(DownloadCard, {
        props: { view, download: makeDownload({ progress: 73 }) },
      })

      expect(wrapper.find('[style*="width: 73%"]').exists()).toBe(true)
    })
  })

  it('shows release and download details on cards', () => {
    const wrapper = mount(DownloadCard, { props: { download: makeDownload() } })

    const text = wrapper.text()
    expect(text).toContain('Alpha.2026.1080p')
    expect(text).toContain('qBittorrent')
    expect(text).toContain('Indexer')
    expect(text).toContain('00:10:00')
    expect(text).toContain('512.0 MB')
  })
})
