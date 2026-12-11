"""공고 1건 → 인스타 카드뉴스 이미지 3장 (1080x1350, 4:5 세로형)."""
from datetime import date
from pathlib import Path
import os
from typing import List

from PIL import Image, ImageDraw, ImageFont

from app import config
from app.models import Notice, display_title, places_text

W, H = 1080, 1350
PAD = 90

# 색상
NAVY = (20, 33, 61)
NAVY_SOFT = (44, 62, 102)
YELLOW = (255, 201, 60)
RED = (235, 87, 87)
BG = (247, 245, 240)
BAR = YELLOW
INK = (28, 28, 30)
GRAY = (120, 120, 128)
LINE = (222, 218, 210)
WHITE = (255, 255, 255)

THEMES = {
    "A_네이비옐로": dict(NAVY=(20, 33, 61), NAVY_SOFT=(44, 62, 102), YELLOW=(255, 201, 60), BG=(247, 245, 240), BAR=(255, 201, 60)),
    "B_블루화이트": dict(NAVY=(37, 84, 220), NAVY_SOFT=(72, 116, 240), YELLOW=(255, 255, 255), BG=(244, 247, 253), BAR=(37, 84, 220)),
    "C_그린라임": dict(NAVY=(16, 72, 58), NAVY_SOFT=(36, 102, 84), YELLOW=(190, 235, 80), BG=(245, 248, 243), BAR=(120, 190, 40)),
}


def set_theme(name):
    globals().update(THEMES[name])


# 공고 종류 → 그룹 → 색. (그룹 이름, 테마, 판단 키워드) — 위에서부터 먼저 맞는 것.
GROUPS = [
    ("자금 지원", "B_블루화이트", ["사업화", "자금", "융자", "금융", "R&D", "기술개발", "바우처",
                                "보조금", "투자", "패키지", "지원금", "펀드"]),
    ("성장 지원", "C_그린라임", ["멘토링", "컨설팅", "교육", "보육", "입주", "공간", "시설", "액셀러",
                              "육성", "아카데미", "캠프", "코칭", "사관학교"]),
    ("기회·네트워크", "A_네이비옐로", ["판로", "해외", "수출", "글로벌", "행사", "경진", "대회", "공모",
                                   "네트워크", "박람회", "전시", "인력", "채용", "IR", "데모데이"]),
]
DEFAULT_GROUP = GROUPS[2]


def classify(n: Notice):
    """분류(category) → 제목 → 내용 순서로 키워드를 찾아 그룹 결정."""
    for text in (n.category, n.title, n.summary):
        for g in GROUPS:
            if any(kw in (text or "") for kw in g[2]):
                return g
    return DEFAULT_GROUP


_WEIGHT = {"regular": 0, "medium": 2, "semibold": 4, "bold": 6}


_NOTO = {"regular": "Regular", "medium": "Medium", "semibold": "Bold", "bold": "Bold"}


def font(size, weight="regular"):
    if "NotoSansCJK" in config.FONT_PATH:           # 리눅스(GitHub Actions): 굵기별 파일, 한국어는 index 1
        path = config.FONT_PATH.replace("Regular", _NOTO[weight])
        if not os.path.exists(path):
            path = config.FONT_PATH.replace("Regular", "Bold" if weight in ("semibold", "bold") else "Regular")
        return ImageFont.truetype(path, size, index=1)
    return ImageFont.truetype(config.FONT_PATH, size, index=_WEIGHT[weight])


def wrap(draw, text, fnt, max_w) -> List[str]:
    """픽셀 너비에 맞춰 줄바꿈 (한글은 단어 단위 → 그래도 길면 글자 단위)."""
    lines, cur = [], ""
    for word in text.split(" "):
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=fnt) <= max_w:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = ""
        for ch in word:                       # 단어 하나가 한 줄보다 긴 경우
            if draw.textlength(cur + ch, font=fnt) > max_w:
                lines.append(cur)
                cur = ""
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def draw_block(draw, xy, text, fnt, fill, max_w, line_gap=1.45, max_lines=None):
    """여러 줄 텍스트를 그리고, 끝난 y 좌표를 돌려줌. max_lines 넘으면 … 처리."""
    x, y = xy
    lines = wrap(draw, text, fnt, max_w)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and draw.textlength(last + "…", font=fnt) > max_w:
            last = last[:-1]
        lines[-1] = last + "…"
    step = int(fnt.size * line_gap)
    for ln in lines:
        draw.text((x, y), ln, font=fnt, fill=fill)
        y += step
    return y


def pill(draw, xy, text, fnt, bg, fg, pad_x=26, pad_y=12):
    x, y = xy
    w = draw.textlength(text, font=fnt)
    h = fnt.size
    draw.rounded_rectangle((x, y, x + w + pad_x * 2, y + h + pad_y * 2), radius=(h + pad_y * 2) // 2, fill=bg)
    draw.text((x + pad_x, y + pad_y - 2), text, font=fnt, fill=fg)
    return x + w + pad_x * 2


def fmt(d: date) -> str:
    if not d:
        return "별도 안내"
    wd = "월화수목금토일"[d.weekday()]
    return f"{d.year}.{d.month:02d}.{d.day:02d}({wd})"


def dday_label(n: Notice) -> str:
    d = n.d_day()
    if d is None:
        return "상시"
    if d < 0:
        return "마감"
    return "D-DAY" if d == 0 else f"D-{d}"


def footer(draw, page, total, dark=False):
    color = (170, 180, 200) if dark else GRAY
    draw.text((PAD, H - PAD - 10), config.BRAND_HANDLE, font=font(30, "medium"), fill=color)
    t = f"{page} / {total}"
    f = font(30, "medium")
    draw.text((W - PAD - draw.textlength(t, font=f), H - PAD - 10), t, font=f, fill=color)


# ───────── 카드 1: 표지 ─────────
def card_cover(n: Notice, total) -> Image.Image:
    img = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(img)

    d.text((PAD, PAD), config.BRAND_NAME, font=font(36, "bold"), fill=YELLOW)

    # D-day 배지 (오른쪽 위)
    label = dday_label(n)
    f = font(46, "bold")
    bw = d.textlength(label, font=f) + 60
    urgent = n.d_day() is not None and 0 <= n.d_day() <= 7
    d.rounded_rectangle((W - PAD - bw, PAD - 14, W - PAD, PAD + 62), radius=38, fill=RED if urgent else YELLOW)
    d.text((W - PAD - bw + 30, PAD - 4), label, font=f, fill=WHITE if urgent else NAVY)

    y = 330
    x = pill(d, (PAD, y), classify(n)[0], font(32, "bold"), YELLOW, NAVY)
    if n.category and n.category != classify(n)[0]:
        pill(d, (x + 14, y), n.category, font(32, "semibold"), NAVY_SOFT, WHITE)
    y += 100

    y = draw_block(d, (PAD, y), display_title(n), font(76, "bold"), WHITE, W - PAD * 2, line_gap=1.3, max_lines=5)

    y += 30
    sub = places_text(n) if n.others else n.org
    if sub:
        d.text((PAD, y), sub, font=font(38, "medium"), fill=(190, 200, 220))

    # 하단 접수기간 박스
    box_top = H - 330
    d.rounded_rectangle((PAD, box_top, W - PAD, box_top + 160), radius=24, fill=NAVY_SOFT)
    d.text((PAD + 40, box_top + 30), "접수 마감", font=font(30, "medium"), fill=(170, 180, 200))
    d.text((PAD + 40, box_top + 78), fmt(n.end_date), font=font(46, "bold"), fill=WHITE)

    footer(d, 1, total, dark=True)
    return img


# ───────── 카드 2: 지원 대상 / 내용 ─────────
def card_detail(n: Notice, total) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((PAD, PAD), "한눈에 보기", font=font(56, "bold"), fill=INK)
    d.rectangle((PAD, PAD + 90, PAD + 80, PAD + 98), fill=BAR)

    y = PAD + 160
    rows = [
        ("지원 대상", n.target or "공고문 참조"),
        ("지원 지역", n.region or "전국"),
        ("지원 내용", n.summary or "공고문 참조"),
    ]
    label_f, body_f = font(34, "bold"), font(38, "regular")
    for i, (label, body) in enumerate(rows):
        d.text((PAD, y), label, font=label_f, fill=NAVY)
        y += 62
        lines = 8 if label == "지원 내용" else 3
        y = draw_block(d, (PAD, y), body, body_f, INK, W - PAD * 2, max_lines=lines)
        y += 30
        if i < len(rows) - 1:
            d.line((PAD, y, W - PAD, y), fill=LINE, width=2)
            y += 40

    footer(d, 2, total)
    return img


# ───────── 카드 3: 신청 방법 ─────────
def card_apply(n: Notice, total) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((PAD, PAD), "신청 방법", font=font(56, "bold"), fill=INK)
    d.rectangle((PAD, PAD + 90, PAD + 80, PAD + 98), fill=BAR)

    y = PAD + 170
    items = [
        ("접수 기간", f"{fmt(n.start_date)} ~ {fmt(n.end_date)}"),
        ("모집 지역", places_text(n, show=8)) if n.others else ("주관 기관", n.org or "-"),
        ("신청 방법", "공고 원문에서 신청서 양식과 제출 방법을 꼭 확인하세요."),
        ("출처", n.source),
    ]
    for label, body in items:
        d.text((PAD, y), label, font=font(32, "bold"), fill=GRAY)
        y = draw_block(d, (PAD, y + 54), body, font(40, "semibold"), INK, W - PAD * 2, max_lines=3) + 40

    # 하단 안내 박스
    box_top = H - 380
    d.rounded_rectangle((PAD, box_top, W - PAD, box_top + 210), radius=24, fill=NAVY)
    d.text((PAD + 44, box_top + 40), "원문 링크는 캡션에 있어요", font=font(40, "bold"), fill=WHITE)
    d.text((PAD + 44, box_top + 110), "저장해두고 마감 놓치지 마세요!", font=font(34, "medium"), fill=YELLOW)

    footer(d, 3, total)
    return img


def render(n: Notice, out_dir: Path) -> List[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    set_theme(classify(n)[1])          # 공고 종류에 맞는 색으로
    makers = [card_cover, card_detail, card_apply]
    paths = []
    for i, make in enumerate(makers, 1):
        p = out_dir / f"{i}.jpg"
        make(n, len(makers)).save(p, "JPEG", quality=92)
        paths.append(p)
    return paths
