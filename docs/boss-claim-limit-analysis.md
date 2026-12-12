# 自动首领讨伐「次数与树脂」：与原生 BetterGI 的差异分析 + 「成功领奖次数限制」实现方案

> 分析分支：`feat/bgi-boss-claim-limit-analysis`（从 `feat/panel-ui-parity` HEAD 开出）
>
> 对照基线：
> - 原生 BetterGI **0.68.0**：安装版 `D:\nhljz\Desktop\maa\BetterGI`（`BetterGI.exe` FileVersion 0.68.0.0）；
>   源码 `D:\nhljz\Documents\GitHub\better-genshin-impact`（tag `0.68.0`，`9a39c769`）。
> - MAS 插件：本仓库 `src/bettergi_adapter` 与 `frontend/src`。

---

## 0. 结论速览

1. 原生 0.68.0 的「次数与树脂」实际上是**三层能力**：
   - 单次运行上限（`AutoBossRunCount`）；
   - **跨运行累计成功领奖上限**（`AutoBossTotalRunCountLimit`）+ 已完成计数（`AutoBossCompletedRunCount`）+ 清空按钮；
   - 达到累计上限时**跳过任务**，并把本轮次数截断为「剩余可领奖次数」。
2. 当前 MAS 右栏只有第一层（`AutoBossRunCount`）和两个补充树脂开关；**累计上限、已完成计数、清空累计三项完全缺失**。
   右栏该组是「刷取设置 7 + 次数与树脂 5 个控件（4 个存储键）」；原生同区域是「刷取设置 7 + 次数与树脂 5 个设置
   （多一个 `AutoBossTotalRunCountLimit`）+ 1 个只读计数 + 1 个清空动作」。
3. MAS 的默认运行方式是**执行层直连**（`dispatcher.runAutoBossTask`），它绕过了原生 `OneDragonTaskItem` 里的
   累计计数/跳过/截断逻辑，因此该功能**不能靠 BGI 现成字段“免费”获得**，必须由 MAS 自己维护计数（至少执行层路径如此）。
4. 顺带在对照中发现一个真实缺陷：关掉「指定讨伐次数」后，残留的须臾/脆弱树脂开关会让
   `AutoBossTask.Validate()` 抛「只有指定讨伐次数模式才能开启须臾树脂或脆弱树脂补充」，整步失败。原生靠
   `OnAutoBossSpecifyRunCountChanged` 自动清零规避，MAS 没有等价处理。

> **落地状态（2026-12-12）**：P0 已实现——右栏上限字段 + 只读计数 + 清空、执行层截断/跳过、
> 日志计数落库、树脂开关防御、单测与 JS 测试。同日实机验证：上限 3、单次 5 → 实际领奖 3 次、
> 计数落库 3、任务正常结束；用 3/3 状态离线构造时正确标记跳过。P1（原生槽位 seed/readback、
> 原生来源）与 P2 待做。

---

## 1. 原生 BGI 的实现拆解（0.68.0）

### 1.1 配置模型

`BetterGenshinImpact/Core/Config/OneDragonFlowConfig.cs:65-93`：

| 字段 | 默认 | 含义 |
| --- | --- | --- |
| `AutoBossSpecifyRunCount` | `false` | 模式开关：`true` = 按成功领奖次数跑；`false` = 刷到原粹树脂耗尽 |
| `AutoBossRunCount` | `1` | **单次运行**上限（成功领奖次数，最小 1） |
| `AutoBossTotalRunCountLimit` | `0` | **累计**成功领奖上限，`0` = 不限 |
| `AutoBossCompletedRunCount` | `0` | 已累计成功领奖次数（持久化） |
| `AutoBossUseTransientResin` | `false` | 原粹不足时用须臾树脂 |
| `AutoBossUseFragileResin` | `false` | 原粹不足时用脆弱树脂 |

联动与边界（同文件 `94-135`）：

- `AutoBossSpecifyRunCount` 由 `true → false` 时，自动把两个补充树脂开关清零。
- `AutoBossRunCount < 1` 回 1；两个累计字段 `< 0` 回 0。

### 1.2 一条龙执行逻辑

`BetterGenshinImpact/Model/OneDragonTaskItem.cs:126-179`：

```csharp
var totalRunCountLimited = config.AutoBossSpecifyRunCount && config.AutoBossTotalRunCountLimit > 0;
var remainingTotalRunCount = config.AutoBossTotalRunCountLimit - config.AutoBossCompletedRunCount;
if (totalRunCountLimited && remainingTotalRunCount <= 0) {
    // 日志：累计成功次数已达到上限 {Limit}，跳过
    return;
}
...
param.RunCount = totalRunCountLimited ? Math.Min(config.AutoBossRunCount, remainingTotalRunCount)
                                      : config.AutoBossRunCount;
if (totalRunCountLimited) {
    param.RewardClaimedCallback = () => config.AutoBossCompletedRunCount++;
}
```

要点：

- **只在「指定次数 + 上限 > 0」时生效**；树脂耗尽模式完全忽略累计上限。
- 本轮次数 = `min(单次上限, 剩余累计额度)`，因此单轮不会越界。
- 计数回调挂在 `AutoBossParam.RewardClaimedCallback`，每次**成功领取奖励**时 `+1`。
- 达到上限时**跳过任务**（`LogInformation`，不是失败）。

### 1.3 计数口径

`BetterGenshinImpact/GameTask/AutoBoss/AutoBossTask.cs`：

- `RunBossLoop`（`160-220`）每轮先判断 `ShouldContinueBeforeRound()`，再预检树脂、战斗、领取征讨之花；
- 只有 `TakeReward()`（`1330-1345`）成功后才 `_successfulRewardCount++` 并触发回调（`199-200`）；
- 因此 `AutoBossCompletedRunCount` 的口径 = **成功领取奖励次数**，与「打了几场」无关（失败/树脂不足不计）。

### 1.4 持久化位置

- 累计次数写在**一条龙配置 JSON**（`User/OneDragon/<配置名>.json`）的 `AutoBossCompletedRunCount`；
- `OneDragonFlowViewModel.ConfigPropertyChanged`（`488-509`）在属性变化时立即调度回 UI 线程保存，
  所以运行中每次领奖都会落盘；
- 清空入口是 `ResetAutoBossCompletedRunCountCommand`（`OneDragonFlowViewModel.cs:453-463`），只清 `AutoBossCompletedRunCount`。

### 1.5 原生 UI 呈现

`BetterGenshinImpact/View/Pages/OneDragonFlowPage.xaml`：

- `1280-1295`：总开关「**成功领奖次数限制**」，帮助文案「开启后，可分别限制单次运行和跨运行累计的成功领奖次数」；
- `1302`：整块内容仅在开关开启时可见；
- `1306-1320`：「单次运行上限：」`AutoBossRunCount`；
- `1338-1355`：「累计运行上限：」`AutoBossTotalRunCountLimit`（0 = 不限）；
- `1357-1376`：「当前已累计成功领奖 N 次；累计上限为 0 时不限制」+「清空累计」按钮。

> 注意：原生这里只提供**一条龙配置级**的一份计数，没有“每个首领任务各算一份”的概念。

### 1.6 独立任务页没有累计能力

`BetterGenshinImpact/GameTask/AutoBoss/AutoBossConfig.cs` 只有单次 `SpecifyRunCount/RunCount`，
没有 `TotalRunCountLimit/CompletedRunCount`。也就是说：**累计上限是“一条龙”专属能力**。

---

## 2. 当前 MAS 插件的现状

### 2.1 右栏字段

`frontend/src/shared/groupSettingsSchema.ts:657-753` 的 `自动首领讨伐`：

- 刷取设置 7 项：首领、队伍、策略、死亡重试、回神像、奖励识别、超时；
- 次数与树脂 5 项：
  - `AutoBossSpecifyRunCount` 用两个互斥开关表达（`invert` 双开关）：「刷取至原粹树脂耗尽」/「指定讨伐次数」；
  - `AutoBossRunCount`「讨伐次数」；
  - `AutoBossUseTransientResin` / `AutoBossUseFragileResin`。

**没有** `AutoBossTotalRunCountLimit`、`AutoBossCompletedRunCount`，也没有“清空累计”入口。

### 2.2 存储与映射

- 右栏值写回 per-user 一条龙副本：`one_dragon.write_user_one_dragon_settings`（`tools/one_dragon.py:2790-2814`），
  白名单 `_ONE_DRAGON_SETTING_KEYS`（`2651-2721`）**不含**两个累计字段；
- 战斗 4 项同时翻译进 `OneDragon.Plan`：`tools/one_dragon_plan.py:317-329` 的 `RIGHTBAR_TO_PLAN`，
  白名单 `BUILTIN_STEP_SETTING_KEYS`（`161-175`）**不含**累计字段；
- 内置模板 `src/bettergi_adapter/resources/OneDragon/默认配置.json:39-49` 也**没有**这两个键。

也就是说：即使前端硬塞，后端白名单也会静默丢弃。

### 2.3 运行时路径（三种，行为不同）

| 模式 | 谁来跑首领 | 累计能力 |
| --- | --- | --- |
| 独立配置 + 执行层（默认，`UseExecutionLayer=True`） | `masOneDragon/main.js` → `dispatcher.runAutoBossTask(param)` | **无**（绕开 `OneDragonTaskItem`） |
| 独立配置 + 关执行层 | MAS 物化槽位 → BGI 自己跑一条龙 | 理论上 BGI 支持，但槽位里没有这两个字段，且每次运行重建/删除 |
| 原生来源 + 覆写常规配置 | BGI 原生一条龙 | 理论上支持，但 MAS 不写这两个字段、且结束会还原配置 |
| 原生来源（不覆写） | BGI 原生一条龙 | 用户自己在 BGI 里设置，MAS 不干预 |

执行层分支证据：`src/bettergi_adapter/resources/MASOneDragon/main.js:432-478`
直接 `new AutoBossParam()` + `setProp` + `dispatcher.runAutoBossTask(p)`；
`BetterGenshinImpact/Core/Script/Dependence/Dispatcher.cs:343-352` 只是 `new AutoBossTask(param).Start(...)`，
**不经过** `OneDragonTaskItem` 的累计逻辑，也不会触发 `RewardClaimedCallback`
（`AutoBossParam.RewardClaimedCallback` 是 `internal`，JS 侧也拿不到）。

同时 `_exclude_tasks`/`plan_combat_bases` 会把执行层接管的首领任务从原生一条龙副本剔除
（`AutoProxy.py:737-747`、`one_dragon.py:1663-1687`），所以也不能“让原生顺手数一遍”。

### 2.4 现有“奖励识别”基础设施

- MAS 已有 `tools/drop_statistics.py:35-48` 解析 BGI 日志里的
  `"自动首领讨伐"：本轮奖励识别结果 ...`；这正是**每次成功领奖打印一行**的日志契约
  （`AutoBossTask.cs:1347-1381`，含空结果 `本轮奖励识别结果为空`）。
- 执行层默认已强制开启首领/秘境的奖励识别：`AutoProxy.py:91-96`、`639-656`；
  模板默认 `AutoBossRewardRecognitionEnabled: true`（`默认配置.json:48`），原生默认是 `false`。

这条现成的日志契约，是 MAS 侧“数成功领奖次数”最直接的信号。

---

## 3. 功能差异对照表

| 能力 | 原生 BetterGI 0.68.0 | 当前 MAS 插件 | 影响 |
| --- | --- | --- | --- |
| 模式语义 | 单开关「成功领奖次数限制」：开=按次数，关=刷到原粹耗尽 | 两个互斥开关（`invert`）：「刷取至原粹树脂耗尽」/「指定讨伐次数」 | 语义等价，但“这是一条**次数限制**”的表达弱化 |
| 单次运行上限 | 「单次运行上限」，最小 1 | 「讨伐次数」，最小 1 | 等价 |
| **累计成功领奖上限** | `AutoBossTotalRunCountLimit`，0=不限 | **无** | 缺功能 |
| **已完成累计展示** | 「当前已累计成功领奖 N 次」 | **无** | 用户不知道还剩多少额度 |
| **清空累计** | 「清空累计」按钮 | **无** | 达到上限后无法在面板内恢复 |
| 达到上限行为 | 跳过任务（正常日志，不判失败） | 无此状态 | — |
| 本轮次数截断 | `min(runCount, 剩余额度)` | 仅 `runCount` | 即使补字段，不截断仍会越界 |
| 计数触发点 | 每次成功领奖回调 +1 | 无 | — |
| 计数持久化 | 一条龙配置 JSON，随属性变化落盘 | 无 | — |
| 生效条件 | `指定次数 && 上限>0` | 无 | — |
| 补充树脂 | 须臾/脆弱，仅指定模式可用 | 同 | 语义一致 |
| 树脂耗尽模式开关联动 | 关闭指定模式时自动清零两个树脂开关 | **只禁用 UI，不清值** | 残留 `true` 会让 `Validate()` 抛异常（见 §7） |
| 默认奖励识别 | `false` | 模板 `true` | 影响掉落统计与“可计数”前提 |
| 作用域 | 一条龙配置级（一份） | 右栏按实例；队列支持同名多实例 | 设计新功能时需决定“按实例”还是“按账号” |
| 运行路径 | 原生 `OneDragonTaskItem` | 默认执行层直连，绕过上述逻辑 | 不能直接复用 BGI 字段 |
| 文案 | 「成功领奖次数限制 / 累计运行上限」 | 「指定讨伐次数 / 次数与树脂」 | 建议补 help，不必强行改名 |

---

## 4. 方案：新增「成功领奖次数限制」

### 4.1 目标与验收标准

功能目标（对齐原生语义）：

1. 在「自动首领讨伐 → 次数与树脂」新增：
   - 「累计成功领奖次数上限」（0 = 不限，最小 0；仅“指定讨伐次数”模式可编辑）；
   - 「当前已累计成功领奖 N 次；累计上限为 0 时不限制」只读展示；
   - 「清空累计」按钮。
2. 运行时：
   - 上限 > 0 且剩余额度 ≤ 0 → **跳过**该首领步骤（不算失败，通知/日志说明原因）；
   - 剩余额度 > 0 → 本轮实际次数 = `min(讨伐次数, 剩余额度)`；
   - 每次**成功领奖**后计数 +1，跨运行持久化；
   - 与原生一致：只在「指定讨伐次数」模式生效；树脂耗尽模式忽略上限。
3. 不改变现有行为：
   - 上限 = 0 时行为与现在完全一致；
   - 未配置该字段的存量账号默认 0；
   - 不影响掉落统计、报告、重试、切号等链路。

验收场景：

| # | 场景 | 期望 |
| --- | --- | --- |
| 1 | 上限 0 | 与原行为一致，不计数 |
| 2 | 上限 5，本次讨伐次数 3，已累计 0 | 跑 3 次，累计 3 |
| 3 | 上限 5，已累计 3，本次讨伐次数 3 | 只跑 2 次（截断），累计 5 |
| 4 | 上限 5，已累计 5 | 跳过首领步骤，日志/通知「已达上限」，其余步骤照跑 |
| 5 | 上限 5，已累计 5，点「清空累计」 | 可再跑 |
| 6 | 树脂耗尽模式 + 上限 5 | 忽略上限（同原生） |
| 7 | 中途树脂不足只领了 1 次 | 累计 +1（不是 +讨伐次数） |
| 8 | 运行失败/取消 | 已领到的次数照常累计 |
| 9 | 同名首领两个实例 | 各自独立计数（建议） |
| 10 | 从原生来源切到独立配置 | 计数不丢/不串（见 §4.7 迁移） |

### 4.2 数据模型

#### 4.2.1 上限值：跟随现有设置链路（Plan + per-user 副本）

- 新原生键：`AutoBossTotalRunCountLimit`（int，≥0，0=不限）；
- 右栏 schema 增加字段，`masterKey: AutoBossSpecifyRunCount, masterValue: true`（与原生“开关开启才显示”一致）；
- 进入 `RIGHTBAR_TO_PLAN` → Plan 键 `totalRunCountLimit`；
- 进入 `_ONE_DRAGON_SETTING_KEYS`（per-user 副本 + 原生来源覆写）；
- 内置模板补默认 `0`；
- `BUILTIN_STEP_SETTING_KEYS` 补 `totalRunCountLimit`（否则 `validate_step_settings` 会丢）。

#### 4.2.2 已累计计数：MAS 自有状态（不要写回 BGI 语义字段）

推荐放在账号配置的隐藏字段：

```python
# config.py 顶部：from auto_mas_core.host.config_types import JsonDictString
class OneDragonFields(ConfigGroup):
    BossClaimCounts: Annotated[JsonDictString, ui(visibility=UiVisibility.HIDE)] = Field(
        default_factory=lambda: "{}",
        description="首领讨伐累计成功领奖次数：JSON 对象，键为执行层步骤 uid（原生路径为 \"native\"）",
    )
```

理由：

- 执行层路径根本不经过 BGI 的 `AutoBossCompletedRunCount`，BGI 不会替 MAS 累计；
- 槽位文件每次运行重建/删除，写进去的计数会被丢；
- 原生来源 + 覆写结束时 MAS 会还原整份配置（`AutoProxy.py:936-960`），BGI 运行期写入的计数会被还原或触发
  “外部修改保护”，两种都不干净；
- 放在账号配置里与 `Data.PeriodTaskRecords` 等“MAS 运行态”同层，切配置来源/换一条龙配置都不丢。

键的选择：**执行层步骤 uid**（`masLog("MAS_STEP_BEGIN: <uid> ...")` 已带 uid）。
比步骤名稳：删掉首实例后基名会转移，uid 不会。

> 备选：放进 per-user 一条龙副本的 `MasBossClaimCounts`。不推荐——会随一条龙副本被复制/归档/还原，
> 且容易和 BGI 字段混在一起。

### 4.3 运行时算法

#### 4.3.1 运行前：算剩余额度并改写本轮参数

时机：`AutoProxy.prepare_account` 里 `build_combat_steps` 之后、`_build_exec_plan_steps()` 之前
（`AutoProxy.py:601-678`）。

对每个“自动首领讨伐”步骤：

```text
if not specifyRunCount:                 # 树脂耗尽模式：不参与（同原生）
    continue
limit = int(settings.totalRunCountLimit or 0)
if limit <= 0:
    continue
done = counts.get(step.uid, 0)
remaining = max(0, limit - done)
if remaining <= 0:
    settings["bossClaimLimitReached"] = True   # main.js 打跳过标记
    continue
settings["runCount"] = max(1, min(int(settings.runCount or 1), remaining))
settings["bossClaimLimitRemaining"] = remaining  # 仅日志/诊断
settings["rewardRecognitionEnabled"] = True       # 计数前提（若未开）
```

注意：

- 必须**只改运行期副本**（`exec_plan_steps` / 槽位写入），不改 per-user 副本里的用户原值；
- 重试路径要在**每次尝试前**重算（原生一条龙的重试循环 `AutoProxy.py:1135-1237`），否则第二次尝试会用旧额度越界；
- 上限 = 0 或非指定模式时**完全不介入**，保证存量行为不变。

#### 4.3.2 跳过语义

- 执行层：main.js 在 `MAS_STEP_BEGIN` 之前判断 `s.bossClaimLimitReached`，打
  `MAS_STEP_SKIP_LIMIT: <uid> 自动首领讨伐 已达累计上限`，返回 `"skipped"`；
  `one_dragon_report.parse_execution_layer_report` 新增该标记。两种口径：
  - MVP：与 `MAS_STEP_SKIP_WEEKDAY` 同口径（不进分步表，只留调度日志），改动最小；
  - 增强：作为一行 `ok=True` 的步骤进分步表并带 `issue`（“已达累计上限”），用户能看到“为什么没跑”。
    建议 P2 再做，避免 P0 动报告结构。
- 原生槽位/原生覆写路径：把「自动首领讨伐」加入 `_exclude`（`AutoProxy.py:737-747` 已有该机制），
  并从 `TaskEnabledList` 去掉；同时推一条调度日志「累计已达上限，本次跳过」；
- 通知：在 `final_task` 的结果文案里带一句“首领讨伐已达累计上限，已跳过”，避免用户以为任务没跑。

#### 4.3.3 运行后：数“成功领奖”并累加

执行层（主路径）：

1. `_run_execution_layer` 结束时（`AutoProxy.py:1521-1538`，`monitor.stop()` 之后）拿到 `exec_log.content`；
2. 用新增的纯函数扫描日志：
   - 只在 `MAS_STEP_BEGIN` → `MAS_STEP_DONE/FAIL/RESIN_END` 区间内计数；
   - 命中 `<来源>：本轮奖励识别结果`（含“为空”）的行 = 一次成功领奖；
   - 按 BEGIN 的 uid 归集；
3. 只对“本次开了累计上限”的步骤累加（同原生的回调挂载条件）；
4. `counts[uid] += n`，`await cur_user_config.commit()`，并推调度日志
   `首领讨伐累计成功领奖 +n（uid，当前 total/limit）`。

原生槽位 / 原生覆写（可选 P1，更精确）：

- 运行前把 `AutoBossTotalRunCountLimit` 和 `AutoBossCompletedRunCount`（MAS 值）写进槽位/原生配置，
  让 BGI 自己截断、计数、跳过；
- 运行后（删除槽位/还原配置之前）读回 `AutoBossCompletedRunCount`，覆盖写回 MAS 状态；
- 原生覆写路径要先把这个易变字段并入 `_native_one_dragon_written` 再比对，否则会被判成“外部修改”而不还原
  （`AutoProxy.py:936-960`）。

> 两条路径的计数**只能二选一**，绝不能“BGI 数一遍 + MAS 再数一遍”。

#### 4.3.4 计数算法与精度

日志契约（`AutoBossTask.cs`）：

- 每次成功领奖：`自动首领讨伐：本轮奖励识别结果 <物品> x<数量>, ...`
  或 `自动首领讨伐：本轮奖励识别结果为空`（`1374-1376`）；
- 每轮开始：`自动首领讨伐：开始第 N 次讨伐 <Boss>`（`170`）；
- 提前结束：`原粹树脂不足或补充失败，结束任务` / `原粹树脂不足或无法领取奖励，结束任务`（`175`/`195`）。

推荐口径：

1. **主**：数 `本轮奖励识别结果` 行（每次成功领奖恰好一行，且包含空结果）；
2. **兜底**：若主口径为 0 但存在 `开始第` 行，用
   `max(开始第 N) - (最后一次开始之后出现“树脂不足/无法领取”结束行 ? 1 : 0)`；
3. 两种口径都拿不到（无识别、日志截断、进程被杀）→ 按 0 计，并打告警日志。

精度边界（需在 help/文档里写清）：

- 奖励识别关掉 / 结果页识别失败时，主口径会少计（可通过“上限开启时强制开启识别”规避大部分）；
- 步骤在领奖后、下一轮前异常退出：主口径仍能数到已领的这一次；
- 彻底崩溃导致日志未落盘：本次可能漏计，属“软上限”。

执行层已默认 `IfSendDropStatistics=True` 强制开启识别（`AutoProxy.py:642-656`），
新功能再补一条“上限开启时强制识别”，两者不冲突。

### 4.4 UI 方案

在 `自动首领讨伐 → 次数与树脂` 增加（顺序对齐原生）：

1. `AutoBossTotalRunCountLimit`（number，min 0）：
   - 文案「累计成功领奖次数上限」；
   - help「0 = 不限制；仅在开启「指定讨伐次数」时生效，按成功领取奖励次数累计」；
   - `masterKey: AutoBossSpecifyRunCount, masterValue: true`。
2. 只读计数行（建议做成独立小组件，不塞进通用 `DragonSettingField`）：
   - 文案「当前已累计成功领奖 **N** 次；累计上限为 0 时不限制」；
   - 右侧「清空累计」按钮（`ConfirmActionButton` 二次确认）；
   - 只在“指定讨伐次数”开启时显示（与原生 `Visibility` 一致）；
   - 需要按 `instance` 读取当前计数（新增 GET 接口）。
3. i18n：`src/bettergi_adapter/i18n/{zh-CN,en-US,ja-JP}.json` 补
   `setting.累计成功领奖次数上限`、`setting.当前已累计成功领奖`、`setting.清空累计` 及 help 文案。

> 不建议把“只读计数 + 按钮”硬塞成 `type: 'text'`：会被当成可编辑并参与 autosave，
> 还可能把只读值写回设置。独立小组件或新增 `type: 'counter'` 更安全（见 §4.6）。

### 4.5 接口

新增两个小接口（`api.py` + `api_service.py`）：

```
GET  /bettergi/one-dragon/boss-claim-count?scriptId&userId&groupName
     → { code, status, message, data: { count, limit } }
POST /bettergi/one-dragon/boss-claim-count/reset
     body { scriptId, userId, groupName }
     → OutBase
```

- `groupName` 是右栏当前实例名（`自动首领讨伐` / `自动首领讨伐-3`）；
- 后端用 `parse_one_dragon_plan` 把实例名解析成 uid；找不到步骤时 `count=0`，reset 幂等返回成功；
- 原生来源（不覆写）模式下这两个接口不适用（面板字段也不应生效），直接返回 0（或按 BGI 配置只读展示，见 P2）。

### 4.6 文件改动清单

| 文件 | 改动 | 目的 |
| --- | --- | --- |
| `src/bettergi_adapter/config.py` | `OneDragonFields` 增 `BossClaimCounts`（隐藏，JsonDictString） | MAS 自有计数 |
| `src/bettergi_adapter/resources/OneDragon/默认配置.json` | 增 `"AutoBossTotalRunCountLimit": 0` | 模板默认 |
| `src/bettergi_adapter/tools/one_dragon.py` | `_ONE_DRAGON_SETTING_KEYS` 增 `AutoBossTotalRunCountLimit` | 右栏读写/物化 |
| `src/bettergi_adapter/tools/one_dragon_plan.py` | `RIGHTBAR_TO_PLAN["自动首领讨伐"]` 增 `AutoBossTotalRunCountLimit → totalRunCountLimit`；`BUILTIN_STEP_SETTING_KEYS` 增 `totalRunCountLimit` | 进 Plan、校验不丢 |
| `frontend/src/shared/groupSettingsSchema.ts` | 增上限字段；计数行（独立组件或新 type） | 右栏 UI |
| `frontend/src/features/user/GroupSettingsPane.vue` | 首领组渲染计数行 + 清空 | 交互 |
| `frontend/src/features/user/{SettingInput,SettingsField}.vue` | 若采用 `type:'counter'` 则补分支（否则不改） | 只读渲染 |
| `frontend/src/features/user/useGroupSettings.ts` | 计数读取/重置调用（或放 Pane 内） | 状态 |
| `src/bettergi_adapter/api.py` / `api_service.py` | 计数 GET/reset 接口 | 前后端契约 |
| `src/bettergi_adapter/resources/MASOneDragon/main.js` | 读 `bossClaimLimitReached` 跳过；`runCount` 已由后端截断；树脂开关防御性清零 | 执行层 |
| `src/bettergi_adapter/tools/one_dragon_report.py` | 支持 `MAS_STEP_SKIP_LIMIT` | 报告 |
| `src/bettergi_adapter/tools/boss_claim.py`（新增） | 日志计数纯函数 | 可单测 |
| `src/bettergi_adapter/AutoProxy.py` | 运行前算额度/改写、运行后计数落库、原生路径 seed/readback | 运行时 |
| `src/bettergi_adapter/i18n/*.json` | 新词条 | 文案 |
| `docs/frontend-ui-gap-analysis.md` | 修正“首领 7+5 字段覆盖完整”的旧结论 | 文档一致性 |
| `docs/manual-acceptance.md` | 补验收项 | 验收 |
| `tests/` | 新增单测/JS 测试 | 回归 |

### 4.7 兼容与迁移

1. **存量账号**：`AutoBossTotalRunCountLimit` 缺失 → 按 0 处理；`BossClaimCounts` 缺失 → `{}`。无需迁移脚本。
2. **原生来源 + 不覆写**：MAS 不写配置，面板字段不应声称生效。建议：该模式下禁用/隐藏上限与清空，
   或显示“由 BetterGI 自身配置管理”。（若要做，只能只读展示 BGI 的 `AutoBossCompletedRunCount`，见 P2。）
3. **从原生来源切到独立配置**：如果用户此前在 BGI 里已有 `AutoBossCompletedRunCount`，首次启用 MAS 上限时
   可做一次性导入（读 BGI 配置 → 写入 MAS 计数），否则会从 0 重新累计。建议 P1 做，并在导入时打日志。
4. **多实例**：按 uid 计数，互不影响；删除实例留下孤儿键，可在保存队列时做一次 GC（非必须）。
5. **改首领/改配置**：计数不自动清零（同原生），面板提供「清空累计」。
6. **并发**：现有约束是同一脚本同一时刻至多一个 BGI 任务（`one_dragon.py:1825-1827`），计数读写无需额外锁。

### 4.8 测试计划

单元测试（Python）：

- `count_boss_claims(log)`：
  - 3 条识别行 → 3；
  - 识别行 + “为空” → 计数包含空结果；
  - 有 `开始第` 无识别 + 结束行 → 兜底 `N-1`；
  - 日志带 `MAS_STEP_BEGIN/DONE` 两个步骤 → 按 uid 分开；
  - 中英文标点/引号/带 logger 前缀 → 仍能命中。
- 额度计算：`limit=0`、`remaining=0`、`runCount > remaining`、`specify=false`、重试重算。
- `RIGHTBAR_TO_PLAN`/`validate_step_settings` 保留 0 值。

JS 测试（`tests/one_dragon.test.mjs`）：

- `bossClaimLimitReached=true` → 不打 `MAS_STEP_BEGIN`，打 `MAS_STEP_SKIP_LIMIT`，不调用 `runAutoBossTask`；
- 正常路径仍设置 `runCount`/`specifyRunCount`；
- 树脂开关防御：`specifyRunCount=false` 时 Param 上两个树脂开关为 false。

接口测试：

- GET 返回 0/已累计；POST reset 后 GET 为 0；非法 uid/用户 400。

手工验收（补进 `docs/manual-acceptance.md`）：

- 上限 5、讨伐次数 3：第一天累计 3；第二天只跑 2；第三天跳过；清空后可再跑；
- 树脂耗尽模式：上限字段禁用，行为不变；
- 切配置来源/重登后计数不丢。

### 4.9 分阶段落地

| 阶段 | 范围 | 估算 |
| --- | --- | --- |
| **P0** | 状态字段 + 右栏上限/计数/清空 + 执行层截断/跳过/日志计数 + 单测 | 1.5～2 人日 |
| **P1** | 原生槽位路径（seed BGI 字段 + 读回）、原生覆写路径、原生计数一次性导入、报告/通知文案 | 1～1.5 人日 |
| **P2** | 原生来源不覆写的只读联动、`MAS_STEP_SKIP_LIMIT` 进分步表、孤儿键 GC、文档收尾 | 0.5～1 人日 |

P0 已覆盖默认运行方式（`UseExecutionLayer=True`），建议先合 P0 验证真实日志计数，再决定 P1 是否改用
BGI 字段读数（两条路线不要同时启用）。

> **范围调整（2026-12-12）**：前端在队列包含战斗组时会把 `OneDragon.UseExecutionLayer` 强制写为
> `true`（`frontend/src/features/user/useDragonQueue.ts:217`），因此正常 UI 下不会出现「非执行层槽位跑首领」。
> P1 的 seed/readback 只对“手工改配置”的极少数场景有意义，暂不实施；P2 的 `MAS_STEP_SKIP_LIMIT`
> 进分步表已随 P0 一并完成（通知显示「⏭ 跳过: 自动首领讨伐（已达累计成功领奖上限）」）。

### 4.10 备选方案与取舍

| 方案 | 优点 | 缺点 | 结论 |
| --- | --- | --- | --- |
| 日志数“奖励识别结果” | 不改上游、执行层现成日志、可单测 | 依赖上游文案/识别开关；崩溃可能漏计 | **推荐（执行层）** |
| MAS 每轮 `runCount=1` 循环调用 | 次数天然精确 | 每轮重新 Prepare/回主界面/切队，重复寻路，慢且改变原生“就近重定位”行为 | 不推荐 |
| 直接写 BGI `TotalRunCountLimit` 让 BGI 数 | 精确、零日志依赖 | 执行层不经过 `OneDragonTaskItem`；槽位被删；原生覆写还原冲突 | 仅用于非执行层路径（P1） |
| 让上游 BGI 暴露 `RewardClaimedCallback` 给 JS | 最干净 | 需改上游 + 等版本；MAS 不能假设用户版本 | 可作为上游建议 |
| 按天限制（每天 N 次）而非累计 | 符合部分用户直觉 | 与原生语义不同、需要额外日期状态 | 不做，保持与原生一致 |

---

## 5. 顺带发现的缺陷：树脂开关残留

### 5.1 现象

1. 用户在「指定讨伐次数」下打开「原粹不足时使用须臾树脂」；
2. 再切回「刷取至原粹树脂耗尽」；
3. 右栏两个树脂开关变灰（`masterKey` 禁用），但**存储值仍是 `true`**（`useGroupSettings` 提交整份快照，
   见 `useGroupSettings.ts:157-189`）；
4. 运行时 main.js 无条件写入 `useTransientResin=true`（`main.js:450-451`）；
5. `AutoBossTask.Validate()`（`AutoBossTask.cs:966-969`）抛
   「只有指定讨伐次数模式才能开启须臾树脂或脆弱树脂补充」→ 整个首领步骤失败。

原生不会踩到：`OnAutoBossSpecifyRunCountChanged` 在关闭时清零（`OneDragonFlowConfig.cs:94-103`）。

### 5.2 建议修复（可随本次功能一起做）

- 前端：切到“树脂耗尽”时用 `update(field, value, related)` 同时把两个树脂开关写 false；
- 后端兜底：`save_one_dragon_settings` / `write_user_one_dragon` 在 `AutoBossSpecifyRunCount=false` 时
  强制两个树脂键为 false（幂等、无副作用）；
- main.js 再加一层防御：`specifyRunCount !== true` 时不写两个树脂开关（或写 false），避免旧 Plan 残留。

---

## 6. 风险清单

| 风险 | 说明 | 缓解 |
| --- | --- | --- |
| 日志文案变更 | 上游改“本轮奖励识别结果”文案 → 计数归零 | 解析失败打告警 + 兜底 `开始第` 口径；上游契约变更时同步 |
| 计数漏记 | 崩溃/识别失败 → 少计，可能多领 1～2 次 | 强制识别；步骤结束即落库；文档说明“软上限” |
| 计数多记 | 兜底口径在“领奖后异常”场景可能多 1 | 主口径优先；兜底仅在该步无识别行时启用 |
| 双计数 | 同时启用 BGI 字段 + MAS 计数 | 明确“MAS 权威”，非执行层路径二选一；代码注释写死 |
| 原生覆写还原 | 易变字段触发“外部修改保护” | 还原前把 `CompletedRunCount` 并入比对基线；只取该字段 |
| 实例名迁移 | 删首实例导致基名转移 | 用 uid 作键；保留清空入口 |
| 原生来源不覆写 | 面板看起来能配但不生效 | UI 明确禁用/提示，或 P2 只读联动 |

---

## 7. 参考代码索引

原生：

- `BetterGenshinImpact/Core/Config/OneDragonFlowConfig.cs:65-135`
- `BetterGenshinImpact/Model/OneDragonTaskItem.cs:126-179`
- `BetterGenshinImpact/GameTask/AutoBoss/AutoBossParam.cs:56-100`
- `BetterGenshinImpact/GameTask/AutoBoss/AutoBossTask.cs:160-229,235-281,1330-1381`
- `BetterGenshinImpact/Core/Script/Dependence/Dispatcher.cs:343-352`
- `BetterGenshinImpact/View/Pages/OneDragonFlowPage.xaml:1280-1378`
- `BetterGenshinImpact/ViewModel/Pages/OneDragonFlowViewModel.cs:409-509`

MAS：

- `frontend/src/shared/groupSettingsSchema.ts:657-753`
- `frontend/src/features/user/useGroupSettings.ts:157-189`
- `src/bettergi_adapter/tools/one_dragon_plan.py:161-175,291-344,811-860`
- `src/bettergi_adapter/tools/one_dragon.py:2651-2721,2790-2814`
- `src/bettergi_adapter/resources/OneDragon/默认配置.json:39-49`
- `src/bettergi_adapter/resources/MASOneDragon/main.js:432-478,520-588`
- `src/bettergi_adapter/AutoProxy.py:601-678,709-795,936-960,1082-1237,1521-1589`
- `src/bettergi_adapter/tools/one_dragon_report.py:429-635`
- `src/bettergi_adapter/tools/drop_statistics.py:35-48`
- `src/bettergi_adapter/api_service.py:364-402`
- `docs/frontend-ui-gap-analysis.md:159`（“首领 7+5 字段覆盖完整”的结论需修正）
