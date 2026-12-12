import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import assert from 'node:assert/strict'
import { test } from 'node:test'

const bridgeSource = readFileSync(
  new URL('../src/bettergi_adapter/resources/MASOneDragon/main.js', import.meta.url),
  'utf8'
)

for (const legacyValue of [false, true]) {
  test(`旧计划中的冒险之证开关为 ${legacyValue} 时仍执行地脉花`, async () => {
    // 新版 BGI 的公开任务参数不再提供 useAdventurerHandbook。
    class LeyLineParam {
      isResinExhaustionMode = false
      openModeCountMin = false
      team = ''
      friendshipTeam = ''
      useFragileResin = false
      useTransientResin = false

      constructor(count, country, leyLineOutcropType) {
        Object.assign(this, { count, country, leyLineOutcropType })
        Object.seal(this)
      }
    }

    const calls = []
    const messages = []
    await runInNewContext(`'use strict';\n${bridgeSource}`, {
      AutoLeyLineOutcropParam: LeyLineParam,
      dispatcher: { runAutoLeyLineOutcropTask: async param => { calls.push(param) } },
      genshin: { returnMainUi: async () => {} },
      log: { info: line => messages.push(line) },
      settings: {
        plan: JSON.stringify({
          version: 1,
          steps: [
            {
              uid: 'leyline',
              name: '自动地脉花',
              enabled: true,
              settings: {
                count: 3,
                country: '蒙德',
                leyLineOutcropType: '启示之花',
                useAdventurerHandbook: legacyValue,
                useFragileResin: String(legacyValue),
                useTransientResin: String(legacyValue),
                isResinExhaustionMode: String(legacyValue),
              },
            },
          ],
        }),
      },
    })

    assert.deepEqual(messages.filter(line => line.startsWith('MAS_STEP_FAIL:')), [])
    assert.ok(messages.includes('MAS_STEP_DONE: leyline 自动地脉花'))
    assert.equal(calls.length, 1)
    const [param] = calls
    assert.deepEqual([param.count, param.country, param.leyLineOutcropType], [3, '蒙德', '启示之花'])
    assert.equal('useAdventurerHandbook' in param, false)
    assert.deepEqual([param.useFragileResin, param.useTransientResin, param.isResinExhaustionMode], [legacyValue, legacyValue, legacyValue])
    assert.equal(messages.at(-1), 'MAS_PLAN_DONE')
  })
}

test('关闭每周秘境后只使用每日秘境、队伍、策略和奖励', async () => {
  class DomainParam {
    setCombatStrategyPath(name) { return name }
  }
  const calls = []
  const messages = []
  await runInNewContext(bridgeSource, {
    AutoDomainParam: DomainParam,
    dispatcher: { runAutoDomainTask: async param => { calls.push(param) } },
    genshin: { returnMainUi: async () => {} },
    log: { info: line => messages.push(line) },
    settings: {
      plan: JSON.stringify({ version: 1, steps: [{
        uid: 'domain', name: '自动秘境', enabled: true,
        settings: {
          weeklyDomainEnabled: false, domainName: 'daily', partyName: 'today',
          combatStrategyPath: 'daily-strategy', sundaySelectedValue: '0',
          weeklyDomain: { default: { domainName: 'weekly', partyName: 'old', strategy: 'old', reward: '2' } },
        },
      }] }),
    },
  })
  assert.ok(messages.includes('MAS_STEP_DONE: domain 自动秘境'), messages.join('\n'))
  assert.equal(calls.length, 1)
  const [param] = calls
  assert.deepEqual(
    [param.domainName, param.partyName, param.combatStrategyPath, param.sundaySelectedValue],
    ['daily', 'today', 'daily-strategy', '0'],
  )
})

test('累计领奖达上限时跳过首领步骤且不调用 BGI', async () => {
  class AutoBossParam {}
  const calls = []
  const messages = []
  await runInNewContext(bridgeSource, {
    AutoBossParam,
    dispatcher: { runAutoBossTask: async param => { calls.push(param) } },
    genshin: { returnMainUi: async () => {} },
    log: { info: line => messages.push(line) },
    settings: {
      plan: JSON.stringify({ version: 1, steps: [{
        uid: 'boss', name: '自动首领讨伐', enabled: true,
        settings: {
          bossName: '急冻树', specifyRunCount: true, runCount: 2,
          bossClaimLimitReached: true,
        },
      }] }),
    },
  })
  assert.equal(calls.length, 0)
  assert.ok(
    messages.includes('MAS_STEP_SKIP_LIMIT: boss 自动首领讨伐 已达累计成功领奖上限'),
    messages.join('\n'),
  )
  assert.ok(!messages.some(line => line.startsWith('MAS_STEP_BEGIN:')))
  assert.equal(messages.at(-1), 'MAS_PLAN_DONE')
})

test('树脂耗尽模式下强制关闭补充树脂开关', async () => {
  class AutoBossParam {}
  const calls = []
  await runInNewContext(bridgeSource, {
    AutoBossParam,
    dispatcher: { runAutoBossTask: async param => { calls.push(param) } },
    genshin: { returnMainUi: async () => {} },
    log: { info: () => {} },
    settings: {
      plan: JSON.stringify({ version: 1, steps: [{
        uid: 'boss', name: '自动首领讨伐', enabled: true,
        settings: {
          bossName: '急冻树', specifyRunCount: false,
          useTransientResin: true, useFragileResin: true, runCount: 3,
        },
      }] }),
    },
  })
  assert.equal(calls.length, 1)
  const [param] = calls
  assert.equal(param.specifyRunCount, false)
  assert.equal(param.useTransientResin, false)
  assert.equal(param.useFragileResin, false)
})
