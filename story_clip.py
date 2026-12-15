# -*- coding: utf-8 -*-
"""
AI 스토리보드 → 쇼츠 영상 (Puture View 🎞 스토리보드 쇼츠에서 보낸 컷으로 만든다)
------------------------------------------------------------
컷마다 AI가 만든 그림(또는 AI 모션 영상) + 큼직한 자막 + 카메라 무빙 + 장면 전환
+ 배경음악·효과음 + 나레이션을 합쳐 9:16 영상을 만든다.

  - 움직임은 영상마다 다르다: 컷별 카메라 무빙·장면 전환·자막 등장 방식을
    seed(만들 때마다 새로 뽑음)로 섞는다. Puture View에서 정해 보낸 값이 있으면 그대로 쓴다.
  - 자막은 AI 그림에 그리지 않고 여기서 Pretendard로 얹는다 (한글 오타 없음).
  - 가격이 나오는 컷과 마지막 컷에는 기준일·변경 가능 안내가 자동으로 들어간다.

결과: output_url/<상품코드>-스토리_<제목>/
    clip.mp4 · cover.jpg · upload.txt · storyboard.json · frames/
"""
import base64
import datetime as dt
import json
import math
import random
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import make_clips as mc  # noqa: E402
import narration  # noqa: E402

W, H, FPS = mc.W, mc.H, mc.FPS
OUT = BASE / "output_url"
LEFT, RIGHT = 90, W - 150          # 네이버 클립 오른쪽 버튼 자리를 피한다
TEXT_W = RIGHT - LEFT
SAFE_BOTTOM = H - 330              # 아래 설명문·제목이 덮는 자리 위까지만 자막

MOTIONS = ["push_in", "pull_out", "pan_left", "pan_right", "tilt_up", "tilt_down", "push_left", "push_right"]
TRANSITIONS = ["fade", "fadeblack", "smoothleft", "smoothup", "slideleft", "slideup", "circleopen",
               "radial", "zoomin", "dissolve", "wipeleft", "fadewhite", "hblur", "squeezeh"]
CAPTION_IN = ["rise", "drop", "slide", "fade"]
ACCENTS = [(255, 214, 10), (255, 236, 61), (120, 230, 255), (255, 180, 70)]


# ───────────────────────── 움직임 계획 ─────────────────────────
def motion_plan(n, seed, given=None):
    """컷 수만큼 카메라 무빙·전환·자막 등장 방식을 고른다. 같은 무빙이 연달아 나오지 않게."""
    rnd = random.Random(seed)
    given = given or [{}] * n
    plan, last_m, last_t = [], None, None
    for i in range(n):
        g = given[i] if i < len(given) else {}
        m = g.get("motion")
        if m not in MOTIONS:
            pool = [x for x in MOTIONS if x != last_m]
            m = "push_in" if i == 0 and rnd.random() < 0.6 else rnd.choice(pool)
        t = g.get("transition")
        if t not in SOFT_TRANSITIONS:
            t = rnd.choice([x for x in SOFT_TRANSITIONS if x != last_t])
        c = g.get("caption_in")
        if c not in CAPTION_IN:
            c = rnd.choice(CAPTION_IN)
        strength = float(g.get("strength") or rnd.uniform(0.09, 0.16))
        plan.append({"motion": m, "transition": t, "caption_in": c, "strength": round(strength, 3)})
        last_m, last_t = m, t
    return plan


def zoompan_expr(motion, frames, s):
    """zoompan 식 (z, x, y). 진행률 p = on/(frames-1), 부드럽게 시작·끝(ease)."""
    p = f"(on/{max(1, frames - 1)})"
    e = f"(0.5-0.5*cos(PI*{p}))"
    zc = f"{1 + s:.3f}"
    cx, cy = "(iw-iw/zoom)/2", "(ih-ih/zoom)/2"
    if motion == "push_in":
        return f"1+{s:.3f}*{e}", cx, cy
    if motion == "pull_out":
        return f"{1 + s:.3f}-{s:.3f}*{e}", cx, cy
    if motion == "pan_left":
        return zc, f"(iw-iw/zoom)*(1-{e})", cy
    if motion == "pan_right":
        return zc, f"(iw-iw/zoom)*{e}", cy
    if motion == "tilt_up":
        return zc, cx, f"(ih-ih/zoom)*(1-{e})"
    if motion == "tilt_down":
        return zc, cx, f"(ih-ih/zoom)*{e}"
    if motion == "push_left":
        return f"1+{s:.3f}*{e}", f"(iw-iw/zoom)*(0.65-0.3*{e})", cy
    if motion == "push_right":
        return f"1+{s:.3f}*{e}", f"(iw-iw/zoom)*(0.35+0.3*{e})", cy
    return "1", cx, cy


# ───────────────────────── 자막 그리기 ─────────────────────────
def is_price(text):
    return bool(re.search(r"\d[\d,]*\s*원", text or ""))


def caption_layer(cut, idx, total, accent, brand, note=""):
    """1080x1920 투명 PNG: 위쪽 진행 막대 + 브랜드 칩 + 큼직한 자막(+작은 안내)."""
    sc = mc.Scene()
    g = sc.g
    # 진행 막대
    gap, y0 = 8, 70
    seg = (W - 2 * LEFT - gap * (total - 1)) / total
    for i in range(total):
        x0 = LEFT + i * (seg + gap)
        g.rounded_rectangle([x0, y0, x0 + seg, y0 + 7], radius=4,
                            fill=(255, 255, 255, 235) if i <= idx else (255, 255, 255, 80))
    # 이름표 (기본은 없음 - 업체명을 강조하지 않는 제품 소개 영상)
    if brand:
        bw = sc.width(brand, "b", 30)
        g.rounded_rectangle([LEFT, 104, LEFT + bw + 36, 104 + 54], radius=27, fill=(0, 0, 0, 120))
        sc.text((LEFT + 18, 113), brand, "b", 30, (255, 255, 255))

    text = (cut.get("caption") or "").strip()
    lines = [l for l in text.split("/") if l.strip()]
    big = "/".join(l for l in lines if not l.strip().startswith("※"))
    small = [l.strip() for l in lines if l.strip().startswith("※")]
    if note and note not in small:
        small.append(note)
    hook = cut.get("role") == "hook" or idx == 0
    size0 = 128 if hook else 104
    size, rows = mc.fit(sc, big, "k", size0, 70, TEXT_W, 3 if hook else 4)
    lh = int(size * 1.24)
    block = len(rows) * lh + sum(42 * len(mc.wrap(sc, x, "m", 28, TEXT_W)) for x in small)
    if hook:
        top = 300                                    # 첫 컷은 화면 위쪽에 크게 (첫 1~2초 후킹)
    else:
        top = SAFE_BOTTOM - block - 30
    # 글자 뒤 그늘 (사진 위에서도 읽히게)
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    sy0, sy1 = top - 260, top + block + 220
    for y in range(max(0, sy0), min(H, sy1)):
        t = min(1.0, (y - sy0) / 260, (sy1 - y) / 220)
        t = t * t * (3 - 2 * t)
        sd.line([(0, y), (W, y)], fill=(0, 0, 0, int(165 * max(0.0, t))))
    sc.gfx.alpha_composite(shade)
    # 큰 자막: 테두리 + 그림자 + 강조 형광펜
    y = top
    stroke = max(4, size // 14)
    for ln in rows:
        x = LEFT
        f = mc.font("k", size)
        asc, desc = f.getmetrics()
        for seg_txt, hi in mc.runs_of(ln):
            w = sc.width(seg_txt, "k", size)
            sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(sh).text((x + 4, y + 7), seg_txt, font=f, fill=(0, 0, 0, 170))
            sc.txt.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6)))
            sc.t.text((x, y), seg_txt, font=f, fill=(255, 255, 255, 255) if not hi else (255, 255, 255, 255),
                      stroke_width=stroke, stroke_fill=(10, 14, 24, 255))
            if hi:   # 강조 단어는 강조색 글자 (테두리 유지)
                sc.t.text((x, y), seg_txt, font=f, fill=accent + (255,), stroke_width=stroke, stroke_fill=(10, 14, 24, 255))
            sc.runs.append(dict(text=seg_txt, x=x, y=y + asc, size=size, font=mc.FONTS["k"]))
            x += w
        y += lh
    for s_ in small:
        for part in mc.wrap(sc, s_, "m", 28, TEXT_W):
            y += 6
            sc.t.text((LEFT, y), part, font=mc.font("m", 28), fill=(255, 255, 255, 225),
                      stroke_width=2, stroke_fill=(0, 0, 0, 200))
            y += 36
    return sc.composite()


SPEAKER_COLORS = [(255, 122, 122), (96, 186, 255), (255, 196, 64), (140, 220, 150)]


def dialogue_layer(cut, upto, idx, total, accent, brand, small, speakers=()):
    """대화형 자막: 말하는 사람 이름표 + 큰 대사. upto = 지금까지 나온 대사 수.
    첫 컷은 화면 위쪽, 나머지는 아래쪽(네이버 클립 버튼·설명 자리 위)."""
    sc = mc.Scene()
    g = sc.g
    gap, y0 = 8, 70
    seg = (W - 2 * LEFT - gap * (total - 1)) / total
    for i in range(total):
        x0 = LEFT + i * (seg + gap)
        g.rounded_rectangle([x0, y0, x0 + seg, y0 + 7], radius=4,
                            fill=(255, 255, 255, 235) if i <= idx else (255, 255, 255, 80))
    if brand:
        bw = sc.width(brand, "b", 30)
        g.rounded_rectangle([LEFT, 104, LEFT + bw + 36, 158], radius=27, fill=(0, 0, 0, 120))
        sc.text((LEFT + 18, 113), brand, "b", 30, (255, 255, 255))
    names = [s.get("name") if isinstance(s, dict) else s for s in speakers]
    lines = cut["lines"][:upto]
    hook = idx == 0
    size0 = 96 if hook else 82
    blocks = []
    for ln in lines:
        txt = (ln.get("text") or "").strip()
        size, rows = mc.fit(sc, txt, "k", size0, 58, TEXT_W, 3)
        blocks.append((ln.get("speaker") or "", size, rows))
    small_rows = [r for s_ in small for r in mc.wrap(sc, s_, "m", 28, TEXT_W)]
    hgt = sum(56 + len(r) * int(sz * 1.22) + 22 for _, sz, r in blocks) + len(small_rows) * 42
    top = 300 if hook else SAFE_BOTTOM - hgt - 20
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    sy0, sy1 = top - 240, top + hgt + 200
    for y in range(max(0, sy0), min(H, sy1)):
        t = min(1.0, (y - sy0) / 240, (sy1 - y) / 200)
        t = t * t * (3 - 2 * t)
        sd.line([(0, y), (W, y)], fill=(0, 0, 0, int(160 * max(0.0, t))))
    sc.gfx.alpha_composite(shade)
    y = top
    for bi, (spk, size, rows) in enumerate(blocks):
        if spk:
            ci = names.index(spk) if spk in names else (bi % 2)
            col = SPEAKER_COLORS[ci % len(SPEAKER_COLORS)]
            tw = sc.width(spk, "eb", 34)
            g.rounded_rectangle([LEFT, y, LEFT + tw + 40, y + 52], radius=26, fill=col + (235,))
            sc.t.text((LEFT + 20, y + 6), spk, font=mc.font("eb", 34), fill=(20, 20, 28, 255))
            sc.runs.append(dict(text=spk, x=LEFT + 20, y=y + 38, size=32, font=mc.FONTS["eb"]))
        y += 56
        f = mc.font("k", size)
        asc, _ = f.getmetrics()
        stroke = max(4, size // 13)
        dim = bi < len(blocks) - 1            # 앞 대사는 살짝 흐리게, 지금 말하는 대사를 또렷하게
        for ln in rows:
            x = LEFT
            for seg_txt, hi in mc.runs_of(ln):
                w = sc.width(seg_txt, "k", size)
                sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                ImageDraw.Draw(sh).text((x + 4, y + 6), seg_txt, font=f, fill=(0, 0, 0, 150))
                sc.txt.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6)))
                fill = accent + (255,) if hi else (255, 255, 255, 255)
                if dim:
                    fill = fill[:3] + (190,)
                sc.t.text((x, y), seg_txt, font=f, fill=fill, stroke_width=stroke, stroke_fill=(10, 14, 24, 255))
                sc.runs.append(dict(text=seg_txt, x=x, y=y + asc, size=size, font=mc.FONTS["k"]))
                x += w
            y += int(size * 1.22)
        y += 22
    for s_ in small_rows:
        y += 6
        sc.t.text((LEFT, y), s_, font=mc.font("m", 28), fill=(255, 255, 255, 225), stroke_width=2, stroke_fill=(0, 0, 0, 200))
        y += 36
    return sc.composite()


# ───────────────────────── 쇼츠 제작 가이드 (GLOK) 공통 레이아웃 ─────────────────────────
#  자막: 화면 위에서 25~35% · 가로폭 60~70% 안 · 최대 2줄 · 반투명 말풍선 박스 · 얇은 그림자
#  이름표: 자막 박스와 같은 스타일 · 아래 25%는 비움(앱 버튼·설명 자리) · 진행바 없음
GUIDE = dict(box_w=int(W * 0.68), pad_x=34, pad_y=22, radius=28, chip_top=int(H * 0.215), gap=14,
             font_max=64, font_min=48, note_size=34, box_fill=(12, 14, 22, 150), safe_bottom=int(H * 0.75))
UNIT_RE = re.compile(r"((?:월|하루|약|총|최대|최소)\s?)?\d[\d,.]*\s?(원|개월|년|%|cm|mm|kg|L|리터|평|인치|도|일|분|초|시간)?")
SOFT_TRANSITIONS = ["fade", "fadeblack", "smoothleft", "smoothright", "smoothup", "slideleft", "slideright", "fade"]


def keep_units(text):
    """'월 34,900원', '72개월'처럼 숫자와 단위가 줄바꿈으로 나뉘지 않게 붙인다(나눌 수 없는 공백)"""
    return UNIT_RE.sub(lambda m: m.group(0).replace(" ", " "), text)


def one_highlight(lines):
    """장면당 노란 강조는 1곳만: 첫 [강조]만 남기고 나머지 괄호는 벗긴다"""
    seen = False
    out = []
    for ln in lines:
        def rep(m):
            nonlocal seen
            if seen:
                return m.group(1)
            seen = True
            return m.group(0)
        out.append(dict(ln, text=mc.TOKEN.sub(rep, ln.get("text") or "")))
    return out


def shadow_box(layer, xy, radius, fill, blur=8, alpha=70, off=3):
    """얇은 그림자 + 반투명 둥근 박스 (이름표·자막 박스 공통)"""
    x0, y0, x1, y1 = xy
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([x0, y0 + off, x1, y1 + off], radius=radius, fill=(0, 0, 0, alpha))
    layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)))
    ImageDraw.Draw(layer).rounded_rectangle(xy, radius=radius, fill=fill)


def thin_text(layer, xy, s, f, fill):
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((xy[0] + 1, xy[1] + 2), s, font=f, fill=(0, 0, 0, 120))
    layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(1.5)))
    ImageDraw.Draw(layer).text(xy, s, font=f, fill=fill)


def caption_box_layer(line, speaker_idx, accent, small, lit=True):
    """한 대사(지금 말하는 줄)만 보여 주는 말풍선 자막. lit=False면 강조 단어도 흰색(말하기 전)."""
    G = GUIDE
    sc = mc.Scene()
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    text = keep_units((line.get("text") or "").strip())
    max_tw = G["box_w"] - 2 * G["pad_x"]
    size = G["font_max"]
    while True:
        rows = mc.wrap(sc, text, "k", size, max_tw)
        if len(rows) <= 2 or size <= G["font_min"]:
            break
        size -= 2
    rows = rows[:2] if len(rows) <= 2 else [rows[0], " ".join(rows[1:])]
    f = mc.font("k", size)
    lh = int(size * 1.26)
    widths = [sum(sc.width(seg, "k", size) for seg, _ in mc.runs_of(r)) for r in rows]
    box_w = min(G["box_w"], int(max(widths) + 2 * G["pad_x"]))
    box_w = max(box_w, 360)
    x0 = (W - box_w) // 2
    spk = (line["label"] if "label" in line else line.get("speaker") or "").strip()   # 내레이션은 이름표 없음
    y = G["chip_top"]
    col = SPEAKER_COLORS[speaker_idx % len(SPEAKER_COLORS)]
    if spk:
        cf = mc.font("eb", 34)
        cw = int(sc.width(spk, "eb", 34)) + 2 * 24 + 22
        shadow_box(layer, (x0, y, x0 + cw, y + 56), G["radius"], G["box_fill"])
        ImageDraw.Draw(layer).ellipse([x0 + 20, y + 22, x0 + 32, y + 34], fill=col + (255,))
        thin_text(layer, (x0 + 42, y + 8), spk, cf, (255, 255, 255, 255))
        y += 56 + G["gap"]
    box_h = len(rows) * lh + 2 * G["pad_y"]
    shadow_box(layer, (x0, y, x0 + box_w, y + box_h), G["radius"], G["box_fill"])
    # 말풍선 꼬리 (말하는 사람 쪽: 첫 인물 왼쪽, 둘째 인물 오른쪽)
    tx = x0 + 70 if speaker_idx % 2 == 0 else x0 + box_w - 70
    ImageDraw.Draw(layer).polygon([(tx - 18, y + box_h - 1), (tx + 18, y + box_h - 1), (tx + (-6 if speaker_idx % 2 == 0 else 6), y + box_h + 22)],
                                  fill=G["box_fill"])
    ty = y + G["pad_y"]
    for r, wdt in zip(rows, widths):
        x = (W - wdt) / 2
        for seg, hi in mc.runs_of(r):
            fill = (accent + (255,)) if (hi and lit) else (255, 255, 255, 255)
            thin_text(layer, (x, ty), seg, f, fill)
            x += sc.width(seg, "k", size)
        ty += lh
    y = y + box_h + 30
    nf = mc.font("b", G["note_size"])
    for s_ in small:
        for part in mc.wrap(sc, keep_units(s_), "b", G["note_size"], G["box_w"]):
            pw = sc.width(part, "b", G["note_size"])
            if y + 46 > G["safe_bottom"]:
                break
            shadow_box(layer, ((W - pw) / 2 - 16, y - 4, (W + pw) / 2 + 16, y + 46), 16, (12, 14, 22, 120), blur=4, alpha=40, off=1)
            thin_text(layer, ((W - pw) / 2, y), part, nf, (255, 255, 255, 235))
            y += 54
    return layer


def ending_layers(folder, text, sub=""):
    """고정 엔딩 템플릿: 가운데 큰 문구 + 아래로 흔들리는 화살표 (문구만 바꿔서 계속 사용)"""
    sc = mc.Scene()
    txt = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    size = 72
    rows = mc.wrap(sc, keep_units(text), "k", size, int(W * 0.78))
    while len(rows) > 2 and size > 52:
        size -= 4
        rows = mc.wrap(sc, keep_units(text), "k", size, int(W * 0.78))
    f = mc.font("k", size)
    lh = int(size * 1.3)
    y = int(H * 0.36)
    for r in rows:
        wdt = sum(sc.width(seg, "k", size) for seg, _ in mc.runs_of(r))
        x = (W - wdt) / 2
        for seg, hi in mc.runs_of(r):
            thin_text(txt, (x, y), seg, f, (255, 214, 10, 255) if hi else (255, 255, 255, 255))
            x += sc.width(seg, "k", size)
        y += lh
    if sub:
        sf = mc.font("b", 38)
        sw = sc.width(sub, "b", 38)
        thin_text(txt, ((W - sw) / 2, y + 16), sub, sf, (255, 255, 255, 220))
    txt.save(folder / "end_text.png")
    arrow = Image.new("RGBA", (220, 260), (0, 0, 0, 0))
    d = ImageDraw.Draw(arrow)
    for k, a in enumerate((255, 190, 120)):
        top = 20 + k * 70
        d.line([(30, top), (110, top + 70), (190, top)], fill=(255, 214, 10, a), width=22, joint="curve")
    arrow = arrow.filter(ImageFilter.GaussianBlur(0.6))
    arrow.save(folder / "end_arrow.png")
    return folder / "end_text.png", folder / "end_arrow.png", int(H * 0.36) + len(rows) * lh + (70 if sub else 30)


def fit_frame(path, size=(W, H)):
    im = Image.open(path).convert("RGB")
    s_ = max(size[0] / im.width, size[1] / im.height)
    im = im.resize((math.ceil(im.width * s_), math.ceil(im.height * s_)), Image.LANCZOS)
    l, t = (im.width - size[0]) // 2, (im.height - size[1]) // 2
    return im.crop((l, t, l + size[0], t + size[1]))


# ───────────────────────── 입력 정리 ─────────────────────────
def save_data_url(data, path):
    if "," in data[:100] and data.startswith("data:"):
        data = data.split(",", 1)[1]
    path.write_bytes(base64.b64decode(data))
    return path


def download(url, path):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (tnc-clip-maker)"})
    path.write_bytes(urllib.request.urlopen(req, timeout=120).read())
    return path


def price_note():
    d = dt.date.today()
    return f"※ {d.year}.{d.month}.{d.day} 기준 · 렌탈료는 매월 프로모션에 따라 변경될 수 있어요"


# ───────────────────────── 분위기 효과·배경음악 (영상마다 다르게) ─────────────────────────
FX_AUTO = ["none", "bokeh", "sparkle", "lightleak", "grain", "vignette", "film"]
FX_KO = {"none": "효과 없음", "bokeh": "빛망울", "sparkle": "반짝이", "lightleak": "따뜻한 빛 번짐", "grain": "필름 질감",
         "vignette": "가장자리 어둡게", "film": "필름 무드", "snow": "눈 내림"}
STYLE_MOODS = {"couple": ["funny", "bright", "chill"], "friend": ["bright", "upbeat", "chill"],
               "family": ["bright", "emotional", "chill"], "firstday": ["upbeat", "bright", "funny"],
               "month": ["chill", "emotional", "bright"], "myth": ["funny", "bright", "upbeat"], "empathy": ["funny", "bright", "chill"],
               "routine": ["chill", "bright", "emotional"], "cinematic": ["emotional", "chill"],
               "price": ["upbeat", "bright", "funny"], "compare": ["bright", "upbeat", "chill"]}


def pick_fx(opts, rnd):
    fx = opts.get("fx") or ("snow" if opts.get("snow") else "auto")
    if fx == "auto":
        return rnd.choice(FX_AUTO)            # 자동에서는 눈(크리스마스)을 고르지 않는다
    return fx if fx in FX_KO else "none"


def fx_layer(kind, folder, seed):
    """위로 천천히 흐르는 빛망울·반짝이 (세로 2배 길이), 옆으로 지나가는 빛 번짐 (가로 2배)"""
    rnd = random.Random(seed)
    if kind == "lightleak":
        img = Image.new("RGBA", (W * 2, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        warm = [(255, 170, 80), (255, 120, 90), (255, 220, 150)]
        for _ in range(5):
            r = rnd.randint(260, 520)
            cx, cy = rnd.randint(200, W * 2 - 200), rnd.randint(0, H)
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=rnd.choice(warm) + (rnd.randint(70, 120),))
        img = img.filter(ImageFilter.GaussianBlur(160))
    else:
        tile = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(tile)
        if kind == "bokeh":
            cols = [(255, 236, 200), (200, 230, 255), (255, 210, 230), (255, 255, 255)]
            for _ in range(22):
                r = rnd.randint(16, 60)
                cx, cy = rnd.uniform(0, W), rnd.uniform(0, H)
                d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=rnd.choice(cols) + (rnd.randint(50, 110),))
            tile = tile.filter(ImageFilter.GaussianBlur(7))
        else:   # sparkle
            for _ in range(60):
                cx, cy, r = rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(2, 6)
                a = rnd.randint(140, 240)
                d.line([(cx - r * 3, cy), (cx + r * 3, cy)], fill=(255, 250, 220, a), width=2)
                d.line([(cx, cy - r * 3), (cx, cy + r * 3)], fill=(255, 250, 220, a), width=2)
                d.ellipse([cx - r / 2, cy - r / 2, cx + r / 2, cy + r / 2], fill=(255, 255, 255, 255))
            tile = tile.filter(ImageFilter.GaussianBlur(0.8))
        img = Image.new("RGBA", (W, H * 2), (0, 0, 0, 0))
        img.paste(tile, (0, 0))
        img.paste(tile, (0, H))
    p = folder / f"fx_{kind}.png"
    img.save(p)
    return p


def load_bgm_maker():
    """numpy가 없으면 처음 한 번 자동으로 설치한다 (1분 안쪽). 실패하면 기존 음원을 쓴다."""
    try:
        import bgm_maker
        return bgm_maker
    except ImportError:
        print("  배경음악 작곡에 필요한 numpy를 설치합니다 (처음 한 번)...", flush=True)
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--user", "numpy"], capture_output=True, timeout=300)
        if r.returncode != 0:
            raise RuntimeError("numpy 자동 설치 실패 - 설치.bat을 실행하거나 'pip install numpy'를 해 주세요")
        import importlib
        import site
        importlib.invalidate_caches()
        try:
            sys.path.append(site.getusersitepackages())
        except Exception:
            pass
        import bgm_maker
        return bgm_maker


def pick_music(opts, seed, total, folder, rnd):
    """반환: (음악 파일, 설명). auto = 영상마다 새로 작곡 (분위기는 이야기 형식에 맞춰 무작위)"""
    choice = opts.get("bgm", "auto")
    if choice == "off":
        return None, None
    if choice in ("christmas", "folder"):
        files = sorted(f for f in (mc.SOUND_DIR / "bgm").glob("*") if f.suffix.lower() in (".wav", ".mp3", ".m4a"))
        xm = [f for f in files if "christmas" in f.name.lower() or "xmas" in f.name.lower()]
        mine = [f for f in files if f not in xm and not f.name.startswith("bgm_")] or [f for f in files if f not in xm]
        pool = xm if choice == "christmas" else mine
        if pool:
            f = rnd.choice(pool)
            return f, f"음악 파일: {f.name}"
    try:
        bgm_maker = load_bgm_maker()
        mood = choice if choice in bgm_maker.MOODS else rnd.choice(STYLE_MOODS.get(opts.get("style"), bgm_maker.MOODS))
        info = bgm_maker.make(folder / "bgm.wav", seed, mood, total + 0.6)
        return folder / "bgm.wav", f"새로 작곡: {info['mood_ko']} · {info['key']} · {info['bpm']}BPM · {info['progression']}"
    except Exception as e:      # numpy가 없으면 기존 음원 중에서 (크리스마스 제외)
        print(f"  ! 배경음악 작곡 생략 ({e}) - 기존 음원 사용")
        files = sorted(f for f in (mc.SOUND_DIR / "bgm").glob("*.wav") if "christmas" not in f.name.lower())
        return (rnd.choice(files), "기존 음원") if files else (None, None)


# ───────────────────────── 만들기 ─────────────────────────
def build_story(data, progress=None):
    say = progress or (lambda m: print(m, flush=True))
    cuts = [c for c in data.get("cuts", []) if c.get("image") or c.get("image_path")]
    if len(cuts) < 2:
        raise RuntimeError("컷이 2개 이상 있어야 영상을 만들 수 있습니다.")
    code = re.sub(r"[^A-Za-z0-9]", "", data.get("code") or "") or "story"
    title = data.get("title") or (cuts[0].get("caption") or "스토리").replace("/", " ")
    stamp = dt.datetime.now().strftime("%m%d_%H%M")
    out = OUT / f"{code}-스토리_{mc.safe_name(title)[:28]}_{stamp}"
    fr = out / "frames"
    fr.mkdir(parents=True, exist_ok=True)
    seed = data.get("seed") or int(time.time() * 1000)
    plan = motion_plan(len(cuts), seed, [c for c in cuts])
    rnd = random.Random(seed)
    accent = tuple(data.get("accent") or rnd.choice(ACCENTS))
    brand = data.get("brand_chip") or ""
    note = price_note()
    opts = data.get("options") or {}

    # 1) 그림·AI 영상 저장
    say("컷 이미지 정리 중...")
    srcs = []
    for i, c in enumerate(cuts):
        img = fr / f"cut_{i:02d}.jpg"
        if c.get("image"):
            raw = save_data_url(c["image"], fr / f"cut_{i:02d}_src")
            fit_frame(raw).save(img, quality=94)
            raw.unlink()
        else:
            fit_frame(c["image_path"]).save(img, quality=94)
        vid = None
        if c.get("video_url"):
            try:
                say(f"AI 모션 영상 받는 중 ({i + 1}/{len(cuts)})")
                vid = download(c["video_url"], fr / f"cut_{i:02d}.mp4")
            except Exception as e:
                say(f"! AI 모션 영상을 받지 못해 사진 무빙으로 대신합니다 ({e})")
        srcs.append((img, vid))

    # 2) 대사(줄)별 목소리·길이  ─ 장면당 4~5초, 목소리가 길면 그만큼 늘린다
    n = len(cuts)
    for c in cuts:                                # 예전 형식(자막 한 덩어리)도 그대로 받는다
        if not c.get("lines"):
            c["lines"] = [{"speaker": "", "text": c.get("narration") or narration.clean(c.get("caption") or "")}]
        c["lines"] = one_highlight(c["lines"])
    say("목소리 준비 중...")
    line_wavs = [[None] * len(c["lines"]) for c in cuts]
    for i, c in enumerate(cuts):                  # Puture View에서 녹음한 AI 성우 음성
        for k, ln in enumerate(c["lines"]):
            if ln.get("voice"):
                p = fr / "voice" / f"v_{i:02d}_{k}.wav"
                p.parent.mkdir(parents=True, exist_ok=True)
                save_data_url(ln["voice"], p)
                line_wavs[i][k] = (p, narration.wav_seconds(p))
    if opts.get("voice", "auto") != "off":       # 녹음이 빠진 대사는 기본 음성으로 채운다
        missing = [(i, k) for i, c in enumerate(cuts) for k, _ in enumerate(c["lines"]) if not line_wavs[i][k]]
        if missing:
            texts = [narration.clean(cuts[i]["lines"][k].get("text") or "") for i, k in missing]
            vs = narration.make_scene_voices(texts, fr / "voice_fill", "auto")
            if vs:
                for (i, k), w in zip(missing, vs):
                    line_wavs[i][k] = w
    GAP, LEAD = 0.2, 0.3
    durs, offs_all, lens_all = [], [], []
    for i, c in enumerate(cuts):
        base = max(4.0, min(5.5, float(c.get("seconds") or 4.5)))
        offs, lens, t = [], [], LEAD
        for k, ln in enumerate(c["lines"]):
            w = line_wavs[i][k]
            sec = w[1] if w and w[0] else max(1.2, len(mc.TOKEN.sub(r"\1", ln.get("text") or "")) * 0.12)
            offs.append(round(t, 2))
            lens.append(sec)
            t += sec + GAP
        d = max(base, t + 0.4)
        if len(offs) > 1 and t + 0.4 < base:       # 짧으면 두 번째 대사를 장면 가운데쯤으로
            offs = [LEAD] + [round(base * (0.45 + 0.2 * (k - 1)), 2) for k in range(1, len(offs))]
        durs.append(round(d, 2))
        offs_all.append(offs)
        lens_all.append(lens)
    XF = 0.45
    end_opt = data.get("ending") or {}
    END = 0.0 if end_opt.get("off") else max(2.0, min(3.0, float(end_opt.get("seconds") or 2.6)))
    total = round(sum(durs) + XF + END, 2)
    voiced = any(w and w[0] for row in line_wavs for w in row)
    names = [s_.get("name") if isinstance(s_, dict) else s_ for s_ in (data.get("cast") or [])]

    # 3) 자막 레이어: 지금 말하는 대사 한 줄만, 강조 단어는 그 단어를 말하는 순간 노랗게
    say("자막 그리는 중...")
    caps = []   # 컷마다 [(png, 시작, 끝, 첫 등장 여부)]
    for i, c in enumerate(cuts):
        L = durs[i] + XF
        txt = " ".join(ln.get("text", "") for ln in c["lines"]) + " " + (c.get("note") or "")
        small = [x for x in [c.get("note"), note if is_price(txt) else ""] if x]
        items = []
        for k, ln in enumerate(c["lines"]):
            spk = ln.get("speaker") or ""
            si = names.index(spk) if spk in names else k % 2
            t0 = max(0.0, offs_all[i][k] - 0.12)
            t1 = offs_all[i][k + 1] - 0.12 if k + 1 < len(c["lines"]) else L + 1
            plain = mc.TOKEN.sub(r"\1", ln.get("text") or "")
            m = mc.TOKEN.search(ln.get("text") or "")
            if m:
                before = len(mc.TOKEN.sub(r"\1", (ln.get("text") or "")[:m.start()]))
                t_hi = offs_all[i][k] + lens_all[i][k] * before / max(1, len(plain))
                t_hi = min(max(t_hi, t0 + 0.25), t1 - 0.1)
                pa, pb = fr / f"cap_{i:02d}_{k}_a.png", fr / f"cap_{i:02d}_{k}_b.png"
                caption_box_layer(ln, si, accent, small, lit=False).save(pa)
                caption_box_layer(ln, si, accent, small, lit=True).save(pb)
                items += [(pa, t0, t_hi, True), (pb, t_hi, t1, False)]
            else:
                pa = fr / f"cap_{i:02d}_{k}.png"
                caption_box_layer(ln, si, accent, small, lit=True).save(pa)
                items.append((pa, t0, t1, True))
        caps.append(items)
    lit_first = [x for x in caps[0] if not x[3]] or caps[0]
    cover = Image.alpha_composite(Image.open(srcs[0][0]).convert("RGBA"), Image.open(lit_first[0][0])).convert("RGB")
    cover.save(out / "cover.jpg", quality=92)

    # 4) ffmpeg
    say("영상 합성 중... (장면 %d개 + 엔딩 · 약 %.1f초)" % (n, total))
    ff = mc.ffmpeg_bin()
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error"]
    fc = []
    nin = 0

    def inp(args):
        nonlocal nin
        cmd.extend(args)
        nin += 1
        return nin - 1

    for i, ((img, vid), du, p) in enumerate(zip(srcs, durs, plan)):
        L = du + XF
        frames = int(round(L * FPS))
        if vid:
            j = inp(["-i", str(vid)])
            fc.append(f"[{j}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},"
                      f"tpad=stop_mode=clone:stop_duration={L:.2f},trim=0:{L:.2f},setpts=PTS-STARTPTS,setsar=1[b{i}]")
        else:
            j = inp(["-i", str(img)])
            z, x, y = zoompan_expr(p["motion"], frames, p["strength"])
            fc.append(f"[{j}:v]scale={W*2}:{H*2}:flags=lanczos,"
                      f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={W}x{H}:fps={FPS},"
                      f"trim=0:{L:.2f},setpts=PTS-STARTPTS,setsar=1[b{i}]")
        ci = p["caption_in"]
        cur = f"b{i}"
        for k, (pth, t0, t1, first) in enumerate(caps[i]):
            j = inp(["-loop", "1", "-t", f"{L:.2f}", "-i", str(pth)])
            q = f"(t-{t0:.2f})"
            oy = (f"if(lt({q},0.35),24*(1-{q}/0.35),0)" if ci in ("rise", "slide") else
                  f"if(lt({q},0.35),-20*(1-{q}/0.35),0)" if ci == "drop" else "0") if first else "0"
            fade = f"fade=t=in:st={t0:.2f}:d={0.25 if first else 0.08}:alpha=1,"
            fc.append(f"[{j}:v]fps={FPS},format=rgba,{fade}format=rgba[t{i}_{k}]")
            nxt = f"s{i}" if k == len(caps[i]) - 1 else f"m{i}_{k}"
            fc.append(f"[{cur}][t{i}_{k}]overlay=x=0:y='{oy}':enable='between(t,{t0:.2f},{t1:.2f})':format=auto"
                      f"{',format=yuv420p' if nxt.startswith('s') else ''}[{nxt}]")
            cur = nxt
    # 엔딩: 마지막 장면을 흐리게 깔고 문구 + 아래로 흔들리는 화살표
    segs = n
    if END:
        blur = Image.open(srcs[-1][0]).convert("RGB").filter(ImageFilter.GaussianBlur(26))
        blur = Image.blend(blur, Image.new("RGB", (W, H), (0, 0, 0)), 0.42)
        blur.save(fr / "end_bg.jpg", quality=92)
        etxt, earrow, ay = ending_layers(fr, end_opt.get("text") or "자세한 내용은 [블로그]에서 확인하세요", end_opt.get("sub") or "")
        EL = END + XF
        j = inp(["-loop", "1", "-t", f"{EL:.2f}", "-i", str(fr / "end_bg.jpg")])
        fc.append(f"[{j}:v]fps={FPS},scale={W}:{H},setsar=1,format=yuv420p[eb]")
        j = inp(["-loop", "1", "-t", f"{EL:.2f}", "-i", str(etxt)])
        fc.append(f"[{j}:v]fps={FPS},format=rgba,fade=t=in:st={XF:.2f}:d=0.35:alpha=1[et]")
        j = inp(["-loop", "1", "-t", f"{EL:.2f}", "-i", str(earrow)])
        fc.append(f"[{j}:v]fps={FPS},format=rgba,fade=t=in:st={XF + 0.3:.2f}:d=0.3:alpha=1[ea]")
        fc.append(f"[eb][et]overlay=0:0:format=auto[ee]")
        fc.append(f"[ee][ea]overlay=x={(W - 220) // 2}:y='{ay}+22*sin(2*PI*1.6*t)':format=auto,format=yuv420p[s{n}]")
        segs = n + 1
    prev, acc = "s0", durs[0]
    fx = pick_fx(opts, rnd)
    final = "vbase" if fx != "none" else "vout"
    seg_durs = durs + ([END] if END else [])
    for i in range(1, segs):
        o = f"x{i}" if i < segs - 1 else final
        tr = plan[i]["transition"] if i < n and plan[i]["transition"] in SOFT_TRANSITIONS else "fade"
        fc.append(f"[{prev}][s{i}]xfade=transition={tr}:duration={XF}:offset={acc:.2f}[{o}]")
        prev, acc = o, acc + seg_durs[i]
    if segs == 1:
        fc.append(f"[s0]null[{final}]")
    if fx in ("snow", "bokeh", "sparkle", "lightleak"):
        layer = mc.snow_layer() if fx == "snow" else fx_layer(fx, fr, seed)
        j = inp(["-loop", "1", "-t", f"{total:.2f}", "-i", str(layer)])
        alpha = {"snow": 0.6, "bokeh": 0.45, "sparkle": 0.7, "lightleak": 0.45}[fx]
        fc.append(f"[{j}:v]fps={FPS},format=rgba,colorchannelmixer=aa={alpha}[fxl]")
        pos = {"snow": f"x=0:y='-{H}+mod(t*120,{H})'", "bokeh": f"x=0:y='-mod(t*45,{H})'",
               "sparkle": f"x=0:y='-mod(t*22,{H})'", "lightleak": f"x='-{W}+{W}*1.6*t/{total:.2f}':y=0"}[fx]
        fc.append(f"[vbase][fxl]overlay={pos}:format=auto,format=yuv420p[vout]")
    elif fx == "grain":
        fc.append("[vbase]noise=alls=6:allf=t+u,format=yuv420p[vout]")
    elif fx == "vignette":
        fc.append("[vbase]vignette=angle=PI/4.6,format=yuv420p[vout]")
    elif fx == "film":
        fc.append("[vbase]vignette=angle=PI/5,noise=alls=5:allf=t+u,eq=saturation=1.08,format=yuv420p[vout]")

    # 소리: 배경음악(목소리보다 작게, 끝에서 서서히 줄임) + 작은 전환음 + 대사
    audio = []
    music = None
    if opts.get("sound", True):
        bgm, music = pick_music(opts, seed, total, fr, rnd)
        if bgm:
            audio.append(("bgm", 0.0, inp(["-stream_loop", "-1", "-i", str(bgm)])))
        st = 0.0
        for i, du in enumerate(durs):
            if i > 0 and (mc.SOUND_DIR / "sfx" / "whoosh.wav").exists():
                audio.append(("whoosh", st - 0.15, inp(["-i", str(mc.SOUND_DIR / "sfx" / "whoosh.wav")])))
            st += du
    st = 0.0
    for i, du in enumerate(durs):
        for k, w in enumerate(line_wavs[i]):
            if w and w[0]:
                audio.append(("voice", st + offs_all[i][k], inp(["-i", str(w[0])])))
        st += du
    if audio:
        labels = []
        fade_out = 2.4 if END else 1.4
        for k, (name, at, j) in enumerate(audio):
            if name == "bgm":
                vol = 0.7 * (0.26 if voiced else 1.0)
                fc.append(f"[{j}:a]aresample=44100,aformat=channel_layouts=stereo,atrim=0:{total:.2f},"
                          f"afade=t=in:st=0:d=0.4,afade=t=out:st={max(0, total - fade_out):.2f}:d={fade_out},volume={vol}[a{k}]")
            else:
                vol = {"whoosh": 0.16, "voice": 1.8}.get(name, 0.4)
                ms = int(max(0, at) * 1000)
                fc.append(f"[{j}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume={vol}[a{k}]")
            labels.append(f"[a{k}]")
        fc.append(f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0,"
                  f"apad,atrim=0:{total:.2f},volume=1.5,alimiter=limit=0.89[aout]")
        amap = ["-map", "[aout]"]
    else:
        j = inp(["-f", "lavfi", "-t", f"{total:.2f}", "-i", "anullsrc=r=44100:cl=stereo"])
        amap = ["-map", f"{j}:a"]
    graph = ";".join(fc)
    script = fr / "filter.txt"
    script.write_text(graph, encoding="utf-8")
    tail = ["-map", "[vout]"] + amap + [
        "-c:v", "libx264", "-preset", opts.get("speed", "veryfast"), "-crf", "20", "-pix_fmt", "yuv420p",
        "-r", str(FPS), "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.2f}", "-movflags", "+faststart",
        str(out / "clip.mp4")]
    # ffmpeg 버전마다 긴 필터를 넘기는 방법이 달라서 차례로 시도한다
    #   짧으면 그대로, 길면 파일로 (-/filter_complex: 7.1 이상, -filter_complex_script: 7.0 이하)
    tries = ([["-filter_complex", graph]] if len(graph) < 24000 else []) + \
            [["-/filter_complex", str(script)], ["-filter_complex_script", str(script)], ["-filter_complex", graph]]
    err = ""
    for opt in tries:
        r = subprocess.run(cmd + opt + tail, capture_output=True)
        if r.returncode == 0:
            break
        err = r.stderr.decode("utf-8", "ignore").strip()
        if not re.search(r"Unrecognized option|Option not found|Invalid argument|too long|filename or extension", err, re.I):
            break                                  # 옵션 문제가 아니면 다른 방법으로 다시 해도 소용없다
    else:
        r = None
    if r is None or r.returncode != 0:
        (out / "ffmpeg_error.txt").write_text(err + "\n\n" + " ".join(cmd), encoding="utf-8")
        raise RuntimeError("영상 합성 실패: " + "\n".join(err.splitlines()[-4:]))

    # 5) 업로드 문구·기록
    desc = data.get("description") or ""
    if any(is_price(" ".join(ln.get("text", "") for ln in c["lines"]) + (c.get("caption") or "")) for c in cuts) \
            and "변경될 수 있어요" not in desc:
        desc += "\n" + note
    tags = data.get("hashtags") or ""
    blog = data.get("blog") or mc.DEFAULT_BLOG
    lines = ["[제목]", title, "", "[설명문]", desc.strip(), "", "[해시태그]", tags, "",
             "[블로그 스티커에 연결할 글]", blog, ""]
    if data.get("url"):
        lines += ["[상품 페이지]", data["url"], ""]
    if opts.get("voice_provider") == "typecast":
        lines += ["[음성 출처]", "Typecast (typecast.ai) AI 음성 - 무료 플랜이면 출처 표기 필수·상업 이용 불가", ""]
    elif opts.get("voice_provider") == "ai":
        lines += ["[음성]", "Google Gemini AI 음성 (AI 생성 음성 포함 표기 권장)", ""]
    lines += [f"[영상 길이] 약 {total:.1f}초", "",
              "[AI 이미지 안내]", "장면 그림은 AI로 만든 이미지입니다. 필요하면 설명문에 'AI 생성 이미지 포함'을 적어 주세요.", "",
              "[업로드 체크]", "□ 제품 모양·색이 실제와 같은지 확인", "□ 가격이 들어간 경우 기준일 표기 확인",
              "□ 블로그 정보 스티커 연결"]
    (out / "upload.txt").write_text("\n".join(lines), encoding="utf-8")
    meta = {k: v for k, v in data.items() if k != "cuts"}
    meta["seed"], meta["plan"], meta["fx"], meta["music"] = seed, plan, fx, music
    meta["cuts"] = [{k: ([{a: b for a, b in ln.items() if a != "voice"} for ln in v] if k == "lines" else v)
                     for k, v in c.items() if k != "image"} for c in cuts]
    (out / "storyboard.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    log_clip(data, out)
    say(f"완료: {total:.1f}초")
    return [{"번호": f"{code}-스토리", "형식": "스토리", "제목": title, "설명문": desc.strip(), "해시태그": tags,
             "블로그": blog, "폴더": str(out), "영상": str(out / "clip.mp4"), "길이": total, "움직임": plan,
             "효과": FX_KO.get(fx, fx), "음악": music, "엔딩": bool(END)}]


def log_clip(data, out):
    """렌탈료 변경 확인(--check)에서 이 영상도 '해당 클립'으로 보이게 기록한다."""
    code, url = data.get("code"), data.get("url")
    if not code or not url or "tncrental" not in url:
        return
    try:
        import url_to_clip as uc
        log = uc.load_log()
        item = log.get(code) or {"url": url, "name": data.get("name", ""), "date": "", "prices": {}, "clips": []}
        cid = out.name
        item["clips"] = list(dict.fromkeys(item.get("clips", []) + [cid]))
        if data.get("prices"):
            item["prices"] = data["prices"]
            d = dt.date.today()
            item["date"] = f"{d.year}.{d.month}.{d.day}"
        log[code] = item
        uc.save_log(log)
    except Exception as e:
        print(f"  ! 가격 기록 생략: {e}")


if __name__ == "__main__":
    # 시험: python story_clip.py storyboard.json  (cuts[].image_path 로 로컬 그림 지정)
    d = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    print(json.dumps(build_story(d), ensure_ascii=False, indent=1))
