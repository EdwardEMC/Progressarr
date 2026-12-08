import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import ServiceSettingsForm from '../../src/components/ServiceSettingsForm.vue'

function render(props: Record<string, unknown> = {}) {
  const wrapper = mount(ServiceSettingsForm, {
    props: { serviceName: 'Radarr', url: 'http://radarr:7878', configured: true, ...props },
  })

  // Buttons are found by position: their labels change while busy.
  const buttons = () => wrapper.findAll('button')

  return {
    wrapper,
    urlInput: () => wrapper.find<HTMLInputElement>('#Radarr-url'),
    keyInput: () => wrapper.find<HTMLInputElement>('#Radarr-api-key'),
    testButton: () => buttons()[0]!,
    saveButton: () => buttons()[1]!,
  }
}

describe('ServiceSettingsForm', () => {
  it('shows the service name and current URL', () => {
    const { wrapper, urlInput, keyInput } = render()

    expect(wrapper.text()).toContain('Connect Progressarr to your Radarr instance.')
    expect(urlInput().element.value).toBe('http://radarr:7878')
    expect(keyInput().element.value).toBe('')
    expect(keyInput().attributes('type')).toBe('password')
  })

  it('only allows testing with both a URL and an API key', async () => {
    const { wrapper, keyInput, urlInput, testButton } = render()

    expect(testButton().attributes()).toHaveProperty('disabled')

    await keyInput().setValue('   ')
    expect(testButton().attributes()).toHaveProperty('disabled')

    await keyInput().setValue('key')
    expect(testButton().attributes()).not.toHaveProperty('disabled')

    await urlInput().setValue('')
    expect(testButton().attributes()).toHaveProperty('disabled')

    await testButton().trigger('click')
    expect(wrapper.emitted('test')).toBeUndefined()
  })

  it('emits the URL and key to test', async () => {
    const { wrapper, keyInput, testButton } = render()

    await keyInput().setValue('key')
    await testButton().trigger('click')

    expect(wrapper.emitted('test')).toEqual([[{ url: 'http://radarr:7878', apiKey: 'key' }]])
  })

  it('saves without an API key to keep the existing one', async () => {
    const { wrapper, urlInput, saveButton } = render()

    await urlInput().setValue('http://new-radarr:7878')
    await saveButton().trigger('click')

    expect(wrapper.emitted('save')).toEqual([[{ url: 'http://new-radarr:7878' }]])
  })

  it('saves a new API key', async () => {
    const { wrapper, keyInput, saveButton } = render()

    await keyInput().setValue('new-key')
    await saveButton().trigger('click')

    expect(wrapper.emitted('save')).toEqual([[{ url: 'http://radarr:7878', apiKey: 'new-key' }]])
  })

  it('needs a URL to save', async () => {
    const { urlInput, saveButton } = render()

    await urlInput().setValue('  ')

    expect(saveButton().attributes()).toHaveProperty('disabled')
  })

  it('can clear the API key field', async () => {
    const { wrapper, keyInput } = render()

    await keyInput().setValue('typed-key')
    ;(wrapper.vm as unknown as { clearApiKey: () => void }).clearApiKey()
    await wrapper.vm.$nextTick()

    expect(keyInput().element.value).toBe('')
  })

  it('follows URL changes from the parent', async () => {
    const { wrapper, urlInput } = render({ url: '' })

    await wrapper.setProps({ url: 'http://loaded:7878' })

    expect(urlInput().element.value).toBe('http://loaded:7878')
  })

  it.each(['loading', 'saving', 'testing'])('disables the form while %s', (state) => {
    const { urlInput, keyInput, saveButton } = render({ [state]: true })

    expect(urlInput().attributes()).toHaveProperty('disabled')
    expect(keyInput().attributes()).toHaveProperty('disabled')
    expect(saveButton().attributes()).toHaveProperty('disabled')
  })

  it('shows progress labels', () => {
    const { wrapper } = render({ saving: true, testing: true })

    expect(wrapper.text()).toContain('Saving...')
    expect(wrapper.text()).toContain('Testing...')
  })

  it('shows connection results, errors and success messages', () => {
    const ok = render({ connectionMessage: 'Connected!', connectionSuccess: true })
    expect(ok.wrapper.text()).toContain('Connected!')
    expect(ok.wrapper.html()).toContain('bg-emerald-50')

    const bad = render({ connectionMessage: 'Rejected.', connectionSuccess: false })
    expect(bad.wrapper.html()).toContain('bg-red-50')

    const messages = render({ error: 'Could not save.', success: 'Saved.' })
    expect(messages.wrapper.text()).toContain('Could not save.')
    expect(messages.wrapper.text()).toContain('Saved.')
  })
})
