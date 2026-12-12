# BetterGI 插件前端 UI 现状 · 与 AUTO-MAS v5.10.0-beta.1 的差异分析

> 目的：说清「插件现在渲染的 UI 是什么」「它和上游 b1 差在哪」「为什么之前的迁移只落了个壳」以及「要 1:1 还原需要动哪些东西」。
>
> 基线：`AUTO-MAS` 仓 `release/v5.10.0-beta.1`（HEAD `e25365356`）。已核对 `git diff v5.10.0-beta.1 HEAD -- frontend` 为空，所以分支 HEAD 与 tag 的前端完全一致，比对基准唯一。
> 现状：本仓 `dev @ 5653cc7`。`src/bettergi_adapter/ui/{script,user}.{js,css}` 与 `frontend/src` 同步（已按新增文案抽样验证，mtime 一致），即「仓库里现在能发的就是源码现在写的」。

---

## 0. 一句话结论

**插件的前端不是"上游 UI 的移植"，而是"照上游布局重写的精简版"。**

- 数据定义是原样搬的：`shared/groupSettingsSchema.ts` 与上游 `bettergiGroupSettingsSchema.ts` **逐字节相同**（`git diff --no-index` 无输出）。
- 渲染层是重写的：上游 27 个手写 UI 文件 / 11,599 行 → 插件 29 个文件 / 6,190 行；但两个核心页面的替换比是 **536 / 2,104（25%）** 和 **424 / 1,541（28%）**。
- 行为层几乎没搬：上游把「防抖保存、脏检查、切组 flush、失败回滚、并发读竞态、Plan 回读」全塞在 composable 里，插件改成「逐字段即时 POST」，于是**看起来一样、用起来不一样、刷新后还可能不对**。
- 后端不缺东西：上游 UI 需要的 21 个接口，插件 `api.py` 一个不缺，路径 1:1 对应。**差距 100% 在前端。**

所以「迁移失败导致 UI 无法复原」不是能力问题，是**迁移策略问题**：当时把"文件结构对齐"当成了"界面还原"，用简化实现占住了上游组件的位置。

---

## 1. 插件当前 UI 的真实形态

### 1.1 交付形态

| 项 | 值 |
| --- | --- |
| 挂载方式 | `panelApi: 2` 插件面板（[manifest.json](../src/bettergi_adapter/ui/manifest.json)） |
| 页面 | `script`（绑定 `scriptType: BetterGI` 的托管编辑）、`user`（账号编辑） |
| 入口 | [`entries/script.ts`](../frontend/src/entries/script.ts)、[`entries/user.ts`](../frontend/src/entries/user.ts) → [`pages/ScriptPage.vue`](../frontend/src/pages/ScriptPage.vue)、[`pages/UserPage.vue`](../frontend/src/pages/UserPage.vue) |
| 构建 | [`build.mjs`](../frontend/build.mjs) → vite IIFE，产物直接写回 `src/bettergi_adapter/ui/` |
| 外部依赖 | `vue / vue-i18n / ant-design-vue / @ant-design/icons-vue / @auto-mas/{host,ui,blocks,controls} / vuedraggable / dayjs` 全部 external，由宿主 `__AUTO_MAS_HOST__` 注入 |
| 体积 | `user.js` 101 KB、`script.js` ~11 KB（不含宿主） |

外部化意味着：**插件不打包 antd/vue，组件写法必须严格贴宿主版本**；也意味着上游那些直接用 `@/components/...`、`@/api`、`useI18n` 的组件**不能直接拷进来**，必须先做适配层。

### 1.2 文件清单与规模

| 页面/模块 | 插件 | 行数 | 上游对应 | 行数 |
| --- | --- | ---: | --- | ---: |
| 账号编辑整页 | [`UserPanel.vue`](../frontend/src/features/user/UserPanel.vue) | 536 | `BetterGIUserEdit.vue` | 2,104 |
| 内置组设置面板 | [`GroupSettingsPane.vue`](../frontend/src/features/user/GroupSettingsPane.vue) | 424 | `BettergiDragonGroupSettings.vue` | 1,541 |
| 组设置状态机 | 无（散落在面板里） | — | `useBettergiGroupSettings.ts` | 344 |
| 项目编辑主体 | [`ProjectEditor.vue`](../frontend/src/features/user/ProjectEditor.vue) | 519 | `BettergiGroupProjectBody.vue` | 1,049 |
| 项目编辑入口 | [`GroupProjects.vue`](../frontend/src/features/user/GroupProjects.vue) | 30（纯转发） | `BettergiGroupProjectEditor.vue` | 130 |
| 队伍配置 | [`TeamSettings.vue`](../frontend/src/features/user/TeamSettings.vue) | 465 | `BettergiTeamSettings.vue` | 965 |
| 队列列表 | [`DragonQueueList.vue`](../frontend/src/features/user/DragonQueueList.vue) | 292 | `BettergiDragonQueueList.vue` | 505 |
| 队列状态机 | [`useDragonQueue.ts`](../frontend/src/features/user/useDragonQueue.ts) | 385 | `useBettergiDragonQueue.ts` | 572 |
| 添加配置组弹窗 | [`AddGroupModal.vue`](../frontend/src/features/user/AddGroupModal.vue) | 576 | `BettergiAddGroupModal.vue` | 476 |
| └ 标签编辑器 | 合并在上 | — | `BettergiAddChips.vue` | 297 |
| └ 候选来源区 | 合并在上 | — | `BettergiAddSources.vue` | 413 |
| 游戏客户端 | [`GameClient.vue`](../frontend/src/features/user/GameClient.vue) | 333 | `BettergiGameClientSection.vue` | 401 |
| 目录快照 | [`useCatalogs.ts`](../frontend/src/features/user/useCatalogs.ts) | 155 | `useBettergiCatalogs.ts` | 297 |
| 队列身份常量 | [`shared/queue.ts`](../frontend/src/shared/queue.ts) | 94 | `bettergiQueueIdentity.ts` | 71 |
| 字段 schema | [`shared/groupSettingsSchema.ts`](../frontend/src/shared/groupSettingsSchema.ts) | 798 | `bettergiGroupSettingsSchema.ts` | 765 |
| 脚本编辑页 | [`ScriptPanel.vue`](../frontend/src/features/script/ScriptPanel.vue) | 318 | `BetterGIScriptEdit.vue` | 372 |
| 更新设置区 | 用宿主 `ProgramUpdateSettings` | — | `BetterGIProgramUpdateSettings.vue` | 73 |
| API 客户端 | [`shared/api.ts`](../frontend/src/shared/api.ts) | 60 | `BetterGiService.ts` | 523 |

> 「合并」项注意：AddGroupModal 576 行并不是比上游的 476 行更全 —— 上游那 476 行是**只管编排**的壳，真正的交互在 Chips(297) + Sources(413) 里；插件把三者压成 576 行，等于砍掉约一半交互。

### 1.3 依赖的宿主能力（这些不是缺口）

插件面板挂在宿主页面里，页头/保存/锁定/备份/通知由宿主提供，所以上游自建的这些组件**本来就不该出现在插件里**：

| 上游组件 | 插件替代 |
| --- | --- |
| `ConfigEditShell` / `ScriptEditHeader` / `UserEditHeader` / `ConfigLockPanel` | 宿主页面外壳 + `panel.locked` |
| `UserAccountHeading` / `UserBasicInfoFields` | `BasicInfoBlock`（`@auto-mas/blocks`） |
| `UserNotifyConfig` | `NotifyBlock` |
| `ExtraScriptSection` | `ScriptHooksBlock` |
| `ConfigRestoreSection` | `panel.hasBackupTargets` + `panel.openRestoreModal()` |
| `GeneralConfigModeSelector` | `ConfigSourceBlock` |
| `GuiSessionMask` + `useBettergiGuiSession` | `panel.startNativeSession()` / `nativeSessionActive` / `nativeSessionLoading` |
| `useSaveQueue` / `useScriptSaveMutation` | `usePanel()` 内部串行 |
| `electronAPI.selectFolder` | `panel.pickPath()` |
| `Modal.confirm` / `message` | `panel.confirm()` / `panel.notify()` |

判差异时必须先把这张表扣掉，否则会把"宿主已经做的事"误算成插件缺失。

---

## 2. 逐页差异

### 2.1 托管编辑页（script）

**结论：这一页基本对齐，只有两处实质差异。**

相同的 4 个区块、同样的顺序：基本信息 → 程序更新 → 游戏配置 → 运行配置。字段名、选项、禁用态（云原神/桌面分身 disabled）一致。

差异：

1. **根目录校验的时机不同（正确性已覆盖）**。上游在 UI 里 `fileExists('${dir}/BetterGI.exe')`，不存在就弹 `bettergiInvalidDirectory` + `bettergiExeNotFound` 并不保存；插件把同一件检查放在了配置层——[`config.py:449-459`](../src/bettergi_adapter/config.py#L449-L459) 的 `validate_root_path`（`phase="runtime"`, `group="Info"`, `field="RootPath"`）会抛 `所选目录中没有 BetterGI.exe`，所以**无效目录同样存不进去**，只是报错从"选择瞬间的专用弹窗"变成"保存失败的通用提示"。本次补了失败时把输入框草稿退回已存值（[:94](../frontend/src/features/script/ScriptPanel.vue#L94)），避免界面显示一条没生效的路径。
2. **运行配置版式**：上游一个 `ScriptRunLimitsSection` 管 4 个值；插件 1 个 `ScriptHardTimeoutField` + 3 个 `ScriptRunLimitField` 走 8/8/8 栅格。功能等价，观感不同。

另外两处"两边都没有"但值得记：

- `Run.UseAdmin`（后端 `supports_desktop_session()` 要用它）两个前端都没暴露控件。
- 启动参数 / 桌面分身 / 问题包导出都不在脚本页（问题包在宿主"设置→高级"）。

### 2.2 账号编辑页（user）

#### 2.2.1 页面骨架

| 上游（5 张 `a-card` 纵向堆叠） | 插件 |
| --- | --- |
| 基本信息（含 用户名:启用:剩余 2:1:1、账户/密码、UID:服务器、客户端、配置来源、采集节点） | `BasicInfoBlock` + `<GameClient>` + `ConfigSourceBlock` + 采集节点下拉 |
| 任务配置（一条龙名/奖励队伍/战斗队伍/战斗策略/左队列+右详情） | `SectionCard` 同结构 |
| 队伍配置 | `TeamSettings` |
| 额外脚本 | `ScriptHooksBlock` |
| 通知配置 | `NotifyBlock` |

骨架对照是齐的。差异集中在"任务配置"卡片内部。

#### 2.2.2 队列列表（`DragonQueueList` 292 vs 505）

插件**缺**：

- ~~**多选批量操作**~~ ✅ 已补：Shift 区间 / Ctrl 逐个、`group-row-multi` 高亮、批量条（已选计数 / 启用 / 禁用 / 危险移除），批量移除走 `panel.confirm`。与上游的差异只在实现上——上游逐行调 `toggleConfigGroup`（靠 `useSaveQueue` 串行兜底），插件改成 composable 里一次合成的 `setEnabled` / `removeMany`（逐行调用会各自快照 `rows.value` 后并发提交，后写覆盖先写）。
- **冻结态**（`isGroupFrozen` + 橙色"已冻结"标签 + `.group-row-frozen`）。注：冻结只服务于上游隐藏的「体力作战」（`STAMINA_COMBAT_VISIBLE=false`），b1 里实际永不触发，**可判定为不必迁**。
- **`select` 事件**：插件的 `DragonQueueList` 直接改 `queue.selectedUid`，不发事件；上游由父级 `selectConfigGroup` 收口。功能等价，只是父级少了一个钩子。

插件**多**：右键直接 `emit('remove')` 并由父级 `panel.confirm` 二次确认（上游是 `Modal.confirm`），等价。

#### 2.2.3 添加配置组弹窗（`AddGroupModal` 576 vs 476 + 297 + 413）

4 个 tab（配置组 / JS 脚本 / 录制 / 地图追踪）都在，左树右表的地图追踪也在。**缺的是交互密度**：

| 能力 | 上游 | 插件 |
| --- | --- | --- |
| 双模式（加入一条龙 / 添加脚本到当前配置组） | `addToGroupMode`，同一弹窗复用 | ✅ 已补：`mode="queue" / "projects"`；projects 模式隐藏「配置组」tab、只挑脚本类，确认后 `add-scripts` 事件把候选交给 `addScripts()` 转 project 行 |
| 候选 Shift 区间批量加入 | `handleListCandidateClick` 锚点区间 | ✅ 已补：三个 tab + 地图追踪各自记锚点，Shift 点击整段追加（跳过冻结/已在队列的项） |
| 已选 chips 的 Shift/拖动框选 | `BettergiAddChips`：Ctrl 切换 + Shift 区间 + 鼠标拖动框选 + 多选 Delete | ✅ 已补：Ctrl 逐个 / Shift 区间 / 按住拖动框选（`window` mouseup 收尾，`justDragged` 吞掉尾随 click）+ 多选 Delete |
| chips 悬停提示 | `bettergiChipSelectHint` | ✅ 已补 |
| 目录快捷按钮（6 个） | 「打开 BGI 脚本站 / JsScript / AutoPathing / 调度器 / KeyMouse / ScriptGroup」 | ✅ 已补齐（6 个全在，见下） |
| 候选冻结/已入队标注 | `bettergiGroupFrozenTip` / `bettergiAlreadyInDragon` | 只有"在队列"标签，且因 `ALLOW_DUPLICATE_GROUPS=true` 永不显示 |

> **目录按钮（已补）**：上游靠 Electron 的 `electronAPI.openFile()`（`electron/preload.ts:288` → IPC `open-file`）打开本地目录，插件面板拿不到该能力，宿主面板 SDK 也只暴露 `openExternal(url)`。因此实现拆成两条：①「打开脚本仓库」走 `panel.openExternal('https://s.bettergi.com/')`；②其余 5 个走新增的后端 `POST /bettergi/open-path`（见 §3），调用方只传**固定键**（`jsScript` / `autoPathing` / `exe` / `keyMouseScript` / `scriptGroup`），目标路径由后端按托管 `RootPath` 现算 —— 前端无法让宿主打开任意路径或执行任意程序。

#### 2.2.4 内置组设置面板（`GroupSettingsPane` 424 vs 1,541）—— 最大差距

这是差距最集中的地方，也是"1:1 还原"的主战场。

| 维度 | 上游 | 插件 |
| --- | --- | --- |
| 周表渲染 | `a-table`，列 = 队伍 / 策略 / 秘境 / 奖励 / 执行 | ✅ 已对齐：`a-table` + 列头，单元格用 `SettingInput` 的 `hide-label` 去重复标签；执行列只在存在 `runKey` 的行出现 |
| 清空周表 | `clearWeeklyTable` / `clearWeeklyFieldTable` + 确认 | ✅ 已补：`ConfirmActionButton` 二次确认；秘境表清队伍/策略/秘境/奖励，地脉花表清非 bool 字段、保留执行开关 |
| 放大 | 「放大」按钮 → `a-modal` 900px 内嵌自己（`embedded`） | ✅ 已补：按钮在面板右上角，弹窗 980px 内嵌同一份 `settings`。放大时**只渲染弹窗那一份**（内联面板 `v-if` 让位），所以不会出现两套草稿 |
| 秘境选择 | 只读输入 + **三级级联弹窗**（地区 → 秘境-类型 → 奖励物品），含「根据提升指南选择秘境」哨兵、`DOMAIN_CATEGORY_LABELS`、圣遗物本禁选第三级、目录拉取失败降级为手输 | ✅ 已对齐：`SettingsPicker` + 三栏弹窗（地区 / 秘境-类型 / 奖励），指南哨兵、圣遗物本空态、清除均实现；差异：未做"目录拉取失败降级为手输"（插件目录接口失败会直接报错，不会退化成输入框） |
| 首领选择 | 只读输入 + **二级连列弹窗**（地区 → 首领-地区），存 name 显示 label | ✅ 已对齐：`SettingsPicker` + 两栏弹窗（地区 / 首领），存 name、显示 `名-地区` |
| 策略选择 | 只读输入 + suffix 清除按钮 + 与顶部「通用战斗策略」**共用**的 560px 弹窗 | ✅ 已对齐：顶部字段也换成只读选择器，弹窗由页面持有；右栏策略字段通过 `onPickStrategy` 回调打开**同一个**弹窗（`field` 为空即写页面字段） |
| 字段布局 | `grid-template-columns: 1fr 2fr`（左标签 + help 图标 / 右控件），滚动区 `max-height:340px` | 竖向 `flex`，无栅格 |
| 冻结视觉 | `locked` 行 `opacity:.55 + pointer-events:none`，且支持 `hideWhenDisabled` 直接隐藏 | 只用 `disabled`，`hideWhenDisabled` 未实现 |
| 保存语义 | 400ms 防抖 + 串行链 + 只提交 dirty store + 引用相等才清脏 + 切组先 `flushPending()` | ✅ 已对齐：新增 `useGroupSettings`（防抖 400ms / 脏检查 / 串行链 / 引用相等才清脏 / 面板销毁时冲刷）。差异：切组不阻断（面板 `:key` 重建时先冲刷再卸载，不会丢编辑，但也无法"冲刷失败就回滚选中组"） |
| 读竞态 | `readVersion / editVersion / userId / uid / key` 五重校验 | ✅ 已补 `readVersion + editVersion + instance`：编辑过就不覆盖，且跳过仍脏的来源 |
| 按需请求 | 只在组里有 `source:'globalDomain'/'globalStygian'` 字段时才发对应请求；只有 `weekly-table` 才拉秘境目录 | `sources` 已按字段推导（等价 ✅） |

**字段覆盖本身是完整的**：`BUILTIN_GROUP_SETTING_SECTIONS` 逐字节同上游，7 个有 schema 的内置组（合成树脂 2 项 / 幽境危战 10 / 地脉花 6+1+4+8×5 / 秘境 3+6+1+8×5 / 首领 7+5 / 每日奖励 2 / 尘歌壶 2）字段、类型、选项、`masterKey` 联动、`invert` 双开关全部一致；「领取邮件」两边都是空态。**缺的只是"怎么把这些字段画出来"。**（注：相对原生 BetterGI 0.68.0，首领「累计成功领奖上限 / 当前已累计 / 清空累计」不在该 schema 的 7+5 里，已在 [boss-claim-limit-analysis.md](boss-claim-limit-analysis.md) 中补齐。）

#### 2.2.5 项目编辑器（`ProjectEditor` 519 vs 1,049 + 130）

已有的：三类来源（JS / 地图追踪 / 录制）切换、项目下拉、追加、拖拽排序（`vuedraggable` + `handle`）、Shift 区间 / Ctrl 逐个多选、批量移除、清空、双击打开「脚本配置 / 脚本说明」双 tab 弹窗、`settings.json` 动态表单（separator / bool / number / select / multi / text 五种分支全在）。

**缺**：

- **添加脚本入口** ✅：工具栏「添加脚本」→ 复用 AddGroupModal 的 `mode="projects"`；行内「来源 + 项目 + 添加」保留为多选快捷通道。
- ~~**乐观更新 + 失败回滚**~~ ✅ 已补：新增 `persistOptimistic()`（先改 `rows` 再落盘，`saveRows` 抛错时回滚到调用前的数组），`addProject` / `addProjects` / `addScripts` 三条添加路径都走它；删除/排序仍用悲观的 `persist()`。
- ~~**`defineExpose` 面**~~ ✅ 已对齐：`{ reload: load, addProjects, removeSelectedProjects: removeSelected, clearProjects }`。
- ~~**项目对象字段比上游"瘦"**~~ ✅ 已补：`makeProject()` 现在对 JS / 录制都写 `allowJsNotification:true` + `allowJsHTTPHash:'`，`jsScriptSettingsObject` 仍只给 JS（与上游 `toScriptGroupProjectRow` 逐字段一致）。
- 项目行信息密度：上游行内有类型徽标与 `folderName` 副标题，插件是「名称 + folder + checkbox」。

#### 2.2.6 队伍配置（`TeamSettings` 465 vs 965）

| 维度 | 上游 | 插件 |
| --- | --- | --- |
| 通用队伍 | 固定首行，不可拖不可删，名称/策略直绑 `OneDragon.PartyName` / `AutoBossStrategyName` | 无此行（顶部两个字段已表达，等价） |
| 排序 | `vuedraggable` 拖拽 | ✅ 已对齐：`vuedraggable` + `.bgi-team-drag` 热区（只有抓手可拖，行内按钮不误触），`@end` 时整表落库 |
| 编辑 | 弹窗（名称 / 策略 / 场景标签即时预览 / 备注 `a-textarea` 200 字） | ✅ 已改为弹窗（760px）；差异：备注仍是单行 `a-input`（未换 `a-textarea`） |
| 场景标签 | 行内渲染 chips（`domain` / `leyline` / `boss` 三种） | ✅ 已补：`sceneTags()` 把条件渲染成 `地区 / 秘境` 这类标签 |
| 场景编辑 | 「战斗场景」弹窗，3 个 tab 内可叠加条件 | 语义相同，但仍是编辑弹窗内的 `a-tabs`（未拆成第二个弹窗） |
| 策略目录 | 「打开策略目录」→ `openBettergiDir('autoFight')` | ✅ 已补：`openTarget('autoFight')` 走后端 `open-path` |
| 批量 | `bettergiTeamBatchDelete` | 未做（队列列表已有批量操作，队伍表暂按行操作） |

数据模型一致（`Teams` JSON：`name/strategy/note/enabled/scenes{domain,leyline,boss}`），选项来源一致（`AUTO_BOSS_CATALOG`、`LEY_LINE_*`、`domainCatalog.rewards`）。

#### 2.2.7 游戏客户端（`GameClient` 333 vs 401）

插件已有：UID、服务器 6 项、客户端路径（输入 + 选择 + 跟随）、渠道 tag、服务器/渠道不匹配告警、B服禁更、检查更新弹窗（轮询 + 5 分钟无进展超时 + 停止）。

**缺**：

- **exe 名校验**（上游只收 `yuanshen.exe` / `genshinimpact.exe`，否则 `bettergiGameClientInvalid`）。
- **资源联动**：上游 `syncResourceWithChannel()` 在识别到渠道后回写 `Switch.Resource`，且「国际服不猜具体区服」；插件只做展示与不匹配告警，不改写。
- **待保存冲刷**：上游用 `pendingPathSave` 去重 + `waitForPendingSaves/hasPendingSaves` 供离开页面时冲刷；插件每个字段 `await` 完成后才算数，但没有"离开前等待"语义。
- 三条状态提示：`bettergiGameClientSynced` / `bettergiGameClientUnknownWarning` / `bettergiGameClientIntlWarning`（插件词表里有 `bettergiGameClientUnknown` 但没接）。

> 另注：上游这段有**已知死代码**（自绘输入链路被 `BoundGamePathField` 替换后未删，`waitForPendingSaves` 实际立即 resolve）。插件反向"做对了"这一点——没有抄那段死代码。

---

## 3. 数据层对比

| 维度 | 结论 |
| --- | --- |
| 接口覆盖面 | 上游 `BetterGiService` 21 个方法（18 条路径，GET/POST 复用 3 条），插件 [`api.py`](../src/bettergi_adapter/api.py) 用 22 条路由**全部覆盖**，路径段一一对应（`/bettergi/strategies` … `/bettergi/game-info`）；另有 1 条插件侧新增接口（见「打开本地目录」行），合计 23 条 |
| 调用方式 | 上游走生成的 `CancelablePromise` + `resp.code !== 200` 抛错；插件走 `panel.request()` 包装（[`shared/api.ts`](../frontend/src/shared/api.ts)） |
| 前缀 | 上游只认 `/api/scripts/bettergi/*`；插件 `plugin.py` 把同一 router 双挂到 `/api/scripts` 与隐藏的 `/api/plugin/bettergi_adapter`，面板内走后者 ✅ |
| 游戏更新 | 上游 = `POST /api/scripts/operations/start {mode:'Update'}` + WS 三主题日志流；插件 = 自建 `panel_router` 的 `/editor/user/{sid}/{uid}/update` + 1.5s 轮询。**插件少一个 WS 依赖，是正向差异** |
| 打开本地目录 | 上游无后端接口，直接调 Electron `electronAPI.openFile(path)`；插件面板拿不到该 API，故新增 `POST /bettergi/open-path`（`{scriptId, key}`，`key` 为 8 个固定键之一，路径由后端按 `RootPath` 现算，`os.startfile` 打开；`exe` 键启动 BetterGI 本体）。上游的这 21 个接口里没有等价物，属**插件侧新增能力** |
| 缺的封装 | 上游有 `useBettergiOneDragonSettings`（6 个请求的统一封装 + 统一抛错 + 日志）、`useBettergiCustomGroups`、`useBettergiGroupSettings`（状态机）；插件把这些摊平进 `UserPanel` / `GroupSettingsPane` / `useDragonQueue`，**没有可复用的请求层** |

一个隐含后果：因为插件没有 `useBettergiGroupSettings` 这类状态机，**"补 UI" 之后还得补一套状态管理**，否则搬过来的 `BettergiDragonGroupSettings.vue` 没有 prop 可喂。

---

## 4. 缺口清单

### P0 — 功能性缺陷（与 UI 还原无关，现在就是错的）

1. **战斗 4 项实例启停，刷新后回弹为"开"。** —— ✅ **已修**
   `persist()` 只给非内置行写 `enabled`（[`useDragonQueue.ts:210`](../frontend/src/features/user/useDragonQueue.ts#L210)），战斗内置组的启用态只存在 Plan 步骤里；`normalize()` 却从 `Queue` 的 `row.enabled` 取值 → 恒为 `undefined` → `enabled()` 返回 `row.enabled !== false` → **恒 true**。
   上游为此专门在 `initDragonList()` 里 `readPlanEnabled()` 回填（`useBettergiDragonQueue.ts:300-307 / 390-397`），并在注释里点名了这个 bug 的现象。
   修法（对齐上游口径）：`enabled()` 对「内置 ∩ 战斗 4 项」改为**回读 Plan 的 `step.enabled`**（按行实例步骤名查，缺步骤按启用处理）；另加一张按行 uid 索引的 `planOverrides` 本地覆盖表，覆盖「点下 → 宿主 `panel.values` 往返」这段窗口，落库失败即回滚，行实例被移除时清理。
2. **`setUseCustomGroups()` 是死代码。**
   [`useDragonQueue.ts:338`](../frontend/src/features/user/useDragonQueue.ts#L338) 定义了、也 `return` 了，但**没有任何组件调用**；词表里的 `manageCustomGroups` 同样没被引用。→ `OneDragon.IfUseCustomGroups` 这个总开关在 UI 上无法操作，只能靠"把某个自定义组加进队列"隐式写成 `true`。

### P1 — 与 b1 明显不同，影响可感知

3. ~~内置组设置面板：周表 / 清空 / 三级秘境弹窗 / 二级首领弹窗 / 策略弹窗 / 放大 / 顶部共用策略弹窗~~ ✅ 全部补齐（§2.2.4）。
4. ~~组设置保存语义：无防抖 / 无脏检查 / 切组不 flush~~ ✅ 已补 `useGroupSettings`（§2.2.4）。
5. ~~队列列表：无 Shift/Ctrl 多选与批量启停/移除~~ ✅ 已补（§2.2.2）。
6. ~~添加弹窗：目录快捷按钮 / Shift 区间 / 拖动框选 / 双模式~~ ✅ 全部补齐（§2.2.3）。
7. ~~队伍配置：箭头排序而非拖拽、行内卡片而非弹窗、无场景标签预览、无策略目录入口~~ ✅ 已补（剩批量删除未做）（§2.2.6）。
8. ~~项目编辑器：添加脚本入口 / 项目对象字段 / `defineExpose` 面 / 乐观更新~~ ✅ 全部补齐（§2.2.5）。
9. ~~脚本页：根目录未校验 `BetterGI.exe`~~ 非缺口：配置层 `validate_root_path` 已经拦截，本次只补了失败时回退草稿（§2.1）。

### P2 — 细节与工程化

10. 词表缺 111 条 `bettergi*` 键（上游用 258 条，插件已有 147 条；分析时为 135/123，本轮补齐了目录按钮与批量操作共 12 条），另有 14 条已定义但未引用（`manageCustomGroups`、`clearQueue`、`up`/`down`/`move`、`bettergiTeamEmpty` 等）。
11. 样式是在"类名层面"对齐：`panel.css` 重写了上游同名 class（`.bettergi-groups-layout`、`.rename-group-form`、`.duplicate-group-form` …），但没有上游的表格/网格布局与之配套，所以"类名对、观感不对"。
12. **CI 没有前端闸门**：`publish.yml` 只跑 `node --test tests/one_dragon.test.mjs` + `python -m build`，**没有 `npm ci / typecheck / build`**，也不校验 `src/bettergi_adapter/ui/*.js` 是否与 `frontend/src` 同步 → 产物与源码漂移不会被发现。
    实测（2026-12-10，vite 8.4.0 / vue-tsc 3.2）：**本地重建除 7 个 scoped 样式 id 外与仓库产物逐字节一致**，即工具链可复现、环境不同只影响 `data-v-<8hex>` 盐值。因此「重建后整文件 diff」不是逻辑变更，而是 scope id 漂移；按**首次出现顺序**把新 id 映射回仓库既有 id（JS/CSS 两侧同映射）即可得到只含真实改动的 diff。建议把这条写进 CI：`build` 后用同一映射归一，再 `git diff --exit-code`。
13. 无视觉/结构回归基线（截图或快照），差异只能靠人眼。

---

## 5. 为什么会「迁移失败、UI 无法复原」

从历史看，这是一个**渐进式替换**的过程，不是一次失败的大迁移：

```
f817193 feat(ui): 迁移 BetterGI 三层编辑界面与插件静态面板
        → frontend/panel/{UserPanel,GroupSettings,GroupProjects,DragonQueue,TeamSettings,SettingInput,panel.css,groupSettingsSchema}.vue|ts
45efe31 feat(ui): 迁移至 panelApi:2 宿主原生 Vue 挂载并对齐 b1 样式
245c035 feat(ui): 迁移至 panelApi:2 整页组合架构并 1:1 还原 v5.10.0-beta.1 编辑页交互
        → frontend/panel/* 删除 → frontend/src/features/* + pages/* + shared/*
```

每次提交都在"加文件、对齐结构、对齐样式"，但**从来没有把上游组件搬进来**。具体有五个成因：

1. **只有数据定义是搬运，渲染是重写。** `groupSettingsSchema.ts` 逐字节相同 → 说明当时确实做了"拷一份"的动作；但 `.vue` 是照着读一遍上游再手写，于是字段一个不少、画法全靠自己。上游 68 KB 的设置面板被压成 15 KB。
2. **组件被"合并"后看起来齐全。** `GroupSettings.vue`（31 行）和 `GroupProjects.vue`（30 行）都是纯转发壳，名字与上游一致、内容为空壳。用文件名比对会误判为已迁移。
3. **行为层（composable）没进迁移清单。** 上游的能力密度其实在 `use*` 里：防抖、脏检查、flush、回滚、五重竞态校验、Plan 回读。插件把这些换成"逐字段 `POST`"，于是**行为差异在静态阅读时不显形**，只在用的时候露出来（正好就是"UI 无法复原"的体感）。
4. **宿主 blocks 顶替了上游私有组件。** `BasicInfoBlock` / `NotifyBlock` / `ScriptHooksBlock` / `ConfigSourceBlock` / `ProgramUpdateSettings` 让页面"看起来像 b1 的 b1"，掩盖了真正被裁掉的是任务配置卡片内部那一大块。
5. **没有闸门、也没有基线。** 没有 typecheck/build 的 CI、没有截图回归、没有"与上游组件行数/文件对应"的对账清单。于是 536 行 vs 2,104 行这种数量级差异，在评审里是不可见的。

还有一条上游自身的坑值得记：b1 里有大段**死 CSS**（`.custom-groups-*`、`.config-group-grid`、`.bettergi-groups-tabs`）和**跨组件 class 复用失效**（策略弹窗复用 `.add-dragon-candidate*`，但样式在 `BettergiAddSources.vue` 的 `scoped` 里；`.configuring-button` 同理）。所以"照抄样式"不等于"照抄效果"，这也间接鼓励了手写。

---

## 6. 若要做整体迁移：适配层与路线

### 6.1 先定目标面

建议**不要**整仓搬运，而是按"是否与宿主重复"切一刀：

| 搬（数据/交互在插件侧） | 不搬（宿主已有） |
| --- | --- |
| `bettergiQueueIdentity.ts`（已有） | `ConfigEditShell` / `ScriptEditHeader` / `UserEditHeader` |
| `useBettergiCatalogs` / `useBettergiDragonQueue` | `ConfigLockPanel`（→ `panel.locked`） |
| `useBettergiGroupSettings` / `useBettergiOneDragonSettings` | `UserAccountHeading` / `UserBasicInfoFields`（→ `BasicInfoBlock`） |
| `BettergiDragonGroupSettings` + 3 个弹窗 | `UserNotifyConfig`（→ `NotifyBlock`） |
| `BettergiGroupProjectBody` / `BettergiGroupProjectEditor` | `ExtraScriptSection`（→ `ScriptHooksBlock`） |
| `BettergiTeamSettings` | `ConfigRestoreSection`（→ `openRestoreModal`） |
| `BettergiDragonQueueList` | `GeneralConfigModeSelector`（→ `ConfigSourceBlock`） |
| `BettergiAddChips` / `AddSources` / `AddGroupModal` | `GuiSessionMask`（→ `startNativeSession`） |
| `BettergiGameClientSection` | `useSaveQueue` / `useScriptSaveMutation` |

### 6.2 适配层（新增 `frontend/src/host-adapter/`）

上游组件的 import 面很窄，一个目录就能兜住：

| 上游依赖 | 适配实现 |
| --- | --- |
| `BetterGiService.xxx(id, ...)` | `panel.request('GET', '/bettergi/xxx', …)` 同名包装，签名不变（组件零改） |
| `useI18n().t('core.edit.KEY')` | `panel.t('plugins.bettergi_adapter.panel.editor.KEY')`（需补 111 条词条） |
| `saveField('Group.Field', v)` / `updateUser` | `panel.saveConfig([{ group, field, value }])` |
| `useScriptConfigLock` | `panel.locked` |
| `useUserApi.getUsers` | `panel.values`（宿主已注入配置） |
| `addUser` / `router.replace` | 宿主在建号时已处理，可直接删 |
| `message` / `Modal.confirm` | `panel.notify` / `panel.confirm` |
| `electronAPI.selectFolder` / `showItemInFolder` | `panel.pickPath` |
| `getLogger` | `console`（或宿主 logger 注入） |
| `useBettergiGuiSession` | `panel.startNativeSession` / `nativeSessionActive` / `nativeSessionLoading` |
| `useConfigBackupApi` | `panel.hasBackupTargets` / `panel.openRestoreModal` |
| `AUTO_BOSS_CATALOG` 等 schema 导出 | 已逐字节相同，直接复用 |

### 6.3 搬运顺序（依赖序，每步可独立验收）

1. 适配层 + 词表补齐（111 条）—— 地基，先把 `t`/`request`/`save` 三条路打通。
2. `useBettergiOneDragonSettings` → 插件版请求层（6 个方法 + 统一抛错）。
3. `useBettergiCatalogs`（补 `loadBettergiDirs` + `openBettergiDir` + `openBettergiScriptSite` + `openBettergiScheduler`，顺带把 6 个目录按钮补回去）。
4. `useBettergiDragonQueue`（对齐 `readPlanEnabled` → 修 P0-1；补 `groupsShowCustom`）。
5. `useBettergiGroupSettings`（状态机：debounce / dirty / flush / 回滚 / 竞态）。
6. `BettergiDragonGroupSettings` + 放大弹窗 + 秘境三级 + 首领二级 + 策略共享弹窗（**最大件，预计占迁移工作量 1/3**）。
7. `BettergiGroupProjectBody` / `Editor`（含 `@add-script` 批量入口）。
8. `BettergiTeamSettings`（拖拽 + 弹窗 + 场景标签）。
9. `BettergiDragonQueueList`（多选批量）。
10. `BettergiAddChips` / `AddSources` / `AddGroupModal`（三步走：先拆出 Chips，再拆 Sources，最后 Modal 收双模式）。
11. `BettergiGameClientSection`（exe 校验 + 资源联动 + pending flush；**跳过其中的死代码**）。

### 6.4 闸门（不做这步，还会再来一次"失败"）

- CI 增加：`npm ci` → `npm run typecheck` → `npm run build` → `git diff --exit-code src/bettergi_adapter/ui`（产物必须与源码一致）。
- 加一份**对账清单**：上游 27 个手写 UI 文件 → 插件对应文件 + 行数比，低于某阈值（如 60%）就告警。本次分析的行数表可直接当基线。
- 有条件的话补 Playwright 截图回归（账号页 5 个状态：空态 / 内置组 / 自定义组 / native 模式 / 弹窗打开）。

---

## 7. 可量化指标（本次分析基线）

| 指标 | 上游 b1 | 插件 dev | 比值 |
| --- | ---: | ---: | ---: |
| 手写 UI 文件数 | 27 | 29 | 107% |
| 手写 UI 行数 | 11,599 | 6,190 | **53%** |
| 账号编辑整页 | 2,104 | 536 | **25%** |
| 内置组设置面板 | 1,541 | 424 | **28%** |
| 队伍配置 | 965 | 465 | 48% |
| 项目编辑主体 | 1,049 | 519 | 49% |
| 队列列表 | 505 | 292 | 58% |
| 队列状态机 | 572 | 385 | 67% |
| 添加弹窗（三件合计） | 1,186 | 576 | **49%** |
| 后端接口覆盖 | 21/21 | 21/21 | 100% |
| 词表 `bettergi*` 键 | 258（`core.edit.*`） | 147 覆盖 + 111 缺 | 57% |
| 字段 schema | 765 | 798 | 逐字节相同 |
| CI 前端闸门 | 有（vite build + tsc） | **无** | — |

---

## 8. 三条可以马上做的事（不依赖整体迁移）

1. ~~**修 P0-1**~~ ✅ 已完成：`enabled()` 对 `builtin ∩ COMBAT_GROUPS` 的行改为回读 Plan 的 `step.enabled`（对齐上游 `readPlanEnabled()`），并配一张按行 uid 索引的本地覆盖表兜住「点下 → values 往返」窗口。
2. ~~**接上目录按钮**~~ ✅ 已完成：6 个按钮进「添加配置组」弹窗（1 个走 `openExternal` 开在线仓库，5 个走后端 `POST /bettergi/open-path` 按固定键打开目录 / 启动 BGI 本体）。
3. **加 CI 闸门**：`npm run build` + 产物 diff（先按 §4-12 的 scope id 归一），再止住"产物与源码漂移"这类隐形问题。

---

*本分析基于实际通读双方源码（插件 6,190 行 / 上游 11,599 行手写 UI 部分），行号引用可直接跳转核对。*

## 9. 怎么自查视觉

前三轮改动全是"改完重建产物、靠 diff 和字符串核对"，看不到真实渲染。现在补了本地预览：

```powershell
cd frontend
$env:NODE_ENV=''
npm run preview:dev        # 或 npm run preview:build 后起静态服务器
```

`preview/` 用 Vite alias 把 `@auto-mas/host|ui|blocks` 换成替身，其余依赖走 node_modules，
因此**不需要启动 AUTO-MAS 宿主**就能渲染账号页的组件；`?scene=weekly|domainpicker|add|team`
会挂载后自动点到位，配合 `msedge --headless --screenshot` 可直接出图。
细节见 [`frontend/preview/README.md`](../frontend/preview/README.md)。

三层验收方式，从轻到重（真机那层的逐条清单见 [manual-acceptance.md](manual-acceptance.md)）：

| 方式 | 能看到 | 看不到 | 成本 |
| --- | --- | --- | --- |
| 产物核对（字符串/结构反解） | 新代码是否真的进包、scope id 是否归一 | 任何布局 | 秒级 |
| **本地预览 + headless 截图** | 布局、间距、禁用态、弹窗、空态 | 宿主块的内部渲染、真实数据 | 分钟级 |
| 装进宿主真机 | 全部，含宿主块与真实配置 | — | 需启用插件 |

预览已经暴露过两个真问题，都是产物核对发现不了的：

1. `SettingsPicker` 把 `@click` 挂在 `a-input` 上——那是组件事件，点在框内空白/后缀不冒泡，
   实际很容易点不开。已改为外层 `div.bgi-picker-hit` 承载点击热区。
2. 弹窗候选的选中态用了 `var(--ant-color-primary-bg)`，宿主若没开 cssVar 该变量不存在，
   选中项会静默变成无高亮。已换成不依赖变量的 `#1677ff` / `#1677ff1f`。

### 9.1 产物闸门（CI）

产物是提交进仓库的（宿主直接加载 `src/bettergi_adapter/ui/*.js|*.css`），所以"改了源码忘了重建"
和"重建了没提交"都必须能被流水线挡住。`.github/workflows/frontend.yml` 只做三件事：

```powershell
npm ci --include=dev
npm run typecheck
node scripts/locales.mjs      # 三语种键集一致（与 pytest 同口径，但不依赖 Python）
npm run check:artifacts       # 构建 → 归一 scope id → 与 HEAD 产物逐字节比对
```

`check:artifacts` 就是 [`frontend/scripts/artifacts.mjs`](../frontend/scripts/artifacts.mjs)：

- 按「首次出现顺序」把本次构建的 `data-v-xxxxxxxx` 映射回已提交产物里的 id，再逐字节比较——
  否则任何机器重建都会因为作用域 id 不同而假失败；
- id **数量**不一致时直接失败并给出处理建议（新增 `<style scoped>` 组件会让按序映射失效：
  要么把样式并入全局面板样式，要么先提交一次产物）；
- 差异时打印首个差异偏移与前后 100 字符，便于定位是哪个模块漏了重建。

本地两种用法：

| 命令 | 判什么 | 什么时候用 |
| --- | --- | --- |
| `npm run fix:artifacts` | 归一后写回工作区 | 提交前，把产物固化成本仓库的 id |
| `node scripts/artifacts.mjs --against disk` | 构建前后产物是否一致 | 怀疑"改了源码忘了 `npm run build`" |
| `npm run check:artifacts` | 构建结果 vs **HEAD 提交的产物** | 与 CI 完全一致的自检 |

三个反例都验证过：产物同步时通过；人为追加一个字节后失败并报偏移；把"旧产物 + 新源码"做成
一个临时提交后失败。

### 9.2 测试与 CI

| 用途 | 命令 |
| --- | --- |
| 单元测试 | `AUTO_MAS_HOST_SOURCE=<AUTO-MAS 仓库> python -m pytest -q` |
| 代码规范 | `python -m ruff check src tests` |
| 一条龙资源生成 | `node --test tests/one_dragon.test.mjs` |

测试跑在**宿主 checkout** 上：`conftest.py` 把 `AUTO_MAS_HOST_SOURCE` 与
`plugins/auto_mas_core/src` 前置进 `sys.path`，所以只装 `auto-mas-core` 轮子不够，需要宿主源码。

依赖见 `pyproject.toml` 的 `[dependency-groups] dev`。其中 **`setuptools>=77` 不是可选项**：
`test_wheel_contains_ui_and_locales` 会现场调用 `setuptools.build_meta.build_wheel` 打一个 wheel，
校验 `ui/*` 与 `i18n/*` 是否都被打进分发包。缺它时报
`ModuleNotFoundError: No module named 'setuptools'` —— 这是环境问题，不是代码问题
（这个困扰了三轮，补上之后 **54 条全绿**）。

`.github/workflows/python-tests.yml`：windows-latest 上取宿主快照（与合规门禁同一个
`1892e6c…`）、装宿主 `requirements.txt` + 本插件 + dev 依赖，再跑 ruff / pytest / 资源生成。
目前是 shadow 运行（`continue-on-error: true`）：宿主依赖较重，先看几轮再删掉那一行转阻塞。

已知既有问题：`ruff format --check` 有 2 个文件未格式化
（`src/bettergi_adapter/tools/program_update.py`、`tests/test_interrupted_install.py`），
与前端迁移无关；CI 只跑 `ruff check`。
