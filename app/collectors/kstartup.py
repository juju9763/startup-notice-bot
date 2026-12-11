import re
from datetime import date
from app import config
from app.models import Notice, parse_date, clean_text
from .base import Collector, pick, find_items


class KStartupCollector(Collector):
    """K-Startup 사업공고 (공공데이터포털: 창업진흥원_K-Startup 조회서비스)."""

    name = "K-Startup"
    URL = "https://apis.data.go.kr/B552735/kisedKstartupService02/getAnnouncementInformation02"

    def is_configured(self):
        return bool(config.DATA_GO_KR_KEY)

    def fetch(self):
        data = self.get_json(self.URL, {
            "serviceKey": config.DATA_GO_KR_KEY,
            "page": 1,
            "perPage": 300,
            "returnType": "json",
            "cond[rcrt_prgs_yn::EQ]": "Y",   # 모집 진행중인 공고만
        })
        notices = []
        for it in find_items(data):
            title = clean_text(pick(it, "biz_pbanc_nm", "intg_pbanc_biz_nm"))
            if NOT_FOR_FOUNDERS.search(title) or not re.search(r"[가-힣]", title):
                continue                     # 창업자가 아니라 운영기관을 뽑는 공고
            end = parse_date(pick(it, "pbanc_rcpt_end_dt"))
            if end and end < date.today():
                continue
            support = re.sub(r"^지원내용\s*", "", clean_text(pick(it, "support_ctnt")))
            notices.append(Notice(
                source=self.name,
                source_id=str(pick(it, "pbanc_sn", "id")),
                title=title,
                org=clean_text(pick(it, "pbanc_ntrp_nm", "sprv_inst")),
                category=clean_text(pick(it, "supt_biz_clsfc")),
                target=clean_text(pick(it, "aply_trgt_ctnt", "aply_trgt")),
                region=clean_text(pick(it, "supt_regin")),
                summary=support or clean_text(pick(it, "pbanc_ctnt")),
                start_date=parse_date(pick(it, "pbanc_rcpt_bgng_dt")),
                end_date=end,
                url=pick(it, "detl_pg_url", "biz_gdnc_url"),
            ))
        return notices


NOT_FOR_FOUNDERS = re.compile(r"주관기관|운영기관|전문기관|수행기관|위탁기관|협약기관|운영사|채용|결과")
