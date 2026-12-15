# -*- coding: utf-8 -*-
"""
티앤씨렌탈 클립 자동 생성기 (5~15초 쇼츠)
------------------------------------------------------------
clips.csv 한 줄 = 클립 1개. 각 줄마다 아래 파일을 만든다.

  output/<번호>_<제목>/
      clip.mp4              ← 네이버 클립에 바로 올릴 9:16 영상
      cover.jpg             ← 커버 이미지
      upload.txt            ← 설명문·해시태그·연결할 블로그 주소
      ae/after_effects.jsx  ← 애프터이펙트에서 같은 영상을 '편집 가능한 레이어'로 다시 만드는 스크립트

사용법
    python make_clips.py                  # clips.csv 전체 생성
    python make_clips.py --only 3,5       # 번호 3, 5만 생성
    python make_clips.py --preview        # 영상 없이 장면 이미지만 빠르게 확인
    python make_clips.py --music bgm.mp3  # 배경음 넣기 (저작권 확보된 음원만)
    python make_clips.py --max-sec 12     # 최대 길이 변경 (기본 15초, 최소 5초)

이미지
    - '이미지폴더' 칸에 폴더를 적으면 그 폴더의 사진을 쓴다.
    - 비어 있고 '이미지검색어'가 있으면 Pexels(무료 상업 이용 가능)에서 자동으로 받아온다.
      → pexels_key.txt 파일에 Pexels API 키를 넣어 두면 된다.
    - 둘 다 없으면 물방울 그라데이션 배경을 쓴다.

문구 규칙
    [대괄호]  → 강조색 + 형광펜 밑줄
    /        → 줄바꿈
    ※로 시작 → 작은 글씨 (비교 기준·조건·출처 표기)
"""
import argparse
import csv
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import visuals  # noqa: E402
import narration  # noqa: E402

# ───────────────────────── 기본 설정 ─────────────────────────
W, H = 1080, 1920
FPS = 30
XF = 0.3                      # 장면 전환(크로스페이드) 시간
PAN = 1.08                    # 배경을 8% 크게 만들어 천천히 이동
BRAND = "티앤씨렌탈"
DEFAULT_BLOG = "https://blog.naver.com/tnc2022"
DEFAULT_END = "자세한 비교는 [블로그]에서"
END_SUB = "아래 블로그 버튼을 눌러 보세요"

LEFT, RIGHT = 96, W - 150     # 오른쪽 버튼·하단 설명 영역을 피한 글자 영역
TEXT_W = RIGHT - LEFT

BASE = Path(__file__).resolve().parent
FONT_DIR = BASE / "fonts"
FONTS = {"m": "Pretendard-Medium", "b": "Pretendard-Bold",
         "eb": "Pretendard-ExtraBold", "k": "Pretendard-Black"}

THEMES = {
    "블루": dict(top=(8, 32, 74), bottom=(0, 122, 170), accent=(255, 214, 10),
                text=(255, 255, 255), card=(0, 18, 45, 150), chip=(255, 214, 10), chip_text=(10, 30, 60),
                dim=0.45),
    "다크": dict(top=(16, 16, 20), bottom=(40, 44, 56), accent=(64, 196, 255),
                text=(255, 255, 255), card=(0, 0, 0, 150), chip=(64, 196, 255), chip_text=(10, 10, 15),
                dim=0.5),
    "화이트": dict(top=(240, 248, 255), bottom=(205, 230, 250), accent=(0, 102, 204),
                 text=(20, 28, 40), card=(255, 255, 255, 210), chip=(0, 102, 204), chip_text=(255, 255, 255),
                 dim=0.15),
    "크리스마스": dict(top=(118, 12, 28), bottom=(12, 64, 44), accent=(255, 211, 92),
                  text=(255, 255, 255), card=(40, 4, 12, 160), chip=(255, 211, 92), chip_text=(90, 8, 20),
                  dim=0.5, xmas=True),
}


def season_theme(today=None):
    """12월 1~25일이면 크리스마스 테마"""
    import datetime as _dt
    d = today or _dt.date.today()
    return "크리스마스" if d.month == 12 and d.day <= 25 else "블루"
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
TOKEN = re.compile(r"\[([^\]]+)\]")


def font(weight, size):
    return ImageFont.truetype(str(FONT_DIR / (FONTS[weight] + ".otf")), size)


# ───────────────────────── 캔버스: 그래픽 레이어 + 글자 레이어 분리 ─────────────────────────
class Scene:
    """그래픽(카드·원·막대)은 PNG로, 글자는 AE에서 수정 가능한 텍스트 레이어 정보로 기록한다."""

    def __init__(self):
        self.gfx = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        self.txt = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        self.g = ImageDraw.Draw(self.gfx)
        self.t = ImageDraw.Draw(self.txt)
        self.runs = []

    def text(self, xy, s, weight, size, color):
        if not s:
            return
        f = font(weight, size)
        col = tuple(color[:3]) + ((color[3],) if len(color) == 4 else (255,))
        self.t.text(xy, s, font=f, fill=col)
        asc, _ = f.getmetrics()
        self.runs.append(dict(text=s, x=round(xy[0], 1), y=round(xy[1] + asc, 1), size=size,
                              font=FONTS[weight], color=[c / 255 for c in col[:3]],
                              opacity=round(col[3] / 255 * 100)))

    def width(self, s, weight, size):
        return self.t.textlength(s, font=font(weight, size))

    def composite(self):
        return Image.alpha_composite(self.gfx, self.txt)


def runs_of(line):
    out, pos = [], 0
    for m in TOKEN.finditer(line):
        if m.start() > pos:
            out.append((line[pos:m.start()], False))
        out.append((m.group(1), True))
        pos = m.end()
    if pos < len(line):
        out.append((line[pos:], False))
    return out


def wrap(sc, text, weight, size, max_w):
    lines = []
    for para in text.split("/"):
        para = para.strip()
        if not para:
            continue
        words, buf, inside = [], "", False
        for ch in para:
            if ch == "[":
                inside = True
            elif ch == "]":
                inside = False
            if ch == " " and not inside:
                words.append(buf)
                buf = ""
            else:
                buf += ch
        if buf:
            words.append(buf)
        cur = ""
        for w in words:
            test = (cur + " " + w).strip()
            if sc.width(TOKEN.sub(r"\1", test), weight, size) <= max_w or not cur:
                cur = test
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
    return lines


def fit(sc, text, weight, size, min_size, max_w, max_lines):
    while size >= min_size:
        lines = wrap(sc, text, weight, size, max_w)
        if len(lines) <= max_lines:
            return size, lines
        size -= 4
    return min_size, wrap(sc, text, weight, min_size, max_w)


def rich_line(sc, x, y, line, weight, size, theme):
    asc, desc = font(weight, size).getmetrics()
    for seg, hi in runs_of(line):
        w = sc.width(seg, weight, size)
        if hi:
            sc.g.rectangle([x - 4, y + asc * 0.74, x + w + 4, y + asc + desc * 0.35],
                           fill=theme["accent"] + (70,))
        sc.text((x, y), seg, weight, size, theme["accent"] if hi else theme["text"])
        x += w


# ───────────────────────── 장면 디자인 ─────────────────────────
def progress(sc, theme, idx, total):
    gap, y, h = 10, 120, 8
    seg = (W - LEFT - 96 - gap * (total - 1)) / total
    for i in range(total):
        x0 = LEFT + i * (seg + gap)
        if i <= idx:
            col = theme["accent"] + (255,)
        else:
            col = (0, 0, 0, 40) if theme is THEMES["화이트"] else (255, 255, 255, 70)
        sc.g.rounded_rectangle([x0, y, x0 + seg, y + h], radius=4, fill=col)


def footer(sc, theme):
    sc.text((LEFT, H - 300), BRAND, "b", 34, theme["text"] + (200,))


def icon_colors(theme):
    if theme is THEMES["화이트"]:
        return theme["accent"], (255, 200, 0), (255, 255, 255)
    return (255, 255, 255), theme["accent"], theme["chip_text"]


PRODUCT_IMG = {"path": None}   # 현재 클립의 제품 이미지 (있으면 아이콘 대신 사용)


def product_card(path, size, pad=0.06):
    """흰 둥근 카드 위에 제품 사진 (그림자 포함)"""
    im = Image.open(path).convert("RGB")
    card = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sh = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([size * .03, size * .05, size * .97, size * .99], radius=int(size * .09),
                                         fill=(0, 0, 0, 110))
    card = Image.alpha_composite(card, sh.filter(ImageFilter.GaussianBlur(size * .025)))
    body = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(body).rounded_rectangle([size * .02, size * .02, size * .98, size * .96], radius=int(size * .09),
                                           fill=(255, 255, 255, 255))
    card = Image.alpha_composite(card, body)
    inner = int(size * (0.94 - 2 * pad))
    s_ = min(inner / im.width, inner / im.height)
    pic = im.resize((max(1, int(im.width * s_)), max(1, int(im.height * s_))), Image.LANCZOS)
    mask = Image.new("L", pic.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, pic.width, pic.height], radius=int(size * .06), fill=255)
    card.paste(pic, ((size - pic.width) // 2, int(size * .02) + (int(size * .94) - pic.height) // 2), mask)
    return card


def put_icon(sc, theme, text, x, y, size, name=None):
    if PRODUCT_IMG["path"] and name != "__icon_only__":
        sc.gfx.alpha_composite(product_card(PRODUCT_IMG["path"], int(size)), (int(x), int(y)))
        return "product"
    if name == "__icon_only__":
        name = None
    name = name or visuals.choose(text)
    m, a, k = icon_colors(theme)
    ic = visuals.render_icon(name, size, m, a, k, font=font)
    sc.gfx.alpha_composite(ic, (int(x), int(y)))
    return name


def photo_block(path, size):
    im = Image.open(path).convert("RGB")
    s_ = max(size / im.width, size / im.height)
    im = im.resize((math.ceil(im.width * s_), math.ceil(im.height * s_)), Image.LANCZOS)
    l, t = (im.width - size) // 2, (im.height - size) // 2
    im = im.crop((l, t, l + size, t + size)).convert("RGBA")
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size, size], radius=int(size * .06), fill=255)
    out = Image.new("RGBA", (size + 60, size + 60), (0, 0, 0, 0))
    sh = Image.new("RGBA", out.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([30, 44, 30 + size, 44 + size], radius=int(size * .06), fill=(0, 0, 0, 140))
    out = Image.alpha_composite(out, sh.filter(ImageFilter.GaussianBlur(18)))
    out.paste(im, (30, 30), mask)
    return out


def scene_hook(row, theme, idx, total):
    sc = Scene()
    progress(sc, theme, idx, total)
    has_photo = bool(row.get("배경사진")) and Path(row["배경사진"]).exists()
    y = 330 if has_photo else 540
    tag = row.get("대상", "")
    if tag:
        size = 38
        tw = sc.width(tag, "b", size)
        sc.g.rounded_rectangle([LEFT, y, LEFT + tw + 48, y + size + 34], radius=36, fill=theme["chip"])
        sc.text((LEFT + 24, y + 14), tag, "b", size, theme["chip_text"])
        y += size + 34 + 50
    size, lines = fit(sc, row["후킹문구"], "k", 100 if has_photo else 116, 72, TEXT_W, 3 if has_photo else 4)
    for ln in lines:
        rich_line(sc, LEFT, y, ln, "k", size, theme)
        y += int(size * 1.28)
    if row.get("부제"):
        y += 20
        sc.text((LEFT, y), row["부제"], "b", 44, theme["text"] + (215,))
        y += 70
    room = (H - 340) - (y + 70)
    if has_photo:
        size = int(min(900, (H - 250) - (y + 40)))
        if size > 300:
            blk = photo_block(row["배경사진"], size)
            sc.gfx.alpha_composite(blk, (int((W - size) / 2 - 30), int(y + 10)))
        room = 0
    if room >= 240:
        isz = min(460, room)
        put_icon(sc, theme, row.get("아이콘") or row["후킹문구"], W - 150 - isz + 40, y + 70, isz,
                 name=row.get("아이콘") or None)
    footer(sc, theme)
    return sc


def scene_point(text, num, theme, idx, total):
    sc = Scene()
    progress(sc, theme, idx, total)
    main_parts, notes = [], []
    for part in text.split("/"):
        (notes if part.strip().startswith("※") else main_parts).append(part.strip())
    size, lines = fit(sc, "/".join(main_parts), "eb", 88, 56, TEXT_W - 80, 4)
    lh = int(size * 1.32)
    note_lines = []
    for n in notes:
        note_lines += wrap(sc, n, "m", 34, TEXT_W - 80)
    block_h = 150 + len(lines) * lh + (30 + len(note_lines) * 48 if note_lines else 0) + 70
    top = max(380, (H - block_h) // 2 - 80)
    sc.g.rounded_rectangle([LEFT - 20, top, RIGHT + 20, top + block_h], radius=44, fill=theme["card"])
    r = 52
    cx, cy = LEFT + 40 + r, top + 60 + r
    sc.g.ellipse([cx - r, cy - r, cx + r, cy + r], fill=theme["accent"])
    s = str(num)
    sc.text((cx - sc.width(s, "k", 60) / 2, cy - 38), s, "k", 60, theme["chip_text"])
    put_icon(sc, theme, text, RIGHT - 170, top + 24, 170)
    y = top + 60 + 2 * r + 40
    for ln in lines:
        rich_line(sc, LEFT + 40, y, ln, "eb", size, theme)
        y += lh
    if note_lines:
        y += 30
        for n in note_lines:
            sc.text((LEFT + 40, y), n, "m", 34, theme["text"] + (190,))
            y += 48
    footer(sc, theme)
    return sc


def split_notes(text):
    main, notes = [], []
    for part in text.split("/"):
        (notes if part.strip().startswith("※") else main).append(part.strip())
    return "/".join(main), notes


def card_frame(sc, theme, top, block_h):
    sc.g.rounded_rectangle([LEFT - 20, top, RIGHT + 20, top + block_h], radius=44, fill=theme["card"])


def scene_stat(text, num, theme, idx, total):
    """숫자:값|설명  → 큰 숫자 강조 장면"""
    sc = Scene()
    progress(sc, theme, idx, total)
    body, notes = split_notes(text)
    body = body.split(":", 1)[1]
    value, _, caption = body.partition("|")
    value, caption = value.strip(), caption.strip()
    vsize = 220
    while sc.width(value, "k", vsize) > TEXT_W - 80 and vsize > 96:
        vsize -= 8
    csize, clines = fit(sc, caption, "eb", 64, 44, TEXT_W - 80, 3)
    note_lines = []
    for n in notes:
        note_lines += wrap(sc, n, "m", 34, TEXT_W - 80)
    block_h = 60 + 150 + vsize + 30 + len(clines) * int(csize * 1.3) + (20 + len(note_lines) * 48) + 60
    top = max(360, (H - block_h) // 2 - 80)
    card_frame(sc, theme, top, block_h)
    put_icon(sc, theme, caption + value, RIGHT - 170, top + 24, 170)
    y = top + 60
    sc.text((LEFT + 40, y), f"POINT {num}", "k", 40, theme["accent"])
    y += 150 - 40
    sc.text((LEFT + 40, y - vsize * 0.12), value, "k", vsize, theme["accent"])
    y += vsize + 30
    for ln in clines:
        rich_line(sc, LEFT + 40, y, ln, "eb", csize, theme)
        y += int(csize * 1.3)
    y += 20
    for n in note_lines:
        sc.text((LEFT + 40, y), n, "m", 34, theme["text"] + (190,))
        y += 48
    footer(sc, theme)
    return sc


TABLE_RE = re.compile(r"^표(?:\((.*?)\))?:(.*)$", re.S)


def scene_table(text, num, theme, idx, total):
    """표(제목):머리1|머리2;값1|값2;...  → 비교표 장면"""
    sc = Scene()
    progress(sc, theme, idx, total)
    body, notes = split_notes(text)
    m = TABLE_RE.match(body)
    title, spec = (m.group(1) or "").strip(), m.group(2)
    rows = [[c.strip() for c in r.split("|")] for r in spec.split(";") if r.strip()]
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    tw = TEXT_W - 40
    first = 0.42 if ncol > 1 else 1.0
    widths = [tw * first] + [tw * (1 - first) / (ncol - 1)] * (ncol - 1) if ncol > 1 else [tw]
    size = 50
    while size > 30:
        ok = all(sc.width(TOKEN.sub(r"\1", r[c]), "eb", size) <= widths[c] - 36 for r in rows for c in range(ncol))
        if ok:
            break
        size -= 2
    rh = int(size * 2.1)
    note_lines = []
    for n in notes:
        note_lines += wrap(sc, n, "m", 34, TEXT_W - 40)
    th = 60 + (90 if title else 0) + rh * len(rows) + (30 + len(note_lines) * 48 if note_lines else 0) + 50
    top = max(340, (H - th) // 2 - 80)
    card_frame(sc, theme, top, th)
    x0, y = LEFT, top + 50
    if title:
        rich_line(sc, x0 + 10, y, title, "k", 52, theme)
        y += 90
    light = theme is THEMES["화이트"]
    for ri, r in enumerate(rows):
        if ri == 0:
            sc.g.rounded_rectangle([x0, y, x0 + tw, y + rh], radius=18, fill=theme["accent"] + (255,))
        elif ri % 2 == 0:
            sc.g.rectangle([x0, y, x0 + tw, y + rh], fill=((0, 0, 0, 18) if light else (255, 255, 255, 22)))
        cx = x0
        for ci, cell in enumerate(r):
            weight = "k" if ri == 0 or ci == 0 else "eb"
            col = theme["chip_text"] if ri == 0 else theme["text"]
            plain = TOKEN.sub(r"\1", cell)
            ty = y + (rh - size * 1.2) / 2
            if ri == 0:
                sc.text((cx + 18, ty), plain, weight, size, col)
            else:
                # 강조 셀은 강조색
                hi = "[" in cell
                sc.text((cx + 18, ty), plain, weight, size, theme["accent"] if hi else col)
            cx += widths[ci]
        y += rh
    if note_lines:
        y += 30
        for n in note_lines:
            sc.text((x0 + 10, y), n, "m", 34, theme["text"] + (190,))
            y += 48
    footer(sc, theme)
    return sc


def scene_any(text, num, theme, idx, total):
    if text.startswith("숫자:"):
        return scene_stat(text, num, theme, idx, total)
    if TABLE_RE.match(split_notes(text)[0]):
        return scene_table(text, num, theme, idx, total)
    return scene_point(text, num, theme, idx, total)


def scene_end(row, theme, idx, total):
    sc = Scene()
    progress(sc, theme, idx, total)
    size, lines = fit(sc, row.get("마무리문구") or DEFAULT_END, "k", 104, 64, TEXT_W, 3)
    y = 660
    for ln in lines:
        rich_line(sc, LEFT, y, ln, "k", size, theme)
        y += int(size * 1.3)
    y += 50
    sc.text((LEFT, y), row.get("마무리부제") or END_SUB, "b", 46, theme["text"] + (225,))
    y += 80
    if row.get("마무리주석"):
        for n in wrap(sc, row["마무리주석"], "m", 34, TEXT_W):
            sc.text((LEFT, y), n, "m", 34, theme["text"] + (190,))
            y += 46
    y += 30
    ax = LEFT + 40
    sc.g.polygon([(ax - 34, y), (ax + 34, y), (ax, y + 46)], fill=theme["accent"])
    if PRODUCT_IMG["path"]:
        put_icon(sc, theme, "", (W - 440) // 2 - 20, y + 60, 440)
    else:
        put_icon(sc, theme, "", W - 150 - 340 + 30, y + 40, 340, name=row.get("마무리아이콘") or "board")
    footer(sc, theme)
    return sc


# ───────────────────────── 배경 ─────────────────────────
def gradient_bg(theme, seed):
    top, bot = theme["top"], theme["bottom"]
    col = Image.new("RGB", (1, H))
    for y in range(H):
        t = y / (H - 1)
        col.putpixel((0, y), tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    img = col.resize((W, H)).convert("RGBA")
    rnd = random.Random(str(seed))
    over = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    if theme.get("xmas"):
        # 전구 불빛(보케) + 작은 눈송이
        lights = [(255, 211, 92), (255, 90, 90), (120, 230, 140), (255, 240, 200)]
        for _ in range(26):
            r = rnd.randint(18, 70)
            cx, cy = rnd.randint(-30, W + 30), rnd.randint(-30, H + 30)
            c = rnd.choice(lights)
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=c + (rnd.randint(40, 90),))
        over = over.filter(ImageFilter.GaussianBlur(14))
        d = ImageDraw.Draw(over)
        for _ in range(90):
            r = rnd.uniform(1.5, 4.5)
            cx, cy = rnd.uniform(0, W), rnd.uniform(0, H)
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, rnd.randint(90, 200)))
        return Image.alpha_composite(img, over).convert("RGB")
    for _ in range(14):
        r = rnd.randint(30, 170)
        cx, cy = rnd.randint(-50, W + 50), rnd.randint(-50, H + 50)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, rnd.randint(14, 34)))
    return Image.alpha_composite(img, over.filter(ImageFilter.GaussianBlur(6))).convert("RGB")


def photo_bg_hook(path, theme):
    """첫 장면용 배경: 같은 사진을 흐리고 어둡게 (선명한 사진은 장면 위에 따로 올린다)"""
    im = Image.open(path).convert("RGB")
    s_ = max(W / im.width, H / im.height)
    im = im.resize((math.ceil(im.width * s_), math.ceil(im.height * s_)), Image.LANCZOS)
    l, t = (im.width - W) // 2, (im.height - H) // 2
    im = im.crop((l, t, l + W, t + H)).filter(ImageFilter.GaussianBlur(28))
    return Image.blend(im, Image.new("RGB", (W, H), tuple(int(c * 0.4) for c in theme["top"])), 0.6)


def photo_bg_hook_old(path, theme):
    im = Image.open(path).convert("RGB")
    s_ = max(W / im.width, H / im.height)
    im = im.resize((math.ceil(im.width * s_), math.ceil(im.height * s_)), Image.LANCZOS)
    l, t = (im.width - W) // 2, (im.height - H) // 2
    im = im.crop((l, t, l + W, t + H))
    grad = Image.new("L", (1, H))
    for y in range(H):
        f = y / H
        a = 0.78 if f < 0.45 else (0.78 - (f - 0.45) * 1.1 if f < 0.75 else 0.45)
        grad.putpixel((0, y), int(255 * max(0.35, a)))
    grad = grad.resize((W, H))
    top = Image.new("RGB", (W, H), tuple(int(c * 0.35) for c in theme["top"]))
    return Image.composite(top, im, grad)


def photo_bg(path, theme):
    im = Image.open(path).convert("RGB")
    s = max(W / im.width, H / im.height)
    im = im.resize((math.ceil(im.width * s), math.ceil(im.height * s)), Image.LANCZOS)
    l, t = (im.width - W) // 2, (im.height - H) // 2
    im = im.crop((l, t, l + W, t + H))
    # 사진 위 글자가 잘 보이도록 충분히 어둡게
    return Image.blend(im, Image.new("RGB", (W, H), (0, 0, 0)), max(theme["dim"], 0.55))


def list_images(folder):
    if not folder:
        return []
    p = Path(folder)
    if not p.is_absolute():
        p = BASE / p
    return sorted(f for f in p.iterdir() if f.suffix.lower() in IMG_EXT) if p.is_dir() else []


def pexels_key():
    k = os.environ.get("PEXELS_API_KEY", "").strip()
    f = BASE / "pexels_key.txt"
    if not k and f.exists():
        k = f.read_text(encoding="utf-8").strip()
    return k


def fetch_pexels(query, need, seed):
    """Pexels에서 세로 사진을 받아 images_cache/<검색어>/ 에 저장. 같은 검색어는 다시 받지 않는다."""
    cache = BASE / "images_cache" / re.sub(r"[^0-9A-Za-z가-힣_-]", "_", query)
    cache.mkdir(parents=True, exist_ok=True)
    have = sorted(f for f in cache.iterdir() if f.suffix.lower() in IMG_EXT)
    credits_file = cache / "credits.json"
    credits = json.loads(credits_file.read_text(encoding="utf-8")) if credits_file.exists() else {}
    key = pexels_key()
    if len(have) < need + 2 and key:
        url = "https://api.pexels.com/v1/search?" + urllib.parse.urlencode(
            {"query": query, "orientation": "portrait", "per_page": 15, "size": "large"})
        try:
            req = urllib.request.Request(url, headers={"Authorization": key, "User-Agent": "tnc-clip-maker/1.0"})
            data = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
            for ph in data.get("photos", []):
                fn = cache / f"{ph['id']}.jpg"
                if not fn.exists():
                    src = ph["src"].get("large2x") or ph["src"]["original"]
                    r = urllib.request.Request(src, headers={"User-Agent": "tnc-clip-maker/1.0"})
                    fn.write_bytes(urllib.request.urlopen(r, timeout=30).read())
                credits[fn.name] = f"{ph.get('photographer', '')} / {ph.get('url', '')}"
            credits_file.write_text(json.dumps(credits, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception as e:
            print(f"    ! Pexels 이미지 받기 실패({query}): {e}")
        have = sorted(f for f in cache.iterdir() if f.suffix.lower() in IMG_EXT)
    if not have:
        return [], {}
    rnd = random.Random(str(seed))
    rnd.shuffle(have)                      # 같은 검색어라도 클립마다 다른 사진 순서
    return have[:max(need, 1)], credits


# ───────────────────────── 장면 길이 (5~15초) ─────────────────────────
def plain_len(text):
    t = re.sub(r"^(숫자|표(\(.*?\))?):", "", text)
    t = "/".join(x for x in t.split("/") if not x.strip().startswith("※"))
    return len(TOKEN.sub(r"\1", t).replace("/", "").replace(" ", "").replace("|", "").replace(";", ""))


def plan_durations(hook, points, max_sec, min_sec):
    d = [max(1.6, min(2.4, 1.0 + plain_len(hook) * 0.06))]
    for p in points:
        if p.startswith("표"):
            d.append(max(3.2, min(4.4, 1.6 + plain_len(p) * 0.045)))
        elif p.startswith("숫자:"):
            d.append(max(2.4, min(3.4, 1.4 + plain_len(p) * 0.05)))
        else:
            d.append(max(1.8, min(3.2, 1.0 + plain_len(p) * 0.065)))
    d += [1.8]
    total = sum(d) + XF
    if total > max_sec:                     # 길면 비율대로 줄인다 (장면당 최소 1.2초)
        k = (max_sec - XF) / sum(d)
        d = [max(1.2, x * k) for x in d]
    elif total < min_sec:
        k = (min_sec - XF) / sum(d)
        d = [x * k for x in d]
    return [round(x, 2) for x in d]


# ───────────────────────── After Effects 스크립트 ─────────────────────────
AE_TEMPLATE = r"""// 티앤씨렌탈 클립 → After Effects 편집용 스크립트
// 사용법: After Effects > 파일 > 스크립트 > 스크립트 파일 실행 > 이 파일 선택
// 글자는 모두 '텍스트 레이어'로 만들어지므로 더블클릭해서 바로 수정할 수 있습니다.
// 카드·번호 원·진행 막대 등 그래픽은 gfx_XX.png (포토샵에서 수정 가능) 입니다.
// 폰트: fonts 폴더의 Pretendard를 먼저 설치하세요.
(function () {
    var D = __DATA__;
    var base = File($.fileName).parent;
    app.beginUndoGroup("TNC Clip Import");
    var proj = app.project ? app.project : app.newProject();
    var folder = proj.items.addFolder(D.name);
    var comp = proj.items.addComp(D.name, D.W, D.H, 1, D.total, D.fps);
    comp.parentFolder = folder;
    comp.bgColor = [0, 0, 0];

    function imp(fname) {
        var f = new File(base.fsName + "/" + fname);
        var io = new ImportOptions(f);
        var item = proj.importFile(io);
        item.parentFolder = folder;
        return item;
    }
    function rgb(c) { return [c[0], c[1], c[2]]; }

    for (var i = 0; i < D.scenes.length; i++) {
        var s = D.scenes[i];
        var st = s.start, en = s.start + s.len;

        // 1) 배경 (천천히 이동)
        var bg = comp.layers.add(imp(s.bg));
        bg.name = "배경 " + (i + 1);
        bg.startTime = 0; bg.inPoint = st; bg.outPoint = en;
        var bp = bg.property("ADBE Transform Group").property("ADBE Position");
        bp.setValueAtTime(st, s.pan0); bp.setValueAtTime(en, s.pan1);
        if (i > 0) {
            var bo = bg.property("ADBE Transform Group").property("ADBE Opacity");
            bo.setValueAtTime(st, 0); bo.setValueAtTime(st + D.xf, 100);
        }

        // 2) 그래픽 (카드·원·막대)
        var g = comp.layers.add(imp(s.gfx));
        g.name = "그래픽 " + (i + 1);
        g.startTime = 0; g.inPoint = st; g.outPoint = en;
        var gp = g.property("ADBE Transform Group").property("ADBE Position");
        gp.setValueAtTime(st, [D.W / 2, D.H / 2 + 50]);
        gp.setValueAtTime(st + 0.5, [D.W / 2, D.H / 2]);
        var go = g.property("ADBE Transform Group").property("ADBE Opacity");
        go.setValueAtTime(st + 0.15, 0); go.setValueAtTime(st + 0.5, 100);

        // 3) 글자 (편집 가능한 텍스트 레이어)
        for (var k = 0; k < s.texts.length; k++) {
            var r = s.texts[k];
            var tl = comp.layers.addText(r.text);
            tl.name = "글자 " + (i + 1) + "-" + (k + 1) + " " + r.text.substr(0, 12);
            tl.startTime = 0; tl.inPoint = st; tl.outPoint = en;
            var sp = tl.property("ADBE Text Properties").property("ADBE Text Document");
            var td = sp.value;
            td.resetCharStyle();
            td.font = r.font;
            td.fontSize = r.size;
            td.applyFill = true;
            td.fillColor = rgb(r.color);
            td.applyStroke = false;
            td.justification = ParagraphJustification.LEFT_JUSTIFY;
            sp.setValue(td);
            var tp = tl.property("ADBE Transform Group").property("ADBE Position");
            tp.setValueAtTime(st, [r.x, r.y + 50]);
            tp.setValueAtTime(st + 0.5, [r.x, r.y]);
            var to = tl.property("ADBE Transform Group").property("ADBE Opacity");
            to.setValueAtTime(st + 0.15, 0); to.setValueAtTime(st + 0.5, r.opacity);
        }
    }
    comp.openInViewer();
    app.endUndoGroup();
    alert("완료: '" + D.name + "' 컴포지션이 만들어졌습니다.\n배경음은 클립 에디터 또는 AE에서 추가하세요.");
})();
"""


PS_TEMPLATE = r"""// 티앤씨렌탈 클립 → Photoshop 장면별 PSD 만들기
// 사용법: Photoshop > 파일 > 스크립트 > 찾아보기 > 이 파일 선택
// 장면마다 scene_XX.psd 가 이 폴더에 만들어집니다.
//   레이어 구성: 배경(사진/그라데이션) · 그래픽(카드·아이콘·표) · 글자(텍스트 레이어, 수정 가능)
// 폰트: fonts 폴더의 Pretendard를 먼저 설치하세요.
(function () {
    var D = __DATA__;
    var base = File($.fileName).parent;
    var oldRuler = app.preferences.rulerUnits, oldType = app.preferences.typeUnits;
    app.preferences.rulerUnits = Units.PIXELS;
    app.preferences.typeUnits = TypeUnits.PIXELS;
    var oldDlg = app.displayDialogs;
    app.displayDialogs = DialogModes.NO;
    for (var i = 0; i < D.scenes.length; i++) {
        var s = D.scenes[i];
        var doc = app.open(new File(base.fsName + "/" + s.bg));
        doc.resizeImage(undefined, undefined, 72, ResampleMethod.NONE);
        doc.resizeCanvas(UnitValue(D.W, "px"), UnitValue(D.H, "px"), AnchorPosition.MIDDLECENTER);
        doc.activeLayer.isBackgroundLayer = false;
        doc.activeLayer.name = "배경";
        var g = app.open(new File(base.fsName + "/" + s.gfx));
        g.activeLayer.duplicate(doc, ElementPlacement.PLACEATBEGINNING);
        g.close(SaveOptions.DONOTSAVECHANGES);
        app.activeDocument = doc;
        doc.activeLayer = doc.layers[0];
        doc.activeLayer.name = "그래픽 (카드·아이콘·표)";
        var grp = doc.layerSets.add();
        grp.name = "글자";
        for (var k = s.texts.length - 1; k >= 0; k--) {
            var r = s.texts[k];
            var L = grp.artLayers.add();
            L.kind = LayerKind.TEXT;
            L.name = r.text;
            var t = L.textItem;
            t.contents = r.text;
            t.font = r.font;
            t.size = UnitValue(r.size, "px");
            var c = new SolidColor();
            c.rgb.red = Math.round(r.color[0] * 255);
            c.rgb.green = Math.round(r.color[1] * 255);
            c.rgb.blue = Math.round(r.color[2] * 255);
            t.color = c;
            t.justification = Justification.LEFT;
            t.position = [UnitValue(r.x, "px"), UnitValue(r.y, "px")];
            L.opacity = r.opacity;
        }
        var out = new File(base.fsName + "/scene_" + (i < 10 ? "0" : "") + i + ".psd");
        doc.saveAs(out, new PhotoshopSaveOptions(), true);
        doc.close(SaveOptions.DONOTSAVECHANGES);
    }
    app.preferences.rulerUnits = oldRuler;
    app.preferences.typeUnits = oldType;
    app.displayDialogs = oldDlg;
    alert("완료: 장면 PSD " + D.scenes.length + "개가 만들어졌습니다.");
})();
"""


def write_ps(out_dir, name, scenes_meta):
    data = dict(name=name, W=W, H=H, scenes=scenes_meta)
    js = json.dumps(data, ensure_ascii=True)
    (out_dir / "ae" / "photoshop_psd.jsx").write_text(PS_TEMPLATE.replace("__DATA__", js), encoding="utf-8")


def write_ae(out_dir, name, scenes_meta, total):
    data = dict(name=name, W=W, H=H, fps=FPS, xf=XF, total=round(total, 2), scenes=scenes_meta)
    js = json.dumps(data, ensure_ascii=True)
    (out_dir / "ae" / "after_effects.jsx").write_text(AE_TEMPLATE.replace("__DATA__", js), encoding="utf-8")


# ───────────────────────── 렌더링 ─────────────────────────
SOUND_DIR = BASE / "sounds"


def snow_layer():
    """세로로 두 배 긴 눈 그림 (반복해서 내려오게 해 눈 내리는 효과)"""
    p = BASE / "assets" / "snow_layer.png"
    if p.exists():
        return p
    p.parent.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(42)
    tile = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    for _ in range(140):
        r = rnd.uniform(2, 7)
        cx, cy = rnd.uniform(0, W), rnd.uniform(0, H)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, rnd.randint(120, 230)))
    tile = tile.filter(ImageFilter.GaussianBlur(0.8))
    full = Image.new("RGBA", (W, H * 2), (0, 0, 0, 0))
    full.paste(tile, (0, 0))
    full.paste(tile, (0, H))
    full.save(p)
    return p


def pick_bgm(seed, xmas=False):
    """sounds/bgm 폴더의 음원 중 하나를 클립마다 돌아가며 고른다 (직접 넣은 음원도 사용 가능)"""
    folder = SOUND_DIR / "bgm"
    files = sorted(f for f in folder.glob("*") if f.suffix.lower() in (".wav", ".mp3", ".m4a")) if folder.is_dir() else []
    xm = [f for f in files if "christmas" in f.name.lower() or "xmas" in f.name.lower()]
    if xmas and xm:
        return xm[sum(ord(c) for c in str(seed)) % len(xm)]
    files = [f for f in files if f not in xm] or files
    if not files:
        return None
    return files[sum(ord(c) for c in str(seed)) % len(files)]


def plan_sfx(points, durs):
    """장면 전환 '휙', 마지막 장면 '띵' (삐 소리처럼 들리는 '톡'은 사용하지 않음)"""
    if not (SOUND_DIR / "sfx").is_dir():
        return []
    plan, start = [], 0.0
    for i, du in enumerate(durs):
        if i > 0:
            plan.append(("whoosh", start - 0.12))
        if i == len(durs) - 1:
            plan.append(("ding", start + 0.35))
        start += du
    return [(n, t) for n, t in plan if (SOUND_DIR / "sfx" / f"{n}.wav").exists()]


def ffmpeg_bin():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        sys.exit("ffmpeg를 찾을 수 없습니다. README의 설치 방법을 확인해 주세요.")


def pan_xy(i, L):
    """ffmpeg crop 위치(t=0, t=L)와 AE 위치 키프레임을 같은 규칙으로 계산."""
    bw, bh = int(W * PAN), int(H * PAN)
    dx, dy = bw - W, bh - H
    direction = 1 if i % 2 == 0 else -1
    def crop(t):
        return (dx / 2 + direction * (dx / 2 - 2) * (t / L - 0.5),
                dy / 2 - (dy / 2 - 2) * (t / L - 0.5))
    c0, c1 = crop(0), crop(L)
    ae0 = [bw / 2 - c0[0], bh / 2 - c0[1]]
    ae1 = [bw / 2 - c1[0], bh / 2 - c1[1]]
    xexpr = f"{dx/2}+{direction}*{dx/2 - 2}*(t/{L:.2f}-0.5)"
    yexpr = f"{dy/2}-{dy/2 - 2}*(t/{L:.2f}-0.5)"
    return xexpr, yexpr, [round(v, 1) for v in ae0], [round(v, 1) for v in ae1]


def render_clip(row, out_dir, args):
    theme = THEMES.get(row.get("테마", ""), THEMES["블루"])
    seed = row.get("번호", "0")
    pts = [row[f"장면{i}"] for i in range(1, 5) if row.get(f"장면{i}")]
    total_scenes = len(pts) + 2
    durs = plan_durations(row["후킹문구"], pts, args.max_sec, args.min_sec)

    # ── 나레이션(읽어주기): 장면별 문장 → 음성, 읽는 시간에 맞춰 장면 길이 조정 ──
    voices = None
    if not args.preview and getattr(args, "voice", "off") not in ("off", None):
        hook_say = row.get("나레이션0") or narration.clean(row["후킹문구"] + ("/" + row["부제"] if row.get("부제") else ""))
        pt_say = [row.get(f"나레이션{i}") or narration.scene_text(p) for i, p in enumerate(pts, 1)]
        end_say = row.get("나레이션끝") or narration.clean(row.get("마무리문구") or DEFAULT_END)
        voices = narration.make_scene_voices([hook_say] + pt_say + [end_say], out_dir / "ae" / "voice", args.voice)
        if voices:
            durs = [round(max(d, v + 0.5), 2) for d, (_, v) in zip(durs, voices)]
            if sum(durs) + XF > 20:
                print(f"    ! 나레이션 때문에 {sum(durs) + XF:.1f}초가 됐습니다. 문장을 줄이면 더 짧아져요.")

    imgs, credits = list_images(row.get("이미지폴더", "")), {}
    if not imgs and row.get("이미지검색어"):
        imgs, credits = fetch_pexels(row["이미지검색어"], total_scenes, seed)
    hook_photo = row.get("배경사진", "")
    if hook_photo and not Path(hook_photo).is_absolute():
        hook_photo = str(BASE / hook_photo)
    prod = row.get("제품이미지", "")
    if prod and not Path(prod).is_absolute():
        prod = str(BASE / prod)
    PRODUCT_IMG["path"] = prod if prod and Path(prod).exists() else None
    if (imgs or hook_photo) and theme is THEMES["화이트"]:
        theme = THEMES["블루"]            # 사진 배경에서는 흰 글자 테마로 자동 전환

    scenes = [scene_hook(row, theme, 0, total_scenes)]
    scenes += [scene_any(p, i, theme, i, total_scenes) for i, p in enumerate(pts, 1)]
    scenes.append(scene_end(row, theme, total_scenes - 1, total_scenes))

    ae_dir = out_dir / "ae"
    ae_dir.mkdir(parents=True, exist_ok=True)
    base_bg = gradient_bg(theme, seed)
    used = []
    meta, start = [], 0.0
    for i, (sc, du) in enumerate(zip(scenes, durs)):
        src = imgs[i % len(imgs)] if imgs else None
        if i == 0 and hook_photo and Path(hook_photo).exists():
            bg = photo_bg_hook(hook_photo, theme)
        else:
            bg = photo_bg(src, theme) if src else base_bg
        if src:
            used.append(src.name)
        big = bg.resize((int(W * PAN), int(H * PAN)), Image.LANCZOS)
        big.save(ae_dir / f"bg_{i:02d}.jpg", quality=90)
        sc.gfx.save(ae_dir / f"gfx_{i:02d}.png")
        sc.composite().save(ae_dir / f"_fg_{i:02d}.png")
        L = du + XF
        _, _, a0, a1 = pan_xy(i, L)
        meta.append(dict(start=round(start, 2), len=round(L, 2), bg=f"bg_{i:02d}.jpg",
                         gfx=f"gfx_{i:02d}.png", pan0=a0, pan1=a1, texts=sc.runs))
        start += du
        if i == 0:
            Image.alpha_composite(bg.convert("RGBA"), sc.composite()).convert("RGB").save(
                out_dir / "cover.jpg", quality=92)
    total_len = sum(durs) + XF
    write_ae(out_dir, out_dir.name, meta, total_len)
    write_ps(out_dir, out_dir.name, meta)

    if args.preview:
        for i in range(len(scenes)):
            b = Image.open(ae_dir / f"bg_{i:02d}.jpg").resize((W, H))
            Image.alpha_composite(b.convert("RGBA"), Image.open(ae_dir / f"_fg_{i:02d}.png")).convert("RGB").save(
                out_dir / f"preview_{i:02d}.jpg", quality=85)
    else:
        cmd = [ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error"]
        for i, du in enumerate(durs):
            cmd += ["-loop", "1", "-t", f"{du + XF:.2f}", "-i", str(ae_dir / f"bg_{i:02d}.jpg")]
            cmd += ["-loop", "1", "-t", f"{du + XF:.2f}", "-i", str(ae_dir / f"_fg_{i:02d}.png")]
        n = len(durs)
        # ── 소리: 배경음악 + 효과음 (sounds 폴더, 자체 제작 음원) ──
        no_sound = getattr(args, "no_sound", False)
        bgm = args.music or (None if no_sound else pick_bgm(seed, xmas=bool(theme.get("xmas"))))
        sfx_plan = [] if no_sound else plan_sfx(pts, durs)
        audio_inputs = []
        if bgm:
            cmd += ["-stream_loop", "-1", "-i", str(bgm)]
            audio_inputs.append(("bgm", 0.0))
        for name, at in sfx_plan:
            cmd += ["-i", str(SOUND_DIR / "sfx" / f"{name}.wav")]
            audio_inputs.append((name, at))
        if voices:
            st = 0.0
            for (vp, _), du in zip(voices, durs):
                if vp:
                    cmd += ["-i", str(vp)]
                    audio_inputs.append(("voice", st + 0.18))
                st += du
        if not audio_inputs:
            cmd += ["-f", "lavfi", "-t", f"{total_len:.2f}", "-i", "anullsrc=r=44100:cl=stereo"]
        n_audio = max(1, len(audio_inputs))
        snow_idx = None
        if theme.get("xmas"):
            snow_idx = 2 * n + n_audio
            cmd += ["-loop", "1", "-t", f"{total_len:.2f}", "-i", str(snow_layer())]
        fc = []
        for i, du in enumerate(durs):
            xe, ye, _, _ = pan_xy(i, du + XF)
            fc.append(f"[{2*i}:v]fps={FPS},crop={W}:{H}:x='{xe}':y='{ye}',setsar=1[b{i}]")
            fc.append(f"[{2*i+1}:v]fps={FPS},format=rgba,fade=t=in:st=0.15:d=0.35:alpha=1[t{i}]")
            fc.append(f"[b{i}][t{i}]overlay=x=0:y='if(lt(t,0.5),50*(1-t/0.5),0)':format=auto,format=yuv420p[s{i}]")
        prev, acc = "s0", durs[0]
        final = "vbase" if snow_idx is not None else "vout"
        for i in range(1, n):
            out = f"x{i}" if i < n - 1 else final
            fc.append(f"[{prev}][s{i}]xfade=transition=fade:duration={XF}:offset={acc:.2f}[{out}]")
            prev, acc = out, acc + durs[i]
        if snow_idx is not None:
            fc.append(f"[{snow_idx}:v]fps={FPS},format=rgba[snow]")
            fc.append(f"[vbase][snow]overlay=x=0:y='-{H}+mod(t*140,{H})':format=auto,format=yuv420p[vout]")
        if audio_inputs:
            labels = []
            for k, (name, at) in enumerate(audio_inputs):
                idx = 2 * n + k
                if name == "bgm":
                    vol = (0.6 if args.music else 0.75) * (0.4 if voices else 1.0)
                    fc.append(f"[{idx}:a]aresample=44100,aformat=channel_layouts=stereo,atrim=0:{total_len:.2f},"
                              f"afade=t=in:st=0:d=0.3,afade=t=out:st={max(0, total_len-1.2):.2f}:d=1.2,"
                              f"volume={vol}[a{k}]")
                else:
                    vol = {"whoosh": 0.7, "pop": 0.9, "ding": 0.75, "voice": 1.9}.get(name, 0.7)
                    ms = int(max(0, at) * 1000)
                    fc.append(f"[{idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
                              f"adelay={ms}|{ms},volume={vol}[a{k}]")
                labels.append(f"[a{k}]")
            fc.append(f"{''.join(labels)}amix=inputs={len(labels)}:duration=first:normalize=0,"
                      f"volume=1.6,alimiter=limit=0.89[aout]" if audio_inputs[0][0] == "bgm" else
                      f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0,"
                      f"apad,atrim=0:{total_len:.2f},volume=1.6,alimiter=limit=0.89[aout]")
            amap = ["-map", "[aout]"]
        else:
            amap = ["-map", f"{2*n}:a"]
        cmd += ["-filter_complex", ";".join(fc), "-map", "[vout]"] + amap + [
            "-c:v", "libx264", "-preset", args.speed, "-crf", "21", "-pix_fmt", "yuv420p",
            "-r", str(FPS), "-c:a", "aac", "-b:a", "160k", "-t", f"{total_len:.2f}",
            "-movflags", "+faststart", str(out_dir / "clip.mp4")]
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode != 0:
            err = r.stderr.decode("utf-8", "ignore").strip()
            (out_dir / "ffmpeg_error.txt").write_text(err + "\n\n" + " ".join(cmd), encoding="utf-8")
            last = "\n".join(err.splitlines()[-4:]) or f"ffmpeg 종료 코드 {r.returncode}"
            raise RuntimeError("영상 합성 실패: " + last)
    for f in ae_dir.glob("_fg_*.png"):
        f.unlink()
    photo_credits = [credits[u] for u in used if u in credits]
    return total_len, sorted(set(photo_credits))


def safe_name(s):
    s = re.sub(r"[\[\]/]", " ", s)
    s = re.sub(r"[^0-9A-Za-z가-힣 _-]", "", s).strip()
    return re.sub(r"\s+", "_", s)[:40] or "clip"


def read_csv(path):
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        sys.exit("CSV 인코딩을 읽을 수 없습니다. UTF-8 또는 CP949로 저장해 주세요.")
    rows = []
    for r in csv.DictReader(text.splitlines()):
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        if r.get("후킹문구"):
            rows.append(r)
    return rows


def write_upload(row, out_dir, length, photo_credits):
    blog = row.get("블로그주소") or DEFAULT_BLOG
    desc = row.get("설명문") or TOKEN.sub(r"\1", row["후킹문구"]).replace("/", " ")
    tags = row.get("해시태그", "")
    lines = ([ "[제목]", row["제목"], ""] if row.get("제목") else []) + [
        "[설명문]", desc, "",
        "[해시태그]", tags, "",
        "[블로그 스티커에 연결할 글]", blog, "",
    ] + (["[상품 페이지 (유튜브 설명란·블로그 글 안에 넣을 링크)]", row["상품주소"], ""] if row.get("상품주소") else []) + [
        f"[영상 길이] 약 {length:.1f}초", "",
    ]
    if row.get("출처"):
        lines += ["[자료 출처 - 내부 보관용]", row["출처"], ""]
    if photo_credits:
        lines += ["[사진 - Pexels]"] + photo_credits + [""]
    lines += ["[업로드 체크]",
              "□ 클립 에디터에서 음원 선택 (배경음을 넣지 않은 경우)",
              "□ 블로그 정보 스티커 연결",
              "□ 가격·조건이 들어간 경우 확인 날짜가 화면에 표기됐는지 확인"]
    (out_dir / "upload.txt").write_text("\n".join(lines), encoding="utf-8")
    return desc, tags, blog


def main():
    ap = argparse.ArgumentParser(description="티앤씨렌탈 클립 자동 생성기")
    ap.add_argument("--csv", default=str(BASE / "clips.csv"))
    ap.add_argument("--out", default=str(BASE / "output"))
    ap.add_argument("--only", help="이 번호만 생성 (쉼표로 여러 개: 1,3,5)")
    ap.add_argument("--music", help="배경음 파일(mp3/wav). 저작권이 확보된 음원만 사용")
    ap.add_argument("--preview", action="store_true", help="영상 없이 장면 이미지만 생성")
    ap.add_argument("--max-sec", type=float, default=15.0, help="최대 길이(초), 기본 15")
    ap.add_argument("--min-sec", type=float, default=5.0, help="최소 길이(초), 기본 5")
    ap.add_argument("--speed", default="veryfast", help="ultrafast / veryfast(기본) / medium(고화질)")
    ap.add_argument("--no-sound", action="store_true", help="배경음악·효과음 없이 만들기")
    ap.add_argument("--voice", default="auto", help="나레이션: auto(기본) / windows / azure / off")
    args = ap.parse_args()

    rows = read_csv(args.csv)
    if args.only:
        want = {x.strip() for x in args.only.split(",")}
        rows = [r for r in rows if r.get("번호") in want]
    if not rows:
        sys.exit("생성할 줄이 없습니다. CSV의 '후킹문구' 칸을 확인하세요.")

    render_rows(rows, Path(args.out), args)


def render_rows(rows, out_root, args):
    out_root.mkdir(parents=True, exist_ok=True)
    summary = []
    for k, row in enumerate(rows, 1):
        name = f"{row.get('번호', k)}_{safe_name(row['후킹문구'])}"
        out_dir = out_root / name
        out_dir.mkdir(parents=True, exist_ok=True)
        print(f"[{k}/{len(rows)}] {name}", flush=True)
        length, credits = render_clip(row, out_dir, args)
        desc, tags, blog = write_upload(row, out_dir, length, credits)
        summary.append([row.get("번호", k), name, f"{length:.1f}", desc, tags, blog])
        print(f"    완료 ({length:.1f}초)", flush=True)

    with open(out_root / "업로드목록.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["번호", "폴더", "길이(초)", "설명문", "해시태그", "블로그주소"])
        w.writerows(summary)
    print(f"\n전체 완료: {len(summary)}개 → {out_root}")
    return summary


if __name__ == "__main__":
    main()
