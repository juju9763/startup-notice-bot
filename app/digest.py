import re
"""'오늘의 알짜 창업공고' 모음 게시물.

- 이미지: 한 장에 최대 6건, 그룹(자금/성장/기회)별로 묶어서 목록 형태
- 텍스트: 단톡방·스토리에 붙여넣을 수 있는 버전
"""
from datetime import date
from pathlib import Path
from typing import List

from PIL import Image, ImageDraw

from app import config, headline
from app.cardnews import (THEMES, GROUPS, classify, font, wrap, dday_label,
                          W, H, PAD, INK, GRAY, LINE, RED, WHITE)
from app.models import Notice, display_title

PER_PAGE = 5          # 한 장에 5건, 최대 2장(10건)
MAX_ITEMS = 10

# 창업자가 찾는 기준으로 묶기 (위에서부터 먼저 맞는 그룹). 제목에서 먼저 찾고, 없으면 분류·내용에서 찾음
DIGEST_GROUPS = [
    ("투자·액셀러레이팅", "A_네이비옐로", ["투자", "액셀러레이", "액셀러", "배치", "데모데이", "IR", "펀드", "VC"]),
    ("인건비·인력", "C_그린라임", ["인건비", "인력", "인턴", "채용", "파견", "고용", "연구원"]),
    ("입주공간", "C_그린라임", ["입주", "사무공간", "사무실", "오피스", "창업공간", "공유오피스", "임대"]),
    ("자금·사업화", "B_블루화이트", ["사업화", "자금", "융자", "바우처", "R&D", "기술개발", "패키지", "지원금", "보조금", "창업자금"]),
    ("교육·네트워크", "A_네이비옐로", []),
]


def digest_group(n):
    for text in (n.title, n.category):               # 내용(summary)은 잡음이 많아 제외
        for g in DIGEST_GROUPS:
            if any(kw in (text or "") for kw in g[2]):
                return g
    return DIGEST_GROUPS[-1]
HEADER = (20, 33, 61)
HEADER_ACCENT = (255, 201, 60)
PAGE_BG = (250, 249, 246)


def _group_color(g):
    return THEMES[g[1]]["NAVY"]


def _sorted(notices: List[Notice]) -> List[Notice]:
    """최대 8건을 그룹 → 마감 순으로 정렬."""
    order = [g[0] for g in DIGEST_GROUPS]
    notices = list(notices)[:MAX_ITEMS]               # 이미 중요도 순으로 들어옴
    return sorted(notices, key=lambda n: (order.index(digest_group(n)[0]), n.end_date or date.max))


def short_title(n):
    """목록용 짧은 제목: 연도·'공고' 같은 군더더기 제거."""
    t = display_title(n)
    t = re.sub(r"20\d{2}\s*년도?\s*|\(\s*20\d{2}\s*\)", "", t)
    t = re.sub(r"\s*(모집|신청|접수)?\s*(재)?공고\s*$", r" \1", t).strip()
    return re.sub(r"\s+", " ", t)


def _fit(d, text, fnt, max_w):
    lines = wrap(d, text, fnt, max_w)
    if len(lines) == 1:
        return lines[0]
    s = lines[0]
    while d.textlength(s + "…", font=fnt) > max_w:
        s = s[:-1]
    return s + "…"


def _page(notices: List[Notice], page, total, today) -> Image.Image:
    img = Image.new("RGB", (W, H), PAGE_BG)
    d = ImageDraw.Draw(img)

    # 상단 헤더
    d.rectangle((0, 0, W, 250), fill=HEADER)
    wd = "월화수목금토일"[today.weekday()]
    d.text((PAD, 62), f"{today.month}.{today.day:02d}({wd})", font=font(34, "semibold"), fill=HEADER_ACCENT)
    d.text((PAD, 112), "오늘의 알짜 창업공고", font=font(64, "bold"), fill=WHITE)
    if total > 1:
        t = f"{page}/{total}"
        d.text((W - PAD - d.textlength(t, font=font(32, "medium")), 70), t, font=font(32, "medium"), fill=(170, 180, 200))

    y = 300
    current = None
    title_f, sub_f, badge_f = font(36, "bold"), font(30, "regular"), font(26, "bold")
    for n in notices:
        g = digest_group(n)
        color = _group_color(g)
        if g[0] != current:                         # 그룹 제목
            current = g[0]
            d.rounded_rectangle((PAD, y, PAD + 14, y + 34), radius=4, fill=color)
            d.text((PAD + 30, y - 2), g[0], font=font(32, "bold"), fill=color)
            y += 62

        # D-day 배지
        label = dday_label(n)
        urgent = n.d_day() is not None and 0 <= n.d_day() <= 7
        bw = d.textlength(label, font=badge_f) + 28
        d.rounded_rectangle((PAD, y + 4, PAD + bw, y + 46), radius=21, fill=RED if urgent else color)
        d.text((PAD + 14, y + 10), label, font=badge_f, fill=WHITE)

        x = PAD + 128
        max_w = W - PAD - x
        d.text((x, y), _fit(d, short_title(n), title_f, max_w), font=title_f, fill=INK)
        d.text((x, y + 54), _fit(d, headline.build(n), sub_f, max_w), font=sub_f, fill=GRAY)
        y += 118
        d.line((x, y - 18, W - PAD, y - 18), fill=LINE, width=2)

    # 하단
    d.text((PAD, H - PAD - 10), config.BRAND_HANDLE, font=font(30, "medium"), fill=GRAY)
    tip = "각 공고 상세는 피드에서 확인하세요"
    d.text((W - PAD - d.textlength(tip, font=font(28, "medium")), H - PAD - 8), tip, font=font(28, "medium"), fill=GRAY)
    return img


def render(notices: List[Notice], out_dir: Path, today=None) -> List[Path]:
    today = today or date.today()
    items = _sorted(notices)
    pages = [items[i:i + PER_PAGE] for i in range(0, len(items), PER_PAGE)]
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, chunk in enumerate(pages, 1):
        p = out_dir / f"digest_{i}.jpg"
        _page(chunk, i, len(pages), today).save(p, "JPEG", quality=92)
        paths.append(p)
    return paths


def text(notices: List[Notice], today=None) -> str:
    """단톡방·스토리용 텍스트."""
    today = today or date.today()
    wd = "월화수목금토일"[today.weekday()]
    lines = [f"📌 {today.month}/{today.day}({wd}) 오늘의 알짜 창업공고", ""]
    current = None
    for n in _sorted(notices):
        g = digest_group(n)
        if g[0] != current:
            current = g[0]
            lines.append(f"<{g[0]}>")
        lines.append(f"[{dday_label(n)}] {headline.build(n)} / {display_title(n)}")
        if n.url:
            lines.append(n.url)
        lines.append("")
    lines.append(f"매일 새 창업 공고 → 인스타 {config.BRAND_HANDLE}")
    return "\n".join(lines)


def caption(notices: List[Notice], today=None) -> str:
    body = text(notices, today)
    tags = "#창업 #창업지원사업 #정부지원사업 #예비창업자 #오늘의공고"
    return (body + "\n\n" + tags)[:2200]
