import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { build } from 'vite'
import vue from '@vitejs/plugin-vue'
import { Window } from 'happy-dom'

const path = relative => fileURLToPath(new URL(relative, import.meta.url))
const result = await build({
  configFile: false,
  root: path('../'),
  plugins: [vue()],
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    lib: {
      entry: path('./fixtures/serenitea-repair.ts'),
      name: 'SereniteaRepairUiTest',
      formats: ['iife'],
    },
    write: false,
    minify: false,
    modulePreload: false,
    reportCompressedSize: false,
  },
  logLevel: 'error',
})
const bundle = (Array.isArray(result) ? result[0] : result).output.find(
  item => item.type === 'chunk'
).code

async function until(read, description) {
  const deadline = Date.now() + 4000
  let value
  while (!(value = read())) {
    if (Date.now() >= deadline) assert.fail('Timed out waiting for ' + description)
    await new Promise(resolve => setTimeout(resolve, 16))
  }
  return value
}

test('旧两项商品先删一项再点恢复，只保存当前留下的一项', async () => {
  const window = new Window({
    // Execute solely the checked-out fixture and locally built bundle.
    settings: { enableJavaScriptEvaluation: true },
  })
  window.document.body.innerHTML = '<div id="app"></div>'
  try {
    window.eval(bundle)
    const goods = () =>
      window.document.querySelector('select[multiple]')
    const selectedGoods = () =>
      [...goods().options].filter(option => option.selected).map(option => option.value)
    assert.deepEqual(selectedGoods(), ['须臾树脂', '祝圣精华'])

    const removed = [...goods().options].find(option => option.value === '祝圣精华')
    removed.selected = false
    goods().dispatchEvent(new window.Event('change', { bubbles: true }))
    await until(
      () => window.sereniteaSelectedChanges?.length === 1,
      'goods selection event'
    )
    assert.deepEqual(JSON.parse(JSON.stringify(window.sereniteaSelectedChanges)), [
      ['须臾树脂'],
    ])
    // 等 Vue 把新的商品草稿渲染回受控 select，再点击修复动作。
    await until(
      () => selectedGoods().length === 1,
      'goods draft to contain only the kept item'
    )
    await new Promise(resolve => setTimeout(resolve, 20))
    assert.deepEqual(selectedGoods(), ['须臾树脂'])
    assert.deepEqual(JSON.parse(JSON.stringify(window.sereniteaChanges)), [])

    const restore = [...window.document.querySelectorAll('button')].find(
      button => button.textContent.trim() === 'bettergiSereniteaPotRepairDaily'
    )
    assert.ok(restore, 'missing restore action')
    restore.click()
    await until(() => window.sereniteaChanges.length === 1, 'restore save')

    assert.deepEqual(JSON.parse(JSON.stringify(window.sereniteaChanges)), [
      ['每天重复', '须臾树脂'],
    ])
    assert.equal(
      window.document.querySelector('.serenitea-alert-stub'),
      null,
      'warning should clear after the repaired value is emitted'
    )
  } finally {
    await window.happyDOM.close()
  }
})
