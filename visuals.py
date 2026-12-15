# -*- coding: utf-8 -*-
"""자체 제작 아이콘 일러스트 + 키워드 자동 선택 (저작권 걱정 없는 그림)"""
from PIL import Image, ImageDraw, ImageFilter

SS = 4  # 4배 크게 그린 뒤 줄여서 매끈하게


def _canvas(size):
    im = Image.new("RGBA", (size * SS, size * SS), (0, 0, 0, 0))
    return im, ImageDraw.Draw(im), size * SS


def _p(s, *v):
    return [int(x * s) for x in v]


def purifier(d, s, c, a, k):
    d.rounded_rectangle(_p(s, .26, .06, .74, .90), radius=int(s * .08), fill=c)
    d.rounded_rectangle(_p(s, .33, .14, .67, .30), radius=int(s * .04), fill=k)
    d.ellipse(_p(s, .42, .19, .48, .25), fill=a)
    d.ellipse(_p(s, .52, .19, .58, .25), fill=a)
    d.rounded_rectangle(_p(s, .43, .40, .57, .48), radius=int(s * .02), fill=k)
    d.rectangle(_p(s, .485, .48, .515, .62), fill=a)
    d.rounded_rectangle(_p(s, .36, .74, .64, .79), radius=int(s * .02), fill=k)
    d.polygon(_p(s, .40, .60, .60, .60, .57, .74, .43, .74), fill=a + (200,) if len(a) == 3 else a)


def glass(d, s, c, a, k):
    d.polygon(_p(s, .26, .12, .74, .12, .66, .90, .34, .90), fill=c)
    d.polygon(_p(s, .31, .42, .69, .42, .655, .85, .345, .85), fill=a)
    d.ellipse(_p(s, .40, .52, .46, .58), fill=k)


def drop(d, s, c, a, k):
    d.polygon(_p(s, .50, .06, .22, .56, .78, .56), fill=c)
    d.ellipse(_p(s, .20, .34, .80, .94), fill=c)
    d.ellipse(_p(s, .32, .58, .44, .74), fill=a)


def calendar(d, s, c, a, k):
    d.rounded_rectangle(_p(s, .12, .18, .88, .90), radius=int(s * .07), fill=c)
    d.rounded_rectangle(_p(s, .12, .18, .88, .38), radius=int(s * .07), fill=a)
    d.rectangle(_p(s, .12, .30, .88, .38), fill=a)
    for x in (.32, .68):
        d.rounded_rectangle(_p(s, x - .03, .10, x + .03, .26), radius=int(s * .03), fill=k)
    for r in range(3):
        for col in range(4):
            x0, y0 = .20 + col * .16, .46 + r * .14
            fill = a if (r, col) == (1, 2) else k
            d.rounded_rectangle(_p(s, x0, y0, x0 + .10, y0 + .09), radius=int(s * .02), fill=fill)


def coin(d, s, c, a, k, font=None):
    d.ellipse(_p(s, .10, .10, .90, .90), fill=a)
    d.ellipse(_p(s, .18, .18, .82, .82), outline=k, width=int(s * .04))
    if font:
        f = font("k", int(s * .42))
        tw = d.textlength("₩", font=f)
        d.text((s / 2 - tw / 2, s * .25), "₩", font=f, fill=k)


def house(d, s, c, a, k):
    d.polygon(_p(s, .50, .08, .08, .46, .92, .46), fill=a)
    d.rectangle(_p(s, .18, .44, .82, .90), fill=c)
    d.rounded_rectangle(_p(s, .42, .60, .58, .90), radius=int(s * .03), fill=k)
    d.rectangle(_p(s, .24, .54, .36, .66), fill=k)


def truck(d, s, c, a, k):
    d.rounded_rectangle(_p(s, .06, .26, .62, .72), radius=int(s * .04), fill=c)
    d.rounded_rectangle(_p(s, .62, .40, .92, .72), radius=int(s * .05), fill=a)
    d.rectangle(_p(s, .68, .45, .84, .56), fill=k)
    for x in (.24, .76):
        d.ellipse(_p(s, x - .10, .64, x + .10, .84), fill=k)
        d.ellipse(_p(s, x - .04, .70, x + .04, .78), fill=c)


def filt(d, s, c, a, k):
    d.rectangle(_p(s, .28, .18, .72, .82), fill=c)
    d.ellipse(_p(s, .28, .74, .72, .90), fill=c)
    d.ellipse(_p(s, .28, .10, .72, .26), fill=a)
    for y in (.38, .50, .62):
        d.rectangle(_p(s, .28, y, .72, y + .04), fill=k)


def check(d, s, c, a, k):
    d.ellipse(_p(s, .08, .08, .92, .92), fill=a)
    d.line(_p(s, .28, .52, .44, .68, .74, .34), fill=k, width=int(s * .09), joint="curve")


def warn(d, s, c, a, k):
    d.polygon(_p(s, .50, .08, .94, .88, .06, .88), fill=a)
    d.rounded_rectangle(_p(s, .46, .34, .54, .64), radius=int(s * .03), fill=k)
    d.ellipse(_p(s, .455, .70, .545, .79), fill=k)


def store(d, s, c, a, k):
    d.rectangle(_p(s, .14, .40, .86, .90), fill=c)
    n = 5
    for i in range(n):
        x0 = .10 + i * (.80 / n)
        d.rectangle(_p(s, x0, .22, x0 + .80 / n, .40), fill=a if i % 2 == 0 else c)
        d.ellipse(_p(s, x0, .32, x0 + .80 / n, .48), fill=a if i % 2 == 0 else c)
    d.rounded_rectangle(_p(s, .40, .62, .60, .90), radius=int(s * .02), fill=k)


def ring(d, s, c, a, k):
    w = int(s * .07)
    d.ellipse(_p(s, .08, .30, .60, .82), outline=c, width=w)
    d.ellipse(_p(s, .40, .30, .92, .82), outline=a, width=w)
    d.polygon(_p(s, .34, .12, .44, .22, .34, .32, .24, .22), fill=a)


def cup(d, s, c, a, k):
    d.rounded_rectangle(_p(s, .18, .42, .70, .90), radius=int(s * .08), fill=c)
    d.arc(_p(s, .56, .52, .88, .78), start=-90, end=90, fill=c, width=int(s * .07))
    for x in (.30, .44, .58):
        d.arc(_p(s, x - .06, .10, x + .06, .24), start=90, end=270, fill=a, width=int(s * .04))
        d.arc(_p(s, x - .06, .22, x + .06, .36), start=-90, end=90, fill=a, width=int(s * .04))


def board(d, s, c, a, k):
    d.rounded_rectangle(_p(s, .18, .14, .82, .92), radius=int(s * .06), fill=c)
    d.rounded_rectangle(_p(s, .36, .08, .64, .22), radius=int(s * .04), fill=a)
    for i, y in enumerate((.36, .52, .68)):
        d.rounded_rectangle(_p(s, .28, y, .36, y + .08), radius=int(s * .02), fill=a)
        d.rounded_rectangle(_p(s, .42, y + .02, .72, y + .06), radius=int(s * .02), fill=k)


ICONS = dict(purifier=purifier, glass=glass, drop=drop, calendar=calendar, coin=coin, house=house,
             truck=truck, filter=filt, check=check, warn=warn, store=store, ring=ring, cup=cup, board=board)

KEYWORDS = [
    ("warn", ["위약금", "주의", "철거", "해지", "분쟁", "피해", "약관"]),
    ("filter", ["필터"]),
    ("truck", ["이사", "이전설치", "배송"]),
    ("ring", ["신혼", "결혼", "혼인"]),
    ("store", ["가게", "매장", "업소", "사장", "손님", "재고", "무점포"]),
    ("cup", ["온수", "커피", "차·", "겨울", "고온수"]),
    ("calendar", ["약정", "개월", "주기", "12월", "기간"]),
    ("coin", ["원", "비용", "렌탈료", "혜택", "수수료", "세액", "공제", "이득"]),
    ("board", ["비교", "표", "체크", "기준"]),
    ("house", ["집", "공간", "싱크대", "1인", "가구"]),
    ("check", ["설치", "A/S", "방문", "관리"]),
    ("purifier", ["정수기", "직수", "저수", "브랜드", "얼음"]),
    ("glass", ["물"]),
]


def choose(text, default="purifier"):
    for name, kws in KEYWORDS:
        if any(k in text for k in kws):
            return name
    return default


def render_icon(name, size, main, accent, ink, font=None, glow=True):
    """size x size RGBA 아이콘. glow=True면 뒤에 은은한 원을 깐다."""
    im, d, s = _canvas(size)
    fn = ICONS.get(name, purifier)
    c, a, k = tuple(main[:3]), tuple(accent[:3]), tuple(ink[:3])
    if name == "coin":
        fn(d, s, c, a, k, font=font)
    else:
        fn(d, s, c, a, k)
    icon = im.resize((size, size), Image.LANCZOS)
    if not glow:
        return icon
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    g = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(g).ellipse([size * .02, size * .02, size * .98, size * .98], fill=a + (45,))
    out = Image.alpha_composite(out, g.filter(ImageFilter.GaussianBlur(size * .03)))
    ss = int(size * .8)
    small = icon.resize((ss, ss), Image.LANCZOS)
    off = int(size * .1)
    sh = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sh.paste((0, 0, 0, 100), (off, off + int(size * .03)), small.split()[3])
    out = Image.alpha_composite(out, sh.filter(ImageFilter.GaussianBlur(size * .025)))
    out.alpha_composite(small, (off, off))
    return out
