import re
from app import config
from app.models import Notice, parse_date, clean_text
from .base import Collector, pick, find_items


class BizinfoCollector(Collector):
    """기업마당 지원사업 공고 API (bizinfo.go.kr 자체 발급 키)."""

    name = "기업마당"
    URL = "https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do"

    def is_configured(self):
        return bool(config.BIZINFO_KEY)

    def fetch(self):
        data = self.get_json(self.URL, {
            "crtfcKey": config.BIZINFO_KEY,
            "dataType": "json",
            "searchCnt": 0,          # 0 = 접수 중인 공고 전체 (모든 분야)
        })
        notices = []
        for it in find_items(data):
            if not is_relevant(it):
                continue
            # 접수기간은 "20250101 ~ 20250131" 같은 문자열로 옴
            period = str(pick(it, "reqstBeginEndDe"))
            start, _, end = period.partition("~")
            tags = [t.strip() for t in str(pick(it, "hashTags", "hashtags")).split(",") if t.strip()]
            url = pick(it, "pblancUrl")
            if url and url.startswith("/"):
                url = "https://www.bizinfo.go.kr" + url
            # 사업개요는 "개요 ☞ 지원대상 ☞ 지원내용" 순서로 적혀 있음
            parts = [p.strip() for p in clean_text(pick(it, "bsnsSumryCn")).split("☞")]
            _overview = parts[0]
            _target = re.split(r"\s-\s|※", parts[1])[0].strip() if len(parts) > 1 else ""
            _support = parts[2] if len(parts) > 2 else ""
            notices.append(Notice(
                source=self.name,
                source_id=str(pick(it, "pblancId")),
                title=clean_text(pick(it, "pblancNm")),
                org=_org(it),
                category=_category(it),
                target=_target or clean_text(pick(it, "trgetNm")),
                region=_region(pick(it, "pblancNm"), tags),
                summary=_support or _overview,
                start_date=parse_date(start),
                end_date=parse_date(end),
                url=url,
                hashtags=tags,
            ))
        return notices


# ── 창업자에게 쓸모 있는 공고만 남기는 규칙 ──────────────────────────────
# '창업' 분야는 전부 포함. 그 밖의 분야(금융·기술·인력·수출·내수·경영)는
#   (대상이 창업기업·예비창업자 등) 또는 (초기 기업이 많이 쓰는 지원 종류)일 때만 포함하고,
#   행정 공고·특정 업종 전용·대기업 대상 등은 제외.
FOUNDER = re.compile(r"창업|예비창업|스타트업|벤처|업력|초기기업|신생기업")
USEFUL = re.compile(r"인건비|채용|일자리도약|연구인력|인턴|수출|해외|글로벌|바우처|지식재산|IP|특허|디자인|"
                    r"판로|입점|박람회|전시회|마케팅|홍보|광고|상세페이지|투자|IR|데모데이|액셀러|입주|"
                    r"컨설팅|멘토링|R&D|기술개발|실증|시제품|사업화|인증")
EXCLUDE = re.compile(r"변경|수정|정정|취소|결과|선정|연장|계획 공고|시행계획|융자|이차보전|특례보증|육성자금|"
                     r"경영안정자금|농업|농산|농식품|농촌|어업|수산|축산|임업|한우|딸기|육묘|관광|여행사|"
                     r"전통시장|상점가|중견기업|대기업|건강검진|협의체|수요조사|신중년|중장년|시니어|포상|표창")


def is_relevant(it) -> bool:
    cat = pick(it, "pldirSportRealmLclasCodeNm")
    if cat == "창업":
        return True
    title = clean_text(pick(it, "pblancNm"))
    if EXCLUDE.search(title):
        return False
    text = " ".join([title, clean_text(pick(it, "trgetNm")), clean_text(pick(it, "bsnsSumryCn"))[:300]])
    if FOUNDER.search(text):
        return True
    # 소상공인 전용 공고는 '창업' 언급이 있을 때만 (기술·스타트업 창업자 중심 계정)
    if pick(it, "trgetNm") == "소상공인":
        return False
    return bool(USEFUL.search(title))


def _category(it) -> str:
    """표지 칩에 쓸 세부 분류 (창업 분야는 그룹 칩만으로 충분해서 비움)."""
    cat = pick(it, "pldirSportRealmLclasCodeNm")
    return {"인력": "인건비·인력", "수출": "수출·해외", "내수": "판로·마케팅", "기술": "기술·R&D",
            "금융": "자금·보증", "경영": "경영지원"}.get(cat, "")


REGIONS = {"서울", "부산", "대구", "인천", "광주", "전남광주", "대전", "울산", "세종", "경기", "강원",
           "충북", "충남", "전북", "전남", "경북", "경남", "제주"}


def _org(it):
    """수행기관이 '기초자치단체'처럼 뭉뚱그려져 있으면 소관기관(예: 경상남도)을 씀."""
    exc = clean_text(pick(it, "excInsttNm"))
    jrsd = clean_text(pick(it, "jrsdInsttNm"))
    if not exc or "자치단체" in exc:
        return jrsd or exc
    return exc


def _region(title, tags):
    """제목의 [지역] 표시를 우선, 없으면 해시태그의 지역들 (여러 개면 모두)."""
    m = re.match(r"\s*\[([^\]]+)\]", str(title))
    if m:
        return m.group(1)
    regions = [t for t in tags if t in REGIONS]
    if not regions or len(regions) >= 5:          # 지역 태그가 여러 개면 사실상 전국 대상
        return "전국"
    return ", ".join(regions)
