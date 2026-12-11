"""공고 → '무엇을, 누구에게' 핵심 한 줄.

예) "최대 1억원 / 예비창업자 · 창업 3년 이내"
    "무료 사무공간 / 서울 · 창업 7년 이내"
지금은 규칙(정규식) 기반. 나중에 Claude API 요약으로 바꾸면 더 정확해짐.
"""
import re

from app.models import Notice

# ── 1) 무엇을: 금액 ─────────────────────────────────────────────
# "월 최대 50만원", "최대 1억 원", "기업당 최대 10백만원", "2천만 원 이내"
MONEY = re.compile(r"(?:(?:월|연|기업당|개소당|팀당|1인당|(?<![가-힣])인당|최대|총상금|총)\s*)+[\d,.]+\s*(?:억|천만|백만|만)?\s*원"
                   r"|[\d,.]+\s*(?:억|천만|백만|만)\s*원(?=\s*(?:이내|한도|까지|지원))")
PERIOD = re.compile(r"\d+\s*개월")
# 금액 바로 앞에 이런 말이 있으면 '받는 돈'이 아니라 '내는 돈'이거나 자격 조건
NOT_BENEFIT = re.compile(r"사용료|관리비|참가비|등록비|자부담|본인부담|부담금|입주비|매출|수출액|자본금|보증금 납부")


def _won(s: str) -> str:
    """'10백만원' → '1,000만원', '500백만원' → '5억원', 띄어쓰기 정리."""
    s = re.sub(r"\s+", " ", s).strip()

    def conv(m):
        man = int(m.group(1).replace(",", "")) * 100          # 백만 → 만 단위
        if man >= 10000 and man % 10000 == 0:
            return f"{man // 10000}억원"
        return f"{man:,}만원"
    s = re.sub(r"([\d,]+)\s*백만\s*원", conv, s)
    return re.sub(r"(\d)\s+(억|천만|만)", r"\1\2", s).replace(" 원", "원")


def money_phrase(text: str) -> str:
    text = text or ""
    for m in MONEY.finditer(text):
        if NOT_BENEFIT.search(text[max(0, m.start() - 60): m.start()]):
            continue
        out = _won(m.group())
        p = PERIOD.search(text[m.end(): m.end() + 25])
        if p and out.startswith("월"):                         # 월 단위 금액일 때만 기간을 붙임
            out += f" × {re.sub(r'[^0-9]', '', p.group())}개월"
        return out
    return ""


# ── 1-2) 무엇을: 금액이 없을 때 지원 종류 ────────────────────────
KINDS = [
    (r"사무공간|사무실|입주공간|공유오피스|보육공간|창업공간|입주기업|입주 모집|입주모집", "사무공간"),
    (r"매장|입점", "매장 입점 기회"),
    (r"법률\s*상담|변호사", "법률 상담"),
    (r"투자\s*상담|투자\s*유치|직접투자|IR", "투자 연계"),
    (r"전시회|박람회|부스|한국관|공동관|팝업", "전시·판로 지원"),
    (r"컨설팅|자문|멘토링|오피스아워", "1:1 컨설팅"),
    (r"특허|지식재산|상표", "특허 지원"),
    (r"보도자료|홍보|마케팅", "홍보 지원"),
    (r"비자", "비자 추천"),
    (r"채용\s*매칭|인재\s*DB", "채용 매칭"),
    (r"교육|특강|강연|아카데미|세미나", "교육"),
    (r"네트워킹|밋업|포럼|데모데이|피칭|경진대회", "네트워킹·발표 기회"),
]


def kind_phrase(n: Notice) -> str:
    text = " ".join([n.title, n.summary])
    free = re.search(r"무료|무상|전액\s*지원|비용\s*없음", text)
    for pat, label in [k for part in (n.title, n.summary) for k in KINDS if re.search(k[0], part)][:1]:
        if True:
            return ("무료 " + label) if free and label in ("사무공간", "법률 상담", "교육", "1:1 컨설팅") else label
    return ""


# ── 2) 누구에게: 핵심 자격만 뽑아서 짧게 ─────────────────────────
def target_tokens(n: Notice) -> list:
    t = " ".join([n.target, n.title])
    toks = []
    if n.region and n.region != "전국" and "," not in n.region:
        toks.append(n.region)                                   # 지역 한정 공고
    if re.search(r"예비\s*창업|예비\)?\s*창업", t):
        toks.append("예비창업자")
    m = re.search(r"(?:창업|업력|설립|개시한 지)\s*(?:후\s*)?(\d{1,2})\s*년\s*(이내|미만|이하)", t)
    if m:
        toks.append(f"창업 {m.group(1)}년 {'이내' if m.group(2) != '미만' else '미만'}")
    if re.search(r"청년|만\s*(?:19|18)\s*세?\s*[~∼-]\s*(?:만\s*)?3\d\s*세", t):
        toks.append("청년")
    if re.search(r"여성", t):
        toks.append("여성")
    if re.search(r"대학\(?원?\)?생|학생\s*창업", t):
        toks.append("대학생")
    if re.search(r"재창업|재도전", t):
        toks.append("재창업자")
    if re.search(r"1인\s*창조기업", t):
        toks.append("1인 창조기업")
    return toks[:3]


JUNK_START = re.compile(r"^[\s\-–·•*□■○●◆◇☆★✓✔▶▷※>①-⑩]+|^\d{1,2}[.)]\s+|^\[[^\]]*\]\s*|^(?:모집|신청|지원)?\s*대상\s*[:：]?\s*"
                        r"|^공고(?:\s*마감)?일\s*(?:현재|기준)\s*|^다음 요건을 충족하는\s*")


def clean_clause(target: str, limit=24) -> str:
    t = re.sub(r"\([^)]*\)|「[^」]*」|\*", "", target or "")
    for _ in range(3):
        t = JUNK_START.sub("", t).strip()
    t = re.split(r"[,;\n※✓✔]|\s-\s", t)[0].strip()
    if len(t) > limit:
        cut = re.split(r"\s및\s|\s또는\s", t)[0].strip()
        t = cut if 6 <= len(cut) <= limit else t[: limit - 1] + "…"
    if len(t) < 4 or not re.search(r"[가-힣]", t) or re.search(r"제\d+조|법」|이런 |포스터", t):
        return ""                                               # 의미 없는 조각은 버림
    return t


def short_target(n_or_text, limit=24) -> str:
    if isinstance(n_or_text, Notice):
        toks = target_tokens(n_or_text)
        if len(toks) >= 2 or (toks and toks[0] not in (n_or_text.region,)):
            return " · ".join(toks)
        clause = clean_clause(n_or_text.target, limit)
        return " · ".join(toks + [clause]) if clause else " · ".join(toks)
    return clean_clause(n_or_text, limit)


def short_summary(text: str, limit=30) -> str:
    s = re.split(r"[.,]", text or "")[0].strip()
    return s if len(s) <= limit else s[: limit - 1] + "…"


def build(n: Notice) -> str:
    benefit = money_phrase(n.summary) or money_phrase(n.title) or kind_phrase(n)
    target = short_target(n)
    parts = [p for p in (benefit, target) if p]
    return " / ".join(parts) if parts else n.org
