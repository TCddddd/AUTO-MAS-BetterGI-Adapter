<script setup lang="ts">
import { computed, onMounted, onScopeDispose, ref, watch } from 'vue'
import {
  HistoryOutlined,
  QuestionCircleOutlined,
  ReloadOutlined,
  SettingOutlined,
  SwapOutlined,
} from '@ant-design/icons-vue'
import { BasicInfoBlock, ConfigSourceBlock, NotifyBlock, ScriptHooksBlock } from '@auto-mas/blocks'
import { FieldLabelWithHint, SectionCard } from '@auto-mas/ui'
import { usePanel, type PluginPanelContext } from '@auto-mas/host'
import { useBetterGiAccount, type Boss, type Domain, type Option } from '../../shared/api'
import {
  assertSaved,
  configChanges,
  translate,
  useOperationStatus,
  type Value,
} from '../../shared/operations'
import type { UserActions } from './userActions'
import { createDraftGuardRegistry } from '../../shared/draftGuards'
import type { Entry } from '../../shared/queue'
import { saveTaskFields } from '../../shared/taskFields'
import { useCatalogs } from './useCatalogs'
import { MAS_CONFIG_NAME, useDragonQueue } from './useDragonQueue'
import DragonQueue from './DragonQueue.vue'
import AddGroupModal from './AddGroupModal.vue'
import RenameGroupModal from './RenameGroupModal.vue'
import DuplicateGroupModal from './DuplicateGroupModal.vue'
import GroupSettings from './GroupSettings.vue'
import GroupProjects from './GroupProjects.vue'
import GameClient from './GameClient.vue'
import SettingInput from './SettingInput.vue'
import SettingsPicker from './SettingsPicker.vue'
import StrategyPickerModal from './StrategyPickerModal.vue'
import TeamSettings from './TeamSettings.vue'
import TeamAdvancedStrategyModal from './TeamAdvancedStrategyModal.vue'
import { useGroupSettings } from './useGroupSettings'
import type { DragonSettingField } from '../../shared/groupSettingsSchema'
import { builtinGroupSettingSections } from '../../shared/autofightSchema'
import {
  DEFAULT_ADVANCED_STRATEGY_NAME,
  effectiveAdvancedStrategyName,
  normalizeAdvancedStrategies,
  type AdvancedStrategySavePayload,
} from '../../shared/advancedStrategies'
import { usePopupContainer } from '../../shared/popup'

const pluginPopupContainer = usePopupContainer()

/**
 * 账号编辑整页：对齐 v5.10.0-beta.1 `BetterGIUserEdit.vue`
 * 基本信息（含游戏客户端 + 配置来源 + 采集节点详情）→ 任务配置（2 栏队列 + 详情）
 * → 队伍配置 → 脚本钩子 → 通知。
 */
const props = defineProps<{ panel: PluginPanelContext }>()

const panel = usePanel(props.panel)
const { values: config, configRevision } = panel
const { disabled, error, report, runOperation } = useOperationStatus(panel)
const account = useBetterGiAccount(panel, report)
const { context, get, reloadContext } = account
const t = (key: string, params?: Record<string, string | number>) => translate(panel, key, params)
/** 自定义组里自管防抖草稿的页面级刷新协议（行走、组级 AutoFight 等）。 */
const draftGuards = createDraftGuardRegistry()
const editor: UserActions = {
  panel,
  ...account,
  disabled,
  report,
  runOperation,
  t,
  registerDraftGuard: guard => draftGuards.register(guard),
}

function saveFields(group: string, fields: Record<string, Value>) {
  return runOperation(async () => {
    assertSaved(await panel.saveConfig(configChanges(group, fields)))
  })
}

/** 任务字段落库：共享来源写托管 `shared`，其余写本账号（见 shared/taskFields）。 */
function saveTask(fields: Record<string, Value>) {
  return runOperation(() => saveTaskFields(editor, fields))
}

const ready = ref(false)
const strategies = ref<Option[]>([])
const domains = ref<Domain[]>([])
const bosses = ref<Boss[]>([])
const oneDragonConfigs = ref<Option[]>([])
const assetError = ref('')
const dailyRewardPartyDraft = ref(
  String(editor.values.value.one_dragon?.daily_reward_party_name ?? '')
)
const addOpen = ref(false)
const renameOpen = ref(false)
const renameTarget = ref<Entry | null>(null)
const duplicateOpen = ref(false)
const duplicateTarget = ref<Entry | null>(null)

const catalogs = useCatalogs(editor)
const queue = useDragonQueue(editor, catalogs)

/** 原生来源：MAS 任务面板整体隐藏（由 BGI 原生配置接管）。 */
const masEnabled = computed(() => config.value.info?.mode !== 'native')
/** 当前是否共享配置（任务区横幅与标签用）。 */
const shared = computed(() => account.isShared.value)
/** 共享横幅：说明影响范围 + 使用共享配置的账号数。 */
const sharedBannerDesc = computed(
  () =>
    `${t('bettergiSharedConfigBannerDesc')}${t('bettergiSharedConfigBannerCount', {
      count: account.sharedAccountCount.value,
    })}`
)
/** 一条龙配置名展示：共享/独立用不同槽位名（后端文件名不变，仅展示）。 */
const masConfigLabel = computed(() =>
  shared.value ? t('bettergiSharedConfigSlot') : MAS_CONFIG_NAME
)
const selected = computed(() => queue.selected.value)
/** 任务字段有效视图：共享来源读托管 `shared`，其余读本账号。 */
const oneDragon = computed(() => editor.values.value.one_dragon ?? {})

const nameLocked = computed(() => selected.value?.kind === 'builtin')

/**
 * 右栏真正绑定、且已确认保存完毕的行。
 *
 * 选中行 `selected` 可以立即跟着点击变，但右栏只跟 `bound` 走：A 的保存还没落库时，
 * 用户点 B 不会把 A 的草稿/实例名换成 B 的，避免「用 B 的键提交 A 的数据」。
 */
const boundUid = ref<number | null>(null)
const bound = computed(
  () => queue.rows.value.find(row => row.uid === boundUid.value) ?? null
)

const projectGroupName = computed(() => (bound.value ? queue.groupName(bound.value) : ''))

/**
 * 内置组设置状态挂在这里（而不是面板内部）：
 * 内联面板与「放大」弹窗要共用同一份草稿，否则两边各写各的会互相覆盖。
 */
const settings = useGroupSettings(editor, {
  group: () => (bound.value?.kind === 'builtin' ? bound.value.name : ''),
  instance: () => (bound.value ? queue.groupName(bound.value) : ''),
  sections: () =>
    bound.value?.kind === 'builtin'
      ? builtinGroupSettingSections(bound.value.name)
      : [],
})

/**
 * 离开页面前的最后一道保护：卸载后宿主会立即取消本面板的请求，onScopeDispose 里的
 * 异步补交发不出去。这里向宿主注册离页守卫，先等未决草稿落库；失败时让用户明确选
 * 「留下重试」或「放弃未保存的更改并离开」，只有后者才允许丢弃本地编辑。
 * 宿主未接入该能力时保持原行为。
 *
 * 宿主对一次离页/关窗里的所有插件守卫共用一个 10 秒总预算；预算耗尽时宿主会关闭
 * 本次守卫弹窗并**直接放行离开**。所以守卫里每一段等待都必须自己先于预算收口：
 * 超时就返回 false 留在页面（草稿还在），绝不能把「超时」交给宿主变成未经确认的离开。
 */
const LEAVE_GUARD_BUDGET_MS = 8_000
const LEAVE_CONFIRM_RESERVE_MS = 1_000

/** 在预算内等一段异步；到点还没结果就回报「未完成」，由调用方决定留在原页。 */
function settleWithin<T>(
  work: Promise<T>,
  ms: number
): Promise<{ done: true; value: T } | { done: false }> {
  return new Promise(resolve => {
    if (ms <= 0) {
      resolve({ done: false })
      return
    }
    let settled = false
    const timer = setTimeout(() => {
      if (settled) return
      settled = true
      resolve({ done: false })
    }, ms)
    work.then(
      value => {
        if (settled) return
        settled = true
        clearTimeout(timer)
        resolve({ done: true, value })
      },
      () => {
        if (settled) return
        settled = true
        clearTimeout(timer)
        resolve({ done: false })
      }
    )
  })
}

const offBeforeLeave = panel.registerBeforeLeave?.(async ({ confirm }) => {
  const startedAt = Date.now()
  // 离页尝试开始：冻结新编辑、停掉防抖，未发的写入不再接进保存链。
  // 同一时间只允许一个保存入口：切组若正在进行，先等它收口再继续（其间的切组点击
  // 会被 applySelection 退回，不会再发起第二笔 flushPending / POST）。
  settings.beginLeave()
  try {
    const switched = await settleWithin(
      waitSwitchIdle(),
      LEAVE_GUARD_BUDGET_MS - LEAVE_CONFIRM_RESERVE_MS
    )
    if (!switched.done) {
      props.panel.notify('error', t('bettergiLeaveTimeoutBlocked'))
      return false
    }
    // 落库必须整批结算完（含并发来源全部 allSettled）才允许进入确认：
    // 只有到那时「放弃」才真的意味着没有写入还会随后落库。
    const flushBudget = LEAVE_GUARD_BUDGET_MS - LEAVE_CONFIRM_RESERVE_MS - (Date.now() - startedAt)
    const flushed = await settleWithin(
      Promise.all([settings.flushPending(true), draftGuards.flush()]),
      flushBudget
    )
    if (!flushed.done) {
      props.panel.notify('error', t('bettergiLeaveTimeoutBlocked'))
      return false
    }
    const [outcome, customDraftsOk] = flushed.value
    if (outcome.ok && customDraftsOk) return true
    const remaining = LEAVE_GUARD_BUDGET_MS - (Date.now() - startedAt)
    const asked = await settleWithin(
      confirm({
        title: t('bettergiLeaveSaveFailedTitle'),
        message: t(
          outcome.saved.length
            ? 'bettergiLeavePartialSaveMessage'
            : 'bettergiLeaveSaveFailedMessage'
        ),
        confirmText: t('bettergiLeaveDiscard'),
        cancelText: t('bettergiLeaveRetry'),
        danger: true,
      }),
      remaining
    )
    if (!asked.done) {
      // 用户没在预算内作答：守卫先于宿主超时返回 false（留在原页），
      // 宿主会随本次守卫收口关掉弹窗；已经落库的来源已清脏，剩下草稿仍可重试/再放弃。
      props.panel.notify('error', t('bettergiLeaveTimeoutBlocked'))
      return false
    }
    if (!asked.value.confirmed) return false
    settings.discardPending()
    draftGuards.discard()
    return true
  } finally {
    // 无论留在原页还是放行离开（随后卸载）都恢复编辑；离开成功时组件马上销毁。
    settings.endLeave()
  }
})

/**
 * 切行/实例改名/切配置来源都要重新读：步骤名由「同组行里 uid 最小者」决定，删掉首实例会让
 * 另一行继承基名，于是同一个 uid 也可能对应不同的读写键；配置来源决定读写落在哪一份
 * （shared / 本账号 one_dragon），同名同 uid 的两侧内容完全不同，所以来源也必须进键。
 */
const selectionKey = computed(() =>
  selected.value
    ? `${config.value.info?.mode ?? ''}:${selected.value.uid}:${selected.value.kind}:${queue.groupName(selected.value)}`
    : ''
)

const zoomOpen = ref(false)

/**
 * 最近一次「已接受」的选择键：保存失败时用它判断是否真的需要换组。
 * 与 `selectionKey` 分开是因为后者是用户操作的目标，前者是真正落定过的状态。
 */
const appliedSettingsKey = ref('')
/** 回退选中行会再次触发下面的 watcher，用它跳过那一轮。 */
const revertingSelection = ref(false)
/** 正在保存旧组/读新组：右栏保持禁用，避免把编辑写进错误的实例。 */
const switching = ref(false)
/** 右栏设置面板的禁用条件：离页尝试期间与切组期间都不接受编辑。 */
const paneDisabled = computed(() => disabled.value || switching.value || settings.leaving.value)
let switchQueued = false
let selectionVersion = 0
/** 正在进行的切组（含其 flush）收口后放行离页守卫，避免两条入口同时发起保存。 */
let switchIdleWaiters: Array<() => void> = []
function waitSwitchIdle(): Promise<void> {
  if (!switching.value) return Promise.resolve()
  return new Promise<void>(resolve => switchIdleWaiters.push(resolve))
}

async function applySelection(next: string, version: number): Promise<void> {
  if (revertingSelection.value) {
    revertingSelection.value = false
    return
  }
  if (switching.value) {
    switchQueued = true
    return
  }
  if (settings.leaving.value) {
    // 离页尝试期间保存入口归离页方：切组不发起新的 flushPending，选中行退回已绑定行。
    if (bound.value) {
      revertingSelection.value = true
      queue.selectedUid.value = bound.value.uid
    }
    return
  }
  if (next === appliedSettingsKey.value) return

  switching.value = true
  try {
    // 切组前必须把草稿写下去：失败就留在原组——草稿与脏标记都还在，用户重试即可。
    // 只有 flush 成功才允许 reset/换绑，绝不把未落库的修改带进下一组。
    const [flushed, customDraftsOk] = await Promise.all([
      settings.flushPending(true),
      draftGuards.flush(),
    ])
    if (!flushed.ok || !customDraftsOk) {
      // 保存失败：草稿与脏标记必须留在原组。用户已经点回原组时不必再回退，
      // 但仍要提示保存失败（否则会被当成“切组没反应”）。
      if (version === selectionVersion) {
        const target = bound.value
        if (target) {
          revertingSelection.value = true
          queue.selectedUid.value = target.uid
        }
      }
      props.panel.notify('error', t('bettergiSettingsSwitchBlocked'))
      return
    }
    if (version !== selectionVersion) {
      // 保存期间用户又点了别的行：本次目标已过期，交给排队的那一轮处理。
      return
    }
    if (selectionKey.value !== next) return

    zoomOpen.value = false
    settings.reset()
    appliedSettingsKey.value = next
    boundUid.value = selected.value?.uid ?? null
    if (bound.value?.kind === 'builtin') await settings.read()
  } finally {
    switching.value = false
    for (const resolve of switchIdleWaiters.splice(0)) resolve()
    if (switchQueued) {
      switchQueued = false
      void applySelection(selectionKey.value, selectionVersion)
    }
  }
}

watch(
  selectionKey,
  next => {
    selectionVersion++
    void applySelection(next, selectionVersion)
  },
  { immediate: true }
)

/**
 * 配置来源切换的保存拦截：`ConfigSourceBlock` 直接调 `panel.saveConfig` 写 `info.mode`。
 * 切来源前先把右栏草稿按**旧来源**结算（此时服务端来源还没变），失败就取消切换；
 * 写成功后 `selectionKey` 随来源变化，watcher 会 reset 并按新来源重读——旧来源的
 * 整份快照与在途读/写结果都不会带进新来源。
 */
const sourceGuardedPanel = new Proxy(panel, {
  get(target, prop, receiver) {
    if (prop !== 'saveConfig') return Reflect.get(target, prop, receiver)
    return async (
      changes: Parameters<PluginPanelContext['saveConfig']>[0],
      phase?: Parameters<PluginPanelContext['saveConfig']>[1]
    ) => {
      const switchesSource = changes.some(
        change => change.group === 'info' && change.field === 'mode'
      )
      if (!switchesSource) return target.saveConfig(changes, phase)
      // 内置组和自定义组（行走 / 组级 AutoFight）的草稿都按旧来源结算；
      // 任一失败就取消来源写入。成功才切换，ProjectEditor 随 mode 重建并按新来源重读。
      const [outcome, customDraftsOk] = await Promise.all([
        settings.flushPending(true),
        draftGuards.flush(),
      ])
      if (!outcome.ok || !customDraftsOk) {
        panel.notify('error', t('bettergiSettingsSwitchBlocked'))
        return { ok: false, code: 'unsaved', message: 'settings unsaved' }
      }
      return target.saveConfig(changes, phase)
    }
  },
}) as PluginPanelContext

/** 策略弹窗：顶部「通用战斗策略」与右栏策略字段共用同一个（field 为空即页面字段）。 */
const strategyOpen = ref(false)
const strategyField = ref<DragonSettingField>()

/** 原生「根据队伍自动选择」是默认策略：空值回显为首项，弹窗也高亮首项。 */
const pageStrategyValue = computed(() => {
  const current = String(oneDragon.value.auto_boss_strategy_name ?? '')
  return current || strategies.value[0]?.value || ''
})

const pageStrategyLabel = computed(() => {
  const current = pageStrategyValue.value
  if (!current) return strategies.value[0]?.label ?? ''
  return strategies.value.find(item => item.value === current)?.label ?? current
})

const strategyCurrent = computed(() => {
  const field = strategyField.value
  if (!field) return pageStrategyValue.value
  const source = field.source ?? 'dragon'
  return String(settings.store.value[source]?.[field.key] ?? '')
})

function openStrategyPicker(field?: DragonSettingField) {
  strategyField.value = field
  strategyOpen.value = true
}

function confirmStrategy(value: string) {
  const field = strategyField.value
  strategyOpen.value = false
  if (!field) {
    updateOneDragon({ auto_boss_strategy_name: value })
    return
  }
  settings.update(field, value)
}

// ---- 顶部通用行的「高级策略设置」：管理默认高级策略定义及队伍引用 ----
type ManagedAdvancedTeamRow = Record<string, unknown> & { advancedStrategy?: string }
const advancedManageOpen = ref(false)
const advancedManageSaving = ref(false)
const advancedTeamRows = computed<ManagedAdvancedTeamRow[]>(() => {
  const raw = oneDragon.value.teams
  try {
    const parsed = typeof raw === 'string' ? JSON.parse(raw) : raw
    return Array.isArray(parsed)
      ? parsed.filter(
          (item): item is ManagedAdvancedTeamRow =>
            !!item && typeof item === 'object' && !Array.isArray(item)
        )
      : []
  } catch {
    return []
  }
})
const advancedProfiles = computed(() =>
  normalizeAdvancedStrategies(
    oneDragon.value.advanced_strategies,
    advancedTeamRows.value.map(row => row.advancedStrategy)
  )
)
function openAdvancedManage() {
  if (disabled.value) return
  advancedManageOpen.value = true
}

async function saveManagedAdvanced(payload: AdvancedStrategySavePayload) {
  if (advancedManageSaving.value) return
  advancedManageSaving.value = true
  try {
    await runOperation(async () => {
      const nextTeams = advancedTeamRows.value.map((row, index) => ({
        ...row,
        advancedStrategy: effectiveAdvancedStrategyName(
          payload.assignments[index],
          payload.strategies
        ),
      }))
      await saveTaskFields(editor, {
        advanced_strategies: JSON.stringify(payload.strategies),
        teams: JSON.stringify(nextTeams),
        default_advanced_strategy: DEFAULT_ADVANCED_STRATEGY_NAME,
      })
      advancedManageOpen.value = false
    })
  } finally {
    advancedManageSaving.value = false
  }
}

/** 基本信息里的账号/密码字段（BasicInfoBlock 的 extra-fields 契约）。 */
const accountFields = computed(() => [
  {
    field: 'id',
    type: 'text' as const,
    label: t('bettergiAccount'),
    hint: t('bettergiAccountHint'),
    placeholder: t('bettergiEnterAccount'),
  },
  {
    field: 'password',
    type: 'password' as const,
    label: t('password'),
    hint: t('bettergiPasswordHint'),
    placeholder: t('bettergiEnterPasswordPlaceholder'),
  },
])

/**
 * 配置来源三态：shared = 托管级共享配置（任务字段与副本在托管内共用一份），
 * independent = 账号独立，native = 直接用 BetterGI 原生配置。
 */
const configModeOptions = computed(() => [
  {
    value: 'shared',
    title: t('configModeShared'),
    description: t('configModeSharedDesc'),
    icon: 'file' as const,
  },
  {
    value: 'independent',
    title: t('configModeIndependent'),
    description: t('configModeIndependentDesc'),
    icon: 'database' as const,
  },
  {
    value: 'native',
    title: t('configModeNative'),
    description: t('configModeNativeDesc'),
    icon: 'setting' as const,
  },
])

const pushLogModeOptions = computed(() => [
  { label: t('bettergiPushLogOff'), value: '关闭' },
  { label: t('bettergiPushLogList'), value: '逐条' },
  { label: t('bettergiPushLogSummary'), value: '汇总' },
])
const pushLogMode = computed(() => String(config.value.notify?.push_log_mode ?? '汇总'))
// 与宿主 Notify._notify_visibility() 的存盘规则一致：账号通知总开关关闭时，
// 节点详情模式仍展示当前值但不可编辑（宿主会跳过禁用字段的写入）。
const pushLogModeEditable = computed(() => Boolean(config.value.notify?.enabled))

watch(
  () => editor.values.value.one_dragon?.daily_reward_party_name,
  next => {
    dailyRewardPartyDraft.value = String(next ?? '')
  }
)

let optionsVersion = 0
let configsVersion = 0
let bossesVersion = 0

async function loadOptions() {
  const version = ++optionsVersion
  const revision = configRevision.value
  assetError.value = ''
  if (!context.value?.rootConfigured) return
  const results = await Promise.allSettled([
    get<{ data: Option[] }>('strategies'),
    get<{ data: Domain[] }>('domain-catalog'),
  ])
  if (version !== optionsVersion || revision !== configRevision.value) return
  const [strategyResult, domainResult] = results
  if (strategyResult.status === 'fulfilled') strategies.value = strategyResult.value.data
  if (domainResult.status === 'fulfilled') domains.value = domainResult.value.data
  const failure = results.find(result => result.status === 'rejected')
  if (failure?.status === 'rejected') assetError.value = String(failure.reason)
}

/**
 * 首领候选单独请求：后端在未配置安装目录时回落内置清单，
 * 不能跟策略/秘境一起被 rootConfigured 的前置判断挡住（旧版允许先选首领再配目录）。
 */
async function loadBossCatalog() {
  const version = ++bossesVersion
  const revision = configRevision.value
  try {
    const result = await get<{ data: Boss[] }>('boss-catalog')
    if (version === bossesVersion && revision === configRevision.value) {
      bosses.value = result.data ?? []
    }
  } catch (cause) {
    if (version === bossesVersion && revision === configRevision.value) {
      assetError.value = String(cause)
    }
  }
}

/** 一条龙配置名候选：下拉展开时按需拉取（与 v5.10.0-beta.1 同语义）。 */
async function loadOneDragonConfigs() {
  const version = ++configsVersion
  const revision = configRevision.value
  if (!context.value?.rootConfigured) return
  try {
    const result = await get<{ data: Option[] }>('one-dragon/configs')
    if (version === configsVersion && revision === configRevision.value) {
      oneDragonConfigs.value = result.data ?? []
    }
  } catch (cause) {
    if (version === configsVersion && revision === configRevision.value) report(cause)
  }
}

onScopeDispose(() => {
  offBeforeLeave?.()
  optionsVersion++
  configsVersion++
  bossesVersion++
})

onMounted(async () => {
  await runOperation(async () => {
    await reloadContext()
    await loadOptions()
    await loadBossCatalog()
  })
  await loadOneDragonConfigs()
  ready.value = true
})

// 配置来源切换（independent ⇄ native）会让整页任务区换语义：
// 目录快照、策略/秘境目录与一条龙配置名都需按新来源重拉。
watch(
  [
    () => config.value.info?.mode,
    configRevision,
    () => context.value?.rootConfigured,
  ],
  () => {
    if (!ready.value) return
    void runOperation(async () => {
      await loadOptions()
      await loadBossCatalog()
      await loadOneDragonConfigs()
    })
  }
)

const retryOptions = () =>
  void runOperation(async () => {
    await loadOptions()
    await loadBossCatalog()
  })

function commitDailyRewardParty() {
  const current = String(editor.values.value.one_dragon?.daily_reward_party_name ?? '')
  if (dailyRewardPartyDraft.value === current) return
  void saveTask({ daily_reward_party_name: dailyRewardPartyDraft.value })
}

function updateOneDragon(fields: Record<string, Value>) {
  void saveTask(fields)
}

/** 采集节点详情：`notify.push_log_mode` 只接受三态字面量。 */
function commitPushLogMode(value: unknown) {
  if (!pushLogModeEditable.value) return
  void saveFields('notify', { push_log_mode: String(value ?? '汇总') })
}

/** 「添加配置」按钮文案：共享 → 添加到独立；独立 → 添加到共享。 */
const copyTargetLabel = computed(() =>
  shared.value ? t('bettergiCopyToIndependent') : t('bettergiCopyToShared')
)

/**
 * 把当前来源的任务配置复制到另一份（shared ⇄ independent）。
 *
 * 方向由账号当前来源决定；复制会覆盖目标侧字段与同名副本文件，因此先弹确认，
 * 并在后端复制前自动归档一份当前配置（可经「配置恢复」找回）。
 */
async function copyTaskConfig() {
  const toShared = !shared.value
  const result = await panel.confirm({
    title: t('bettergiCopyTaskTitle'),
    message: toShared
      ? t('bettergiCopyToSharedConfirm')
      : t('bettergiCopyToIndependentConfirm'),
    confirmText: copyTargetLabel.value,
    cancelText: t('cancel'),
    danger: !toShared,
  })
  if (!result.confirmed) return
  await runOperation(async () => {
    const data = await editor.post<{ fields?: number; files?: number }>(
      'one-dragon/copy-task-config',
      {}
    )
    await reloadContext()
    panel.notify(
      'success',
      t('bettergiCopyTaskDone', {
        fields: data?.fields ?? 0,
        files: data?.files ?? 0,
      })
    )
  })
}

function openAdd() {
  if (!masEnabled.value) return
  addOpen.value = true
}

function openRename(row: Entry) {
  renameTarget.value = row
  renameOpen.value = true
}

/** 另存为新配置组：以当前行为前名，弹窗输入后名生成新引用行。 */
function openDuplicate(row: Entry) {
  duplicateTarget.value = row
  duplicateOpen.value = true
}

function confirmDuplicate(suffix: string) {
  const row = duplicateTarget.value
  if (row) queue.duplicate(row, suffix)
  duplicateTarget.value = null
}

function confirmRename(payload: { displayName: string; suffix: string }) {
  const row = renameTarget.value
  if (!row) return
  const target = queue.rows.value.find(item => item.uid === row.uid)
  if (!target) return
  queue.rename(target, payload)
  renameTarget.value = null
}

function removeRow(row: Entry) {
  void panel
    .confirm({
      title: t('bettergiRemoveFromDragonTitle'),
      message: t('bettergiRemoveFromDragonContent'),
      confirmText: t('confirm'),
      cancelText: t('cancel'),
      danger: true,
    })
    .then(result => {
      if (result.confirmed) queue.remove(row)
    })
}

/** 批量移除：与单行移除同一套确认，确认后一次落库。 */
function removeRows(rows: Entry[]) {
  void panel
    .confirm({
      title: t('bettergiMultiRemoveTitle'),
      message: t('bettergiMultiRemoveContent'),
      confirmText: t('bettergiMultiRemove'),
      cancelText: t('cancel'),
      danger: true,
    })
    .then(result => {
      if (result.confirmed) queue.removeMany(rows)
    })
}
</script>

<template>
  <div class="bettergi-page">
    <a-alert v-if="error" type="error" show-icon closable :message="error" @close="error = ''" />

    <a-alert
      v-if="context && !context.rootConfigured"
      type="warning"
      show-icon
      :message="t('pickScriptRootDirectory')"
    />

    <a-alert v-if="assetError" type="error" show-icon :message="assetError">
      <template #action>
        <a-button size="small" @click="retryOptions">
          <template #icon><ReloadOutlined /></template>
          {{ t('reload') }}
        </a-button>
      </template>
    </a-alert>

    <BasicInfoBlock :panel="panel" :extra-fields="accountFields">
      <GameClient :editor="editor" :disabled="disabled" :t="t" />

      <ConfigSourceBlock
        :panel="sourceGuardedPanel"
        embedded
        compact
        :show-actions="false"
        :quick-config-readonly="true"
        :options="configModeOptions"
        :base-binding="{ group: 'info', field: 'mode' }"
        :quick-config-binding="shared ? undefined : { group: 'info', field: 'if_quick_config' }"
      />

      <!-- 共享配置：任务字段与副本落在托管 Default，改动会同步到所有 shared 账号 -->
      <a-alert
        v-if="shared"
        type="warning"
        show-icon
        :message="t('bettergiSharedConfigBanner')"
        :description="sharedBannerDesc"
      />

      <a-row :gutter="24">
        <a-col :xs="24" :md="12">
          <a-form-item>
            <template #label>
              <FieldLabelWithHint
                :text="t('bettergiCollectNodeDetail')"
                :hint="t('bettergiCollectNodeDetailHint')"
                variant="form"
              />
            </template>
            <a-select
              size="large"
              class="bgi-select-full"
              :value="pushLogMode"
              :options="pushLogModeOptions"
              :disabled="disabled || !pushLogModeEditable"
              @change="commitPushLogMode"
            />
          </a-form-item>
        </a-col>
        <a-col v-if="masEnabled" :xs="24" :md="12">
          <a-form-item>
            <template #label><span class="bgi-form-label">&nbsp;</span></template>
            <a-button size="large" block :disabled="disabled" @click="copyTaskConfig">
              <template #icon><SwapOutlined /></template>
              {{ copyTargetLabel }}
            </a-button>
          </a-form-item>
        </a-col>
      </a-row>
    </BasicInfoBlock>

    <a-form layout="vertical" class="bgi-panel">
      <SectionCard variant="plain" :title="t('taskConfiguration')">
        <template v-if="panel.hasBackupTargets?.value" #actions>
          <a-button size="small" :disabled="disabled" @click="panel.openRestoreModal?.()">
            <template #icon><HistoryOutlined /></template>
            {{ t('configRestoreTitle') }}
          </a-button>
        </template>

        <div class="bgi-stack">
          <a-alert v-if="!masEnabled" type="info" show-icon :message="t('bettergiDirectModeAlert')" />
          <a-alert
            v-if="masEnabled"
            type="info"
            show-icon
            :message="shared ? t('bettergiSharedConfigHowTo') : t('bettergiMasConfigHowTo')"
            :description="
              shared ? t('bettergiSharedConfigHowTo2') : t('bettergiMasConfigHowTo2')
            "
          />

          <a-row :gutter="24">
            <a-col :xs="24" :md="12">
              <a-form-item>
                <template #label>
                  <FieldLabelWithHint
                    :text="t('bettergiOneDragonName')"
                    :hint="t('bettergiOneDragonNameHint')"
                    variant="form"
                  />
                </template>
                <a-select
                  size="large"
                  class="bgi-select-full"
                  show-search
                  option-filter-prop="label"
                  :value="
                    masEnabled ? masConfigLabel : String(config.task?.one_dragon_config_name ?? '')
                  "
                  :options="
                    masEnabled
                      ? [{ label: masConfigLabel, value: masConfigLabel }]
                      : oneDragonConfigs
                  "
                  :disabled="disabled || masEnabled"
                  @dropdown-visible-change="
                    (open: boolean) => {
                      if (open && !masEnabled) void loadOneDragonConfigs()
                    }
                  "
                  @change="
                    (v: unknown) =>
                      void saveFields('task', { one_dragon_config_name: String(v ?? '') })
                  "
                />
              </a-form-item>
            </a-col>
            <a-col :xs="24" :md="12" class="bettergi-task-config-strong-column">
              <a-form-item v-if="masEnabled">
                <template #label>
                  <span class="bgi-form-label">
                    {{ t('bettergiDailyRewardParty') }}
                  </span>
                </template>
                <a-input
                  v-model:value="dailyRewardPartyDraft"
                  size="large"
                  :disabled="disabled"
                  :placeholder="t('bettergiEnterDailyRewardParty')"
                  @blur="commitDailyRewardParty"
                  @press-enter="commitDailyRewardParty"
                />
              </a-form-item>
              <a-form-item v-else>
                <template #label>
                  <span class="bgi-form-label">&nbsp;</span>
                </template>
                <a-button
                  type="primary"
                  size="large"
                  block
                  :loading="panel.nativeSessionLoading?.value"
                  :disabled="disabled || panel.nativeSessionActive?.value"
                  @click="panel.startNativeSession?.()"
                >
                  <template #icon><SettingOutlined /></template>
                  {{ t('bettergiConfigure') }}
                </a-button>
              </a-form-item>
            </a-col>
          </a-row>

          <template v-if="masEnabled">
            <a-row :gutter="24">
              <a-col :xs="24" :md="8" class="bettergi-task-config-strong-column">
                <SettingInput
                  :editor="editor"
                  :field="{
                    key: 'party_name',
                    label: 'bettergiBattleParty',
                    type: 'text',
                    help: 'bettergiKeepExistingHint',
                  }"
                  :value="oneDragon.party_name"
                  :disabled="disabled"
                  @change="updateOneDragon({ party_name: $event })"
                />
              </a-col>
              <a-col :xs="24" :md="8" class="bettergi-task-config-strong-column">
                <SettingsPicker
                  :editor="editor"
                  :field="{
                    key: 'auto_boss_strategy_name',
                    label: 'bettergiBattleStrategy',
                    type: 'strategy',
                    help: 'bettergiBattleStrategyHint',
                  }"
                  :value="pageStrategyLabel"
                  :disabled="disabled"
                  @pick="openStrategyPicker()"
                  @clear="updateOneDragon({ auto_boss_strategy_name: '' })"
                />
              </a-col>
              <a-col :xs="24" :md="8">
                <a-form-item>
                  <template #label>
                    <span class="bgi-form-label bettergi-task-config-strong-label">
                      <span>{{ t('bettergiTeamAdvancedStrategyColumn') }}</span>
                      <a-tooltip :title="t('bettergiAdvancedSettingsHelp')">
                        <QuestionCircleOutlined class="bgi-help-icon" />
                      </a-tooltip>
                    </span>
                  </template>
                  <a-button
                    class="bettergi-advanced-settings-button"
                    size="large"
                    block
                    :disabled="disabled"
                    @click="openAdvancedManage"
                  >
                    <template #icon><SettingOutlined /></template>
                    {{ t('bettergiAdvancedSettingsButton') }}
                  </a-button>
                </a-form-item>
              </a-col>
            </a-row>

            <div class="bettergi-groups-layout">
              <DragonQueue
                :queue="queue"
                :disabled="disabled"
                :t="t"
                @add="openAdd"
                @duplicate="openDuplicate"
                @rename="openRename"
                @copy="(row: Entry) => queue.duplicate(row)"
                @remove="removeRow"
                @remove-many="removeRows"
              />

              <div class="bettergi-groups-detail-pane">
                <template v-if="bound">
                  <div class="bettergi-groups-detail-header">
                    <div class="bettergi-groups-detail-title">
                      <a-tag size="small">{{ queue.prefixLabel(bound) }}</a-tag>
                      <span class="bettergi-groups-detail-name">{{ queue.label(bound) }}</span>
                    </div>
                    <div
                      class="config-group-item-capsule"
                      :class="{ active: queue.enabled(bound) }"
                      role="switch"
                      :aria-checked="queue.enabled(bound)"
                      @click="queue.toggle(bound)"
                    >
                      <span class="config-group-item-dot"></span>
                    </div>
                  </div>

                  <template v-if="context?.rootConfigured">
                    <!-- 状态在页面级（settings），所以不需要按 uid 重建；放大时只渲染弹窗那一份，
                         避免同一组出现两个面板实例互相覆盖草稿 -->
                    <GroupSettings
                      v-if="bound.kind === 'builtin' && !zoomOpen"
                      :editor="editor"
                      :group="bound.name"
                      :instance="queue.groupName(bound)"
                      :strategies="strategies"
                      :domains="domains"
                      :bosses="bosses"
                      :disabled="paneDisabled"
                      :t="t"
                      :settings="settings"
                      :on-pick-strategy="openStrategyPicker"
                      @zoom="zoomOpen = true"
                    />
                    <GroupProjects
                      v-else-if="bound.kind !== 'builtin'"
                      :key="`project:${bound.uid}:${config.info?.mode ?? ''}`"
                      :editor="editor"
                      :row="bound"
                      :name="projectGroupName"
                      :catalogs="catalogs"
                      :disabled="paneDisabled"
                      :t="t"
                    />
                  </template>
                </template>
                <div v-else class="bettergi-groups-detail-empty">
                  {{ t('choose') }}
                </div>
              </div>
            </div>
          </template>
        </div>
      </SectionCard>

      <TeamSettings
        v-if="masEnabled"
        :editor="editor"
        :strategies="strategies"
        :domains="domains"
        :bosses="bosses"
        :disabled="disabled"
        :t="t"
        :open-target="catalogs.openTarget"
      />
      <TeamAdvancedStrategyModal
        v-if="advancedManageOpen"
        v-model:open="advancedManageOpen"
        :t="t"
        :strategies="advancedProfiles"
        :teams="advancedTeamRows"
        :target-index="-1"
        :saving="advancedManageSaving"
        @save="saveManagedAdvanced"
      />
    </a-form>

    <ScriptHooksBlock :panel="panel" />
    <NotifyBlock :panel="panel" />

    <AddGroupModal
      v-model:open="addOpen"
      :catalogs="catalogs"
      :queue="queue"
      :disabled="disabled"
      :t="t"
    />

    <RenameGroupModal
      v-model:open="renameOpen"
      :row="renameTarget"
      :name-locked="nameLocked"
      :t="t"
      @confirm="confirmRename"
    />

    <DuplicateGroupModal
      v-model:open="duplicateOpen"
      :row="duplicateTarget"
      :t="t"
      @confirm="confirmDuplicate"
    />

    <!-- 放大：与内联面板共用同一个 settings 实例（同一份草稿、同一条落库链） -->
    <a-modal
      :get-container="pluginPopupContainer"
      v-model:open="zoomOpen"
      :footer="null"
      :width="980"
      :z-index="1050"
      :title="bound ? `${t('bettergiGroupSettingsZoom')} · ${queue.label(bound)}` : t('bettergiGroupSettingsZoom')"
    >
      <GroupSettings
        v-if="zoomOpen && bound && bound.kind === 'builtin'"
        embedded
        :editor="editor"
        :group="bound.name"
        :instance="queue.groupName(bound)"
        :strategies="strategies"
        :domains="domains"
        :bosses="bosses"
        :disabled="paneDisabled"
        :t="t"
        :settings="settings"
        :on-pick-strategy="openStrategyPicker"
      />
    </a-modal>

    <!-- 策略选择：顶部字段、右栏各组与队伍配置共用同一个弹窗组件。 -->
    <StrategyPickerModal
      v-model:open="strategyOpen"
      :t="t"
      :options="strategies"
      :current="strategyCurrent"
      @select="confirmStrategy"
    />
  </div>
</template>
