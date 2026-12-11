import re
from datetime import date

from app import config
from app.models import Notice, parse_date, clean_text
from .base import Collector, find_items
from .web import FOUNDER_HINT, NOT_FOUNDER

SE_HINT = re.compile(FOUNDER_HINT.pattern + r"|상주|성장지원센터|멤버십|사회적기업가|소셜벤처")


class SeisCollector(Collector):
    """한국사회적기업진흥원 지원사업 공고 (공공데이터포털 B552745/pmPbancService). 사회적기업·사회적경제 창업 중심."""

    name = "사회적기업진흥원"
    URL = "https://apis.data.go.kr/B552745/pmPbancService/pmPbancList"

    def is_configured(self):
        return bool(config.DATA_GO_KR_KEY)

    def fetch(self):
        notices = []
        for page in (1, 2):                                    # 최신순 200건이면 접수중 공고를 충분히 포함
            data = self.get_json(self.URL, {"serviceKey": config.DATA_GO_KR_KEY, "pageNo": page,
                                            "numOfRows": 100, "type": "json"})
            for it in find_items(data):
                title = clean_text(it.get("pbancNm"))
                end = parse_date(it.get("pbancEndYmd"))
                if not end or end < date.today():
                    continue
                if not SE_HINT.search(title + " " + str(it.get("bizClsfCdNm") or "")) or NOT_FOUNDER.search(title):
                    continue
                body = clean_text(re.sub(r"<[^>]+>", " ", str(it.get("content") or "")))
                m = re.search(r"모집\s*대상\s*(.{5,80}?)(?:\s*■|\s*\d\.|$)", body)
                notices.append(Notice(
                    source=self.name,
                    source_id=str(it.get("pbancKey")),
                    title=title,
                    org=clean_text(it.get("sprvsnInstNm") or it.get("excnInstNm") or "한국사회적기업진흥원"),
                    category="사회적기업·사회적경제",
                    target="",                                          # 본문 대상 문구는 형식이 제각각이라 사용 안 함
                    region=clean_text(it.get("sprtRgnNm")) or "전국",
                    summary="",
                    start_date=parse_date(it.get("pbancBgngYmd")),
                    end_date=end,
                    url=it.get("aplyUrlAddr") or "",
                ))
        return notices
