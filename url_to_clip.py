# -*- coding: utf-8 -*-
"""
티앤씨렌탈 상품 URL → 쇼츠 자동 생성
------------------------------------------------------------
상품 상세페이지 주소를 넣으면
  1) 상품명·스펙·기능·약정별 렌탈료·사진을 읽고
  2) '광고'가 아니라 '시청자 고민 → 답' 구조의 대본을 4가지 버전으로 자동 작성하고
  3) 바로 영상(9:16, 5~15초)까지 만든다.

사용법
    python url_to_clip.py "https://all.tncrental.co.kr/shop/goods_view.php?goods=G050384"
    python url_to_clip.py urls.txt                 # 한 줄에 주소 하나씩
    python url_to_clip.py URL --only 공간,하루      # 원하는 버전만
    python url_to_clip.py --check                  # 렌탈료 변경 확인 (매달 공지 후 실행)
    python url_to_clip.py --check --rebuild        # 바뀐 클립만 새 가격으로 다시 만들기

대본 버전
    공간   : 주방이 좁다면? → 가로 폭 → 기능 → 렌탈료표
    하루   : 하루 얼마? → 하루 환산 금액 → 렌탈료표 → 관리방식 차이
    일시불 : 일시불 vs 렌탈 → 금액 비교표 → 관리 포함 → 하루 금액
    기능   : 3초 정리 → 핵심 기능 3가지

렌탈료 안내
    가격이 나오는 모든 장면과 마지막 장면에 '기준일 + 변경될 수 있음' 문구가 자동으로 들어간다.
    만든 날의 가격은 output_url/price_log.json 에 저장되며, --check 로 현재 가격과 비교한다.
"""
import argparse
import datetime as dt
import json
import re
import sys
import urllib.request
from pathlib import Path

from bs4 import BeautifulSoup
from PIL import Image

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import make_clips as mc  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (tnc-clip-maker)"}
OUT = BASE / "output_url"
LOG = OUT / "price_log.json"
TODAY = dt.date.today()
DATE_STR = f"{TODAY.year}.{TODAY.month}.{TODAY.day}"
PRICE_NOTE = f"※ {DATE_STR} 티앤씨렌탈 기준 · 렌탈료는 매월 프로모션에 따라 변경될 수 있어요"
THEME = None   # None이면 날짜에 맞춰 자동 (12/1~25 크리스마스)


# ───────────────────────── 1. 페이지 읽기 ─────────────────────────
def fetch(url_or_file):
    p = Path(url_or_file)
    if p.exists():
        return p.read_text(encoding="utf-8")
    req = urllib.request.Request(url_or_file, headers=UA)
    raw = urllib.request.urlopen(req, timeout=20).read()
    for enc in ("utf-8", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", "ignore")


def won(t):
    m = re.search(r"([\d,]+)\s*원", t or "")
    return int(m.group(1).replace(",", "")) if m else None


def parse(html, url=""):
    soup = BeautifulSoup(html, "html.parser")
    og = {m.get("property"): m.get("content") for m in soup.find_all("meta") if m.get("property")}
    g = {"url": url or og.get("og:url", "")}
    name_el = soup.select_one(".cmp-name")
    name = name_el.get_text(" ", strip=True) if name_el else (og.get("og:title", "").split(" - ")[0])
    g["name"] = re.sub(r"^\[[^\]]*\]\s*", "", name).strip()
    m = soup.select_one(".cmp-modelno b")
    g["model"] = m.get_text(strip=True) if m else ""
    b = soup.select_one(".cmp-badge")
    g["badge"] = b.get_text(" ", strip=True) if b else ""
    g["spec"] = {}
    for cell in soup.select(".spec-cell"):
        k, v = cell.select_one(".k"), cell.select_one(".v")
        if k and v:
            g["spec"][k.get_text(strip=True)] = v.get_text(" ", strip=True)
    g["points"] = []
    for tr in soup.select(".ai-briefing-table tbody tr"):
        tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(tds) >= 3:
            g["points"].append((tds[1], tds[2]))
    rows = []
    for tr in soup.select("tr.cmp-r"):
        per = tr.select_one(".cmp-per")
        per_txt = per.contents[0].strip() if per and per.contents else ""
        md = re.search(r"의무\s*(\d+)\s*/\s*계약\s*(\d+)", per_txt)
        pr = tr.select_one(".cmp-pr")
        price = won(pr.contents[0] if pr and pr.contents else "")
        s_ = tr.select_one(".cmp-pc-only s") or tr.select_one("s")
        cd = tr.select_one(".cmp-cd")
        pm = tr.select_one(".cmp-pm")
        rows.append(dict(manage=tr.get("data-m", ""), duty=int(md.group(1)) if md else None,
                         contract=int(md.group(2)) if md else None,
                         other="타사보상" in per_txt or "cmp-other" in (tr.get("class") or []),
                         normal=won(s_.get_text() if s_ else ""), price=price,
                         card=won(cd.get_text() if cd else ""),
                         promo=(pm.get_text(" ", strip=True) if pm else "").replace("-", "").strip()))
    g["rows"] = [r for r in rows if r["price"]]
    cmp_m = re.search(r"var\s+CMP\s*=\s*(\{.*?\});\s*\n", html, re.S)
    cmp = {}
    if cmp_m:
        try:
            cmp = json.loads(cmp_m.group(1))
        except json.JSONDecodeError:
            cmp = {}
    imgs = [u.replace("kr//", "kr/") for u in cmp.get("common_images", [])]
    if og.get("og:image"):
        imgs.insert(0, og["og:image"])
    seen, g["images"] = set(), []
    for u in imgs:
        if u not in seen:
            seen.add(u)
            g["images"].append(u)
    v0 = (cmp.get("vendors") or [{}])[0]
    g["brand"] = v0.get("brand_name") or g["name"].split()[0]
    brief = v0.get("briefing", "")
    m1 = re.search(r"일시불\s*:\s*([\d,]+)\s*원", brief)
    m2 = re.search(r"렌탈료 총합\s*:\s*([^\r\n]*?)([\d,]+)\s*원", brief)
    g["lump"] = int(m1.group(1).replace(",", "")) if m1 else None
    g["total"] = int(m2.group(2).replace(",", "")) if m2 else None
    g["total_label"] = m2.group(1).strip() if m2 else ""
    g["code"] = cmp.get("goods_code") or (re.search(r"goods=([A-Z]\d+)", url or "") or [None, "item"])[1]
    return g


# ───────────────────────── 2. 사진 받기·분류 ─────────────────────────
def is_cutout(path):
    """테두리가 대부분 흰색이면 누끼(제품 단독) 사진으로 본다."""
    im = Image.open(path).convert("RGB").resize((60, 60))
    px = [im.getpixel((x, y)) for x in range(60) for y in (0, 1, 58, 59)] + \
         [im.getpixel((x, y)) for y in range(60) for x in (0, 1, 58, 59)]
    white = sum(1 for p in px if min(p) > 235)
    return white / len(px) > 0.8


def get_images(g):
    folder = BASE / "images_cache" / g["code"]
    folder.mkdir(parents=True, exist_ok=True)
    files = sorted(f for f in folder.iterdir() if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".webp"))
    if not files:
        for i, u in enumerate(g["images"][:6]):
            try:
                data = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=20).read()
                raw = folder / f"{i:02d}_raw{Path(u).suffix or '.jpg'}"
                raw.write_bytes(data)
                im = Image.open(raw)
                im.seek(0)                                  # 움직이는 GIF는 첫 장면
                bg = Image.new("RGB", im.size, (255, 255, 255))
                bg.paste(im.convert("RGBA"), mask=im.convert("RGBA").split()[3])
                out = folder / f"{i:02d}.png"
                bg.save(out)
                raw.unlink()
                files.append(out)
            except Exception as e:
                print(f"  ! 사진 받기 실패: {u} ({e})")
    cut = [f for f in files if is_cutout(f)]
    life = [f for f in files if f not in cut]
    return cut, life


# ───────────────────────── 3. 대본 자동 작성 ─────────────────────────
def short_name(g):
    n = g["name"].replace(g["brand"], "").strip()
    return n if len(n) <= 14 else n[:14].rstrip()


def fmt(n):
    return f"{n:,}"


def base_rows(g):
    normal = [r for r in g["rows"] if not r["other"] and r["duty"]]
    return normal or g["rows"]


def price_table(g, title="월 렌탈료 · 관리 방식별"):
    rows = base_rows(g)
    duties = sorted({r["duty"] for r in rows if r["duty"]})
    if len(duties) > 3:
        duties = [duties[0], duties[len(duties) // 2], duties[-1]]
    has_visit = any(r["manage"] == "visit" for r in rows)
    head = "약정|셀프관리|방문관리" if has_visit else "약정|월 렌탈료"
    lines = [head]
    best = min(r["price"] for r in rows)
    for d in duties:
        def cell(m):
            r = next((x for x in rows if x["duty"] == d and x["manage"] == m), None)
            if not r:
                return "-"
            t = fmt(r["price"]) + "원"
            return f"[{t}]" if r["price"] == best else t
        lines.append(f"의무 {d}개월|{cell('self')}|{cell('visit')}" if has_visit else f"의무 {d}개월|{cell('self')}")
    return f"표({title}):" + ";".join(lines) + "/※ 월 렌탈료 기준 · 기간 한정 프로모션·제휴카드 할인 별도/" + PRICE_NOTE


def cheapest(g, manage="self"):
    rows = [r for r in base_rows(g) if r["manage"] == manage] or base_rows(g)
    return min(rows, key=lambda r: r["price"])


def size_mm(g):
    m = re.search(r"(\d+)\s*x\s*(\d+)\s*x\s*(\d+)", g["spec"].get("크기", ""))
    return tuple(int(x) for x in m.groups()) if m else None


def feature_table(g, n=3):
    pts = g["points"][:n] or [(f.strip(), "") for f in g["spec"].get("기능", "").split(",")[:n]]
    lines = ["POINT|기능"] + [f"{i}|{clean_feat(f)}" for i, (f, _) in enumerate(pts, 1)]
    return "표(이런 기능이 들어 있어요):" + ";".join(lines)


def clean_feat(f):
    return re.sub(r"^(스마트|올인원)\s*", "", f)


def trim(t, n=24):
    """문장을 단어 단위로 짧게 (말줄임표 없이)"""
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= n:
        return t
    cut = t[:n]
    return cut[:cut.rfind(" ")] if " " in cut else cut


def common(g, kind):
    tag_name = re.sub(r"\s+", "", short_name(g))
    tags = f"#{g['brand']}정수기 #정수기렌탈 #{tag_name} #정수기추천 #티앤씨렌탈"
    return {
        "번호": f"{g['code']}-{kind}", "대상": g["brand"], "형식": kind, "테마": THEME or mc.season_theme(),
        "블로그주소": mc.DEFAULT_BLOG, "상품주소": g["url"], "해시태그": tags,
        "마무리부제": "프로필 링크 · 블로그 버튼에서 확인하세요",
        "마무리주석": PRICE_NOTE,
        "출처": f"티앤씨렌탈 상품 상세페이지 ({DATE_STR} 조회) {g['url']}",
    }


def scripts(g):
    out = []
    sz = size_mm(g)
    self_low = cheapest(g, "self")
    visit_low = cheapest(g, "visit")
    daily = round(self_low["price"] / 30)

    if sz and sz[0] <= 230:
        w_cm = sz[0] / 10
        r = common(g, "공간")
        r.update({
            "후킹문구": "주방이 좁아서/[정수기 자리]가 없다면?",
            "부제": f"{short_name(g)} 가로 폭 재 봤어요",
            "장면1": f"숫자:{w_cm:g}cm|가로 폭이 [A4 용지(21cm)]보다 좁아요/※ 제조사 표기 크기 {g['spec'].get('크기', '')}"
                   if sz[0] < 210 else f"숫자:{w_cm:g}cm|가로 폭이 [{w_cm:g}cm]예요/※ 제조사 표기 크기 {g['spec'].get('크기', '')}",
            "장면2": feature_table(g),
            "장면3": price_table(g),
            "마무리문구": "약정·관리별 렌탈료 전체는/[티앤씨렌탈]에서",
            "나레이션0": "주방이 좁아서 정수기 자리가 없다면?",
            "나레이션1": (f"이 정수기, 가로 폭이 {w_cm:g}센티예요. A4 용지보다 좁아요." if sz[0] < 210
                       else f"이 정수기, 가로 폭이 {w_cm:g}센티예요."),
            "나레이션2": ", ".join(clean_feat(p[0]) for p in g["points"][:3]) + "까지 들어 있어요." if g["points"] else "",
            "나레이션3": f"렌탈료는 월 {fmt(self_low['price'])}원부터예요.",
            "나레이션끝": "자세한 건 블로그에서 확인하세요.",
            "제목": f"주방 좁아도 OK, 가로 {w_cm:g}cm 정수기",
            "설명문": (f"주방이 좁아서 정수기 놓을 자리가 고민이라면?\n"
                     f"{g['name']}는 가로 폭이 {w_cm:g}cm예요.\n※ 제조사 표기 크기: {g['spec'].get('크기', '')}\n\n"
                     f"✔ {g['points'][0][0] if g['points'] else '주요 기능'}\n"
                     + "".join(f"✔ {p[0]}\n" for p in g['points'][1:3]) +
                     f"✔ 월 렌탈료 {fmt(self_low['price'])}원부터 (셀프관리 · 의무 {self_low['duty']}개월)\n\n"
                     f"약정·관리 방식별 렌탈료와 이번 달 혜택은 블로그에 정리해 뒀어요.\n"
                     f"※ {DATE_STR} 티앤씨렌탈 기준이며, 렌탈료는 매월 프로모션에 따라 변경될 수 있어요."),
        })
        out.append(r)

    r = common(g, "하루")
    diff = visit_low["price"] - self_low["price"] if visit_low is not self_low else 0
    r.update({
        "후킹문구": f"{g['brand']} 정수기,/하루 [얼마]면 될까?",
        "부제": f"{short_name(g)} 렌탈료를 하루로 나눠 봤어요",
        "장면1": f"숫자:하루 약 {fmt(daily)}원|셀프관리 · 의무 {self_low['duty']}개월 기준/"
               f"※ 월 {fmt(self_low['price'])}원 ÷ 30일 · 카드할인 전/{PRICE_NOTE}",
        "장면2": price_table(g),
        "장면3": (f"방문관리는 셀프보다/월 [{fmt(diff)}원] 더 내는 대신/[정기 방문 관리]가 포함돼요/{PRICE_NOTE}"
                if diff > 0 else f"[{g['badge'] or '이번 달 프로모션'}]/{PRICE_NOTE}"),
        "마무리문구": "내 조건에 맞는 약정은/[티앤씨렌탈]에서 비교",
        "나레이션0": f"{g['brand']} 정수기, 하루에 얼마면 될까요?",
        "나레이션1": f"셀프관리 {self_low['duty']}개월 기준이면, 하루 약 {fmt(daily)}원이에요.",
        "나레이션2": "관리 방식별 렌탈료는 표로 정리했어요.",
        "나레이션3": (f"방문관리는 월 {fmt(diff)}원 더, 대신 정기 관리를 받아요." if diff > 0
                   else "이번 달 프로모션도 꼭 확인하세요."),
        "나레이션끝": "내 조건에 맞는 약정, 블로그에서 비교해 보세요.",
        "제목": f"{g['brand']} 정수기, 하루 약 {fmt(daily)}원?",
        "설명문": (f"{g['name']} 렌탈료를 하루로 나눠 봤어요.\n\n"
                 f"✔ 셀프관리 · 의무 {self_low['duty']}개월: 월 {fmt(self_low['price'])}원 → 하루 약 {fmt(daily)}원\n"
                 + (f"✔ 방문관리 · 의무 {visit_low['duty']}개월: 월 {fmt(visit_low['price'])}원\n" if diff > 0 else "")
                 + (f"✔ 방문관리는 월 {fmt(diff)}원 더 내는 대신 정기 방문 관리 포함\n" if diff > 0 else "")
                 + f"\n제휴카드 할인 전 금액이에요. 카드 혜택까지 넣은 실제 금액은 블로그에서 확인하세요.\n"
                 f"※ {DATE_STR} 티앤씨렌탈 기준이며, 렌탈료는 매월 프로모션에 따라 변경될 수 있어요."),
    })
    out.append(r)

    if g["lump"] and g["total"]:
        r = common(g, "일시불")
        r.update({
            "후킹문구": "같은 정수기,/[일시불 vs 렌탈] 뭐가 나을까?",
            "부제": f"{g['brand']} {short_name(g)} 기준으로 계산",
            "장면1": f"표(결제 방식별 총액):구분|금액;일시불|{fmt(g['lump'])}원;렌탈 총합|{fmt(g['total'])}원"
                   f"/※ 렌탈 총합: {g['total_label'] or '약정 기간'} · 상세페이지 표기/{PRICE_NOTE}",
            "장면2": "렌탈 금액에는/[정기 관리 서비스]가 포함돼요/※ 상세페이지 안내 기준",
            "장면3": f"숫자:하루 약 {fmt(daily)}원|렌탈로 쓰면 (셀프관리 · {self_low['duty']}개월)/{PRICE_NOTE}",
            "마무리문구": "나에게 맞는 방식은/[티앤씨렌탈]에서 상담",
            "나레이션0": "같은 정수기, 일시불이 나을까요, 렌탈이 나을까요?",
            "나레이션1": f"일시불은 {fmt(g['lump'])}원, 렌탈 총합은 {fmt(g['total'])}원이에요.",
            "나레이션2": "렌탈 금액에는 정기 관리 서비스가 포함돼 있어요.",
            "나레이션3": f"렌탈로 쓰면 하루 약 {fmt(daily)}원이에요.",
            "나레이션끝": "나에게 맞는 방식, 블로그에서 확인하세요.",
            "제목": "정수기 일시불 vs 렌탈, 총액 비교해 봤어요",
            "설명문": (f"같은 {g['name']}, 결제 방식에 따라 총액이 이렇게 달라요.\n\n"
                     f"✔ 일시불: {fmt(g['lump'])}원\n"
                     f"✔ 렌탈 총합: {fmt(g['total'])}원 · {g['total_label'] or '약정 기간'}\n"
                     f"✔ 렌탈 금액에는 정기 관리 서비스가 포함돼요 (상세페이지 안내 기준)\n\n"
                     f"관리를 직접 할지, 맡길지에 따라 유리한 쪽이 달라요. 비교표는 블로그에 정리해 뒀어요.\n"
                     f"※ {DATE_STR} 티앤씨렌탈 기준이며, 렌탈료는 매월 프로모션에 따라 변경될 수 있어요."),
        })
        out.append(r)

    if g["points"]:
        r = common(g, "기능")
        r.update({
            "후킹문구": f"{g['brand']} {short_name(g)},/[핵심만] 10초 정리",
            "부제": f"출시 {g['spec'].get('출시년월', '')}".strip() if g["spec"].get("출시년월") else "",
        })
        for i, (f, d) in enumerate(g["points"][:3], 1):
            r[f"장면{i}"] = "[" + clean_feat(f) + "]/" + trim(d)
        r.update({"마무리문구": "렌탈료·혜택은/[티앤씨렌탈]에서 확인",
                  "제목": f"{g['brand']} {short_name(g)}, 핵심 기능 3가지",
                  "설명문": (f"{g['name']} 핵심만 10초로 정리했어요.\n\n"
                           + "".join(f"✔ {p[0]}: {trim(p[1], 30)}\n" for p in g['points'][:3]) +
                           f"\n렌탈료와 이번 달 혜택은 블로그에서 확인하세요.\n"
                           f"※ {DATE_STR} 티앤씨렌탈 기준이며, 렌탈료는 매월 프로모션에 따라 변경될 수 있어요.")})
        out.append(r)
    return out


# ───────────────────────── 4. 가격 기록·변경 확인 ─────────────────────────
def snapshot(g):
    return {f"{r['manage']}-{r['duty']}-{'other' if r['other'] else 'base'}": r["price"] for r in g["rows"]}


def load_log():
    return json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else {}


def save_log(log):
    OUT.mkdir(parents=True, exist_ok=True)
    LOG.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")


def refresh_date():
    """서버처럼 오래 켜 두는 경우에도 기준일이 항상 오늘이 되도록"""
    global TODAY, DATE_STR, PRICE_NOTE
    TODAY = dt.date.today()
    DATE_STR = f"{TODAY.year}.{TODAY.month}.{TODAY.day}"
    PRICE_NOTE = f"※ {DATE_STR} 티앤씨렌탈 기준 · 렌탈료는 매월 프로모션에 따라 변경될 수 있어요"


def build(url, args, html=None, progress=None):
    global THEME
    t = getattr(args, "theme", None)
    THEME = None if t in (None, "", "auto", "자동") else t
    """상품 페이지 → 영상들. html을 주면(크롬 확장) 사이트에 다시 접속하지 않는다.
    반환: [{번호, 형식, 제목, 설명문, 해시태그, 폴더}]"""
    refresh_date()
    say = progress or (lambda m: print(m, flush=True))
    say(f"페이지 읽는 중: {url}")
    g = parse(html if html is not None else fetch(url), url if url.startswith("http") else "")
    say(f"상품: {g['name']} ({g['model']}) · 렌탈료 {len(g['rows'])}개 조건 · 사진 {len(g['images'])}장")
    if not g["rows"]:
        raise RuntimeError("렌탈료 표를 찾지 못했습니다. 티앤씨렌탈 상품 상세페이지인지 확인해 주세요.")
    say("사진 준비 중...")
    cut, life = get_images(g)
    rows = scripts(g)
    if args.only:
        want = [x.strip() for x in args.only.split(",")]
        rows = [r for r in rows if r["형식"] in want]
    for i, r in enumerate(rows):
        if life:
            r["배경사진"] = str(life[i % len(life)])
        if cut:
            r["제품이미지"] = str(cut[i % len(cut)])
    # 시트로도 저장 → 문구를 고치고 make_clips.py --csv 로 다시 만들 수 있음
    sheet = OUT / f"{g['code']}_대본.csv"
    OUT.mkdir(parents=True, exist_ok=True)
    cols = list(dict.fromkeys(k for r in rows for k in r))
    import csv
    with open(sheet, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    results = []
    for i, r in enumerate(rows, 1):
        say(f"영상 만드는 중 ({i}/{len(rows)}): {r['형식']}편")
        mc.render_rows([r], OUT, args)
        folder = OUT / f"{r['번호']}_{mc.safe_name(r['후킹문구'])}"
        results.append({"번호": r["번호"], "형식": r["형식"], "제목": r.get("제목", ""),
                        "설명문": r.get("설명문", ""), "해시태그": r.get("해시태그", ""),
                        "블로그": r.get("블로그주소", ""), "폴더": str(folder)})
    log = load_log()
    prev = log.get(g["code"], {})
    clips = [r["번호"] for r in rows]
    if prev.get("date") == DATE_STR:          # 같은 날 여러 번 만들면 목록을 합친다
        clips = list(dict.fromkeys(prev.get("clips", []) + clips))
    log[g["code"]] = {"url": g["url"], "name": g["name"], "date": DATE_STR, "prices": snapshot(g), "clips": clips}
    save_log(log)
    say(f"완료: {len(results)}개")
    return results


def check(args):
    log = load_log()
    if not log:
        print("기록된 클립이 없습니다.")
        return
    changed = []
    for code, item in log.items():
        if not item.get("url"):
            continue
        try:
            g = parse(fetch(item["url"]), item["url"])
        except Exception as e:
            print(f"  ! {item['name']}: 페이지를 읽지 못함 ({e})")
            continue
        now = snapshot(g)
        diff = {k: (item["prices"].get(k), v) for k, v in now.items() if item["prices"].get(k) != v}
        if diff:
            changed.append((code, item, diff))
            print(f"■ 변경: {item['name']} (만든 날 {item['date']})")
            for k, (a, b) in list(diff.items())[:6]:
                print(f"     {k}: {a and fmt(a)}원 → {fmt(b)}원")
            print(f"     해당 클립: {', '.join(item['clips'])}  → 내리거나 다시 올리세요")
        else:
            print(f"□ 그대로: {item['name']}")
    if args.rebuild:
        for code, item, _ in changed:
            build(item["url"], args)
    print(f"\n확인 완료: 변경 {len(changed)}개 / 전체 {len(log)}개")


# ───────────────────────── 5. 목록 페이지 일괄 만들기 ─────────────────────────
def list_products(html, base="https://all.tncrental.co.kr/shop/"):
    """상품 목록 페이지 → [(상품코드, 상세페이지 주소, 상품명)]"""
    from urllib.parse import urljoin
    soup = BeautifulSoup(html, "html.parser")
    out, seen = [], set()
    for a in soup.select('a[href*="goods_view.php"]'):
        m = re.search(r"goods=([A-Z]\d+)", a.get("href", ""))
        if not m or m.group(1) in seen:
            continue
        seen.add(m.group(1))
        h1 = a.find("h1")
        out.append((m.group(1), urljoin(base, a["href"]), h1.get_text(" ", strip=True) if h1 else m.group(1)))
    return out


def already_made(code, kind):
    """오늘 이미 만든 상품·버전이면 건너뛴다 (중간에 멈췄다가 다시 돌려도 이어서 진행)"""
    log = load_log().get(code)
    if not log or log.get("date") != DATE_STR:
        return False
    return any(c == f"{code}-{kind}" and any((OUT).glob(f"{c}_*/clip.mp4")) for c in log.get("clips", []))


def build_many(items, args, versions, mode="rotate", progress=None, should_stop=None):
    """여러 상품을 차례로 만든다. 한 상품이 실패해도 다음 상품은 계속.
    mode: rotate = 상품마다 선택한 버전을 돌아가며 1개씩 / all = 선택한 버전 모두"""
    refresh_date()
    say = progress or (lambda m: print(m, flush=True))
    versions = versions or ["하루"]
    results, errors = [], []
    total = len(items)
    for i, (code, url, name) in enumerate(items, 1):
        if should_stop and should_stop():
            say("중지했습니다.")
            break
        want = [versions[(i - 1) % len(versions)]] if mode == "rotate" else list(versions)
        todo = [v for v in want if not already_made(code, v)]
        if not todo:
            say(f"[{i}/{total}] {name} - 오늘 이미 만들어서 건너뜀")
            continue
        say(f"[{i}/{total}] {name} ({', '.join(todo)}편)")
        a = argparse.Namespace(**vars(args))
        a.only = ",".join(todo)
        try:
            res = build(url, a, progress=lambda m: None)
            for r in res:
                r["상품"] = name
            results += res
        except Exception as e:
            errors.append({"상품": name, "주소": url, "오류": str(e)[:300]})
            say(f"[{i}/{total}] {name} - 실패: {str(e)[:80]}")
    write_batch_sheet(results, errors)
    say(f"완료: 영상 {len(results)}개 · 실패 {len(errors)}개")
    return results, errors


def write_batch_sheet(results, errors):
    import csv
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M")
    p = OUT / f"일괄업로드목록_{stamp}.csv"
    with open(p, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["상품", "버전", "제목", "설명문", "해시태그", "영상 폴더", "업로드 날짜(직접 기록)"])
        for r in results:
            w.writerow([r.get("상품", ""), r["형식"], r["제목"], r["설명문"], r["해시태그"], r["폴더"], ""])
        for e in errors:
            w.writerow([e["상품"], "실패", "", e["오류"], "", e["주소"], ""])
    return p


def main():
    ap = argparse.ArgumentParser(description="티앤씨렌탈 상품 URL → 쇼츠 자동 생성")
    ap.add_argument("targets", nargs="*", help="상품 URL 또는 URL 목록 파일(.txt)")
    ap.add_argument("--only", help="버전 선택: 공간,하루,일시불,기능")
    ap.add_argument("--check", action="store_true", help="저장된 클립의 렌탈료가 바뀌었는지 확인")
    ap.add_argument("--batch", action="store_true", help="목록 페이지 주소를 넣으면 목록의 상품을 모두 만들기")
    ap.add_argument("--all-versions", action="store_true", help="--batch와 함께: 상품마다 선택한 버전을 모두 만들기")
    ap.add_argument("--rebuild", action="store_true", help="--check와 함께: 바뀐 상품만 다시 생성")
    ap.add_argument("--music")
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--max-sec", type=float, default=15.0)
    ap.add_argument("--min-sec", type=float, default=5.0)
    ap.add_argument("--speed", default="veryfast")
    ap.add_argument("--no-sound", action="store_true", help="배경음악·효과음 없이 만들기")
    ap.add_argument("--voice", default="auto", help="나레이션: auto(기본) / windows / azure / off")
    ap.add_argument("--theme", default="auto", help="배경: auto(시즌 자동) / 블루 / 다크 / 화이트 / 크리스마스")
    args = ap.parse_args()
    if args.check:
        if not args.rebuild:
            check(args)
            try:
                ans = input("\n바뀐 상품을 새 가격으로 다시 만들까요? (y/n): ").strip().lower()
            except EOFError:
                ans = ""
            if ans == "y":
                args.rebuild = True
                check(args)
            return
        return check(args)
    targets = []
    for t in args.targets:
        p = Path(t)
        if p.suffix == ".txt" and p.exists():
            targets += [l.strip() for l in p.read_text(encoding="utf-8").splitlines() if l.strip().startswith("http")]
        else:
            targets.append(t)
    if not targets:
        print("티앤씨렌탈 상품 상세페이지 주소를 붙여넣고 Enter 를 누르세요.")
        print("(여러 개는 urls.txt 에 한 줄씩 적은 뒤 urls.txt 라고 입력)\n")
        try:
            t = input("주소: ").strip().strip('"')
        except EOFError:
            t = ""
        if not t:
            sys.exit("주소가 비어 있습니다.")
        p = Path(t) if not t.startswith("http") else None
        if p and p.suffix == ".txt" and (p.exists() or (BASE / t).exists()):
            p = p if p.exists() else BASE / t
            targets = [l.strip() for l in p.read_text(encoding="utf-8").splitlines() if l.strip().startswith("http")]
        else:
            targets = [t]
    if args.batch or any("goods.php" in t and "goods_view" not in t for t in targets):
        items = []
        for t in targets:
            items += list_products(fetch(t))
        print(f"상품 {len(items)}개를 만듭니다.")
        vers = [v.strip() for v in (args.only or "공간,하루,일시불,기능").split(",")]
        args.only = None
        build_many(items, args, vers, mode="all" if args.all_versions else "rotate")
        return
    for t in targets:
        build(t, args)


if __name__ == "__main__":
    main()
