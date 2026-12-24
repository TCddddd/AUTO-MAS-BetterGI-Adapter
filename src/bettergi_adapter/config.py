#   AUTO-MAS: A Multi-Script, Multi-Config Management and Automation Software
#   Copyright © 2025-2026 AUTO-MAS Team

#   This file is part of AUTO-MAS.

#   AUTO-MAS is free software: you can redistribute it and/or modify
#   it under the terms of the GNU Affero General Public License as
#   published by the Free Software Foundation, either version 3 of
#   the License, or (at your option) any later version.

#   AUTO-MAS is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty
#   of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See
#   the GNU Affero General Public License for more details.

#   You should have received a copy of the GNU Affero General Public License
#   along with AUTO-MAS. If not, see <https://www.gnu.org/licenses/>.

#   Contact: DLmaster_361@163.com


from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Literal, Self, cast

from auto_mas_core import (
    Plugin,
    ScriptEntry,
    TagItem,
    UserEntry,
    config_manager,
    ui_visibility,
)
from auto_mas_core.host.config import (
    ConfigCollection,
    ConfigGroup,
    FieldChangeEvent,
    UiVisibility,
    Virtual,
    collection,
    encrypted,
    legacy,
    tz,
    ui,
    virtual_field,
)
from auto_mas_core.host.config_types import (
    FilePath,
    FolderPath,
    JsonDictString,
    JsonListString,
    WindowsNameString,
)
from auto_mas_core.host.models_config_queue import Webhook
from auto_mas_core.host.models_config_shared import (
    none_as,
)
from auto_mas_core.host.utils import constants as _utils_constants
from auto_mas_core.services import run_in_worker
from pydantic import Field, model_validator

from .constants import (
    _BGI_LEGACY_SERVERS_TO_RESOURCE,
    _migrate_bgi_account_switch_default,
)


# 专项自行生成账号标签，不依赖宿主私有展示函数。
def _tag_last_status(status: object) -> str:
    """「上次」标签文案。存储值的默认是「未知」，但从没跑过的用户显示「未知」很怪，
    页面上写成「未运行」；其余状态（成功 / 失败 / 运行中）原样。"""

    text = str(status or "").strip()
    return "未运行" if text in ("", "未知") else text


def _tag_notes(config: Any) -> dict:
    """备注标签。"""
    notes = config.info.notes
    return {
        "text": (f"备注：{notes}" if len(notes) <= 20 else f"备注：{notes[:20]}..."),
        "color": "default",
    }


def _tag_remained_days(config: Any) -> dict:
    """剩余天数标签。"""
    remained_day = config.info.remained_day
    if remained_day == -1:
        tag_color = "default"
    elif remained_day == 0:
        tag_color = "red"
    elif remained_day <= 3:
        tag_color = "orange"
    elif remained_day <= 7:
        tag_color = "yellow"
    elif remained_day <= 30:
        tag_color = "blue"
    else:
        tag_color = "green"
    return {
        "text": (
            f"剩余天数：{remained_day}天" if remained_day >= 0 else "剩余天数：无期限"
        ),
        "color": tag_color,
    }


def _is_empty_webhook_collection(value: Any) -> bool:
    """判断旧版/宿主导出的空集合形状；不能只靠 dict 真值，空集合外层仍带键。"""
    return value in (None, [], {}, {"order": [], "data": {}})


class ShareableTaskFields(ConfigGroup):
    """一条龙任务字段中**可被 shared 账号共用**的部分。

    账号的 ``OneDragon`` 段与托管的 ``Shared`` 段共用本基类：字段、默认值与描述
    只写一份，避免共享/独立两套模型漂移。账号私有字段（``BossClaimCounts``）留在
    子类里，绝不进入共享配置。
    """

    advanced_strategies: Annotated[
        JsonListString,
        legacy(group="OneDragon", name="AdvancedStrategies"),
        legacy(group="Shared", name="AdvancedStrategies"),
    ] = Field(
        default_factory=lambda: "[]",
        description='队伍配置的高级战斗策略定义：JSON 数组字符串，元素为 {"name": str, "settings": {"general"|"domain"|"leyline"|"boss"|"stygian"|"custom": {AutoFight字段: 显式覆盖值}}}。第一项为受保护的「默认高级策略」；general 汇集五项共用或多项共用的 AutoFight 字段，仅向各自标注适用的任务投影；其余作用域只保留超出通用归并的任务专用字段，不再重复通用项；未出现的字段继承原任务/配置组设置。',
    )

    auto_boss_strategy_name: Annotated[
        str,
        legacy(group="OneDragon", name="AutoBossStrategyName"),
        legacy(group="Shared", name="AutoBossStrategyName"),
    ] = Field(
        default_factory=lambda: "",
        description="战斗策略（对应 BetterGI 一条龙的 AutoBossStrategyName，留空不覆盖） 默认「根据队伍自动选择」为 BetterGI 内置策略名",
    )

    auto_fight_defaults: Annotated[
        str,
        ui(visibility=UiVisibility.HIDE),
        legacy(group="OneDragon", name="AutoFightDefaults"),
        legacy(group="Shared", name="AutoFightDefaults"),
    ] = Field(
        default_factory=lambda: "{}",
        description="适配层共享战斗默认值（JSON 字符串，仅四个内置战斗专项使用；由「战斗策略高级」标签页读写，不属于原生配置）",
    )

    custom_groups: Annotated[
        JsonListString,
        legacy(group="OneDragon", name="CustomGroups"),
        legacy(group="Shared", name="CustomGroups"),
    ] = Field(
        default_factory=lambda: "[]",
        description='自定义配置组列表：JSON 数组字符串，元素为 {"name": str, "enabled": bool}',
    )

    daily_reward_party_name: Annotated[
        str,
        legacy(group="OneDragon", name="DailyRewardPartyName"),
        legacy(group="Shared", name="DailyRewardPartyName"),
    ] = Field(
        default_factory=lambda: "",
        description="领取奖励队伍（对应 BetterGI 一条龙的 DailyRewardPartyName，留空不覆盖）",
    )

    default_advanced_strategy: Annotated[
        str,
        legacy(group="OneDragon", name="DefaultAdvancedStrategy"),
        legacy(group="Shared", name="DefaultAdvancedStrategy"),
    ] = Field(
        default_factory=lambda: "默认高级策略",
        description="队伍配置默认项使用的固定高级策略名称，恒为「默认高级策略」；具体 AutoFight 覆盖项存于 AdvancedStrategies",
    )

    groups: Annotated[
        list[str],
        legacy(group="OneDragon", name="Groups"),
        legacy(group="Shared", name="Groups"),
    ] = Field(
        default_factory=lambda: [
            "领取邮件",
            "合成树脂",
            "自动幽境危战",
            "自动地脉花",
            "自动首领讨伐",
            "自动秘境",
            "领取尘歌壶奖励",
            "领取每日奖励",
        ],
        description="一条龙要执行的内置配置组（按组名，默认全部 8 组开启）",
    )

    if_use_custom_groups: Annotated[
        bool,
        legacy(group="OneDragon", name="IfUseCustomGroups"),
        legacy(group="Shared", name="IfUseCustomGroups"),
    ] = Field(
        default_factory=lambda: False,
        description="是否管理自定义配置组（总开关；OFF 时沿 BetterGI 原生设置，自定义组原样保留）",
    )

    if_use_teams: Annotated[
        bool,
        legacy(group="OneDragon", name="IfUseTeams"),
        legacy(group="Shared", name="IfUseTeams"),
    ] = Field(
        default_factory=lambda: False,
        description="「队伍配置」总开关（胶囊开关）：ON 时表格内队伍参与运行时「战斗场景」选队； OFF 时数据保留但不参与匹配（通用队伍 PartyName/AutoBossStrategyName 照旧生效）。",
    )

    party_name: Annotated[
        str,
        legacy(group="OneDragon", name="PartyName"),
        legacy(group="Shared", name="PartyName"),
    ] = Field(
        default_factory=lambda: "",
        description="战斗队伍（对应 BetterGI 一条龙的通用 PartyName，留空不覆盖）",
    )

    plan: Annotated[
        str, legacy(group="OneDragon", name="Plan"), legacy(group="Shared", name="Plan")
    ] = Field(
        default_factory=lambda: "",
        description="一条龙执行计划（Plan）JSON 字符串：{version, steps:[{uid,kind,name,enabled,settings}]}。 战斗 4 项（自动秘境/自动地脉花/自动幽境危战/自动首领讨伐）直连执行层时由本字段 承载其 per-任务参数；右栏对应设置仅写入本字段（不落原生一条龙配置）。",
    )

    queue: Annotated[
        JsonListString,
        legacy(group="OneDragon", name="Queue"),
        legacy(group="Shared", name="Queue"),
    ] = Field(
        default_factory=lambda: "[]",
        description='一条龙队列（可视化编排）：JSON 数组字符串，按执行顺序存储，元素为 {"kind": str, "name": str}（kind ∈ builtin/js/pathing/scriptgroup/custom， 内置组名命中时后端强制 builtin）。仅表达顺序与成员（含同名重复实例）， 行启停仍由 Groups / CustomGroups 承载；为空或非法时回退旧行为 （按副本 TaskOrder 相对顺序，不重排）。',
    )

    teams: Annotated[
        JsonListString,
        legacy(group="OneDragon", name="Teams"),
        legacy(group="Shared", name="Teams"),
    ] = Field(
        default_factory=lambda: "[]",
        description='队伍配置表：JSON 数组字符串，数组顺序即界面展示顺序（可拖拽重排），元素为 {"name": str,            # 队伍名称（游戏内队伍名） "strategy": str,        # 战斗策略名（留空 = 跟随通用策略 AutoBossStrategyName） "advancedStrategy": str, # 高级战斗策略名称，引用 AdvancedStrategies；留空或失效时回落「默认高级策略」 "scenes": {             # 战斗场景（可跨标签页任意叠加，空则本行不参与匹配） "domain": [{"region": str, "domain": str, "reward": str}],   # 秘境：地区/秘境名/奖励档 "leyline": [{"country": str, "type": str}],                  # 地脉花：地区/地脉类型 "boss": [{"region": str, "boss": str}]},                     # 首领讨伐：地区/首领名 "note": str,            # 备注 "enabled": bool}        # 启用状态 默认「通用队伍」固定首行不落本字段（名称/策略直绑 PartyName / AutoBossStrategyName，高级策略固定为 DefaultAdvancedStrategy）。 运行期由 team_resolver 按 L1 精确匹配 + 随机选取，写入 Plan 步骤的 masTeamOverride / masStrategyOverride（最高优先级，压过每周行与步骤级字段）；命中的队伍所选 AdvancedStrategies 再投影为战斗步骤/自定义配置组的 AutoFight 高级覆盖。',
    )

    use_execution_layer: Annotated[
        bool,
        legacy(group="OneDragon", name="UseExecutionLayer"),
        legacy(group="Shared", name="UseExecutionLayer"),
    ] = Field(
        default_factory=lambda: True,
        description="是否启用「直连执行层」：战斗 4 项由 MAS 自编排 Plan 驱动（按需求恒开，预留开关）。",
    )


class SharedTaskFields(ShareableTaskFields):
    """托管级共享配置（``shared`` 来源账号共用）。

    与账号的 ``OneDragon`` 段字段一致，唯一区别是没有 ``BossClaimCounts``
    （累计领奖次数按账号统计），并多一个 ``SeededAt`` 幂等标记。
    """

    seeded_at: Annotated[
        str, ui(visibility=UiVisibility.HIDE), legacy(group="Shared", name="SeededAt")
    ] = Field(
        default_factory=lambda: "",
        description="共享配置首次播种时间（ISO 字符串，空=尚未播种；仅用于幂等，不参与运行）",
    )


class BetterGIUserConfig(UserEntry):
    "BetterGI 账号配置（更好的原神）"

    async def update(self, other: Self, *, check_visibility: bool = True) -> None:
        """在一次提交内联动队列与计划；录制副本在提交成功后准备。"""
        if not check_visibility or "queue" not in other.one_dragon.model_fields_set:
            async with config_manager.transaction():
                await super().update(other, check_visibility=check_visibility)
            return

        from .api_service import normalize_user_queue, prepare_queue_recordings
        from .tools.one_dragon import write_keymouse_groups

        accounts = self.parent
        script = accounts.parent if accounts is not None else None
        if not isinstance(script, BetterGIConfig):
            raise ValueError("找不到账号所属托管")
        async with config_manager.transaction():
            fields = {
                name: other.one_dragon.__dict__[name]
                for name in other.one_dragon.model_fields_set
            }
            normalize_user_queue(self, fields)
            patch = other.model_copy(
                update={"one_dragon": type(other.one_dragon).model_validate(fields)}
            )
            await super().update(patch, check_visibility=check_visibility)
            root = script.info.root_path
            if root is not None:
                queue = self.one_dragon.queue

                async def prepare_recordings() -> None:
                    if self.deleted or self.one_dragon.queue != queue:
                        return
                    recordings = await run_in_worker(
                        partial(
                            prepare_queue_recordings,
                            root,
                            str(script.uid),
                            str(self.uid),
                            queue,
                        )
                    )
                    if recordings:
                        async with config_manager.execution_gate():
                            if (
                                not self.deleted
                                and self.one_dragon.queue == queue
                                and script.info.root_path == root
                            ):
                                await run_in_worker(
                                    partial(write_keymouse_groups, recordings)
                                )

                config_manager.on_commit(prepare_recordings)

    class DataFields(ConfigGroup):
        last_proxy_date: Annotated[
            datetime,
            tz(_utils_constants.UTC4),
            ui(format="date"),
            legacy(group="Data", name="LastProxyDate"),
        ] = Field(
            description="上次代理日期",
            default_factory=lambda: datetime(2000, 1, 1, tzinfo=_utils_constants.UTC4),
        )

        last_proxy_status: Annotated[
            Literal["未知", "成功", "失败", "维护中", "运行中"],
            legacy(group="Data", name="LastProxyStatus"),
        ] = Field(
            description="上次代理状态（未知/成功/失败）", default_factory=lambda: "未知"
        )

        proxy_times: Annotated[
            int, Field(ge=0, le=9999), legacy(group="Data", name="ProxyTimes")
        ] = Field(description="代理次数", default_factory=lambda: 0)

    data: DataFields = Field(default_factory=DataFields)

    @model_validator(mode="before")
    @classmethod
    def _prepare_input(cls, value):
        """旧版同时保存了基类默认值和专项设置，读取专项实际使用的值。"""
        if isinstance(value, dict):
            value = dict(value)
            # 公测宿主曾把旧版 Webhook 直接写进 Notify_CustomWebhooks，同时基类已声明
            # 默认空的 custom_webhooks。只在「旧集合有实际项、新集合是空壳」时移掉空壳，
            # 让标准 legacy 迁移接管旧项；新集合已有内容时始终优先，不能翻转别名顺序。
            if (
                "Notify_CustomWebhooks" in value
                and "custom_webhooks" in value
                and not _is_empty_webhook_collection(value["Notify_CustomWebhooks"])
                and _is_empty_webhook_collection(value["custom_webhooks"])
            ):
                value.pop("custom_webhooks")
            if "Info" in value or "Notify" in value:
                if isinstance(value.get("Info"), dict) and isinstance(
                    value.get("info"), dict
                ):
                    metadata = dict(value["info"])
                    for old, current in (
                        ("Base", "mode"),
                        ("Mode", "mode"),
                        ("IfQuickConfig", "if_quick_config"),
                    ):
                        if old in value["Info"]:
                            metadata.pop(current, None)
                    value["info"] = metadata
                if "Notify" in value:
                    value.pop("notify", None)
        return super()._prepare_input(value)

    class InfoFields(UserEntry.Info):
        config_path: Virtual[str] = None
        name: Annotated[WindowsNameString, legacy(group="Info", name="Name")] = Field(
            default_factory=lambda: "新账号", description="账号名称"
        )
        notes: Annotated[
            str, legacy(group="Info", name="Notes"), ui(widget="textarea")
        ] = Field(default_factory=lambda: "无", description="备注")
        remained_day: Annotated[
            int,
            Field(ge=-1, le=9999),
            none_as(-1),
            legacy(group="Info", name="RemainedDay"),
        ] = Field(default_factory=lambda: -1, description="剩余天数")
        enabled: Annotated[bool, legacy(group="Info", name="Status")] = Field(
            default_factory=lambda: True, description="是否启用"
        )
        id: Annotated[str, encrypted(), legacy(group="Info", name="Id")] = Field(
            description="账号", default_factory=lambda: ""
        )
        password: Annotated[str, encrypted(), legacy(group="Info", name="Password")] = (
            Field(description="密码", default_factory=lambda: "")
        )
        if_script_after_task: Annotated[
            bool, legacy(group="Info", name="IfScriptAfterTask")
        ] = Field(default_factory=lambda: False, description="是否在任务后执行脚本")
        if_script_before_task: Annotated[
            bool, legacy(group="Info", name="IfScriptBeforeTask")
        ] = Field(default_factory=lambda: False, description="是否在任务前执行脚本")
        script_after_task: Annotated[
            FilePath, legacy(group="Info", name="ScriptAfterTask")
        ] = Field(default_factory=lambda: None, description="任务后脚本路径")
        script_before_task: Annotated[
            FilePath, legacy(group="Info", name="ScriptBeforeTask")
        ] = Field(default_factory=lambda: None, description="任务前脚本路径")
        mode: Annotated[
            Literal["shared", "independent", "native"],
            legacy(
                group="Info",
                name="Mode",
                convert=_utils_constants.normalize_base_source,
            ),
            ui(options=["shared", "independent", "native"]),
            legacy(group="Info", name="Base"),
        ] = Field(
            default_factory=lambda: "independent",
            description="base 来源（shared=托管级共享/independent=账号独立/native=原生）："
            "shared 时任务字段写在托管的 Shared 段、副本落在 data/{script}/Default，"
            "所有 shared 账号共用一份；independent 按账号独立；native 不读写 MAS 配置",
        )
        if_quick_config: Annotated[
            bool,
            ui(visibility=UiVisibility.HIDE),
            legacy(group="Info", name="IfQuickConfig"),
        ] = Field(
            default_factory=lambda: True,
            description="是否启用覆写常规配置（与配置来源独立，按账号保存）",
        )

    info: InfoFields = Field(default_factory=InfoFields)

    class NotifyFields(UserEntry.Notify):
        if_send_drop_statistics: Annotated[
            bool,
            legacy(group="Notify", name="IfSendDropStatistics"),
            ui(visibility=lambda entry: entry._notify_visibility()),
        ] = Field(
            default_factory=lambda: True,
            description="是否统计掉落（BGI「奖励识别」）：默认开启；开启后运行前强制打开奖励识别， 并把日志里的逐轮识别结果汇总进统计通知",
        )
        if_send_statistic: Annotated[
            bool,
            legacy(group="Notify", name="IfSendStatistic"),
            ui(visibility=lambda entry: entry._notify_visibility()),
        ] = Field(default_factory=lambda: False, description="是否发送账号统计信息")
        push_log_mode: Annotated[
            Literal["关闭", "逐条", "汇总"],
            legacy(group="Notify", name="PushLogMode"),
            ui(visibility=lambda entry: entry._notify_visibility()),
        ] = Field(
            default_factory=lambda: "汇总",
            description="任务报告节点详情的推送模式（一条龙/执行层分步表）： 关闭 = 不注入；逐条 = 逐条带回时间戳；汇总 = 按状态聚合",
        )
        error_screenshot_mode: Literal["关闭", "仅保存", "保存并推送"] = Field(
            default_factory=lambda: "仅保存",
            description="任务报错截图：关闭 = 不抓取；仅保存 = 仅保存到本地 debug/bgi-task-errors；"
            "保存并推送 = 保存后随最终代理结果通知附带截图（实际展示取决于渠道能力）。默认仅保存，不对外发送",
        )
        route_report_mode: Annotated[
            Literal["跟随通用", "无", "简洁", "详细"],
            ui(visibility=lambda entry: entry._notify_visibility()),
        ] = Field(
            default_factory=lambda: "跟随通用",
            description="大地图路线任务（锄大地）专用播报：跟随通用 = 保持现有通用分步表；"
            "无 = 两类报告都隐藏路线节点但保留真实成败；简洁 = 按材料类别汇总本次运行成功/尝试路线数；"
            "详细 = 逐条展示材料类别、路线、状态、耗时、原因",
        )

    notify: NotifyFields = Field(default_factory=NotifyFields)

    class OneDragonFields(ShareableTaskFields):
        """账号侧任务字段：共享字段 + 账号私有的累计领奖次数。"""

        boss_claim_counts: Annotated[
            JsonDictString,
            ui(visibility=UiVisibility.HIDE),
            legacy(group="OneDragon", name="BossClaimCounts"),
        ] = Field(
            default_factory=lambda: "{}",
            description='首领讨伐累计成功领奖次数：JSON 对象，键为执行层步骤 uid（原生路径为 "native"）；'
            "与 BGI 的 AutoBossCompletedRunCount 无关，由 MAS 维护",
        )

    one_dragon: OneDragonFields = Field(default_factory=OneDragonFields)

    class SwitchFields(ConfigGroup):
        game_path: Annotated[FilePath, legacy(group="Switch", name="GamePath")] = Field(
            default_factory=lambda: None,
            description="游戏客户端路径（账号级覆盖，可空）：官服/B服/国际服是三个互相隔离的客户端， B站账号只能登录B服客户端。留空 = 跟随 BetterGI 全局配置的游戏路径；填写后该账号运行时由 MAS 按此路径临时拉起游戏（不修改 BetterGI 配置），实现同托管 混服账号各用各的客户端",
        )

        resource: Annotated[
            Literal["官服", "B服", "亚服", "欧服", "美服", "港澳台服"],
            legacy(group="Switch", name="Resource"),
        ] = Field(
            default_factory=lambda: "官服",
            description="切换账号配置（BetterGI「切换账号多模式」脚本专项适配） 账号/密码复用 info.id / info.password（密码经 EncryptValidator 加密） 切换模式不再由账号配置，运行时按密码是否填写推断： 填密码 → 「账号+密码+OCR」，未填 → 「下拉列表」；B服 强制「B服切换另一个账号匹配+键鼠」。 游戏服务器（账号所在服务器：官服/B服/国际服各服务器）",
        )

        uid: Annotated[str, legacy(group="Switch", name="Uid")] = Field(
            default_factory=lambda: "",
            description="账号 UID（可不填，切换前识别一致将不执行切换动作；仅 BetterGI 脚本方式生效）",
        )

    switch: SwitchFields = Field(default_factory=SwitchFields)

    class TaskFields(ConfigGroup):
        one_dragon_config_name: Annotated[
            str, legacy(group="Task", name="OneDragonConfigName")
        ] = Field(
            default_factory=lambda: "",
            description="BetterGI「一条龙」配置名，对应脚本一条龙页面中已保存的配置名称",
        )

    task: TaskFields = Field(default_factory=TaskFields)
    custom_webhooks: Annotated[
        ConfigCollection[Webhook], legacy(group="", name="Notify_CustomWebhooks")
    ] = collection(Webhook)

    def getTags(self) -> list[dict[str, str]]:
        tags = []
        last_status = self.data.last_proxy_status
        tags.append(
            {
                "text": f"上次：{_tag_last_status(last_status)}",
                "color": "red" if last_status == "失败" else "green",
            }
        )
        if self.info.if_quick_config:
            from .tools.config_source import is_shared

            config_name = "MAS共享配置" if is_shared(self) else "MAS独立配置"
        else:
            config_name = self.task.one_dragon_config_name or "未设置"
        tags.append({"text": f"一条龙：{config_name}", "color": "orange"})
        tags.append(_tag_remained_days(self))
        tags.append(_tag_notes(self))
        return tags

    @classmethod
    def normalize_payload(cls, data):
        data = deepcopy(data)
        normalized_data = deepcopy(data) if isinstance(data, dict) else {}
        switch = normalized_data.get("Switch")
        if isinstance(switch, dict) and "Resource" not in switch:
            if switch.get("Modes") == "B服切换另一个账号匹配+键鼠":
                switch["Resource"] = "B服"
            elif switch.get("GlobalAccount"):
                server = switch.get("Servers")
                switch["Resource"] = (
                    _BGI_LEGACY_SERVERS_TO_RESOURCE.get(server, "亚服")
                    if isinstance(server, str)
                    else "亚服"
                )
            else:
                switch["Resource"] = "官服"
        normalized_data = cls._prepare_input(normalized_data)
        info = normalized_data.get("info")
        if isinstance(info, dict):
            base = info.get("mode")
            if base in ("shared", "independent", "native"):
                info["if_quick_config"] = base != "native"
        return normalized_data

    @virtual_field("info.tags")
    def compute_tags(self) -> list[TagItem]:
        try:
            return [TagItem(**item) for item in self.getTags()]
        except Exception as exc:
            return [TagItem(text=str(exc), color="red")]

    @virtual_field("info.config_path")
    def plugin_config_path(self):
        """账号编辑目录：shared 来源指向托管共享目录（``Default``），其余按账号分桶。"""
        from auto_mas_core import Config

        from .tools.config_source import DEFAULT_OWNER, is_shared

        users = self.parent
        script = users.parent if users is not None else None
        if not isinstance(script, BetterGIConfig):
            return ""
        owner = DEFAULT_OWNER if is_shared(self) else str(self.uid)
        return str(Config.data_path / str(script.uid) / owner)

    async def _activate_from_payload(self, payload, *, regenerate_uuids=False):
        await super()._activate_from_payload(
            type(self).normalize_payload(payload), regenerate_uuids=regenerate_uuids
        )

    @staticmethod
    async def apply_config_source(
        user: BetterGIUserConfig, event: FieldChangeEvent
    ) -> None:
        """来源切换时同步派生开关，并做「只补缺」的共享配置播种。

        - ``IfQuickConfig`` 由来源派生（native=关，shared/independent=开），保持旧语义；
        - 切到 shared：把本账号的任务字段与副本播种为托管共享配置（幂等，见
          ``tools.config_source.seed_shared_from_user``），否则用户切过去会像丢了配置；
        - 切回 independent：账号目录为空时从共享配置补一份，切回来接得上。

        播种失败只记日志，绝不阻断来源切换。
        """
        user.info.if_quick_config = event.value != "native"
        await user.commit()

        from .tools.config_source import (
            BASE_INDEPENDENT,
            BASE_SHARED,
            config_base,
            script_of,
            seed_account_from_shared,
            seed_shared_from_user,
        )

        script = script_of(user)
        if script is None:
            return
        base = config_base(user)
        if base == BASE_SHARED:
            await seed_shared_from_user(script, user)
        elif base == BASE_INDEPENDENT:
            await seed_account_from_shared(script, user)


BetterGIUserConfig.connect(
    BetterGIUserConfig.apply_config_source, phase="runtime", group="info", field="mode"
)


class BetterGIConfig(ScriptEntry):
    "BetterGI 配置（更好的原神，原生 GUI 原生来源 + 仅一条龙任务）"

    class UpdateFields(ConfigGroup):
        takeover_enabled: Annotated[
            bool, legacy(group="Update", name="TakeoverEnabled")
        ] = Field(
            default=False,
            description="运行前由 MAS 下载校验 BetterGI 官方安装包并静默更新，普通检查下载失败后沿用当前安装；运行期暂时屏蔽本体更新提示，结束恢复",
        )
        channel: Annotated[
            Literal["stable", "beta"], legacy(group="Update", name="Channel")
        ] = Field(default="stable", description="BetterGI 正式版或公测版（上游 alpha）")
        mirror_chyan_cdk: Annotated[
            str, encrypted(), legacy(group="Update", name="MirrorChyanCDK")
        ] = Field(
            default="",
            description="BetterGI Mirror 酱 CDK，留空使用全局 CDK，无 CDK 使用 GitHub",
        )

    updates: UpdateFields = Field(default_factory=UpdateFields)

    class GameFields(ConfigGroup):
        close_on_finish: Annotated[bool, legacy(group="Game", name="CloseOnFinish")] = (
            Field(default_factory=lambda: True, description="任务结束后关闭游戏")
        )

        controller: Annotated[
            Literal["电脑端-前台", "电脑端-云原神", "电脑端-桌面分身"],
            ui(visibility=UiVisibility.DISABLE),
            legacy(group="Game", name="Controller"),
        ] = Field(
            default_factory=lambda: "电脑端-前台",
            description="控制器（游戏控制方式：电脑端-前台 / 电脑端-云原神 / 电脑端-桌面分身） ⚠️ 预留字段：当前运行时不读取（BetterGI 自行管理游戏控制），云原神 / 桌面分身 尚未开发。为将来支持而保留占位并持久化，恒为默认「电脑端-前台」，勿被判定死代码误删。",
        )

        if_auto_update: Annotated[bool, legacy(group="Game", name="IfAutoUpdate")] = (
            Field(
                default_factory=lambda: False,
                description="是否在启动 BetterGI 前由 MAS 检查并接管原神客户端更新",
            )
        )

    game_options: GameFields = Field(default_factory=GameFields)

    class InfoFields(ScriptEntry.Info):
        name: Annotated[str, legacy(group="Info", name="Name")] = Field(
            description="托管名称", default_factory=lambda: "新 BetterGI 托管"
        )

        root_path: Annotated[FolderPath, legacy(group="Info", name="RootPath")] = Field(
            description="脚本根目录", default_factory=lambda: None
        )

    info: InfoFields = Field(default_factory=InfoFields)

    # 托管级共享配置（`info.mode = shared` 的账号共用）：一段任务字段 + 一份
    # `data/{script_id}/Default` 副本目录。它是数据载体，界面由账号页按来源投影渲染，
    # 不单独出编辑页；首次切换来源时由 apply_config_source 播种。
    shared: SharedTaskFields = Field(default_factory=SharedTaskFields)

    class RunFields(ConfigGroup):
        account_switch_method: Annotated[
            Literal["BGI", "MAS"], legacy(group="Run", name="AccountSwitchMethod")
        ] = Field(
            default_factory=lambda: "MAS",
            description="账号切换方式（托管级，参考 MaaEnd Run.account_switch_method）： BGI = BetterGI「切换账号多模式」脚本执行（国际服请改用此方式）；MAS = MAS 侧 前台 OCR 直接操控游戏切号（官服/B服，游戏由 MAS 托管启动），官服/B服推荐。 默认值双轨：新建托管取类默认 MAS；既有托管（配置无该键）由 load 迁移固化 旧默认 BGI（见 _migrate_bgi_account_switch_default），保持升级前行为。",
        )

        hard_time_limit: Annotated[
            int,
            Field(ge=1, le=9999),
            none_as(1),
            legacy(group="Run", name="HardTimeLimit"),
        ] = Field(
            default_factory=lambda: 120,
            description="单账号运行总时限（分钟），包含等待和全部重试",
        )

        proxy_times_limit: Annotated[
            int,
            Field(ge=0, le=9999),
            none_as(0),
            legacy(group="Run", name="ProxyTimesLimit"),
        ] = Field(description="每日代理次数限制", default_factory=lambda: 0)

        run_time_limit: Annotated[
            int,
            Field(ge=1, le=9999),
            none_as(1),
            legacy(group="Run", name="RunTimeLimit"),
        ] = Field(description="日志超时限制", default_factory=lambda: 10)

        run_times_limit: Annotated[
            int,
            Field(ge=1, le=9999),
            none_as(1),
            legacy(group="Run", name="RunTimesLimit"),
        ] = Field(description="重试次数限制", default_factory=lambda: 3)

        use_admin: Annotated[bool, legacy(group="Run", name="UseAdmin")] = Field(
            default_factory=lambda: True,
            description="以管理员身份运行 MAS 时 BetterGI 也以管理员权限启动（子进程继承令牌）；MAS 未提权时以普通权限启动，并在调度日志提示。"
            "不会单独用 runas 提权 BGI——提权后的 BGI 无法被 MAS 接管（OpenProcess 拒绝访问）或可靠终止。",
        )

        failure_replay_enabled: Annotated[
            bool, ui(span=8), legacy(group="Run", name="failure_replay_enabled")
        ] = Field(default=False, description="OBS 失败回放")

    run: RunFields = Field(default_factory=RunFields)

    @ui_visibility("run.failure_replay_enabled")
    def _failure_replay_visibility(self) -> UiVisibility:
        return (
            UiVisibility.SHOW
            if Plugin.services.get("obs.save_replay") is not None
            else UiVisibility.HIDE
        )

    users: ConfigCollection[BetterGIUserConfig] = collection(BetterGIUserConfig)

    @classmethod
    def normalize_payload(cls, data):
        """迁移原账号集合名称，保留 UID、顺序及字段。"""
        data, _ = _migrate_bgi_account_switch_default(data)
        if "UserData" in data:
            data["users"] = data.pop("UserData")
        if "UserData" in data.get("SubConfigsInfo", {}):
            data["SubConfigsInfo"]["users"] = data["SubConfigsInfo"].pop("UserData")
        return data

    async def _activate_from_payload(self, payload, *, regenerate_uuids=False):
        """在集合激活边界转换旧配置文档。"""
        await super()._activate_from_payload(
            type(self).normalize_payload(payload), regenerate_uuids=regenerate_uuids
        )

    @staticmethod
    def validate_root_path(_script: BetterGIConfig, event: FieldChangeEvent) -> None:
        """保留原编辑页对 BetterGI 安装目录的检查。"""
        path = cast(Path | None, event.value)
        if path is not None and not (path / "BetterGI.exe").is_file():
            raise ValueError("所选目录中没有 BetterGI.exe")


BetterGIConfig.connect(
    BetterGIConfig.validate_root_path, phase="runtime", group="info", field="root_path"
)
