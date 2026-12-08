import { describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import type { Component } from 'vue'

import JellyfinSettingsView from '../../src/views/settings/JellyfinSettingsView.vue'
import RadarrSettingsView from '../../src/views/settings/RadarrSettingsView.vue'
import SeerrSettingsView from '../../src/views/settings/SeerrSettingsView.vue'
import SettingsView from '../../src/views/settings/SettingsView.vue'
import SonarrSettingsView from '../../src/views/settings/SonarrSettingsView.vue'
import ServiceSettingsForm from '../../src/components/ServiceSettingsForm.vue'
import type { SettingsResponse } from '../../src/api/settings'
import { makeRouter, mockFetch, type Reply } from '../helpers'

function settings(overrides: Partial<SettingsResponse> = {}): SettingsResponse {
  return {
    radarr: { url: 'http://radarr:7878', configured: true },
    sonarr: { url: 'http://sonarr:8989', configured: true },
    seerr: { url: null, configured: false },
    jellyfin: { url: 'http://jellyfin:8096', configured: true },
    ...overrides,
  }
}

async function render(view: Component) {
  const router = makeRouter()
  await router.push('/settings')

  const wrapper = mount(view, { global: { plugins: [router] } })
  await flushPromises()

  return wrapper
}

// --------------------------------------------------------------------------
// Radarr / Sonarr / Seerr share the same form and behaviour
// --------------------------------------------------------------------------

describe.each([
  ['Radarr', 'radarr', RadarrSettingsView],
  ['Sonarr', 'sonarr', SonarrSettingsView],
  ['Seerr', 'seerr', SeerrSettingsView],
] as const)('%s settings', (name, service, view) => {
  const loaded = settings({ [service]: { url: `http://${service}:1234`, configured: true } })

  function form(wrapper: VueWrapper) {
    return wrapper.findComponent(ServiceSettingsForm)
  }

  function api(routes: Record<string, Reply | (() => Reply)> = {}) {
    return mockFetch({
      'GET /api/settings': { body: loaded },
      'PUT /api/settings': { body: loaded },
      ...routes,
    })
  }

  it('loads the current URL', async () => {
    const fake = api()
    const hold = fake.hold()
    const router = makeRouter()
    const wrapper = mount(view, { global: { plugins: [router] } })

    expect(wrapper.text()).toContain('Loading settings...')

    hold.resolve(new Response(JSON.stringify(loaded)))
    await flushPromises()

    expect(form(wrapper).props()).toMatchObject({
      serviceName: name,
      url: `http://${service}:1234`,
      configured: true,
    })
  })

  it('reports when settings cannot be loaded', async () => {
    api({ 'GET /api/settings': { status: 500 } })

    const wrapper = await render(view)

    expect(form(wrapper).props('error')).toBe(`Unable to load ${name} settings.`)
  })

  it('saves a new URL and API key', async () => {
    const fake = api()
    const wrapper = await render(view)

    form(wrapper).vm.$emit('save', { url: 'http://new:1', apiKey: 'new-key' })
    await flushPromises()

    expect(fake.callsTo('PUT', '/api/settings')[0]!.body).toEqual({
      [service]: { url: 'http://new:1', api_key: 'new-key' },
    })
    expect(form(wrapper).props('success')).toBe(`${name} settings saved successfully.`)
    expect(form(wrapper).props('url')).toBe('http://new:1')
  })

  it('keeps the existing API key when none is entered', async () => {
    const fake = api()
    const wrapper = await render(view)

    form(wrapper).vm.$emit('save', { url: 'http://new:1' })
    await flushPromises()

    expect(fake.callsTo('PUT', '/api/settings')[0]!.body).toEqual({
      [service]: { url: 'http://new:1' },
    })
  })

  it('clears the API key field after saving', async () => {
    api()
    const wrapper = await render(view)

    await form(wrapper).find(`#${name}-api-key`).setValue('typed')
    form(wrapper).vm.$emit('save', { url: 'http://new:1', apiKey: 'typed' })
    await flushPromises()

    expect(form(wrapper).find<HTMLInputElement>(`#${name}-api-key`).element.value).toBe('')
  })

  it('reports save failures', async () => {
    api({ 'PUT /api/settings': { status: 500 } })
    const wrapper = await render(view)

    form(wrapper).vm.$emit('save', { url: 'http://new:1' })
    await flushPromises()

    expect(form(wrapper).props('error')).toBe(`Unable to save ${name} settings.`)
    expect(form(wrapper).props('success')).toBe('')
  })

  it.each([
    { success: true, message: `Successfully connected to ${name}.` },
    { success: false, message: `${name} rejected the API key.` },
  ])('shows the connection test result %o', async (result) => {
    const fake = api({ [`POST /api/settings/${service}/test`]: { body: result } })
    const wrapper = await render(view)

    form(wrapper).vm.$emit('test', { url: 'http://host:1', apiKey: 'key' })
    await flushPromises()

    expect(fake.callsTo('POST', `/api/settings/${service}/test`)[0]!.body).toEqual({
      url: 'http://host:1',
      api_key: 'key',
    })
    expect(form(wrapper).props('connectionMessage')).toBe(result.message)
    expect(form(wrapper).props('connectionSuccess')).toBe(result.success)
    expect(form(wrapper).props('testing')).toBe(false)
  })

  it('reports a failed connection test request', async () => {
    api({ [`POST /api/settings/${service}/test`]: { status: 500 } })
    const wrapper = await render(view)

    form(wrapper).vm.$emit('test', { url: 'http://host:1', apiKey: 'key' })
    await flushPromises()

    expect(form(wrapper).props('connectionMessage')).toBe(`Unable to test the ${name} connection.`)
    expect(form(wrapper).props('connectionSuccess')).toBe(false)
  })
})

// --------------------------------------------------------------------------
// Jellyfin
// --------------------------------------------------------------------------

describe('Jellyfin settings', () => {
  function buttonLabelled(wrapper: VueWrapper, label: string) {
    return wrapper.findAll('button').find((b) => b.text() === label)!
  }

  it('loads the current URL', async () => {
    mockFetch({ 'GET /api/settings': { body: settings() } })

    const wrapper = await render(JellyfinSettingsView)

    expect(wrapper.find<HTMLInputElement>('#jellyfin-url').element.value).toBe(
      'http://jellyfin:8096',
    )
    expect(wrapper.find<HTMLInputElement>('#jellyfin-api-key').element.value).toBe('')
  })

  it('reports load failures', async () => {
    mockFetch({ 'GET /api/settings': { status: 500 } })

    const wrapper = await render(JellyfinSettingsView)

    expect(wrapper.text()).toContain('Unable to load settings.')
  })

  it('saves without sending a blank API key', async () => {
    const api = mockFetch({
      'GET /api/settings': { body: settings() },
      'PUT /api/settings': { body: settings() },
    })
    const wrapper = await render(JellyfinSettingsView)

    await wrapper.find('#jellyfin-url').setValue('http://new-jellyfin:8096')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(api.callsTo('PUT', '/api/settings')[0]!.body).toEqual({
      jellyfin: { url: 'http://new-jellyfin:8096' },
    })
    expect(wrapper.text()).toContain('Jellyfin settings saved.')
  })

  it('saves a new API key and clears the field', async () => {
    const api = mockFetch({
      'GET /api/settings': { body: settings() },
      'PUT /api/settings': { body: settings() },
    })
    const wrapper = await render(JellyfinSettingsView)

    await wrapper.find('#jellyfin-api-key').setValue('new-key')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(api.callsTo('PUT', '/api/settings')[0]!.body).toEqual({
      jellyfin: { url: 'http://jellyfin:8096', api_key: 'new-key' },
    })
    expect(wrapper.find<HTMLInputElement>('#jellyfin-api-key').element.value).toBe('')
  })

  it('reports save failures', async () => {
    mockFetch({ 'GET /api/settings': { body: settings() }, 'PUT /api/settings': { status: 500 } })
    const wrapper = await render(JellyfinSettingsView)

    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(wrapper.text()).toContain('Unable to save settings.')
  })

  it.each([
    [{ success: true, message: 'Successfully connected to Jellyfin.' }],
    [{ success: false, message: 'Jellyfin rejected the API key (HTTP 401).' }],
  ])('tests the connection %o', async (result) => {
    const api = mockFetch({
      'GET /api/settings': { body: settings() },
      'POST /api/settings/jellyfin/test': { body: result },
    })
    const wrapper = await render(JellyfinSettingsView)

    await wrapper.find('#jellyfin-api-key').setValue('key')
    await buttonLabelled(wrapper, 'Test Connection').trigger('click')
    await flushPromises()

    expect(api.callsTo('POST', '/api/settings/jellyfin/test')[0]!.body).toEqual({
      url: 'http://jellyfin:8096',
      api_key: 'key',
    })
    expect(wrapper.text()).toContain(result.message)
  })

  it('reports a failed connection test request', async () => {
    mockFetch({
      'GET /api/settings': { body: settings() },
      'POST /api/settings/jellyfin/test': { status: 500 },
    })
    const wrapper = await render(JellyfinSettingsView)

    await buttonLabelled(wrapper, 'Test Connection').trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('Unable to test Jellyfin connection.')
  })
})

// --------------------------------------------------------------------------
// Overview
// --------------------------------------------------------------------------

describe('Settings overview', () => {
  function badges(wrapper: VueWrapper): Record<string, string> {
    return Object.fromEntries(
      wrapper
        .findAll('a')
        // Only the overview cards (the sidebar links have no heading).
        .filter((link) => link.find('h3').exists())
        .map((link) => [link.find('h3').text(), link.find('span').text()]),
    )
  }

  it('shows which services are configured', async () => {
    mockFetch({ 'GET /api/settings': { body: settings() } })

    const wrapper = await render(SettingsView)

    expect(badges(wrapper)).toEqual({
      Radarr: 'Configured',
      Sonarr: 'Configured',
      Seerr: 'Not configured',
      Jellyfin: 'Configured',
    })
  })

  it('shows everything as not configured if settings fail to load', async () => {
    mockFetch({ 'GET /api/settings': { status: 403 } })

    const wrapper = await render(SettingsView)

    expect(Object.values(badges(wrapper))).toEqual([
      'Not configured',
      'Not configured',
      'Not configured',
      'Not configured',
    ])
  })
})
