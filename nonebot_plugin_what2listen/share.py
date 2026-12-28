"""Build a clickable song share using SnowLuma's default card provider."""

import json

import httpx

from .songs import Song

CARD_URL = "https://ss.xingzhige.com/music_card/card"


async def share_card(song: Song) -> str:
    if song.source not in ("qq", "163") or not song.link:
        raise ValueError("歌曲没有平台链接")
    # This provider no longer resolves QQ track IDs. Without a real audio URL,
    # request a link preview instead of advertising an in-chat player.
    payload = {
        "type": song.source,
        "title": song.name,
        "singer": song.artist,
        "url": song.link,
        "image": "",
        "audio": "",
    }
    async with httpx.AsyncClient(timeout=5) as client:
        response = await client.post(CARD_URL, json=payload)
        response.raise_for_status()
    if len(response.content) > 32768:
        raise ValueError("卡片过大")
    card = response.json()
    if not isinstance(card, dict) or card.get("app") != "com.tencent.tuwen.lua":
        raise ValueError("不是分享卡片")
    meta = card.get("meta")
    news = meta.get("news") if isinstance(meta, dict) else None
    if (
        card.get("view") != "news"
        or not isinstance(news, dict)
        or news.get("jumpUrl") != song.link
        or news.get("title") != song.name
        or news.get("desc") != song.artist
        or not isinstance(card.get("config"), dict)
        or not card["config"].get("token")
    ):
        raise ValueError("分享卡片不完整或与歌曲不符")
    return json.dumps(card, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
