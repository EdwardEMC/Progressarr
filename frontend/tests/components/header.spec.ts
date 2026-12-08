import { describe, expect, it } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

import LogoutButton from '../../src/components/LogoutButton.vue'
import ThemeToggle from '../../src/components/ThemeToggle.vue'
import AppLayout from '../../src/components/AppLayout.vue'
import DashboardLayout from '../../src/layouts/DashboardLayout.vue'
import { useAuthStore } from '../../src/stores/auth'
import { makeRouter, mockFetch } from '../helpers'

describe('ThemeToggle', () => {
  it('switches between dark and light', async () => {
    const wrapper = mount(ThemeToggle)
    const button = wrapper.find('button')

    expect(button.attributes('aria-label')).toBe('Switch to light mode')

    await button.trigger('click')

    expect(button.attributes('aria-label')).toBe('Switch to dark mode')
    expect(localStorage.getItem('progressarr-theme')).toBe('light')
    expect(document.documentElement.classList.contains('dark')).toBe(false)
  })
})

describe('LogoutButton', () => {
  it('logs out and goes to the login page', async () => {
    const api = mockFetch({ 'POST /api/auth/logout': { body: {} } })
    const router = makeRouter()
    await router.push('/')

    const auth = useAuthStore()
    auth.authType = 'local_admin'

    const wrapper = mount(LogoutButton, { global: { plugins: [router] } })
    await wrapper.find('button').trigger('click')
    await flushPromises()

    expect(api.callsTo('POST', '/api/auth/logout')).toHaveLength(1)
    expect(auth.isAuthenticated).toBe(false)
    expect(router.currentRoute.value.name).toBe('login')
  })
})

describe('DashboardLayout', () => {
  async function render(authType: 'jellyfin' | 'local_admin', isAdmin = false) {
    const router = makeRouter()
    await router.push('/history')

    const auth = useAuthStore()
    auth.authType = authType
    auth.user = authType === 'jellyfin' ? { id: 1, username: 'alice', is_admin: isAdmin } : null

    const wrapper = mount(DashboardLayout, { global: { plugins: [router] } })

    return { wrapper, router }
  }

  it('shows settings to administrators', async () => {
    const { wrapper, router } = await render('local_admin')

    await wrapper.find('button[aria-label="Settings"]').trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.name).toBe('settings')
  })

  it('hides settings from regular users', async () => {
    const { wrapper } = await render('jellyfin')

    expect(wrapper.find('button[aria-label="Settings"]').exists()).toBe(false)
  })

  it('shows settings to Jellyfin administrators', async () => {
    const { wrapper } = await render('jellyfin', true)

    expect(wrapper.find('button[aria-label="Settings"]').exists()).toBe(true)
  })

  it('goes home from the logo and renders the child route', async () => {
    const { wrapper, router } = await render('jellyfin')

    expect(wrapper.text()).toContain('History')

    await wrapper.find('h1').trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.name).toBe('dashboard')
  })
})

describe('AppLayout', () => {
  it('links to every settings page and shows the slot content', async () => {
    const router = makeRouter()
    await router.push('/settings')

    const wrapper = mount(AppLayout, {
      global: { plugins: [router] },
      slots: { default: 'Page body', header: 'Page header' },
    })

    const links = wrapper.findAll('a').map((link) => link.attributes('href'))
    expect(links).toEqual([
      '/',
      '/settings',
      '/settings/radarr',
      '/settings/sonarr',
      '/settings/seerr',
      '/settings/jellyfin',
    ])
    expect(wrapper.text()).toContain('Page body')
    expect(wrapper.text()).toContain('Page header')
  })

  it('signs out from the sidebar', async () => {
    mockFetch({ 'POST /api/auth/logout': { body: {} } })
    const router = makeRouter()
    await router.push('/settings')
    useAuthStore().authType = 'local_admin'

    const wrapper = mount(AppLayout, { global: { plugins: [router] } })
    await wrapper
      .findAll('button')
      .find((b) => b.text() === 'Sign out')!
      .trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.name).toBe('login')
  })
})
