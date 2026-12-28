import asyncio
import json
from datetime import datetime
from unittest.mock import AsyncMock

import httpx
import pytest
from nonebot.adapters.onebot.v11 import MessageSegment

import nonebot_plugin_what2listen as plugin
from nonebot_plugin_what2listen.songs import Song, search
from nonebot_plugin_what2listen.store import Store

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def init(tmp_path, monkeypatch):
    monkeypatch.setattr(plugin, "config", plugin.Config(what2listen_path=tmp_path))
    monkeypatch.setattr(plugin, "store", Store(tmp_path / "test.db"))
    monkeypatch.setattr(plugin, "pending", {})
    monkeypatch.setattr(
        plugin,
        "search",
        AsyncMock(
            return_value=[
                Song("示例", "歌手", "qq", "11", "AB1"),
                Song("示例", "歌手", "163", "11"),
            ]
        ),
    )


@pytest.fixture
def ask(bot, dispatch):
    async def call(*args, **kwargs):
        bot.call_api.reset_mock()
        await dispatch(*args, **kwargs)
        assert bot.call_api.await_count
        return str(bot.call_api.call_args.kwargs["message"])

    return call


async def test_metadata():
    assert plugin.__plugin_meta__.name == "今天听什么"
    assert plugin.__plugin_meta__.supported_adapters == {"~onebot.v11"}
    assert plugin.Config.model_json_schema()["properties"]
    assert not plugin.store.path.exists()


async def test_manual(ask):
    assert "为空" in await ask("/今天听什么")
    assert "已添加" in await ask("/添加歌曲 A | 甲")
    assert "已在" in await ask("/添加歌曲 a | 甲")
    assert "A · 甲" in await ask("/现在听什么")
    assert "A · 甲" in await ask("/听什么歌单")
    assert "A | 甲" in await ask("/导出歌单")
    assert "还没有" in await ask("/我的推荐", user=2)
    assert "为空" in await ask("/本群歌单", group=11)
    assert "页码" in await ask("/本群歌单 -1")
    assert "页码" in await ask("/本群歌单 2")
    assert "歌手" in await ask("/添加歌曲 A | ")
    plugin.search.assert_not_awaited()


@pytest.mark.parametrize("role", ["admin", "owner"])
async def test_delegation(ask, role, monkeypatch):
    assert "没有" in await ask("/歌单设置 关闭")
    assert "仅超级用户" in await ask("/歌单管理权限 关闭", role=role)
    assert "管理权限 · 关闭" in await ask("/歌单管理权限 关闭", user=42)
    assert "没有" in await ask("/每日推荐 开启", role=role)
    assert "没有" in await ask("/歌单设置 关闭", role=role)
    assert "每日推荐 · 开启" in await ask("/每日推荐 开启", role=role, group=20)
    assert "设置 · 关闭" in await ask("/歌单设置 关闭", user=42)
    monkeypatch.setattr(plugin, "store", Store(plugin.store.path))
    assert "已关闭" in await ask("/添加歌曲 A | 甲")
    assert "没有" in await ask("/歌单设置 开启", role=role)
    assert "管理权限 · 开启" in await ask("/歌单管理权限 开启", user=42)
    assert "设置 · 开启" in await ask("/歌单设置 开启", role=role)


async def test_delete(ask):
    await ask("/添加歌曲 A | 甲")
    assert "没有这个编号" in await ask("/删除歌曲 1", group=12, user=42)
    assert "只能" in await ask("/删除歌曲 1", user=2)
    await ask("/歌单管理权限 关闭", user=42)
    assert "只能" in await ask("/删除歌曲 1", user=2, role="owner")
    assert "已删除" in await ask("/删除歌曲 #1")
    await ask("/添加歌曲 B | 乙")
    assert "已删除" in await ask("/删除歌曲 2", user=42)


async def test_candidates(ask):
    assert "90 秒" in await ask("/添加歌曲 示例")
    assert "过期" in await ask("/选歌 1", user=2)
    assert "过期" in await ask("/选歌 1", group=20)
    assert "列表" in await ask("/选歌 0")
    assert "列表" in await ask("/选歌 3")
    assert "已添加" in await ask("/选歌 1")
    assert "y.qq.com/n/ryqq/songDetail/AB1" in await ask("/今天听什么")
    await ask("/添加歌曲 示例")
    assert "已添加" in await ask("/选歌 2")
    assert "music.163.com/song?id=11" in await ask("/导出歌单")
    assert "2 首" in await ask("/推荐榜")


async def test_expire_cancel(ask, monkeypatch):
    monkeypatch.setattr(plugin, "monotonic", lambda: 1)
    await ask("/添加歌曲 示例")
    assert "已取消" in await ask("/选歌 取消")
    await ask("/添加歌曲 示例")
    monkeypatch.setattr(plugin, "monotonic", lambda: 91)
    assert "过期" in await ask("/选歌 1")


async def test_offline(ask):
    plugin.config.what2listen_online = False
    assert "手动" in await ask("/添加歌曲 示例")
    plugin.search.assert_not_awaited()
    assert "已添加" in await ask("/添加歌曲 示例 | 作者")


async def test_partial_search(monkeypatch):
    original = httpx.AsyncClient

    def reply(req):
        if "qq.com" in req.url.host:
            raise httpx.ConnectTimeout("test")
        return httpx.Response(
            200,
            json={
                "result": {
                    "songs": [{}, {"name": "示例", "id": 12, "ar": [{"name": "甲"}]}]
                }
            },
        )

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: original(transport=httpx.MockTransport(reply), **kw),
    )
    assert await search("示例") == [Song("示例", "甲", "163", "12")]


async def test_legacy(ask, tmp_path):
    path = tmp_path / "music.json"
    row = {"name": "示例", "singer": "甲", "type": "qq", "song_id": 22}
    path.write_text(json.dumps({"data": [row, {}]}))
    assert "仅超级用户" in await ask("/导入旧歌单")
    assert "格式" in await ask("/导入旧歌单", user=42)
    assert "为空" in await ask("/本群歌单")
    path.write_text(json.dumps({"data": [row]}))
    assert "导入 1" in await ask("/导入旧歌单", user=42)
    assert "跳过重复 1" in await ask("/导入旧歌单", user=42)
    assert "songid=22" in await ask("/今天听什么")


async def test_daily(ask, bot, monkeypatch):
    monkeypatch.setattr(plugin, "get_bots", lambda: {"999": bot})
    await ask("/添加歌曲 A | 甲")
    now = datetime(2026, 1, 1, 20)
    bot.call_api.reset_mock()
    await plugin.push_daily(now)
    bot.call_api.assert_not_awaited()
    await ask("/每日推荐 开启", role="admin")
    bot.call_api.reset_mock()
    await plugin.push_daily(now.replace(hour=19))
    bot.call_api.assert_not_awaited()
    await plugin.push_daily(now)
    await plugin.push_daily(now)
    bot.call_api.assert_awaited_once()
    assert bot.call_api.call_args.kwargs["group_id"] == 10
    await ask("/歌单设置 关闭", role="admin")
    bot.call_api.reset_mock()
    await plugin.push_daily(now.replace(day=2))
    bot.call_api.assert_not_awaited()


async def test_concurrency():
    store = plugin.store
    tasks = [
        asyncio.to_thread(store.run, store.add, "1:2", str(i), Song("A", "B"))
        for i in range(6)
    ]
    assert sum(bool(x) for x in await asyncio.gather(*tasks)) == 1
    assert not store.run(store.pick, "2:2")


async def test_ignore_and_text_only(dispatch, bot):
    await dispatch("今天听什么")
    await dispatch("/今天听什么呀")
    bot.call_api.assert_not_awaited()
    msg = MessageSegment.text("/添加歌曲 [CQ:at,qq=all] | 甲")
    await dispatch(msg)
    await dispatch("/今天听什么")
    assert all(seg.type == "text" for seg in bot.call_api.call_args.kwargs["message"])
