import assert from 'node:assert/strict'
import test from 'node:test'

import {
  DEFAULT_SERENITEA_PURCHASE_DAY,
  SERENITEA_PURCHASE_DAY_OPTIONS,
  SERENITEA_PURCHASE_GOODS_OPTIONS,
  composeSereniteaPurchase,
  decodeSereniteaPurchase,
  mergeSereniteaPurchaseGoods,
  repairSereniteaPurchaseAsDaily,
} from '../src/shared/sereniteaPurchase.ts'

const DAYS = SERENITEA_PURCHASE_DAY_OPTIONS.map(item => item.value)
const GOODS = SERENITEA_PURCHASE_GOODS_OPTIONS.map(item => item.value)

test('日期候选与原生 SereniteaPotSchedule 逐字一致，商品候选中不含日期', () => {
  assert.deepEqual(DAYS, [
    '每天重复',
    '星期一',
    '星期二',
    '星期三',
    '星期四',
    '星期五',
    '星期六',
    '星期日',
  ])
  assert.deepEqual(GOODS, [
    '布匹',
    '须臾树脂',
    '大英雄的经验',
    '流浪者的经验',
    '精锻用魔矿',
    '摩拉',
    '祝圣精华',
    '祝圣油膏',
  ])
})

test('七个星期和每天均可带着有序商品往返', () => {
  for (const day of DAYS) {
    const raw = [day, '须臾树脂', '祝圣精华']
    assert.deepEqual(decodeSereniteaPurchase(raw), {
      schedule: day,
      goods: ['须臾树脂', '祝圣精华'],
      valid: true,
      issue: null,
      unknown: [],
    })
    assert.deepEqual(composeSereniteaPurchase(day, raw.slice(1)), raw)
  }
})

test('空数组保持不购买；日期空壳不落盘', () => {
  assert.deepEqual(decodeSereniteaPurchase([]), {
    schedule: '',
    goods: [],
    valid: true,
    issue: null,
    unknown: [],
  })
  assert.deepEqual(composeSereniteaPurchase(DEFAULT_SERENITEA_PURCHASE_DAY, []), [])
  for (const day of DAYS) {
    assert.equal(decodeSereniteaPurchase([day]).valid, true)
    assert.deepEqual(composeSereniteaPurchase(day, []), [])
  }
})

test('旧仅商品配置可回显商品，但不会静默变成每天购买', () => {
  const legacy = ['须臾树脂', '祝圣精华']
  assert.deepEqual(decodeSereniteaPurchase(legacy), {
    schedule: '',
    goods: legacy,
    valid: false,
    issue: 'missing_schedule',
    unknown: [],
  })
  assert.deepEqual(composeSereniteaPurchase('', legacy), [])
  assert.deepEqual(composeSereniteaPurchase('星期四', legacy), ['星期四', ...legacy])
})

test('旧仅商品配置可由显式修复动作恢复为每天购买，且只处理这一种损坏', () => {
  const legacy = ['须臾树脂', '祝圣精华']
  assert.deepEqual(repairSereniteaPurchaseAsDaily(legacy), ['每天重复', ...legacy])

  for (const raw of [
    [],
    ['每天重复', '须臾树脂'],
    ['星期一'],
    ['随便哪天', '须臾树脂'],
    ['星期一', '不存在的商品'],
    null,
  ]) {
    assert.equal(repairSereniteaPurchaseAsDaily(raw), null, String(raw))
  }
})

test('恢复为每天购买按当前商品草稿提交，不会买回刚取消的商品', () => {
  const legacy = ['须臾树脂', '祝圣精华']
  const currentGoods = mergeSereniteaPurchaseGoods(legacy, ['须臾树脂'])

  assert.deepEqual(currentGoods, ['须臾树脂'])
  assert.deepEqual(repairSereniteaPurchaseAsDaily(legacy, currentGoods), [
    '每天重复',
    '须臾树脂',
  ])
  // 草稿把所有商品都取消了，修复动作只能落为不购买，不能回退到旧两项。
  assert.deepEqual(repairSereniteaPurchaseAsDaily(legacy, []), [])
  // 非「缺日期」的原始配置不因传入草稿而变成可修复。
  assert.equal(repairSereniteaPurchaseAsDaily(['每天重复', ...legacy], currentGoods), null)
})

test('非法形状被标记，缺少有效日期时绝不会拼出消费配置', () => {
  const cases = [
    [null, 'invalid_shape'],
    ['星期一', 'invalid_shape'],
    [['星期一', 1], 'invalid_shape'],
    [['星期一', ''], 'invalid_shape'],
    [['随便哪天'], 'invalid_schedule'],
    [['星期一', '不存在的商品'], 'unknown_goods'],
    [['星期一', '星期二', '须臾树脂'], 'unknown_goods'],
    [['星期一', '须臾树脂', '须臾树脂'], 'duplicate_goods'],
  ]
  for (const [raw, issue] of cases) {
    const state = decodeSereniteaPurchase(raw)
    assert.equal(state.valid, false, String(raw))
    assert.equal(state.issue, issue, String(raw))
    if (!state.schedule) {
      assert.deepEqual(composeSereniteaPurchase(state.schedule, state.goods), [])
    }
  }
  const unknown = decodeSereniteaPurchase(['星期三', '须臾树脂', '额外项'])
  assert.deepEqual(unknown.unknown, ['额外项'])
  assert.deepEqual(unknown.goods, ['须臾树脂'])
  // 用户之后明确改选日期/商品时只提交识别到的部分，不保留损坏项。
  assert.deepEqual(
    composeSereniteaPurchase(unknown.schedule, unknown.goods),
    ['星期三', '须臾树脂']
  )
  const duplicate = decodeSereniteaPurchase(['星期三', '须臾树脂', '须臾树脂'])
  assert.equal(duplicate.issue, 'duplicate_goods')
  assert.deepEqual(composeSereniteaPurchase(duplicate.schedule, duplicate.goods), [
    '星期三',
    '须臾树脂',
  ])
})

test('商品增删保留已有顺序，新选项只追加', () => {
  const current = ['祝圣精华', '须臾树脂']
  assert.deepEqual(
    mergeSereniteaPurchaseGoods(current, ['须臾树脂', '布匹', '祝圣精华']),
    ['祝圣精华', '须臾树脂', '布匹']
  )
  assert.deepEqual(mergeSereniteaPurchaseGoods(current, ['祝圣精华']), ['祝圣精华'])
  assert.deepEqual(mergeSereniteaPurchaseGoods(current, []), [])
  assert.deepEqual(mergeSereniteaPurchaseGoods(current, ['每天重复', '须臾树脂']), ['须臾树脂'])
})
