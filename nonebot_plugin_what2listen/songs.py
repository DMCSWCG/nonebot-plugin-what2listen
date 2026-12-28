"""Song metadata only. Never fetch audio or accept arbitrary lookup URLs."""

import asyncio
import re
from dataclasses import dataclass

import httpx

LABELS = {"qq": "QQ音乐", "163": "网易云", "local": "手动"}


@dataclass(frozen=True)
class Song:
    name: str
    artist: str
    source: str = "local"
    sid: str = ""
    mid: str = ""

    def __post_init__(self):
        for key in ("name", "artist"):
            value = " ".join(getattr(self, key).split())
            if not 1 <= len(value) <= 100:
                raise ValueError("歌名和歌手各需 1 到 100 个字符")
            object.__setattr__(self, key, value)
        if self.source not in LABELS or (
            self.source != "local" and not re.fullmatch(r"[0-9]{1,20}", self.sid)
        ):
            raise ValueError("无效的歌曲来源或编号")
        if self.mid and not re.fullmatch(r"[a-zA-Z0-9]{1,40}", self.mid):
            raise ValueError("无效的歌曲标识")

    @property
    def text(self):
        return f"{self.name} · {self.artist} [{LABELS[self.source]}]"

    @property
    def link(self):
        if self.source == "163":
            return f"https://music.163.com/song?id={self.sid}"
        if self.source == "qq":
            if self.mid:
                return f"https://y.qq.com/n/ryqq/songDetail/{self.mid}"
            return f"https://i.y.qq.com/v8/playsong.html?songid={self.sid}"
        return ""

    @property
    def identity(self):
        if self.source == "local":
            return (self.name.casefold(), self.artist.casefold())
        return (self.sid, "")

    def recommendation(self):
        return f"今天听这首吧 🎧\n{self.text}\n{self.link}".strip()


async def lookup(client: httpx.AsyncClient, source: str, keyword: str):
    try:
        if source == "qq":
            response = await client.get(
                "https://c.y.qq.com/splcloud/fcgi-bin/smartbox_new.fcg",
                params={"format": "json", "key": keyword},
            )
        else:
            response = await client.get(
                "https://music.163.com/api/cloudsearch/pc",
                params={"type": 1, "limit": 5, "s": keyword},
            )
        response.raise_for_status()
        data = response.json()
        if source == "qq":
            songs = data["data"]["song"]["itemlist"]
        else:
            songs = data["result"].get("songs", [])
        if not isinstance(songs, list):
            return []
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return []
    found = []
    for row in songs:
        try:
            if source == "qq":
                item = Song(
                    row["name"],
                    row["singer"],
                    source,
                    str(row["id"]),
                    row.get("mid", ""),
                )
            else:
                item = Song(
                    row["name"],
                    "/".join(a["name"] for a in row["ar"]),
                    source,
                    str(row["id"]),
                )
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if item not in found:
            found.append(item)
        if len(found) == 3:
            break
    return found


async def search(keyword: str):
    async with httpx.AsyncClient(timeout=6) as client:
        qq, netease = await asyncio.gather(
            lookup(client, "qq", keyword), lookup(client, "163", keyword)
        )
    return qq + netease
