#!/usr/bin/env node
/**
 * 词条一致性：`src/bettergi_adapter/i18n/*.json` 的**所有**语种文件必须有同一批键
 * （新增语种时漏翻译会在这里被挡住，而不是等到界面上显示原始 key）。
 * 与 pytest 里的 `test_panel_editor_locales_share_one_key_set` 同口径，
 * 放在前端闸门里是因为 CI 的前端任务不装 Python。
 */
import { readdirSync, readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const i18nDir = resolve(here, '../../src/bettergi_adapter/i18n')
const LOCALES = readdirSync(i18nDir)
  .filter(name => name.endsWith('.json'))
  .map(name => name.slice(0, -5))
  .sort()
if (!LOCALES.includes('zh-CN')) {
  process.stderr.write('✖ 缺少基准语种 zh-CN.json\n')
  process.exit(1)
}

const tables = new Map()
for (const locale of LOCALES) {
  const path = resolve(i18nDir, `${locale}.json`)
  tables.set(locale, JSON.parse(readFileSync(path, 'utf8')))
}

const reference = tables.get('zh-CN')
const referenceKeys = Object.keys(reference).sort()
let failed = false

// 仅检查“所有语种文件键集一致”挡不住源码引用了从未新增的词条：各语种可以一起
// 完整，却同时缺少某个界面标签。这里把面板里的静态 bettergi 词条也纳入同一闸门。
const sourceDir = resolve(here, '../src')
const sourceFiles = []
function collectSources(directory) {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const path = resolve(directory, entry.name)
    if (entry.isDirectory()) collectSources(path)
    else if (entry.name.endsWith('.vue') || entry.name.endsWith('.ts')) sourceFiles.push(path)
  }
}
collectSources(sourceDir)
const referencedKeys = new Set()
for (const file of sourceFiles) {
  const source = readFileSync(file, 'utf8')
  for (const match of source.matchAll(/\bt\(\s*['"](bettergi[^'"]+)['"]/g)) {
    referencedKeys.add(match[1])
  }
}

for (const locale of LOCALES) {
  const table = tables.get(locale)
  const keys = Object.keys(table).sort()
  const missing = referenceKeys.filter(key => !(key in table))
  const extra = keys.filter(key => !(key in reference))
  if (!missing.length && !extra.length) continue
  failed = true
  if (missing.length) process.stderr.write(`✖ ${locale} 缺少 ${missing.length} 条：${missing.slice(0, 5).join(', ')}\n`)
  if (extra.length) process.stderr.write(`✖ ${locale} 多出 ${extra.length} 条：${extra.slice(0, 5).join(', ')}\n`)
  const missingReferences = [...referencedKeys].filter(
    key => !Object.hasOwn(table, `plugins.bettergi_adapter.panel.editor.${key}`)
  )
  if (missingReferences.length) {
    failed = true
    process.stderr.write(
      `✖ ${locale} 缺少面板引用的 ${missingReferences.length} 条词条：${missingReferences.slice(0, 5).join(', ')}\n`
    )
  }
}

if (failed) process.exit(1)
process.stdout.write(
  `✔ ${LOCALES.length} 个语种键集一致（${referenceKeys.length} 条），面板静态引用的 ${referencedKeys.size} 条词条均有定义\n`
)
