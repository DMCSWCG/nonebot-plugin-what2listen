"""SQLite operations run off the event loop, one transaction per command."""

import json
import random
import sqlite3
from contextlib import closing
from pathlib import Path

from .discovery import DISCOVERY
from .display import SongList
from .songs import Song

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
 scope TEXT PRIMARY KEY, enabled INTEGER, admins INTEGER, daily INTEGER DEFAULT 0, sent TEXT
);
CREATE TABLE IF NOT EXISTS thresholds (
 scope TEXT PRIMARY KEY, value INTEGER NOT NULL CHECK(value >= 0)
);
CREATE TABLE IF NOT EXISTS songs (
 id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT NOT NULL, owner TEXT NOT NULL,
 name TEXT, artist TEXT, source TEXT, sid TEXT, mid TEXT, key1 TEXT, key2 TEXT,
 UNIQUE(scope,source,key1,key2)
);
CREATE INDEX IF NOT EXISTS by_group ON songs(scope,id);
"""
FIELDS = "name,artist,source,sid,mid"


class Store:
    def __init__(self, path: Path, enabled=True, admins=True, threshold=20):
        self.path = path
        self.enabled = enabled
        self.admins = admins
        self.threshold = threshold

    def run(self, method, *args):
        self.path.parent.mkdir(exist_ok=True, parents=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            return method(db, *args)

    def settings(self, db, scope):
        return db.execute(
            "SELECT COALESCE(enabled,?),COALESCE(admins,?),daily FROM settings WHERE scope=?",
            (self.enabled, self.admins, scope),
        ).fetchone() or (self.enabled, self.admins, False)

    @staticmethod
    def configure(db, scope, key, value):
        if key not in {"enabled", "admins", "daily"}:
            raise ValueError(key)
        db.execute(
            f"INSERT INTO settings(scope,{key}) VALUES(?,?) ON CONFLICT(scope) DO UPDATE SET {key}=excluded.{key}",
            (scope, value),
        )

    @staticmethod
    def add(db, scope, user, song):
        cur = db.execute(
            "INSERT INTO songs(scope,owner,name,artist,source,sid,mid,key1,key2) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
            (
                scope,
                user,
                song.name,
                song.artist,
                song.source,
                song.sid,
                song.mid,
                *song.identity,
            ),
        )
        return cur.lastrowid if cur.rowcount else None

    @staticmethod
    def remove(db, scope, user, manager, number):
        row = db.execute(
            "SELECT owner,name FROM songs WHERE scope=? AND id=?", (scope, number)
        ).fetchone()
        if not row:
            return "本群没有这个编号，请先查看本群歌单"
        if row[0] != user and not manager:
            return "只能删除自己添加的歌曲"
        db.execute("DELETE FROM songs WHERE scope=? AND id=?", (scope, number))
        return f"已删除《{row[1]}》"

    def get_threshold(self, db, scope):
        row = db.execute(
            "SELECT value FROM thresholds WHERE scope=?", (scope,)
        ).fetchone()
        return row[0] if row else self.threshold

    @staticmethod
    def set_threshold(db, scope, value):
        if value is None:
            db.execute("DELETE FROM thresholds WHERE scope=?", (scope,))
        else:
            db.execute("INSERT OR REPLACE INTO thresholds VALUES(?,?)", (scope, value))

    def pick(self, db, scope):
        threshold = self.get_threshold(db, scope)
        if threshold:
            count = db.execute(
                "SELECT COUNT(*) FROM songs WHERE scope=?", (scope,)
            ).fetchone()[0]
            # One slot per group song. All remaining slots share the discovery pool.
            if count < threshold and random.randrange(threshold) >= count:
                rows = db.execute(
                    "SELECT source,sid,name,artist FROM songs WHERE scope=?", (scope,)
                )
                ids, titles = set(), set()
                for source, sid, name, artist in rows:
                    ids.add((source, sid))
                    titles.add((name.casefold(), artist.casefold()))
                candidates = [
                    song
                    for song in DISCOVERY
                    if (song.source, song.sid) not in ids
                    and (song.name.casefold(), song.artist.casefold()) not in titles
                ]
                if candidates:
                    return random.choice(candidates)
        row = db.execute(
            f"SELECT {FIELDS} FROM songs WHERE scope=? ORDER BY RANDOM() LIMIT 1",
            (scope,),
        ).fetchone()
        return Song(*row) if row else None

    @staticmethod
    def page(db, scope, user, page, export=False):
        query = "FROM songs WHERE scope=?"
        params = [scope]
        if user:
            query += " AND owner=?"
            params.append(user)
        total = db.execute("SELECT COUNT(*) " + query, params).fetchone()[0]
        if not total:
            return (
                "你还没有推荐过歌曲"
                if user
                else "本群歌单为空，发送「添加歌曲 歌名 | 歌手」试试"
            )
        pages = (total + 7) // 8
        if not 1 <= page <= pages:
            return f"页码范围为 1 至 {pages}"
        rows = db.execute(
            f"SELECT id,{FIELDS} {query} ORDER BY id LIMIT 8 OFFSET ?",
            (*params, (page - 1) * 8),
        )
        title = "我的推荐" if user else "本群歌单"
        songs = [(number, Song(*row)) for number, *row in rows]
        if not export:
            return SongList(title, songs, total, page, pages)
        lines = [f"{title} · {total} 首 · {page}/{pages}"]
        lines.extend(
            f"{song.name} | {song.artist} {song.link}".rstrip() for _, song in songs
        )
        return "\n".join(lines)

    @staticmethod
    def ranking(db, scope):
        return db.execute(
            "SELECT owner,COUNT(*) AS n FROM songs WHERE scope=? AND owner!='' GROUP BY owner ORDER BY n DESC,MIN(id) LIMIT 10",
            (scope,),
        ).fetchall()

    def import_file(self, db, scope, path):
        if not path.is_file():
            return "请先由机器人维护者放置旧版 music.json"
        if path.stat().st_size > 2_000_000:
            return "旧歌单超过 2 MB"
        rows = json.loads(path.read_bytes())["data"]
        if not isinstance(rows, list):
            raise TypeError("无效的歌单")
        songs = [
            Song(row["name"], row["singer"], row["type"], str(row["song_id"]))
            for row in rows
        ]
        count = sum(bool(self.add(db, scope, "", song)) for song in songs)
        return f"导入 {count} 首，跳过重复 {len(rows) - count} 首"

    def due(self, db, bot_id, date):
        rows = db.execute(
            "SELECT scope FROM settings WHERE daily=1 AND COALESCE(enabled,?) AND COALESCE(sent,'')!=? AND scope LIKE ?",
            (self.enabled, date, f"{bot_id}:%"),
        ).fetchall()
        ready = []
        for (scope,) in rows:
            song = self.pick(db, scope)
            if song:
                db.execute("UPDATE settings SET sent=? WHERE scope=?", (date, scope))
                ready.append((int(scope.split(":")[1]), song))
        return ready
