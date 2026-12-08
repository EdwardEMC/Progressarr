import { describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'

import SetupView from '../../src/views/SetupView.vue'
import { useSetupStore } from '../../src/stores/setup'
import { makeRouter, mockFetch } from '../helpers'

async function render() {
  const router = makeRouter()
  await router.push('/setup')

  const wrapper = mount(SetupView, { global: { plugins: [router] } })

  return { wrapper, router }
}

async function fill(
  wrapper: VueWrapper,
  values: { url?: string; key?: string; password?: string; confirm?: string } = {},
) {
  await wrapper.find('#jellyfin-url').setValue(values.url ?? 'http://jellyfin:8096')
  await wrapper.find('#jellyfin-api-key').setValue(values.key ?? 'jellyfin-key')
  await wrapper.find('#admin-password').setValue(values.password ?? 'admin-password')
  await wrapper
    .find('#confirm-password')
    .setValue(values.confirm ?? values.password ?? 'admin-password')
}

function testButton(wrapper: VueWrapper) {
  return wrapper.findAll('button[type="button"]').find((b) => b.text().includes('Test'))!
}

async function submit(wrapper: VueWrapper) {
  await wrapper.find('form').trigger('submit')
  await flushPromises()
}

describe('SetupView', () => {
  it('rejects mismatched passwords without calling the server', async () => {
    const api = mockFetch()
    const { wrapper } = await render()

    await fill(wrapper, { password: 'admin-password', confirm: 'different-password' })
    await submit(wrapper)

    expect(wrapper.text()).toContain('Administrator passwords do not match.')
    expect(api.calls).toHaveLength(0)
  })

  it('rejects short passwords', async () => {
    const api = mockFetch()
    const { wrapper } = await render()

    await fill(wrapper, { password: 'short' })
    await submit(wrapper)

    expect(wrapper.text()).toContain('Administrator password must be at least 8 characters.')
    expect(api.calls).toHaveLength(0)
  })

  it('completes setup and opens the app', async () => {
    const api = mockFetch({ 'POST /api/setup': { body: { message: 'ok' } } })
    const { wrapper, router } = await render()

    await fill(wrapper)
    await submit(wrapper)

    expect(api.calls[0]!.body).toEqual({
      jellyfin_url: 'http://jellyfin:8096',
      jellyfin_api_key: 'jellyfin-key',
      admin_password: 'admin-password',
    })
    expect(api.calls[0]!.init?.credentials).toBe('include')
    expect(useSetupStore().setupRequired).toBe(false)
    expect(router.currentRoute.value.path).toBe('/')
  })

  it('shows the server error', async () => {
    mockFetch({
      'POST /api/setup': { status: 400, body: { detail: 'Jellyfin rejected the API key.' } },
    })
    const { wrapper, router } = await render()

    await fill(wrapper)
    await submit(wrapper)

    expect(wrapper.text()).toContain('Jellyfin rejected the API key.')
    expect(router.currentRoute.value.name).toBe('setup')
    expect(useSetupStore().setupRequired).toBeNull()
  })

  it('falls back to a generic error', async () => {
    mockFetch({ 'POST /api/setup': { status: 500, body: {} } })
    const { wrapper } = await render()

    await fill(wrapper)
    await submit(wrapper)

    expect(wrapper.text()).toContain('Unable to complete setup.')
  })

  it('reports when the server is unreachable', async () => {
    const api = mockFetch()
    api.fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    const { wrapper } = await render()

    await fill(wrapper)
    await submit(wrapper)

    expect(wrapper.text()).toContain('Unable to connect to Progressarr.')
  })

  it('shows progress while setting up', async () => {
    const api = mockFetch()
    const response = api.hold()
    const { wrapper } = await render()

    await fill(wrapper)
    await wrapper.find('form').trigger('submit')

    expect(wrapper.text()).toContain('Setting up Progressarr...')
    expect(wrapper.find('#jellyfin-url').attributes()).toHaveProperty('disabled')

    response.resolve(new Response('{"detail":"x"}', { status: 400 }))
    await flushPromises()

    expect(wrapper.text()).toContain('Complete Setup')
  })

  describe('connection test', () => {
    it('needs a URL and API key', async () => {
      mockFetch()
      const { wrapper } = await render()

      expect(testButton(wrapper).attributes()).toHaveProperty('disabled')

      await wrapper.find('#jellyfin-url').setValue('http://jellyfin:8096')
      expect(testButton(wrapper).attributes()).toHaveProperty('disabled')

      await wrapper.find('#jellyfin-api-key').setValue('key')
      expect(testButton(wrapper).attributes()).not.toHaveProperty('disabled')
    })

    it.each([
      [{ success: true, message: 'Successfully connected to Jellyfin.' }],
      [{ success: false, message: 'Jellyfin rejected the API key (HTTP 401).' }],
    ])('shows the result %o', async (result) => {
      const api = mockFetch({ 'POST /api/settings/jellyfin/test': { body: result } })
      const { wrapper } = await render()

      await fill(wrapper)
      await testButton(wrapper).trigger('click')
      await flushPromises()

      expect(api.calls[0]!.body).toEqual({ url: 'http://jellyfin:8096', api_key: 'jellyfin-key' })
      expect(wrapper.text()).toContain(result.message)
    })

    it('reports a failed test request', async () => {
      mockFetch({ 'POST /api/settings/jellyfin/test': { status: 500 } })
      const { wrapper } = await render()

      await fill(wrapper)
      await testButton(wrapper).trigger('click')
      await flushPromises()

      expect(wrapper.text()).toContain('Unable to test Jellyfin connection.')
    })
  })
})
