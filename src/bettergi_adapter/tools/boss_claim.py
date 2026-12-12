#   AUTO-MAS: A Multi-Script, Multi-Config Management and Automation Software
#   Copyright © 2025-2026 AUTO-MAS Team
#
#   This file is part of AUTO-MAS.
#
#   AUTO-MAS is free software: you can redistribute it and/or modify
#   it under the terms of the GNU Affero General Public License as
#   published by the Free Software Foundation, either version 3 of the
#   License, or (at your option) any later version.
#
#   AUTO-MAS is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty
#   of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See
#   the GNU Affero General Public License for more details.
#
#   You should have received a copy of the GNU Affero General Public License
#   along with AUTO-MAS. If not, see <https://www.gnu.org/licenses/>.

"""首领讨伐「成功领奖次数」的日志解析与累计状态序列化。

执行层通过 ``dispatcher.runAutoBossTask`` 直连 BetterGI，绕过了原生
``OneDragonTaskItem`` 的累计计数逻辑（``AutoBossParam.RewardClaimedCallback`` 是
``internal``，JS 也拿不到），因此 MAS 只能从日志还原“成功领奖”次数。

日志契约（BGI ``AutoBossTask``，属上游对外契约，改文案时这里解析不到即为 0）：

- 每轮开始：``自动首领讨伐：开始第 N 次讨伐 <Boss>``
- 每次成功领奖：``自动首领讨伐：本轮奖励识别结果 <物品> x<数量>, ...``
  或 ``自动首领讨伐：本轮奖励识别结果为空``（识别到没有奖励时也会打一行）
- 本轮失败收尾：``自动首领讨伐：原粹树脂不足或补充失败，结束任务`` /
  ``自动首领讨伐：原粹树脂不足或无法领取奖励，结束任务``

主口径数「本轮奖励识别结果」行（每次成功领奖恰好一行）；日志里没有识别行时，
退化为「开始第 N 次讨伐」的最大 N，并在最后一次开始后出现失败收尾时减一。
"""

from __future__ import annotations

import json
import re
from typing import Any

# MAS 执行层步骤标记（与 resources/MASOneDragon/main.js 一致）
_STEP_BEGIN = re.compile(r"^MAS_STEP_BEGIN:\s*(\S+)\s+(.+?)\s*$")
_STEP_END = re.compile(r"^MAS_STEP_(?:DONE|FAIL|RESIN_END):\s*(\S+)\s+(.+?)\s*$")

# 首领日志来源名允许带引号（实测旧版 BGI 会输出 "自动首领讨伐"：...）：
# 冒号前允许最多 3 个非冒号字符，覆盖引号/空格等包裹，不再逐个转义引号。
_SOURCE = r"自动首领讨伐[^：:\n]{0,3}[：:]"
_CLAIM_LINE = re.compile(_SOURCE + r"\s*本轮奖励识别结果")
_START_LINE = re.compile(_SOURCE + r"\s*开始第\s*(\d+)\s*次讨伐")
_FAIL_END_LINE = re.compile(
    _SOURCE + r"\s*原粹树脂不足(?:或补充失败|或无法领取奖励)[，,]?\s*结束任务"
)

# 原生一条龙阶段没有 MAS 步骤标记，统一落到这个键（P0 不消费，仅留作扩展）
NATIVE_KEY = "native"


def _is_boss_task_name(name: str) -> bool:
    """是否是首领讨伐执行层步骤名（基名或 ``基名-后缀``）。"""

    return name == "自动首领讨伐" or name.startswith("自动首领讨伐-")


def _count_block(lines: list[str]) -> int:
    """数一段日志里的成功领奖次数（主口径 + 兜底口径）。"""

    recognition = sum(1 for line in lines if _CLAIM_LINE.search(line))
    if recognition > 0:
        return recognition

    starts: list[int] = []
    last_start_index = -1
    for index, line in enumerate(lines):
        matched = _START_LINE.search(line)
        if matched is None:
            continue
        starts.append(int(matched.group(1)))
        last_start_index = index
    if not starts:
        return 0

    failed_after_last_start = any(
        _FAIL_END_LINE.search(line) for line in lines[last_start_index + 1 :]
    )
    return max(0, max(starts) - (1 if failed_after_last_start else 0))


def collect_boss_claims(log: str) -> dict[str, int]:
    """从执行层/一条龙日志里还原每个首领步骤的成功领奖次数。

    Args:
        log: 原始日志文本（可含时间戳、logger 前缀与多相日志）。

    Returns:
        ``{步骤 uid: 成功领奖次数}``。落在 MAS 步骤区间外的首领日志归到
        ``NATIVE_KEY``；计数为 0 的键不返回。
    """

    counts: dict[str, int] = {}
    block_key: str | None = None
    block_lines: list[str] = []
    native_lines: list[str] = []
    in_step = False

    def flush() -> None:
        nonlocal block_key, block_lines
        if block_key is not None:
            value = _count_block(block_lines)
            if value > 0:
                counts[block_key] = counts.get(block_key, 0) + value
        block_key = None
        block_lines = []

    for raw in log.splitlines():
        line = raw.strip()
        if not line:
            continue

        begin = _STEP_BEGIN.match(line)
        if begin is not None:
            flush()
            in_step = True
            uid, name = begin.group(1), begin.group(2)
            block_key = uid if _is_boss_task_name(name) else None
            continue

        if _STEP_END.match(line) is not None:
            flush()
            in_step = False
            continue

        if block_key is not None:
            block_lines.append(line)
        elif not in_step and (
            _CLAIM_LINE.search(line)
            or _START_LINE.search(line)
            or _FAIL_END_LINE.search(line)
        ):
            native_lines.append(line)

    flush()
    native_value = _count_block(native_lines)
    if native_value > 0:
        counts[NATIVE_KEY] = native_value
    return counts


def decode_claim_counts(raw: Any) -> dict[str, int]:
    """把 ``OneDragon.BossClaimCounts`` 的 JSON 字符串解码为 ``{键: 次数}``。

    非法 JSON、非对象、非正整数一律忽略，保证坏数据不会让任务起不来。
    """

    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    counts: dict[str, int] = {}
    for key, value in data.items():
        key = str(key).strip()
        if not key:
            continue
        try:
            count = int(value)
        except (TypeError, ValueError):
            continue
        if count > 0:
            counts[key] = count
    return counts


def encode_claim_counts(counts: dict[str, int]) -> str:
    """把 ``{键: 次数}`` 序列化为稳定 JSON（丢 0 值、按键入排序）。"""

    clean = {
        str(key): int(value)
        for key, value in (counts or {}).items()
        if str(key).strip() and int(value) > 0
    }
    return json.dumps(clean, ensure_ascii=False, sort_keys=True)
