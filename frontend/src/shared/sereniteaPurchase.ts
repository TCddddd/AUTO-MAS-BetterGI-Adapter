// 与 BGI OneDragonFlowPage.SereniteaPotSchedule 及 GetDayOfWeekFromConfig
// 的匹配字面量逐字一致。落盘值不随界面语言变化，只能单选。
export const SERENITEA_PURCHASE_DAY_OPTIONS = [
  { label: '每天重复', value: '每天重复' },
  { label: '星期一', value: '星期一' },
  { label: '星期二', value: '星期二' },
  { label: '星期三', value: '星期三' },
  { label: '星期四', value: '星期四' },
  { label: '星期五', value: '星期五' },
  { label: '星期六', value: '星期六' },
  { label: '星期日', value: '星期日' },
]

// 与 BGI GoToSereniteaPotTask 的 potBuyItem switch 一致。日期不是商品，
// 「每天重复」等日期标记不能混入这个候选集。
export const SERENITEA_PURCHASE_GOODS_OPTIONS = [
  { label: '布匹', value: '布匹' },
  { label: '须臾树脂', value: '须臾树脂' },
  { label: '大英雄的经验', value: '大英雄的经验' },
  { label: '流浪者的经验', value: '流浪者的经验' },
  { label: '精锻用魔矿', value: '精锻用魔矿' },
  { label: '摩拉', value: '摩拉' },
  { label: '祝圣精华', value: '祝圣精华' },
  { label: '祝圣油膏', value: '祝圣油膏' },
]

const DAYS = new Set(SERENITEA_PURCHASE_DAY_OPTIONS.map(item => item.value))
const GOODS = new Set(SERENITEA_PURCHASE_GOODS_OPTIONS.map(item => item.value))

/** 空配置只作界面初始值；用户真正选择商品时才把它写进首项。 */
export const DEFAULT_SERENITEA_PURCHASE_DAY = '每天重复'

export type SereniteaPurchaseIssue =
  | 'invalid_shape'
  | 'missing_schedule'
  | 'invalid_schedule'
  | 'unknown_goods'
  | 'duplicate_goods'

export type SereniteaPurchaseState = {
  /** 已配置的合法日期；缺失/非法时为空串（不能自作主张替用户挑一天）。 */
  schedule: string
  goods: string[]
  valid: boolean
  issue: SereniteaPurchaseIssue | null
  unknown: string[]
}

/**
 * 解码原生 `SecretTreasureObjects`，只用于界面回显与问题提示。
 * 与后端 `tools/serenitea_pot.py::decode_serenitea_purchase` 保持同一规则。
 */
export function decodeSereniteaPurchase(raw: unknown): SereniteaPurchaseState {
  if (!Array.isArray(raw)) {
    return { schedule: '', goods: [], valid: false, issue: 'invalid_shape', unknown: [] }
  }
  if (raw.length === 0) {
    return { schedule: '', goods: [], valid: true, issue: null, unknown: [] }
  }
  if (!raw.every(item => typeof item === 'string' && item.length > 0)) {
    return { schedule: '', goods: [], valid: false, issue: 'invalid_shape', unknown: [] }
  }
  const values = raw as string[]
  const [first, ...rest] = values
  if (!DAYS.has(first)) {
    if (GOODS.has(first)) {
      // 旧 MAS 多选生成的「仅商品」数组。原生首项不是日期时不会购买；这里
      // 只保留商品供用户接着选日期，不悄悄补上会实际花钱的「每天重复」。
      return {
        schedule: '',
        goods: [...new Set(values.filter(item => GOODS.has(item)))],
        valid: false,
        issue: 'missing_schedule',
        unknown: [],
      }
    }
    return { schedule: '', goods: [], valid: false, issue: 'invalid_schedule', unknown: [] }
  }
  const unknown = [...new Set(rest.filter(item => !GOODS.has(item)))]
  const goods = rest.filter(item => GOODS.has(item))
  if (unknown.length) {
    return {
      schedule: first,
      goods: [...new Set(goods)],
      valid: false,
      issue: 'unknown_goods',
      unknown,
    }
  }
  if (new Set(goods).size !== goods.length) {
    return {
      schedule: first,
      goods: [...new Set(goods)],
      valid: false,
      issue: 'duplicate_goods',
      unknown: [],
    }
  }
  return { schedule: first, goods, valid: true, issue: null, unknown: [] }
}

/**
 * 合成为原生位置编码数组。无商品返回 `[]`；没有有效日期时不写半截配置。
 */
export function composeSereniteaPurchase(
  schedule: string,
  goods: readonly string[]
): string[] {
  const cleanGoods = [...new Set(goods.filter(item => GOODS.has(item)))]
  if (!DAYS.has(schedule) || cleanGoods.length === 0) return []
  return [schedule, ...cleanGoods]
}

/**
 * 旧 MAS 多选只留下商品时，为用户提供“恢复为每天购买”的明确修复动作。
 *
 * 只恢复缺失日期这一种可确定的损坏，不拿它兜底未知日期、未知商品等其它坏值；
 * 补上每天购买会实际花费洞天宝钱，所以返回值只能由用户点击后提交，绝不能在
 * 读取、运行物化或保存其它字段时自动调用。
 */
export function repairSereniteaPurchaseAsDaily(
  raw: unknown,
  goods: readonly string[] = decodeSereniteaPurchase(raw).goods
): string[] | null {
  const state = decodeSereniteaPurchase(raw)
  if (state.issue !== 'missing_schedule') return null
  // 是否可修复看原始落盘值；最终买什么必须看用户当前草稿，避免把刚取消的
  // 商品从旧 props 里又重新买回来。全部取消时 compose 返回 []，等价于不购买。
  return composeSereniteaPurchase(DEFAULT_SERENITEA_PURCHASE_DAY, goods)
}

/**
 * 商品增删的顺序规则：原已选商品保持顺序，新选的追加在后。
 * 不用 Select 回调数组直接覆盖，以免勾选顺序改变原生意图。
 */
export function mergeSereniteaPurchaseGoods(
  current: readonly string[],
  selected: readonly string[]
): string[] {
  const wanted = new Set(selected)
  const kept = current.filter(item => GOODS.has(item) && wanted.has(item))
  const added = selected.filter(
    item => GOODS.has(item) && !kept.includes(item)
  )
  return [...new Set([...kept, ...added])]
}
