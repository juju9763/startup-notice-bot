import html
import re
from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from typing import Optional


@dataclass
class Notice:
    """여러 출처의 공고를 하나의 형태로 맞춘 것."""

    source: str              # 출처 이름 (예: K-Startup)
    source_id: str           # 출처 안에서의 공고 번호
    title: str
    org: str = ""            # 주관/담당 기관
    category: str = ""       # 사업 분류 (사업화, 멘토링, 시설·공간 ...)
    target: str = ""         # 지원 대상
    region: str = ""         # 지원 지역
    summary: str = ""        # 지원 내용 요약
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    url: str = ""
    hashtags: list = field(default_factory=list)

    @property
    def key(self) -> str:
        """중복 제거용 키: 출처가 달라도 같은 공고면 같은 키가 나오도록 제목을 정규화."""
        t = re.sub(r"\[[^\]]*\]|\([^)]*\)", "", self.title)   # [기관명], (재공고) 등 제거
        t = re.sub(r"[^0-9A-Za-z가-힣]", "", t)
        return t.lower()

    @property
    def family(self) -> str:
        """같은 사업을 여러 지역에서 따로 공고할 때(예: 시·군별 청년어촌정착지원) 하나로 묶기 위한 키."""
        t = re.sub(r"\[[^\]]*\]|\([^)]*\)|「|」|『|』", " ", self.title)
        t = re.sub(r"20\d{2}\s*년?\s*도?", " ", t)
        t = re.sub(r"(^|\s)\S+(특별시|광역시|특별자치시|특별자치도|도|시|군|구)(?=\s)", " ", t)  # 지역명 제거
        t = re.sub(r"재공고|공고|신청|접수|모집|사업|대상자|참여자|지원|안내|추가|수정|정정|계획|희망|공모|실시", "", t)
        return re.sub(r"자$", "", re.sub(r"[^0-9A-Za-z가-힣]", "", t))

    @property
    def place(self) -> str:
        """제목 앞의 지역 표시. 예) '[부산] 사하구 …' → '부산 사하구'"""
        m = re.match(r"\s*\[([^\]]+)\]\s*(\S+(?:시|군|구))?", self.title)
        if not m:
            return self.region
        return " ".join(p for p in m.groups() if p)

    def d_day(self, today: Optional[date] = None) -> Optional[int]:
        if not self.end_date:
            return None
        return (self.end_date - (today or date.today())).days

    others: list = field(default_factory=list, repr=False)   # 같은 사업을 공고한 다른 지역 (저장 안 함)

    def to_dict(self):
        d = asdict(self)
        d.pop("others", None)
        d["start_date"] = self.start_date.isoformat() if self.start_date else None
        d["end_date"] = self.end_date.isoformat() if self.end_date else None
        return d

    @classmethod
    def from_dict(cls, d):
        d = dict(d)
        d["start_date"] = parse_date(d.get("start_date"))
        d["end_date"] = parse_date(d.get("end_date"))
        return cls(**d)


def parse_date(v) -> Optional[date]:
    """'20250131', '2025-01-31', '2025.01.31' 등 여러 형식을 날짜로 변환."""
    if not v:
        return None
    if isinstance(v, date):
        return v
    digits = re.sub(r"\D", "", str(v))[:8]
    if len(digits) != 8:
        return None
    try:
        return datetime.strptime(digits, "%Y%m%d").date()
    except ValueError:
        return None


def clean_text(v) -> str:
    """HTML 태그·공백 정리."""
    if not v:
        return ""
    s = re.sub(r"<[^>]+>", " ", str(v))
    s = html.unescape(s).replace("\xa0", " ")       # &middot; &nbsp; 등 → 실제 문자
    return re.sub(r"\s+", " ", s).strip()


_FULL = r"(20\d{2})\s*[년.\-/]\s*(\d{1,2})\s*[월.\-/]\s*(\d{1,2})\s*일?"
_TAIL = r"(?:(20\d{2})\s*[년.\-/]\s*)?(?:(\d{1,2})\s*[월.\-/]\s*)?(\d{1,2})\s*일?"
_PERIOD = re.compile(_FULL + r"[^~∼\n]{0,25}[~∼]\s*" + _TAIL)


def extract_period(text: str):
    """공고 본문에서 접수기간 찾기. 예) '2026년 12월 2일(수) ~ 23일(수)' → (12/2, 12/23).

    '접수/신청 기간' 근처에 있는 기간을 우선으로 하고, 없으면 본문의 첫 기간."""
    if not text:
        return None, None
    near = re.search(r"(접수|신청)[^□\n]{0,40}", text)
    candidates = []
    if near:
        candidates.append(text[near.start(): near.start() + 200])
    candidates.append(text)
    for chunk in candidates:
        m = _PERIOD.search(chunk)
        if not m:
            continue
        y1, m1, d1, y2, m2, d2 = m.groups()
        try:
            start = date(int(y1), int(m1), int(d1))
            end = date(int(y2 or y1), int(m2 or m1), int(d2))
        except ValueError:
            continue
        if end < start:                               # 12월 ~ 1월처럼 해를 넘기는 경우
            end = date(end.year + 1, end.month, end.day)
        return start, end
    return None, None


def merge_families(notices):
    """같은 사업(family)끼리 하나로 묶음. 대표 공고 1건 + 나머지는 대표.others 에 넣음.
    대표는 마감이 가장 늦은 것(가장 오래 신청 가능한 것)."""
    groups = {}
    for n in notices:
        groups.setdefault(n.family or n.key, []).append(n)
    out = []
    for items in groups.values():
        items.sort(key=lambda n: n.end_date or date.max, reverse=True)
        head = items[0]
        head.others = items[1:]
        out.append(head)
    return out


def display_title(n: Notice) -> str:
    """여러 지역에서 같은 사업을 공고하면 '[19개 지역] 청년어촌정착지원 사업…' 처럼 보여줌."""
    if not n.others:
        return n.title
    t = re.sub(r"^\s*\[[^\]]*\]\s*(\S+(?:시|군|구)\s+)?", "", n.title)
    return f"[{len(n.others) + 1}개 지역] {t}"


def places_text(n: Notice, show=3) -> str:
    """'부산 사하구, 경기 안산시, 경남 사천시 외 16곳'"""
    ps = [x.place for x in [n] + list(n.others) if x.place]
    if len(ps) <= show:
        return ", ".join(ps)
    return ", ".join(ps[:show]) + f" 외 {len(ps) - show}곳"
