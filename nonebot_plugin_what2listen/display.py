"""Render a playlist on a worker thread, without downloading fonts or covers."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .songs import LABELS, Song


@dataclass(frozen=True)
class SongList:
    title: str
    rows: list[tuple[int, Song]]
    total: int
    page: int = 1
    pages: int = 1
    choices: bool = False

    def hint(self, prefix: str):
        if self.choices:
            return f"90 秒内发送「{prefix}选歌 序号」或「{prefix}选歌 取消」"
        if self.pages > 1:
            target = self.page + 1 if self.page < self.pages else 1
            return f"查看第 {target} 页 · {prefix}{self.title} {target}"
        return f"随机听一首 · {prefix}今天听什么"

    def plain(self, prefix):
        lines = [f"{self.title} · {self.total} 首 · {self.page}/{self.pages}"]
        lines.extend(
            f"{i}." + " " + s.text if self.choices else f"#{i} {s.text}"
            for i, s in self.rows
        )
        return "\n".join([*lines, self.hint(prefix)])


def font_path(preferred: Path | None):
    if preferred:
        return str(preferred)
    for name in (
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    ):
        if Path(name).is_file():
            return name
    raise OSError("未找到中文字体，请设置 WHAT2LISTEN_FONT")


def fit(text, font, width):
    if font.getlength(text) <= width:
        return text
    left, right = 0, len(text)
    while left < right:
        mid = (left + right + 1) // 2
        if font.getlength(text[:mid] + "…") <= width:
            left = mid
        else:
            right = mid - 1
    return text[:left] + "…"


def render(page: SongList, prefix: str, preferred: Path | None = None) -> bytes:
    path = font_path(preferred)

    def font(size):
        return ImageFont.truetype(
            path, size, index=2 if path.endswith("NotoSansCJK-Regular.ttc") else 0
        )

    title, main, sub, small, number = map(font, (54, 35, 27, 25, 31))
    ink = "#202338"
    mint = "#76f0c4"
    height = 206 + 126 * len(page.rows) + 100
    img = Image.new("RGB", (960, height), ink)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((18, 184, 942, height - 18), radius=30, fill="#fbfaf6")

    def label(x, y, text, f, colour, anchor="lm", bold=False):
        d.text((x, y), text, font=f, fill=colour, anchor=anchor, stroke_width=int(bold))

    for i, h in enumerate((10, 26, 39, 19, 30, 12)):
        x = 50 + 10 * i
        d.rounded_rectangle((x, 53 - h // 2, x + 5, 53 + h // 2), radius=3, fill=mint)
    label(122, 52, "今天听什么", sub, mint, bold=True)
    label(48, 122, page.title, title, "white", bold=True)
    label(384, 129, f"共 {page.total} 首", sub, "#bcbfd3")
    for radius, colour in [
        (106, "#393c55"),
        (94, "#27293e"),
        (82, "#393c55"),
        (80, "#27293e"),
        (63, "#393c55"),
        (61, "#27293e"),
        (43, "#ff957e"),
        (11, ink),
    ]:
        d.ellipse((800 - radius, 88 - radius, 800 + radius, 88 + radius), fill=colour)
    d.rectangle((680, 184, 910, 199), fill="#fbfaf6")
    for i, (idx, song) in enumerate(page.rows):
        y = 206 + i * 126
        if i:
            d.line((53, y, 905, y), fill="#e1e0dc", width=2)
        tag = f"{idx:02d}" if page.choices else f"#{idx}"
        nf = number if len(tag) <= 4 else font(max(12, 125 // len(tag)))
        label(99, y + 60, tag, nf, "#555872", "mm", True)
        label(177, y + 41, fit(song.name, main, 535), main, ink, bold=True)
        label(177, y + 88, fit(song.artist, sub, 700), sub, "#65687c")
        bg, fg = {
            "qq": ("#def6e8", "#0a7043"),
            "163": ("#ffe6e0", "#ac3829"),
            "local": ("#e8e5fa", "#5741a4"),
        }[song.source]
        d.rounded_rectangle((745, y + 17, 905, y + 67), radius=24, fill=bg)
        label(825, y + 41, LABELS[song.source], small, fg, "mm")
    d.rounded_rectangle((36, height - 97, 924, height - 34), radius=18, fill="#e9ebf3")
    label(58, height - 67, fit(page.hint(prefix), sub, 746), sub, ink)
    label(893, height - 67, f"{page.page}/{page.pages}", small, "#555872", "rm")
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
