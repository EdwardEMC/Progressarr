import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, ref } from 'vue'

import PasswordInput from '../../src/components/inputs/PasswordInput.vue'
import SelectInput from '../../src/components/inputs/SelectInput.vue'

// --------------------------------------------------------------------------
// PasswordInput
// --------------------------------------------------------------------------

describe('PasswordInput', () => {
  function render(props: Record<string, unknown> = {}) {
    return mount(PasswordInput, { props: { modelValue: 'secret', ...props } })
  }

  it('passes attributes through to the input', () => {
    const input = render({
      id: 'pw',
      placeholder: 'Password',
      autocomplete: 'new-password',
      required: true,
      minlength: 8,
    }).find('input')

    expect(input.element.value).toBe('secret')
    expect(input.attributes()).toMatchObject({
      id: 'pw',
      placeholder: 'Password',
      autocomplete: 'new-password',
      minlength: '8',
      type: 'password',
    })
    expect(input.attributes()).toHaveProperty('required')
  })

  it('emits typed values', async () => {
    const wrapper = render()

    await wrapper.find('input').setValue('new value')

    expect(wrapper.emitted('update:modelValue')).toEqual([['new value']])
  })

  it('toggles visibility', async () => {
    const wrapper = render()
    const toggle = wrapper.find('button[title="Show password"]')

    await toggle.trigger('click')

    expect(wrapper.find('input').attributes('type')).toBe('text')
    expect(wrapper.find('button[title="Hide password"]').exists()).toBe(true)

    await wrapper.find('button[title="Hide password"]').trigger('click')

    expect(wrapper.find('input').attributes('type')).toBe('password')
  })

  it('pastes from the clipboard', async () => {
    vi.stubGlobal('navigator', {
      clipboard: { readText: vi.fn().mockResolvedValue('pasted-key') },
    })
    const wrapper = render()

    await wrapper.find('button[title="Paste from clipboard"]').trigger('click')
    await flushPromises()

    expect(wrapper.emitted('update:modelValue')).toEqual([['pasted-key']])
    expect(wrapper.text()).not.toContain('Unable to access the clipboard')
  })

  it('explains when the clipboard is unavailable', async () => {
    vi.stubGlobal('navigator', {
      clipboard: { readText: vi.fn().mockRejectedValue(new Error('denied')) },
    })
    const wrapper = render()

    await wrapper.find('button[title="Paste from clipboard"]').trigger('click')
    await flushPromises()

    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
    expect(wrapper.text()).toContain('Unable to access the clipboard')
  })

  it('disables everything when disabled', () => {
    const wrapper = render({ disabled: true })

    expect(wrapper.find('input').attributes()).toHaveProperty('disabled')
    wrapper.findAll('button').forEach((button) => {
      expect(button.attributes()).toHaveProperty('disabled')
    })
  })
})

// --------------------------------------------------------------------------
// SelectInput
// --------------------------------------------------------------------------

/** A parent using SelectInput with v-model, like the app's filters do. */
function renderSelect(initial = 'b', options?: string[], props: Record<string, unknown> = {}) {
  const value = ref(initial)
  const dynamic = options ?? null

  const Parent = defineComponent({
    setup() {
      return () =>
        h(
          SelectInput,
          {
            modelValue: value.value,
            'onUpdate:modelValue': (next: string) => {
              value.value = next
            },
            id: 'picker',
            ariaLabel: 'Picker',
            ...props,
          },
          () =>
            dynamic
              ? dynamic.map((option) => h('option', { value: option }, option.toUpperCase()))
              : [
                  h('option', { value: '' }, 'Any'),
                  h('option', { value: 'a' }, 'Alpha'),
                  h('option', { value: 'b' }, 'Bravo'),
                  h('option', { value: 'c', disabled: true }, 'Charlie'),
                  h('option', { value: 'd' }, 'Delta'),
                ],
        )
    },
  })

  const wrapper = mount(Parent, { attachTo: document.body })

  return { wrapper, value, combobox: () => wrapper.find('[role="combobox"]') }
}

function highlighted(wrapper: ReturnType<typeof mount>): string | undefined {
  return wrapper
    .findAll('[role="option"]')
    .find((option) => option.classes().includes('bg-zinc-100'))
    ?.text()
}

describe('SelectInput', () => {
  it('shows the selected option label', () => {
    const { combobox } = renderSelect('b')

    expect(combobox().text()).toBe('Bravo')
    expect(combobox().attributes('aria-label')).toBe('Picker')
    expect(combobox().attributes('aria-expanded')).toBe('false')
  })

  it('opens a list of options on click', async () => {
    const { wrapper, combobox } = renderSelect()

    await combobox().trigger('click')

    const options = wrapper.findAll('[role="option"]')
    expect(options.map((option) => option.text())).toEqual([
      'Any',
      'Alpha',
      'Bravo',
      'Charlie',
      'Delta',
    ])
    expect(combobox().attributes('aria-expanded')).toBe('true')
    expect(options[2]!.attributes('aria-selected')).toBe('true')
    expect(options[3]!.attributes()).toHaveProperty('disabled')
  })

  it('selects an option on click and closes', async () => {
    const { wrapper, combobox, value } = renderSelect()

    await combobox().trigger('click')
    await wrapper.findAll('[role="option"]')[1]!.trigger('click')

    expect(value.value).toBe('a')
    expect(combobox().text()).toBe('Alpha')
    expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
  })

  it('ignores clicks on disabled options', async () => {
    const { wrapper, combobox, value } = renderSelect()

    await combobox().trigger('click')
    await wrapper.findAll('[role="option"]')[3]!.trigger('click')

    expect(value.value).toBe('b')
  })

  it('supports keyboard navigation, skipping disabled options', async () => {
    const { wrapper, combobox, value } = renderSelect('b')

    await combobox().trigger('keydown', { key: 'ArrowDown' })
    expect(highlighted(wrapper)).toBe('Bravo')

    // Charlie is disabled, so the next option is Delta.
    await combobox().trigger('keydown', { key: 'ArrowDown' })
    expect(highlighted(wrapper)).toBe('Delta')

    // Wraps around.
    await combobox().trigger('keydown', { key: 'ArrowDown' })
    expect(highlighted(wrapper)).toBe('Any')

    await combobox().trigger('keydown', { key: 'ArrowUp' })
    expect(highlighted(wrapper)).toBe('Delta')

    await combobox().trigger('keydown', { key: 'Home' })
    expect(highlighted(wrapper)).toBe('Any')

    await combobox().trigger('keydown', { key: 'End' })
    expect(highlighted(wrapper)).toBe('Delta')

    await combobox().trigger('keydown', { key: 'Enter' })
    expect(value.value).toBe('d')
    expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
  })

  it('opens with Enter or Space and closes with Escape', async () => {
    const { wrapper, combobox, value } = renderSelect()

    await combobox().trigger('keydown', { key: ' ' })
    expect(wrapper.find('[role="listbox"]').exists()).toBe(true)

    await combobox().trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
    expect(value.value).toBe('b')

    await combobox().trigger('keydown', { key: 'Enter' })
    expect(wrapper.find('[role="listbox"]').exists()).toBe(true)
  })

  it('highlights the first enabled option when nothing is selected', async () => {
    const { wrapper, combobox } = renderSelect('zzz')

    expect(combobox().text()).toBe('')

    await combobox().trigger('click')

    expect(highlighted(wrapper)).toBe('Any')
  })

  it('follows the mouse', async () => {
    const { wrapper, combobox } = renderSelect()

    await combobox().trigger('click')
    await wrapper.findAll('[role="option"]')[4]!.trigger('mouseenter')

    expect(highlighted(wrapper)).toBe('Delta')
  })

  it('closes when clicking outside', async () => {
    const { wrapper, combobox } = renderSelect()

    await combobox().trigger('click')
    document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    await wrapper.vm.$nextTick()

    expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('does nothing when disabled', async () => {
    const { wrapper, combobox } = renderSelect('b', undefined, { disabled: true })

    await combobox().trigger('click')
    await combobox().trigger('keydown', { key: 'Enter' })

    expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
  })

  it('reads options generated with v-for', async () => {
    const { wrapper, combobox } = renderSelect('y', ['x', 'y', 'z'])

    expect(combobox().text()).toBe('Y')

    await combobox().trigger('click')

    expect(wrapper.findAll('[role="option"]').map((option) => option.text())).toEqual([
      'X',
      'Y',
      'Z',
    ])
  })
})
