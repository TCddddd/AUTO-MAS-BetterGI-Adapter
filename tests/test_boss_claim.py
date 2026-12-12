"""首领讨伐「成功领奖次数」：日志还原、状态序列化与运行期截断/跳过。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

from bettergi_adapter.AutoProxy import AutoProxyTask
from bettergi_adapter.tools import boss_claim


def test_collect_claims_counts_recognition_lines():
    log = """
MAS_STEP_BEGIN: uid1 自动首领讨伐
"自动首领讨伐"：开始第 1 次讨伐 急冻树
"自动首领讨伐"：本轮奖励识别结果 "摩拉 x800, 冒险家的经验 x2"
MAS_STEP_DONE: uid1 自动首领讨伐
MAS_STEP_BEGIN: uid2 自动首领讨伐-3
自动首领讨伐：开始第 1 次讨伐 无相之雷
自动首领讨伐：本轮奖励识别结果为空
MAS_STEP_DONE: uid2 自动首领讨伐-3
"""
    assert boss_claim.collect_boss_claims(log) == {"uid1": 1, "uid2": 1}


def test_collect_claims_falls_back_to_round_starts():
    ok_log = """
MAS_STEP_BEGIN: u 自动首领讨伐
自动首领讨伐：开始第 1 次讨伐 X
自动首领讨伐：开始第 2 次讨伐 X
MAS_STEP_DONE: u 自动首领讨伐
"""
    failed_log = """
MAS_STEP_BEGIN: u 自动首领讨伐
自动首领讨伐：开始第 1 次讨伐 X
自动首领讨伐：原粹树脂不足或无法领取奖励，结束任务
MAS_STEP_FAIL: u 自动首领讨伐
"""
    assert boss_claim.collect_boss_claims(ok_log) == {"u": 2}
    assert boss_claim.collect_boss_claims(failed_log) == {}


def test_collect_claims_ignores_non_boss_steps_and_buckets_native():
    log = """
MAS_STEP_BEGIN: domain 自动秘境
自动首领讨伐：本轮奖励识别结果 "摩拉 x800"
MAS_STEP_DONE: domain 自动秘境
自动首领讨伐：开始第 1 次讨伐 X
自动首领讨伐：本轮奖励识别结果 "摩拉 x800"
"""
    assert boss_claim.collect_boss_claims(log) == {"native": 1}


def test_claim_counts_roundtrip_and_bad_json():
    encoded = boss_claim.encode_claim_counts({"b": 2, "a": 1, "zero": 0})
    assert encoded == '{"a": 1, "b": 2}'
    assert boss_claim.decode_claim_counts(encoded) == {"a": 1, "b": 2}
    assert boss_claim.decode_claim_counts("not-json") == {}
    assert boss_claim.decode_claim_counts("[1, 2]") == {}
    assert boss_claim.decode_claim_counts('{"a": "x", "b": -1}') == {}


async def test_apply_boss_claim_limits_truncates_and_skips():
    worker = object.__new__(AutoProxyTask)
    worker.use_execution_layer = True
    worker._boss_claim_limited_uids = set()
    worker._boss_limit_skipped = []
    worker._boss_claim_counts = {}
    worker._push_dispatch_log = AsyncMock()
    worker.plan_combat_steps = [
        {
            "uid": "u1",
            "name": "自动首领讨伐",
            "settings": {
                "specifyRunCount": True,
                "runCount": 3,
                "totalRunCountLimit": 5,
            },
        },
        {
            "uid": "u2",
            "name": "自动首领讨伐-2",
            "settings": {
                "specifyRunCount": True,
                "runCount": 1,
                "totalRunCountLimit": 2,
            },
        },
        {
            "uid": "u3",
            "name": "自动首领讨伐-3",
            "settings": {
                "specifyRunCount": False,
                "runCount": 3,
                "totalRunCountLimit": 5,
            },
        },
    ]
    worker.cur_user_config = SimpleNamespace(
        OneDragon=SimpleNamespace(BossClaimCounts='{"u1": 3, "u2": 2, "u3": 0}')
    )

    await worker._apply_boss_claim_limits()

    u1, u2, u3 = worker.plan_combat_steps
    assert u1["settings"]["runCount"] == 2
    assert u1["settings"]["rewardRecognitionEnabled"] is True
    assert u1["settings"]["bossClaimLimitRemaining"] == 2
    assert u2["settings"]["bossClaimLimitReached"] is True
    assert worker._boss_limit_skipped == ["自动首领讨伐-2"]
    # 树脂耗尽模式不参与累计上限
    assert "bossClaimLimitReached" not in u3["settings"]
    assert "totalRunCountLimit" in u3["settings"]
    assert worker._boss_claim_limited_uids == {"u1"}


async def test_apply_boss_claim_limits_warns_without_execution_layer():
    worker = object.__new__(AutoProxyTask)
    worker.use_execution_layer = False
    worker._boss_claim_limited_uids = set()
    worker._boss_limit_skipped = []
    worker._boss_claim_counts = {}
    worker._push_dispatch_log = AsyncMock()
    worker.cur_user_config = SimpleNamespace(
        OneDragon=SimpleNamespace(BossClaimCounts="{}")
    )
    worker.plan_combat_steps = [
        {
            "uid": "u1",
            "name": "自动首领讨伐",
            "settings": {"specifyRunCount": True, "totalRunCountLimit": 5},
        }
    ]

    await worker._apply_boss_claim_limits()

    assert worker._boss_claim_limited_uids == set()
    worker._push_dispatch_log.assert_awaited_once()


def test_skip_limit_marker_is_reported_as_skipped():
    from bettergi_adapter.tools.one_dragon_report import parse_execution_layer_report
    from bettergi_adapter.tools.push_log import steps_to_push_log

    log = "MAS_STEP_SKIP_LIMIT: uid 自动首领讨伐 已达累计成功领奖上限\nMAS_PLAN_DONE\n"
    steps = parse_execution_layer_report(log)
    assert steps is not None and len(steps) == 1
    step = steps[0]
    assert step["task"] == "自动首领讨伐"
    assert step["ok"] is True
    assert step.get("skipped") is True
    assert "上限" in step["issue_text"]
    assert steps_to_push_log(steps)[0][1] == (
        "⏭ 跳过: 自动首领讨伐（已达累计成功领奖上限）"
    )


async def test_record_boss_claims_increments_once():
    worker = object.__new__(AutoProxyTask)
    worker._boss_claims_recorded = False
    worker._boss_claim_limited_uids = {"u1"}
    worker._boss_claim_counts = {"u1": 3}
    worker._push_dispatch_log = AsyncMock()
    worker.cur_user_config = SimpleNamespace(
        OneDragon=SimpleNamespace(BossClaimCounts='{"u1": 3}'),
        commit=AsyncMock(),
    )
    log = """
MAS_STEP_BEGIN: u1 自动首领讨伐
自动首领讨伐：本轮奖励识别结果 "摩拉 x800"
自动首领讨伐：本轮奖励识别结果 "摩拉 x800"
MAS_STEP_DONE: u1 自动首领讨伐
"""

    await worker._record_boss_claims(log)
    assert worker.cur_user_config.OneDragon.BossClaimCounts == '{"u1": 5}'
    worker.cur_user_config.commit.assert_awaited_once()

    # 同一实例重复调用不得二次累计
    await worker._record_boss_claims(log)
    assert worker.cur_user_config.OneDragon.BossClaimCounts == '{"u1": 5}'
    worker.cur_user_config.commit.assert_awaited_once()
