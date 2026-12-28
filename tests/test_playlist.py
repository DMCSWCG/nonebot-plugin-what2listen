import asyncio
import base64
import json
from datetime import datetime
from io import BytesIO
from unittest.mock import AsyncMock

import httpx
import pytest
from nonebot.adapters.onebot.v11 import MessageSegment
from nonebot.adapters.onebot.v11.exception import ActionFailed
from PIL import Image, ImageFont

import nonebot_plugin_what2listen as plugin
from nonebot_plugin_what2listen.songs import Song, search
from nonebot_plugin_what2listen.store import Store

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def init(tmp_path, monkeypatch):
    monkeypatch.setattr(plugin, "config", plugin.Config(what2listen_path=tmp_path))
    monkeypatch.setattr(plugin, "store", Store(tmp_path / "test.db", threshold=0))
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
    plugin.config.what2listen_image = False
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
    plugin.config.what2listen_image = False
    assert "90 秒" in await ask("/添加歌曲 示例")
    assert "过期" in await ask("/选歌 1", user=2)
    assert "过期" in await ask("/选歌 1", group=20)
    assert "列表" in await ask("/选歌 0")
    assert "列表" in await ask("/选歌 3")
    assert "已添加" in await ask("/选歌 1")
    assert "[CQ:music,type=qq,id=11]" == await ask("/今天听什么")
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
    plugin.config.what2listen_music_card = False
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


async def test_image_lists(ask, bot, monkeypatch):
    from nonebot_plugin_what2listen import display

    # CI runners may have no system CJK fonts.
    try:
        display.font_path(None)
    except OSError:
        monkeypatch.setattr(display, "font_path", lambda _: "fixture")
        default = ImageFont.load_default()
        monkeypatch.setattr(ImageFont, "truetype", lambda *args, **kw: default)
    for cmd in ("/添加歌曲 示例", "/本群歌单", "/我的推荐"):
        await ask(cmd)
        (segment,) = bot.call_api.call_args.kwargs["message"]
        assert segment.type == "image"
        png = base64.b64decode(segment.data["file"].removeprefix("base64://"))
        with Image.open(BytesIO(png)) as im:
            assert im.format == "PNG" and im.width == 960
            im.verify()
        if cmd.startswith("/添加"):
            await ask("/选歌 2")
    assert await ask("/今天听什么") == "[CQ:music,type=163,id=11]"
    assert "示例 | 歌手" in await ask("/导出歌单")


async def test_media_fallback(ask, bot, tmp_path):
    plugin.config.what2listen_font = tmp_path / "missing.ttf"
    assert "/选歌 取消" in await ask("/添加歌曲 示例")
    await ask("/选歌 1")
    bot.call_api.side_effect = [ActionFailed(retcode=100), {"message_id": 1}]
    assert "y.qq.com/n/ryqq/songDetail/AB1" in await ask("/今天听什么")
    assert bot.call_api.await_count == 2
    send = AsyncMock(side_effect=asyncio.TimeoutError)
    with pytest.raises(asyncio.TimeoutError):
        await plugin.deliver(send, Song("示例", "歌手", "163", "12"))
    send.assert_awaited_once()


async def test_daily_card(ask, bot, monkeypatch):
    monkeypatch.setattr(plugin, "get_bots", lambda: {"999": bot})
    await ask("/添加歌曲 示例")
    await ask("/选歌 2")
    await ask("/每日推荐 开启", role="owner")
    bot.call_api.reset_mock()
    await plugin.push_daily(datetime(2026, 1, 1, 20))
    bot.call_api.assert_awaited_once()
    assert bot.call_api.call_args.kwargs["message"] == MessageSegment.music("163", 11)


async def test_image_rejected(ask, bot, monkeypatch):
    monkeypatch.setattr(plugin, "render", lambda *args: b"png")
    bot.call_api.side_effect = [ActionFailed(retcode=100), {"message_id": 2}]
    assert "/选歌 序号" in await ask("/添加歌曲 示例")
    assert bot.call_api.await_count == 2
    (segment,) = bot.call_api.call_args_list[0].kwargs["message"]
    assert segment.type == "image"


@pytest.mark.parametrize("source", ["qq", "163"])
async def test_snowluma_card(source, monkeypatch):
    song = Song("示例", "歌手", source, "123")
    plugin.config.what2listen_snowluma_share = True
    response = {
        "app": "com.tencent.tuwen.lua",
        "view": "news",
        "config": {"token": "fixture"},
        "meta": {
            "news": {"title": song.name, "desc": song.artist, "jumpUrl": song.link}
        },
    }
    post = AsyncMock(
        return_value=httpx.Response(
            200,
            json=response,
            request=httpx.Request("POST", "https://example.invalid/"),
        )
    )
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    send = AsyncMock()
    await plugin.deliver(send, song)
    assert post.call_args.kwargs["json"] == {
        "type": source,
        "title": song.name,
        "singer": song.artist,
        "url": song.link,
        "image": "",
        "audio": "",
    }
    assert json.loads(send.call_args.args[0].data["data"]) == response
    post.reset_mock()
    plugin.config.what2listen_music_card = False
    await plugin.deliver(send, song)
    post.assert_not_awaited()
    assert send.call_args.args[0].type == "text"


@pytest.mark.parametrize(
    "content",
    [
        "关闭id解析功能",
        "[]",
        json.dumps(
            {
                "app": "com.tencent.tuwen.lua",
                "view": "news",
                "config": {"token": "fixture"},
                "meta": {
                    "news": {
                        "title": "A",
                        "desc": "B",
                        "jumpUrl": "https://example.invalid/",
                    }
                },
            }
        ),
    ],
)
async def test_invalid_share_falls_back(content, monkeypatch):
    plugin.config.what2listen_snowluma_share = True
    song = Song("A", "B", "qq", "11")
    post = AsyncMock(
        return_value=httpx.Response(
            200, text=content, request=httpx.Request("POST", "https://example.invalid/")
        )
    )
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    send = AsyncMock()
    await plugin.deliver(send, song)
    send.assert_awaited_once_with(MessageSegment.text(song.recommendation()))


async def test_storage_paths(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    local = tmp_path / "localstore" / "playlist.db"
    monkeypatch.setattr(
        plugin.localstore, "get_plugin_data_file", lambda name: local.parent / name
    )
    assert plugin.database_path(plugin.Config()) == local
    previous = tmp_path / "data/what2listen/playlist.db"
    previous.parent.mkdir(parents=True)
    previous.touch()
    assert plugin.database_path(plugin.Config()).resolve() == previous
    assert (
        plugin.database_path(plugin.Config(what2listen_path=tmp_path))
        == tmp_path / "playlist.db"
    )


async def test_threshold_access(ask, monkeypatch):
    cfg = plugin.Config()
    assert cfg.what2listen_threshold == 20
    with pytest.raises(ValueError):
        plugin.Config(what2listen_threshold=-1)
    monkeypatch.setattr(plugin, "store", Store(plugin.store.path, threshold=12))
    assert "没有" in await ask("/补歌阈值 20")
    assert "12 首" in await ask("/补歌阈值", role="admin")
    assert "30 首" in await ask("/补歌阈值 30", role="owner")
    assert "用法" in await ask("/补歌阈值 -1", role="owner")
    assert "12 首" in await ask("/补歌阈值", role="admin", group=11)
    assert plugin.store.run(plugin.store.get_threshold, "1000:10") == 12
    monkeypatch.setattr(plugin, "store", Store(plugin.store.path))
    assert "30 首" in await ask("/补歌阈值", role="admin")
    await ask("/歌单管理权限 关闭", user=42)
    assert "没有" in await ask("/补歌阈值 0", role="owner")
    assert "20 首" in await ask("/补歌阈值 默认", user=42)
    assert "已关闭" in await ask("/补歌阈值 0", user=42)
    assert "为空" in await ask("/现在听啥")


@pytest.mark.parametrize("count", [0, 1, 5, 10, 19, 20, 21])
async def test_exact_discovery_ratio(count):
    from unittest.mock import patch

    from nonebot_plugin_what2listen.discovery import DISCOVERY

    store = Store(plugin.store.path)
    scope = "1:2"
    other = Song("其他群", "不要抽到")
    store.run(store.add, "1:3", "7", other)
    for i in range(count):
        store.run(store.add, scope, "7", Song(str(i), "群友"))
    with patch("random.randrange", side_effect=range(20)) as draw:
        results = [store.run(store.pick, scope) for _ in range(20)]
    assert all(call.args == (20,) for call in draw.call_args_list)
    assert sum(song in DISCOVERY for song in results) == max(0, 20 - count)
    assert other not in results
    assert all(song in DISCOVERY or song.artist == "群友" for song in results)


async def test_discovery_duplicates(monkeypatch):
    import importlib

    module = importlib.import_module("nonebot_plugin_what2listen.store")
    a, b, c = module.DISCOVERY[:3]
    assert len({song.sid for song in module.DISCOVERY}) == len(module.DISCOVERY)
    monkeypatch.setattr(module, "DISCOVERY", (a, b, c))
    monkeypatch.setattr(module.random, "randrange", lambda _: 19)
    store = Store(plugin.store.path)
    store.run(store.add, "1:2", "7", Song("同编号", "甲", a.source, a.sid))
    store.run(store.add, "1:2", "7", Song(b.name, b.artist))
    assert store.run(store.pick, "1:2") == c
    store.run(store.add, "1:2", "7", c)
    assert store.run(store.pick, "1:2").name in {"同编号", b.name, c.name}


async def test_empty_daily_and_no_pollution(ask, bot, monkeypatch):
    monkeypatch.setattr(plugin, "store", Store(plugin.store.path))
    monkeypatch.setattr(plugin, "get_bots", lambda: {"999": bot})
    assert "CQ:music" in await ask("/现在听啥")
    await ask("/每日推荐 开启", role="owner")
    bot.call_api.reset_mock()
    now = datetime(2026, 1, 1, 20)
    await plugin.push_daily(now)
    await plugin.push_daily(now)
    bot.call_api.assert_awaited_once()
    assert bot.call_api.call_args.kwargs["message"].type == "music"
    assert "为空" in await ask("/本群歌单")
    assert "为空" in await ask("/导出歌单")
    assert "还没有" in await ask("/我的推荐")
    assert "还没有" in await ask("/推荐榜")
    await ask("/歌单设置 关闭", role="owner")
    assert "已关闭" in await ask("/现在听啥")


async def test_upgrade_existing_database():
    import sqlite3
    from contextlib import closing

    store = Store(plugin.store.path)
    scope = "1:2"
    song = Song("保留歌曲", "群友")
    store.run(store.add, scope, "7", song)
    store.run(store.configure, scope, "admins", False)
    with closing(sqlite3.connect(store.path)) as db:
        db.execute("DROP TABLE thresholds")
    assert store.run(store.get_threshold, scope) == 20
    assert not store.run(store.settings, scope)[1]
    assert store.run(store.ranking, scope) == [("7", 1)]
    store.run(store.set_threshold, scope, 0)
    assert store.run(store.pick, scope) == song
