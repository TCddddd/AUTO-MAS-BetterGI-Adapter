<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Value } from '../../shared/operations'
import {
  DEFAULT_SERENITEA_PURCHASE_DAY,
  SERENITEA_PURCHASE_DAY_OPTIONS,
  SERENITEA_PURCHASE_GOODS_OPTIONS,
  composeSereniteaPurchase,
  decodeSereniteaPurchase,
  mergeSereniteaPurchaseGoods,
  repairSereniteaPurchaseAsDaily,
} from '../../shared/sereniteaPurchase'
import type { UserActions } from './userActions'

/**
 * 尘歌壶洞天百宝购买的专用控件。
 *
 * BGI 的 `SecretTreasureObjects` 是位置编码数组 `[购买日期, ...商品]`，
 * 不是两个独立顶层键，也不能交给通用多选直接透传。这里同时持有日期与商品，
 * 只把整体编码后的数组交回既有设置状态机（settings.update → 原键落库）。
 */
const props = defineProps<{
  editor: UserActions
  value?: Value
  disabled?: boolean
}>()

const emit = defineEmits<{ change: [value: Value] }>()

const decoded = computed(() => decodeSereniteaPurchase(props.value))
const draftDay = ref('')
const draftGoods = ref<string[]>([])

function resetDraft() {
  const state = decoded.value
  // 只有「合法的空数组」显示新建默认；坏旧值保持未选择，等待用户明确挑一天。
  draftDay.value =
    state.valid && !state.schedule ? DEFAULT_SERENITEA_PURCHASE_DAY : state.schedule
  draftGoods.value = [...state.goods]
}

watch(() => props.value, resetDraft, { immediate: true, deep: true })

const dayOptions = computed(() =>
  SERENITEA_PURCHASE_DAY_OPTIONS.map(item => ({
    value: item.value,
    label: props.editor.t(item.label),
  }))
)

const goodsOptions = computed(() =>
  SERENITEA_PURCHASE_GOODS_OPTIONS.map(item => ({
    value: item.value,
    label: props.editor.t(item.label),
  }))
)

const warning = computed(() => {
  const state = decoded.value
  if (state.issue === 'missing_schedule') {
    return props.editor.t('bettergiSereniteaPotMissingDay')
  }
  if (state.issue === 'unknown_goods') {
    return `${props.editor.t('bettergiSereniteaPotUnknownGoods')} ${state.unknown.join(' / ')}`
  }
  if (state.issue === 'duplicate_goods') {
    return props.editor.t('bettergiSereniteaPotDuplicateGoods')
  }
  if (state.issue) {
    return props.editor.t('bettergiSereniteaPotInvalidConfig')
  }
  return ''
})

function onDayChange(value: unknown) {
  const nextDay = String(value ?? '')
  draftDay.value = nextDay
  // 还没选商品时只保留本地日期草稿，不落一个只有日期的空壳。
  if (draftGoods.value.length > 0) {
    emit('change', composeSereniteaPurchase(nextDay, draftGoods.value))
  }
}

function onGoodsChange(values: unknown) {
  const selected = Array.isArray(values) ? values.map(String) : []
  const nextGoods = mergeSereniteaPurchaseGoods(draftGoods.value, selected)
  draftGoods.value = nextGoods
  if (nextGoods.length === 0) {
    // 清空商品就是明确的「不购买」；不保留日期空壳。
    emit('change', [])
    return
  }
  if (dayOptions.value.some(option => option.value === draftDay.value)) {
    emit('change', composeSereniteaPurchase(draftDay.value, nextGoods))
  }
}

/** 只修复「只有商品、缺日期」这一种旧值；仍由用户点击，不在读取时自动补日期。 */
function repairAsDaily() {
  const repaired = repairSereniteaPurchaseAsDaily(props.value, draftGoods.value)
  if (repaired) emit('change', repaired)
}

/** 明确不购买：写空数组，让旧坏值离开待修复状态，而不是继续留下无效日期空壳。 */
function declinePurchase() {
  emit('change', [])
}
</script>

<template>
  <section class="bettergi-serenitea-purchase" :class="{ 'is-disabled': !!disabled }">
    <div class="bettergi-serenitea-purchase__heading">
      <div class="bettergi-serenitea-purchase__title">
        {{ editor.t('bettergiSereniteaPotPurchase') }}
      </div>
      <div class="bettergi-serenitea-purchase__desc">
        {{ editor.t('bettergiSereniteaPotPurchaseHelp') }}
      </div>
    </div>

    <div class="bettergi-serenitea-purchase__row">
      <label class="bettergi-serenitea-purchase__label">
        {{ editor.t('bettergiSereniteaPotPurchaseDay') }}
      </label>
      <a-select
        class="bettergi-serenitea-purchase__select"
        size="large"
        :value="draftDay || undefined"
        :options="dayOptions"
        :placeholder="editor.t('bettergiSereniteaPotPurchaseDayPlaceholder')"
        :disabled="disabled"
        @change="onDayChange"
      />
    </div>

    <div class="bettergi-serenitea-purchase__row">
      <label class="bettergi-serenitea-purchase__label">
        {{ editor.t('bettergiSereniteaPotPurchaseGoods') }}
      </label>
      <a-select
        class="bettergi-serenitea-purchase__select"
        size="large"
        mode="multiple"
        :value="draftGoods"
        :options="goodsOptions"
        :placeholder="editor.t('bettergiSereniteaPotPurchaseGoodsPlaceholder')"
        :disabled="disabled"
        @change="onGoodsChange"
      />
    </div>

    <div class="bettergi-serenitea-purchase__hint">
      {{ editor.t('bettergiSereniteaPotNoGoodsHint') }}
    </div>
    <a-alert v-if="warning" type="warning" show-icon :message="warning" />
    <div v-if="decoded.issue === 'missing_schedule'" class="bettergi-serenitea-purchase__actions">
      <a-button type="primary" :disabled="disabled" @click="repairAsDaily">
        {{ editor.t('bettergiSereniteaPotRepairDaily') }}
      </a-button>
      <a-button :disabled="disabled" @click="declinePurchase">
        {{ editor.t('bettergiSereniteaPotDeclinePurchase') }}
      </a-button>
    </div>
  </section>
</template>

<style>
.bettergi-serenitea-purchase {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 14px 16px;
  border: 1px solid rgba(128, 128, 128, 0.24);
  border-radius: 8px;
}

.bettergi-serenitea-purchase__title {
  font-weight: 600;
  color: var(--ant-color-text);
}

.bettergi-serenitea-purchase__desc,
.bettergi-serenitea-purchase__hint {
  margin-top: 4px;
  color: var(--ant-color-text-tertiary);
  font-size: 12px;
  line-height: 1.6;
}

.bettergi-serenitea-purchase__row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.bettergi-serenitea-purchase__label {
  color: var(--ant-color-text-secondary);
  font-size: 13px;
}

.bettergi-serenitea-purchase__select {
  width: 100%;
}

.bettergi-serenitea-purchase__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.bettergi-serenitea-purchase.is-disabled {
  opacity: 0.68;
}
</style>
