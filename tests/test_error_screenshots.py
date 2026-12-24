import sys
from contextlib import ExitStack
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from PIL import Image

from bettergi_adapter.AutoProxy import AutoProxyTask
from bettergi_adapter.tools import error_screenshots as shots


def _frame(*, blank: bool = False) -> Image.Image:
    image = Image.new("RGB", (32, 18), (90, 100, 110))
    if not blank:
        for x in range(32):
            image.putpixel((x, x % 18), (20 + x * 7, 200 - x * 3, 30 + x))
    return image


def test_scan_error_signals_covers_execution_native_and_custom_errors():
    signals = shots.scan_error_signals(
        [
            "[21:00:00.000] [INF] [inst] BetterGenshinImpact.Service.ScriptService",
            '→ 开始执行JS脚本: "每日任务"',
            "[21:00:01.000] [ERR] [inst] BetterGenshinImpact.GameTask.TaskRunner",
            "任务执行异常: 无法传送",
            "[21:00:02.000] [FTL] [inst] BetterGenshinImpact.App",
            "进程致命错误",
            "[21:00:03.000] [WRN] [inst] BetterGenshinImpact.Core.Script.Group.ScriptGroupProject",
            "此追踪脚本未正常走完！",
            "[21:00:04.000] [WRN] [inst] BetterGenshinImpact.Core.Script.Group.ScriptGroupProject",
            "实际战斗次数(1)<预期战斗次数（5），判定失败，此次不纳入成功锄地规划的统计上限！",
            "MAS_STEP_FAIL: uid1 自动地脉花 识别失败",
            "MAS_STEP_MISSING_CONFIG: uid2 自动首领讨伐 未选择首领",
            "MAS_PLAN_FAIL boom",
            "[21:00:05.000] [WRN] [inst] Other",
            "一条无害提示",
        ]
    )

    assert signals == [
        "BetterGI 错误日志（TaskRunner）",
        "BetterGI 致命错误（App）",
        "地图追踪未正常走完",
        "地图追踪未达到完成条件",
        "步骤失败：自动地脉花（识别失败）",
        "步骤配置缺失：自动首领讨伐（未选择首领）",
        "执行层编排失败：boom",
    ]


async def test_error_screenshot_off_never_captures(monkeypatch):
    called = False

    def unexpected():
        nonlocal called
        called = True
        return _frame()

    monkeypatch.setattr(shots, "capture_game_window_image", unexpected)
    collector = shots.ErrorScreenshotCollector(mode="关闭", account="旅行者")
    assert await collector.capture("任意错误") is False
    assert collector.records == []
    assert called is False


async def test_error_screenshot_save_only_keeps_local_and_labels_account(
    tmp_path, monkeypatch
):
    path = tmp_path / "error.jpg"
    monkeypatch.setattr(shots, "capture_game_window_image", lambda: _frame())
    monkeypatch.setattr(shots, "save_error_screenshot", lambda image: path)
    collector = shots.ErrorScreenshotCollector(mode="仅保存", account="旅行者")

    assert await collector.capture("步骤失败：自动秘境") is True

    assert collector.enabled is True
    assert collector.should_push is False
    assert collector.records[0].path == path
    assert collector.records[0].label == "旅行者 · 步骤失败：自动秘境"


async def test_error_screenshot_blank_frame_is_discarded(monkeypatch):
    monkeypatch.setattr(shots, "capture_game_window_image", lambda: _frame(blank=True))
    saved = False

    def unexpected_save(image):
        nonlocal saved
        saved = True
        return None

    monkeypatch.setattr(shots, "save_error_screenshot", unexpected_save)
    collector = shots.ErrorScreenshotCollector(mode="保存并推送", account="旅行者")

    assert await collector.capture("BetterGI 错误日志") is False
    assert collector.records == []
    assert saved is False


async def test_error_screenshot_capture_failure_and_limit_are_non_fatal(
    tmp_path, monkeypatch
):
    def unavailable():
        raise RuntimeError("窗口暂不可用")

    monkeypatch.setattr(shots, "capture_game_window_image", unavailable)
    failed = shots.ErrorScreenshotCollector(mode="保存并推送", account="旅行者")
    assert await failed.capture("错误") is False
    assert failed.records == []

    calls = 0

    def next_path(image):
        nonlocal calls
        calls += 1
        return tmp_path / f"error-{calls}.jpg"

    monkeypatch.setattr(shots, "capture_game_window_image", lambda: _frame())
    monkeypatch.setattr(shots, "save_error_screenshot", next_path)
    limited = shots.ErrorScreenshotCollector(
        mode="保存并推送", account="旅行者", limit=2
    )
    assert [await limited.capture(f"错误{i}") for i in range(4)] == [
        True,
        True,
        False,
        False,
    ]
    assert [record.path.name for record in limited.records] == [
        "error-1.jpg",
        "error-2.jpg",
    ]
    assert limited.should_push is True


def test_error_screenshot_save_uses_local_diagnostic_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    path = shots.save_error_screenshot(_frame())

    assert path is not None
    assert path.parent == tmp_path / "debug" / "bgi-task-errors"
    assert path.suffix == ".jpg"
    assert path.is_file()
    with Image.open(path) as saved:
        assert saved.format == "JPEG"


@pytest.mark.skipif(sys.platform != "win32", reason="PrintWindow 仅 Windows 可用")
def test_printwindow_captures_covered_target_not_front_window():
    """目标窗口被纯蓝窗口完全遮住时，只允许得到目标自己的纯红画面。"""

    try:
        import tkinter as tk

        import win32gui
    except ImportError:
        pytest.skip("缺少 Tk 或 pywin32")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("当前桌面会话无法创建测试窗口")
    try:
        root.configure(bg="#ff0000")
        root.geometry("260x180+100+100")
        root.overrideredirect(True)
        cover = tk.Toplevel(root)
        cover.configure(bg="#0000ff")
        cover.geometry("300x220+80+80")
        cover.overrideredirect(True)
        root.update()
        cover.lift()
        root.update()
        target_hwnd = win32gui.GetParent(root.winfo_id()) or root.winfo_id()
        cover_hwnd = win32gui.GetParent(cover.winfo_id()) or cover.winfo_id()
        assert win32gui.IsWindowVisible(target_hwnd)
        assert win32gui.IsWindowVisible(cover_hwnd)

        target = shots.capture_window_client_image(target_hwnd)
        front = shots.capture_window_client_image(cover_hwnd)

        assert target.size == (260, 180)
        assert target.getcolors(maxcolors=target.width * target.height) == [
            (target.width * target.height, (255, 0, 0))
        ]
        assert front.getcolors(maxcolors=front.width * front.height) == [
            (front.width * front.height, (0, 0, 255))
        ]
    finally:
        root.destroy()


def test_pushable_error_screenshots_requires_push_mode(tmp_path):
    worker = object.__new__(AutoProxyTask)
    worker._error_screenshots = shots.ErrorScreenshotCollector(
        mode="仅保存", account="账号A"
    )
    record = shots.ErrorScreenshot(
        path=tmp_path / "a.jpg",
        label="账号A · 步骤失败",
        captured_at=datetime.now(),
    )
    worker._error_screenshots.records.append(record)
    assert worker.pushable_error_screenshots == []

    worker._error_screenshots.mode = "保存并推送"
    assert worker.pushable_error_screenshots == [record]


async def test_proxy_report_attaches_enabled_error_screenshot(tmp_path, monkeypatch):
    from bettergi_adapter import manager

    uid = uuid4()
    path = tmp_path / "error.jpg"
    _frame().save(path, format="JPEG")
    record = shots.ErrorScreenshot(
        path=path,
        label="账号A · 步骤失败：自动秘境",
        captured_at=datetime.now(),
    )
    expander = object.__new__(manager.BetterGIExpander)
    expander.task_info = SimpleNamespace(mode=manager.TaskMode.AUTO_PROXY)
    expander._ran_account = True
    expander._failed_execution_users = set()
    expander._reports = {uid: ("关闭", ())}
    expander._error_screenshot_reports = {uid: [record]}
    expander._update_root = None
    expander.begin_time = "2026-01-01 12:00:00"
    expander._install_access = ExitStack()
    expander.script_info = SimpleNamespace(
        name="测试托管",
        user_list=[
            SimpleNamespace(
                uid=uid,
                name="账号A",
                status="完成",
                info=SimpleNamespace(name="账号A", result=""),
            )
        ],
    )
    expander._render_user_results = lambda **kwargs: ""
    send = AsyncMock()
    monkeypatch.setattr(manager.Notify, "push_proxy_result", send)

    await expander.finish()

    kwargs = send.await_args.kwargs
    assert len(kwargs["images"]) == 1
    assert kwargs["images"][0].id == "bettergi-error-failure-1"
    assert kwargs["images"][0].alt == record.label
    screenshots = kwargs["report"].template_fields["screenshots"]
    assert screenshots == [
        {"image_ref": "notify-image://bettergi-error-failure-1", "label": record.label}
    ]


async def test_error_screenshot_mode_defaults_to_save_only_and_roundtrips(tmp_path):
    from app.config import ConfigCollection, config_manager
    from app.utils import io

    from bettergi_adapter.config import BetterGIConfig, BetterGIUserConfig

    sid, uid = str(uuid4()), str(uuid4())
    payload = {
        "order": [{"uid": sid, "type": "BetterGIConfig"}],
        "data": {
            sid: {
                "Info": {"Name": "原托管"},
                "users": {
                    "order": [{"uid": uid, "type": "BetterGIUserConfig"}],
                    "data": {uid: {"Info": {"Name": "原账号"}}},
                },
            }
        },
    }
    scripts = ConfigCollection.build([BetterGIConfig])
    path = tmp_path / "scripts.yaml"
    io.write_file(path, payload)
    config_manager.register_root(scripts, path)
    await scripts.activate()
    user = scripts[sid].users[uid]
    assert user.notify.error_screenshot_mode == "仅保存"
    assert user.notify.route_report_mode == "跟随通用"

    await user.update(
        BetterGIUserConfig.model_validate(
            {
                "notify": {
                    "enabled": True,
                    "error_screenshot_mode": "保存并推送",
                    "route_report_mode": "详细",
                }
            }
        )
    )
    await user.update(
        BetterGIUserConfig.model_validate({"notify": {"enabled": False}})
    )
    # 本地报错截图不依赖消息通知，关闭通知总开关后仍可修改。
    await user.update(
        BetterGIUserConfig.model_validate({"notify": {"error_screenshot_mode": "关闭"}})
    )
    await config_manager.flush()
    config_manager.unregister_root(scripts)

    restored = ConfigCollection.build([BetterGIConfig])
    config_manager.register_root(restored, path)
    await restored.activate()
    try:
        reloaded = restored[sid].users[uid]
        assert reloaded.notify.enabled is False
        assert reloaded.notify.error_screenshot_mode == "关闭"
        assert reloaded.notify.route_report_mode == "详细"
    finally:
        config_manager.unregister_root(restored)


def test_notify_mode_translations_cover_every_declarative_option():
    """宿主自动渲染通知字段，标签和每个落盘值都必须有对应词条。"""
    import json
    from pathlib import Path
    from typing import get_args

    from bettergi_adapter.config import BetterGIUserConfig

    locale_dir = Path(__file__).resolve().parents[1] / "src/bettergi_adapter/i18n"
    locale_files = sorted(locale_dir.glob("*.json"))
    assert locale_files
    tables = {
        path.name: json.loads(path.read_text(encoding="utf-8")) for path in locale_files
    }

    for field_name in ("error_screenshot_mode", "route_report_mode"):
        field = BetterGIUserConfig.NotifyFields.model_fields[field_name]
        options = get_args(field.annotation)
        assert options
        prefix = f"plugins.bettergi_adapter.config.notify.{field_name}"
        for locale, table in tables.items():
            assert table.get(f"{prefix}.label"), (locale, field_name, "label")
            assert table.get(f"{prefix}.tip"), (locale, field_name, "tip")
            for value in options:
                # 键必须是实际存盘字面量；显示语言只影响译文，不能翻译键名。
                assert table.get(f"{prefix}.options.{value}"), (locale, field_name, value)
