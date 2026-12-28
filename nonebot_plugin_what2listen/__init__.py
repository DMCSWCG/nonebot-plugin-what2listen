"""今天听什么 · 由群友共同维护的歌单。"""

import asyncio
import re
import sqlite3
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import monotonic
from typing import Annotated

import httpx
from nonebot import get_bots, get_driver, get_plugin_config, logger, on_command, require
from nonebot.adapters.onebot.v11 import (
    GROUP,
    Bot,
    GroupMessageEvent,
    Message,
    MessageSegment,
)
from nonebot.exception import ActionFailed, AdapterException
from nonebot.params import Command, CommandArg, CommandStart
from nonebot.permission import SUPERUSER
from nonebot.plugin import PluginMetadata
from pydantic import BaseModel, Field

from .display import SongList, render
from .share import share_card
from .songs import Song, search
from .store import Store

require("nonebot_plugin_localstore")
import nonebot_plugin_localstore as localstore


class Config(BaseModel):
    what2listen_path: Path | None = None
    what2listen_enabled: bool = True
    what2listen_allow_group_admin: bool = True
    what2listen_online: bool = True
    what2listen_image: bool = True
    what2listen_font: Path | None = None
    what2listen_music_card: bool = True
    what2listen_snowluma_share: bool = False
    what2listen_threshold: int = Field(20, ge=0)
    what2listen_daily_hour: int = Field(20, ge=0, le=23)


HELP = """今天听什么 🎧
添加歌曲 歌名 → 选歌 序号
添加歌曲 歌名 | 歌手（手动）
今天听什么 · 本群歌单 [页码] · 我的推荐
删除歌曲 编号 · 推荐榜 · 导出歌单 [页码]
歌单设置 · 每日推荐 开启/关闭
补歌阈值 [首数/默认] · 0 关闭随机补歌
歌单管理权限 开启/关闭（仅超级用户）
请使用机器人的命令前缀。"""

__plugin_meta__ = PluginMetadata(
    name="今天听什么",
    description="群友共建图片歌单，支持 QQ 音乐和网易云音乐搜索、分享卡片、随机推荐和每日推送。",
    usage=HELP,
    type="application",
    homepage="https://github.com/DMCSWCG/nonebot-plugin-what2listen",
    supported_adapters={"~onebot.v11"},
    config=Config,
)


def database_path(config: Config) -> Path:
    if config.what2listen_path is not None:
        return config.what2listen_path / "playlist.db"
    previous = Path("data/what2listen/playlist.db")
    if previous.is_file():
        return previous
    return localstore.get_plugin_data_file("playlist.db")


config = get_plugin_config(Config)
store = Store(
    database_path(config),
    config.what2listen_enabled,
    config.what2listen_allow_group_admin,
    config.what2listen_threshold,
)
pending: dict[tuple[str, str], tuple[float, list[Song]]] = {}
SETTINGS = {"歌单设置": "enabled", "歌单管理权限": "admins", "每日推荐": "daily"}
PICK = {
    "今天听什么",
    "今天听啥",
    "现在听什么",
    "现在听啥",
    "现在听点啥",
    "现在听什么歌",
}
PAGES = {"本群歌单", "听什么歌单", "我的推荐", "导出歌单"}
RANK = {"推荐榜", "谁的品味最好"}
commands = {
    *PICK,
    *PAGES,
    *SETTINGS,
    "补歌阈值",
    *RANK,
    "添加歌曲",
    "选歌",
    "删除歌曲",
    "歌单帮助",
    "导入旧歌单",
}
matcher = on_command(
    "今天听什么",
    aliases=commands - {"今天听什么"},
    permission=GROUP,
    priority=10,
    block=True,
    force_whitespace=True,
)


def status(enabled, admins, daily):
    return "\n".join(
        f"{key} · {'开启' if value else '关闭'}"
        for key, value in zip(SETTINGS, (enabled, admins, daily))
    )


def change(db, cmd, arg, scope, user, root, admin):
    enabled, admins, daily = store.settings(db, scope)
    manager = root or (admin and admins)
    if cmd == "补歌阈值":
        if not manager:
            return "你没有本群歌单管理权限"
        if arg == "默认":
            store.set_threshold(db, scope, None)
        elif arg:
            if not re.fullmatch(r"[0-9]{1,9}", arg):
                return "用法：补歌阈值 首数（0 关闭）或「补歌阈值 默认」"
            store.set_threshold(db, scope, int(arg))
        threshold = store.get_threshold(db, scope)
        return f"补歌阈值 · {threshold} 首" if threshold else "补歌阈值 · 已关闭"
    if cmd in SETTINGS:
        if cmd == "歌单管理权限" and not root:
            return "仅超级用户能调整管理权限"
        if not manager:
            return "你没有本群歌单管理权限"
        if not arg:
            return status(enabled, admins, daily)
        if arg not in ("开启", "关闭"):
            return f"用法：{cmd} 开启/关闭"
        store.configure(db, scope, SETTINGS[cmd], arg == "开启")
        return status(*store.settings(db, scope))
    if not enabled:
        return "本群歌单已关闭"
    if cmd == "歌单帮助":
        return HELP
    if cmd in PICK:
        song = store.pick(db, scope)
        return (
            song if song else "本群歌单为空，先用「添加歌曲 歌名 | 歌手」加入第一首吧"
        )
    if cmd in PAGES:
        if arg and not re.fullmatch(r"[1-9][0-9]{0,7}", arg):
            return "页码须为正整数"
        return store.page(
            db,
            scope,
            user if cmd == "我的推荐" else None,
            int(arg or "1"),
            cmd == "导出歌单",
        )
    if cmd in RANK:
        return store.ranking(db, scope)
    if cmd == "删除歌曲":
        if not re.fullmatch(r"#?[1-9][0-9]{0,17}", arg):
            return "请按本群歌单中的编号删除，例如「删除歌曲 12」"
        return store.remove(db, scope, user, manager, int(arg.lstrip("#")))
    if cmd == "导入旧歌单":
        if not root:
            return "仅超级用户能导入旧歌单"
        try:
            return store.import_file(db, scope, store.path.with_name("music.json"))
        except (KeyError, ValueError, AttributeError, TypeError):
            return "旧歌单格式不正确，未导入"
    if isinstance(arg, Song):
        number = store.add(db, scope, user, arg)
        return f"已添加 #{number} {arg.text}" if number else "这首歌已在本群歌单中"
    return None


async def respond(bot, event, cmd, arg):
    scope = f"{bot.self_id}:{event.group_id}"
    user = str(event.user_id)
    key = (scope, user)
    root = await SUPERUSER(bot, event)
    admin = event.sender.role in ("admin", "owner")

    async def apply(value):
        return await asyncio.to_thread(
            store.run, change, cmd, value, scope, user, root, admin
        )

    result = await apply(arg)
    if isinstance(result, list):
        lines = ["本群推荐榜 · 在榜歌曲数"]
        for i, (uid, count) in enumerate(result, 1):
            name = f"群友 …{uid[-4:]}"
            try:
                info = await bot.get_group_member_info(
                    group_id=event.group_id, user_id=int(uid)
                )
                name = info.get("card") or info.get("nickname") or name
            except AdapterException:
                pass
            lines.append(f"{i}. {name} · {count} 首")
        return "\n".join(lines) if result else "还没有群友推荐歌曲"
    if result is not None:
        return result

    now = monotonic()
    for k, (expiry, _) in list(pending.items()):
        if expiry <= now:
            pending.pop(k, None)
    if cmd == "选歌":
        if key not in pending:
            return "没有待选歌曲或选择已过期，请重新添加歌曲"
        candidates = pending[key][1]
        if arg == "取消":
            pending.pop(key)
            return "已取消选歌"
        if not re.fullmatch("[1-6]", arg) or int(arg) > len(candidates):
            return "请输入列表中的序号，或发送「选歌 取消」"
        pending.pop(key)
        return await apply(candidates[int(arg) - 1])

    pending.pop(key, None)
    if "|" in arg:
        try:
            song = Song(*arg.split("|", 1))
        except ValueError as exc:
            return str(exc)
        return await apply(song)
    if not arg or len(arg) > 80 or not config.what2listen_online:
        return "请使用「添加歌曲 歌名 | 歌手」手动添加" + (
            "，或输入 1 到 80 字的歌名搜索" if config.what2listen_online else ""
        )
    songs = await search(arg)
    if not songs:
        return "暂时没有搜索结果，可以用「添加歌曲 歌名 | 歌手」手动添加"
    pending[key] = (monotonic() + 90, songs)
    return SongList("搜索结果", list(enumerate(songs, 1)), len(songs), choices=True)


async def deliver(send, reply, prefix=""):
    """Send media separately. A timeout may mean it was sent, so never retry it."""
    media = None
    if isinstance(reply, SongList):
        if config.what2listen_image:
            try:
                raw = await asyncio.to_thread(
                    render, reply, prefix, config.what2listen_font
                )
                media = MessageSegment.image(raw)
            except (OSError, ValueError, RuntimeError, TypeError) as exc:
                logger.warning(f"歌单绘图失败，改用文字（{type(exc).__name__}）")
        text = reply.plain(prefix)
    elif isinstance(reply, Song):
        if config.what2listen_music_card and reply.source in {"qq", "163"}:
            if config.what2listen_snowluma_share:
                try:
                    media = MessageSegment.json(await share_card(reply))
                except (httpx.HTTPError, ValueError, RecursionError) as exc:
                    logger.warning(
                        f"分享卡片生成失败，改发歌曲链接（{type(exc).__name__}）"
                    )
            else:
                media = MessageSegment.music(type_=reply.source, id_=int(reply.sid))
        text = reply.recommendation()
    else:
        text = reply
    if media is not None:
        try:
            await send(media)
            return
        except ActionFailed:
            logger.warning(f"OneBot 拒绝发送 {media.type}，改用文字")
    await send(MessageSegment.text(text))


@matcher.handle()
async def handle(
    bot: Bot,
    event: GroupMessageEvent,
    prefix: Annotated[str, CommandStart()],
    cmd: Annotated[tuple[str, ...], Command()],
    arg: Annotated[Message, CommandArg()],
):
    try:
        reply = await respond(bot, event, cmd[-1], arg.extract_plain_text().strip())
    except (OSError, sqlite3.Error) as exc:
        logger.warning(f"读写歌单失败（{type(exc).__name__}）")
        reply = "歌单暂时不可用，请联系机器人维护者检查数据目录"
    await deliver(matcher.send, reply, prefix)


async def push_daily(now):
    if now.hour != config.what2listen_daily_hour or not store.path.exists():
        return
    for bot in list(get_bots().values()):
        if not isinstance(bot, Bot):
            continue
        ready = await asyncio.to_thread(
            store.run, store.due, bot.self_id, now.date().isoformat()
        )
        for group, song in ready:
            try:

                async def send(segment, bot=bot, group=group):
                    await bot.send_group_msg(group_id=group, message=segment)

                await deliver(send, song)
            except (AdapterException, OSError, asyncio.TimeoutError) as exc:
                logger.warning(f"发送每日推荐失败（{type(exc).__name__}）")


async def ticker():
    while True:
        try:
            await push_daily(datetime.now(timezone(timedelta(hours=8))))
        except (OSError, sqlite3.Error, ValueError) as exc:
            logger.warning(f"检查每日推荐失败（{type(exc).__name__}）")
        await asyncio.sleep(60)


task: asyncio.Task | None = None


@get_driver().on_startup
async def start():
    global task
    task = asyncio.create_task(ticker())


@get_driver().on_shutdown
async def stop():
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
