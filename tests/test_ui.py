"""验证 BetterGI 全页前端产物挂载和分发包。"""

import json
from pathlib import Path
from shutil import copy2, copytree
from zipfile import ZipFile

from app.api import plugin_router
from app.api._config_editors import config_editor_context
from app.api.scripts import router as scripts_router
from app.config import ConfigCollection, config_manager
from app.core import Config, Plugin
from app.core.i18n import I18nManager
from app.models.config import PluginRecord, PluginRegistryCollection
from app.plugin.calls import CallGate
from app.plugin.frontend import MountedFrontend
from app.plugin.http import HttpRegistry
from app.plugin.types import PluginState
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

import bettergi_adapter
from bettergi_adapter.config import BetterGIConfig
from bettergi_adapter.plugin import Plugin as Adapter

PACKAGE = Path(bettergi_adapter.__file__).resolve().parent
SOURCE = Path(__file__).resolve().parents[1]
NAME = "bettergi_adapter"
LOCALES = ("zh-CN", "en-US", "ja-JP")


async def mount_frontend(monkeypatch):
    registry = PluginRegistryCollection.build()
    await registry.activate()
    record_id = registry.add(
        PluginRecord,
        payload={"info": {"plugin_name": NAME, "state": PluginState.ENABLED}},
    )
    await registry.commit()
    record = registry[record_id]
    record._plugin_cls = Adapter
    record._plugin = Adapter()
    monkeypatch.setattr(Config, "plugin_registry", registry)
    monkeypatch.setattr(Plugin, "script_types", {record.uid: Adapter.decl})

    gate = CallGate()
    monkeypatch.setitem(Plugin._calls, record.uid, gate)
    frontend = MountedFrontend.load(PACKAGE, NAME, "BetterGI", None, gate)
    assert frontend is not None
    assert frontend.diagnostics == []
    assert frontend.block_pages == frozenset()
    assert [
        (binding.surface, binding.scriptType, binding.page)
        for binding in frontend.bindings
    ] == [
        ("script", "BetterGI", "script"),
        ("user", "BetterGI", "user"),
    ]

    app = FastAPI()
    app.include_router(plugin_router)
    app.include_router(scripts_router)
    http = HttpRegistry()
    monkeypatch.setattr(Plugin, "http", http)
    http.bind_app(app)
    http.mount(NAME, [], router=Adapter.api_router, frontend=frontend, gate=gate)
    return app, frontend


async def test_built_panel_served_for_native_mount(monkeypatch):
    app, frontend = await mount_frontend(monkeypatch)
    root = f"/api/plugin/{NAME}/ui/{frontend.revision}"
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        script_page = frontend.pages["script"]["web"]
        assert script_page.panelApi == 2
        assert script_page.entry == "script.js"
        assert script_page.styles == ["script.css"]

        user_page = frontend.pages["user"]["web"]
        assert user_page.panelApi == 2
        assert user_page.entry == "user.js"
        assert user_page.styles == ["user.css"]

        for entry, style in (("script.js", "script.css"), ("user.js", "user.css")):
            js_resp = await client.get(f"{root}/{entry}")
            assert js_resp.status_code == 200
            assert js_resp.headers["Content-Type"].startswith("text/javascript")
            assert js_resp.headers["X-Content-Type-Options"] == "nosniff"
            assert "__AUTO_MAS_PLUGIN_MODULE__" in js_resp.text
            assert "__AUTO_MAS_HOST__" in js_resp.text

            css_resp = await client.get(f"{root}/{style}")
            assert css_resp.status_code == 200
            assert css_resp.headers["Content-Type"].startswith("text/css")
            assert css_resp.headers["X-Content-Type-Options"] == "nosniff"

    manager = I18nManager(Config.resource_path / "i18n")
    manager.set_package_roots({NAME: PACKAGE})
    for locale in LOCALES:
        messages, _ = await manager.get_messages(locale)
        panel = messages["plugins"][NAME]["panel"]["editor"]
        assert (
            panel["queue"]
            and panel["bettergiTeamConfig"]
            and panel["bettergiGameClient"]
        )


async def test_editor_blocks_and_scoped_routes(monkeypatch, tmp_path):
    scripts = ConfigCollection.build([BetterGIConfig])
    await scripts.activate()
    monkeypatch.setattr(Config, "ScriptConfig", scripts)
    monkeypatch.setitem(config_manager._collections, "ScriptConfig", scripts)
    app, frontend = await mount_frontend(monkeypatch)

    await Adapter().pre_enable()
    script_uid, script = await Config.add_script("BetterGI")
    script_id = str(script_uid)
    installation = tmp_path.with_name(f"{tmp_path.name}-installation")
    root = installation / "User" / "OneDragon"
    root.mkdir(parents=True)
    (installation / "BetterGI.exe").touch()
    await script.update(
        BetterGIConfig.model_validate({"Info": {"RootPath": installation}})
    )
    (root / "默认配置.json").write_text("{}", encoding="utf-8")

    script_ui = config_editor_context(script)
    assert script_ui.blocks is None
    assert script_ui.frontendSurfaces["script"] == frontend.surface_mount(
        name=NAME, page="script"
    )

    user_uid, user = await Config.add_user(script_id)
    user_id = str(user_uid)
    ui = config_editor_context(user)
    assert ui.blocks is None
    assert ui.frontendSurfaces["user"] == frontend.surface_mount(name=NAME, page="user")
    assert [(pool.key, pool.kind) for pool in ui.backupTargets] == [
        ("mas", "user"),
        ("native", "script"),
    ]
    assert ui.nativeSession == "config"
    for pool in ui.backupTargets:
        assert (await Config.list_config_backups(script_id, user_id, pool.key))[
            "items"
        ] == []

    headers = {
        "X-Plugin-Ui-Provider": NAME,
        "X-Plugin-Ui-Activation": frontend.activation_id,
        "X-Plugin-Ui-Page": "user",
    }
    ids = {"scriptId": script_id, "userId": user_id}
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        prefix = f"/api/plugin/{NAME}"
        for path in ("/api/scripts", prefix):
            result = await client.get(
                f"{path}/bettergi/one-dragon/configs", params=ids, headers=headers
            )
            assert result.status_code == result.json()["code"] == 200, result.text
            assert result.json()["data"][0]["value"] == "默认配置"
        editor = f"{prefix}/editor/user/{script_id}/{user_id}"
        context = await client.get(editor, headers=headers)
        assert context.json() == {
            "base": "independent",
            "rootConfigured": True,
            "gamePath": "",
            "plan": "",
        }

        result = await client.post(
            "/api/scripts/user/update",
            headers=headers,
            json={**ids, "data": {"OneDragon": {"PartyName": "战斗队伍"}}},
        )
        assert result.status_code == result.json()["code"] == 200, result.text
        assert user.OneDragon.PartyName == "战斗队伍"
        settings = {
            **ids,
            "configName": "MAS独立配置",
            "groupName": "自动秘境",
        }
        result = await client.post(
            f"{prefix}/bettergi/one-dragon/settings",
            headers=headers,
            json={**settings, "settings": {"DomainName": "测试秘境"}},
        )
        assert result.status_code == result.json()["code"] == 200, result.text
        reloaded = await client.get(
            f"{prefix}/bettergi/one-dragon/settings", params=settings, headers=headers
        )
        assert reloaded.json()["data"]["DomainName"] == "测试秘境"

        boss_settings = {
            **ids,
            "configName": "MAS独立配置",
            "groupName": "自动首领讨伐",
        }
        result = await client.post(
            f"{prefix}/bettergi/one-dragon/settings",
            headers=headers,
            json={
                **boss_settings,
                "settings": {
                    "AutoBossSpecifyRunCount": True,
                    "AutoBossTotalRunCountLimit": 5,
                },
            },
        )
        assert result.status_code == result.json()["code"] == 200, result.text
        boss_step = next(
            step
            for step in json.loads(user.OneDragon.Plan)["steps"]
            if step["name"] == "自动首领讨伐"
        )
        user.OneDragon.BossClaimCounts = json.dumps({boss_step["uid"]: 2})
        await user.commit()

        claim = await client.get(
            f"{prefix}/bettergi/one-dragon/boss-claim-count",
            params={**ids, "groupName": "自动首领讨伐"},
            headers=headers,
        )
        assert claim.json()["count"] == 2
        assert claim.json()["limit"] == 5

        result = await client.post(
            f"{prefix}/bettergi/one-dragon/boss-claim-count/reset",
            headers=headers,
            json={**ids, "groupName": "自动首领讨伐"},
        )
        assert result.status_code == result.json()["code"] == 200, result.text
        claim = await client.get(
            f"{prefix}/bettergi/one-dragon/boss-claim-count",
            params={**ids, "groupName": "自动首领讨伐"},
            headers=headers,
        )
        assert claim.json()["count"] == 0

        result = await client.post(
            "/api/scripts/user/update",
            json={**ids, "data": {"Info": {"Base": "native"}}},
        )
        assert result.status_code == result.json()["code"] == 200, result.text
        assert user.Info.IfQuickConfig is False
        assert (await client.get(editor, headers=headers)).json()["base"] == "native"


def test_wheel_contains_ui_and_locales(tmp_path, monkeypatch):
    from setuptools.build_meta import build_wheel

    sources = tmp_path / "sources"
    sources.mkdir()
    for filename in ("pyproject.toml", "README.md", "LICENSE"):
        copy2(SOURCE / filename, sources)
    copytree(SOURCE / "src" / NAME, sources / "src" / NAME)
    monkeypatch.chdir(sources)
    wheel = tmp_path / build_wheel(str(tmp_path))
    with ZipFile(wheel) as archive:
        paths = {
            f"{NAME}/ui/manifest.json",
            f"{NAME}/ui/script.js",
            f"{NAME}/ui/script.css",
            f"{NAME}/ui/user.js",
            f"{NAME}/ui/user.css",
            *(f"{NAME}/i18n/{locale}.json" for locale in LOCALES),
        }
        assets = {
            path.relative_to(sources / "src").as_posix()
            for folder in ("ui", "i18n")
            for path in (sources / "src" / NAME / folder).rglob("*")
            if path.is_file()
        }
        assert paths <= assets <= set(archive.namelist())
        for path in assets:
            assert archive.read(path) == (sources / "src" / path).read_bytes()


def test_panel_editor_locales_share_one_key_set():
    """三语种的 `panel.editor.*` 键集必须一致：少一条，界面上就会直接显示原始 key。"""

    prefix = "plugins.bettergi_adapter.panel.editor."
    key_sets = {
        locale: {
            key
            for key in json.loads(
                (PACKAGE / "i18n" / f"{locale}.json").read_text(encoding="utf-8")
            )
            if key.startswith(prefix)
        }
        for locale in LOCALES
    }
    base = key_sets["zh-CN"]
    assert base, "词表里没有任何 panel.editor 键"
    for locale, keys in key_sets.items():
        assert keys == base, (
            f"{locale} 与 zh-CN 键集不一致：缺 {sorted(base - keys)}，多 {sorted(keys - base)}"
        )
