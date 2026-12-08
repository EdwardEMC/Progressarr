import { describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'

import LoginView from '../../src/views/LoginView.vue'
import { useAuthStore } from '../../src/stores/auth'
import { makeRouter, mockFetch } from '../helpers'

async function render() {
  const router = makeRouter()
  await router.push('/login')

  const wrapper = mount(LoginView, { global: { plugins: [router] } })

  return { wrapper, router }
}

function tab(wrapper: VueWrapper, label: 'Jellyfin' | 'Administrator') {
  return wrapper.findAll('button').find((b) => b.text() === label)!
}

async function submit(wrapper: VueWrapper) {
  await wrapper.find('form').trigger('submit')
  await flushPromises()
}

describe('LoginView', () => {
  it('starts on the Jellyfin tab', async () => {
    const { wrapper } = await render()

    expect(wrapper.text()).toContain('Sign in with Jellyfin')
    expect(wrapper.find('#username').exists()).toBe(true)
  })

  it.each([
    ['', '', 'Please enter your username and password.'],
    ['alice', '', 'Please enter your username and password.'],
    ['', 'pw', 'Please enter your username and password.'],
  ])('validates username=%j password=%j', async (username, password, message) => {
    const api = mockFetch()
    const { wrapper } = await render()

    await wrapper.find('#username').setValue(username)
    await wrapper.find('#jellyfin-password').setValue(password)
    await submit(wrapper)

    expect(wrapper.text()).toContain(message)
    expect(api.calls).toHaveLength(0)
  })

  it('signs in with Jellyfin and opens the dashboard', async () => {
    const api = mockFetch({
      'POST /api/auth/login': { body: { user: { id: 1, username: 'alice', is_admin: false } } },
    })
    const { wrapper, router } = await render()

    await wrapper.find('#username').setValue('alice')
    await wrapper.find('#jellyfin-password').setValue('pw')
    await submit(wrapper)

    expect(api.calls[0]!.body).toEqual({ username: 'alice', password: 'pw' })
    expect(useAuthStore().authType).toBe('jellyfin')
    expect(router.currentRoute.value.name).toBe('dashboard')
  })

  it.each([
    [401, { detail: 'nope' }, 'Invalid username or password.'],
    [
      502,
      { detail: 'Unable to reach Jellyfin. Please try again later.' },
      'Unable to reach Jellyfin',
    ],
  ])('shows login failures (%i)', async (status, body, message) => {
    mockFetch({ 'POST /api/auth/login': { status, body } })
    const { wrapper, router } = await render()

    await wrapper.find('#username').setValue('alice')
    await wrapper.find('#jellyfin-password').setValue('wrong')
    await submit(wrapper)

    expect(wrapper.text()).toContain(message)
    expect(router.currentRoute.value.name).toBe('login')
  })

  it('signs in as the administrator', async () => {
    const api = mockFetch({ 'POST /api/auth/admin-login': { body: { message: 'ok' } } })
    const { wrapper, router } = await render()

    await tab(wrapper, 'Administrator').trigger('click')

    expect(wrapper.text()).toContain('Progressarr Administrator')
    expect(wrapper.find('#username').exists()).toBe(false)

    await submit(wrapper)
    expect(wrapper.text()).toContain('Please enter your administrator password.')

    await wrapper.find('#admin-password').setValue('secret')
    await submit(wrapper)

    expect(api.calls[0]!.body).toEqual({ password: 'secret' })
    expect(router.currentRoute.value.name).toBe('dashboard')
  })

  it('shows administrator login failures', async () => {
    mockFetch({
      'POST /api/auth/admin-login': {
        status: 401,
        body: { detail: 'Invalid administrator password.' },
      },
    })
    const { wrapper } = await render()

    await tab(wrapper, 'Administrator').trigger('click')
    await wrapper.find('#admin-password').setValue('wrong')
    await submit(wrapper)

    expect(wrapper.text()).toContain('Invalid administrator password.')
  })

  it('clears the error when switching tabs', async () => {
    mockFetch()
    const { wrapper } = await render()

    await submit(wrapper)
    expect(wrapper.text()).toContain('Please enter')

    await tab(wrapper, 'Administrator').trigger('click')
    expect(wrapper.text()).not.toContain('Please enter')
  })

  it('disables the form while signing in', async () => {
    const api = mockFetch()
    const response = api.hold()
    const { wrapper } = await render()

    await wrapper.find('#username').setValue('alice')
    await wrapper.find('#jellyfin-password').setValue('pw')
    await wrapper.find('form').trigger('submit')

    expect(wrapper.text()).toContain('Signing in...')
    expect(wrapper.find('#username').attributes()).toHaveProperty('disabled')

    response.resolve(new Response('{}', { status: 401 }))
    await flushPromises()

    expect(wrapper.text()).toContain('Sign in')
    expect(wrapper.find('#username').attributes()).not.toHaveProperty('disabled')
  })
})
