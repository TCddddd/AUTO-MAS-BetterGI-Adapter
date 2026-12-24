import { createApp, defineComponent, h, ref, type PropType } from 'vue'
import SereniteaPotPurchase from '../../src/features/user/SereniteaPotPurchase.vue'

type Option = { label: string; value: string }

const changes: string[][] = []
;(window as unknown as { sereniteaChanges: string[][] }).sereniteaChanges = changes
const selectedChanges: string[][] = []
;(window as unknown as { sereniteaSelectedChanges: string[][] }).sereniteaSelectedChanges =
  selectedChanges

const SelectStub = defineComponent({
  name: 'ASelect',
  props: {
    value: { type: [String, Array] as PropType<string | string[]>, default: undefined },
    options: { type: Array as PropType<Option[]>, default: () => [] },
    mode: { type: String, default: '' },
    disabled: Boolean,
  },
  emits: ['change'],
  setup(props, { emit }) {
    return () =>
      h(
        'select',
        {
          class: 'serenitea-select-stub',
          multiple: props.mode === 'multiple',
          disabled: props.disabled,
          onChange: (event: Event) => {
            const target = event.target as HTMLSelectElement
            const next =
              props.mode === 'multiple'
                ? [...target.options]
                    .filter(option => option.selected)
                    .map(option => option.value)
                : target.value
            if (Array.isArray(next)) selectedChanges.push([...next])
            emit('change', next)
          },
        },
        props.options.map(option => {
          const selected = Array.isArray(props.value)
            ? props.value.includes(option.value)
            : props.value === option.value
          return h('option', { value: option.value, selected }, option.label)
        })
      )
  },
})

const ButtonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean, type: String },
  emits: ['click'],
  setup(props, { slots, emit }) {
    return () =>
      h(
        'button',
        {
          type: 'button',
          disabled: props.disabled,
          'data-kind': props.type ?? 'default',
          onClick: () => emit('click'),
        },
        slots.default?.()
      )
  },
})

const AlertStub = defineComponent({
  name: 'AAlert',
  props: { message: String },
  setup(props) {
    return () => h('div', { class: 'serenitea-alert-stub' }, props.message)
  },
})

const App = defineComponent({
  setup() {
    const value = ref(['须臾树脂', '祝圣精华'])
    const update = (next: string[]) => {
      value.value = [...next]
      changes.push([...next])
    }
    return () =>
      h(SereniteaPotPurchase, {
        editor: { t: (key: string) => key },
        value: value.value,
        onChange: update,
      })
  },
})

const app = createApp(App)
app.component('a-select', SelectStub)
app.component('a-button', ButtonStub)
app.component('a-alert', AlertStub)
app.mount('#app')
