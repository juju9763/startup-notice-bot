import re
from datetime import date

from app import config
from app.models import Notice, parse_date, clean_text, extract_period
from .base import Collector, pick, find_items

# 중기부 공고에는 기관 대상(주관기관 모집), 포상, 계획 변경 같은 창업자와 무관한 글이 많아서 걸러냄
EXCLUDE = re.compile(r"주관기관|운영기관|수탁기관|전담기관|포상|유공|변경|수정|정정|취소|결과|선정|"
                     r"지정기간|수요조사|시행계획|융자계획|후보과제")
INCLUDE = re.compile(r"모집|참여기업|창업기업|신청|접수|지원사업")


class MssCollector(Collector):
    """중소벤처기업부 사업공고 (공공데이터포털, XML 응답)."""

    name = "중소벤처기업부"
    URL = "https://apis.data.go.kr/1421000/mssBizService_v2/getbizList_v2"

    def is_configured(self):
        return bool(config.DATA_GO_KR_KEY)

    def fetch(self):
        data = self.get_json(self.URL, {
            "serviceKey": config.DATA_GO_KR_KEY,
            "pageNo": 1,
            "numOfRows": 100,
        })
        notices = []
        for it in find_items(data):
            title = clean_text(pick(it, "title"))
            if not title or EXCLUDE.search(title) or not INCLUDE.search(title):
                continue
            body = clean_text(pick(it, "dataContents"))
            start = parse_date(pick(it, "applicationStartDate"))
            end = parse_date(pick(it, "applicationEndDate"))
            if not end:                               # 날짜 칸이 비어 있으면 본문에서 찾기
                s2, e2 = extract_period(body)
                start, end = start or s2, e2
            if not end or end < date.today():         # 마감일을 모르거나 이미 마감된 공고는 제외
                continue
            dept = clean_text(pick(it, "writerPosition"))
            notices.append(Notice(
                source=self.name,
                source_id=str(pick(it, "itemId")),
                title=title,
                org=f"중소벤처기업부 {dept}".strip(),
                summary=body[:400],
                start_date=start,
                end_date=end,
                url=pick(it, "viewUrl"),
            ))
        return notices
