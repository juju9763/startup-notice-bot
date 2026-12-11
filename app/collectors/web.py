"""API가 없는 기관 사이트의 공고 게시판 수집기.

수집 원칙 (사이트 운영자 배려):
  - robots.txt에서 금지한 사이트는 수집하지 않음 (창조경제혁신센터, 모두의 창업, 청년창업사관학교 등)
  - 하루 1번, 요청 사이 1초 이상 쉬기, 사이트당 상세페이지는 하루 최대 MAX_DETAIL건
  - 본문은 복사하지 않고 제목·기간·짧은 요약 + 원문 링크만 사용
"""
import re
import time
from datetime import date, timedelta
from typing import List, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app import store
from app.models import Notice, parse_date, clean_text, extract_period
from .base import Collector

UA = "Mozilla/5.0 (compatible; startup-notice-bot/0.1; +https://blog.naver.com/juju9763)"
BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36 "
RECRUIT = re.compile(r"모집|공고|신청|참여|참가|접수|선발|입주")
SKIP = re.compile(r"결과|선정|발표|합격|변경|취소|연기|주차|휴관|채용|임원|직원|당선|수상|휴무|점검|개인정보|용역|수행사|POOL|포상|유공자")
MAX_AGE_DAYS = 60
FOUNDER_HINT = re.compile(r"창업|스타트업|예비|벤처|입주|보육|액셀|투자|IR|데모데이|MWC|CES|전시|박람회|공동관|"
                         r"수출|해외|글로벌|바우처|시제품|사업화|기술개발|R&D|실증|오픈이노베이션|판로")
NOT_FOUNDER = re.compile(r"소상공인|사회연대|사회적경제|아이돌봄|일경험|구직|근로자|임차인|점포|전통시장|운영 파트너|"
                         r"운영기관|운영사|위탁|공모전|영상|사진|자금|융자|보증|이차보전")
MAX_DETAIL = 10


class WebCollector(Collector):
    name = "web"
    base = ""
    region = "전국"

    browser_ua = False                                     # 브라우저 형태 이름이 아니면 막는 사이트용

    def __init__(self):
        super().__init__()
        self.session.headers["User-Agent"] = (BROWSER_UA + UA) if self.browser_ua else UA

    # ── 사이트마다 구현: 목록에서 {title, url, posted, end?, category?, method?, data?} 목록 반환
    def list_items(self) -> List[dict]:
        raise NotImplementedError

    def get(self, url, method="GET", data=None) -> BeautifulSoup:
        time.sleep(1.2)                                    # 예의상 천천히
        r = self.session.request(method, url, data=data, timeout=30)
        r.raise_for_status()
        r.encoding = r.apparent_encoding if r.encoding in (None, "ISO-8859-1") else r.encoding
        return BeautifulSoup(r.text, "html.parser")

    def fetch(self) -> List[Notice]:
        known = store.known_keys()
        out, details = [], 0
        cutoff = date.today() - timedelta(days=MAX_AGE_DAYS)
        for it in self.list_items():
            title = clean_text(it["title"])
            if not RECRUIT.search(title) or SKIP.search(title):
                continue
            if self.founder_only and (not FOUNDER_HINT.search(title) or NOT_FOUNDER.search(title)):
                continue                                   # 종합 지원기관: 창업자용 공고만
            if it.get("posted") and it["posted"] < cutoff:
                continue
            n = Notice(source=self.name, source_id=it["url"], title=title, org=self.name,
                       region=self.region, category=it.get("category", ""), url=it["url"],
                       end_date=it.get("end"), start_date=it.get("start"))
            if n.key in known:                             # 이미 저장된 공고는 상세페이지 다시 안 봄
                continue
            if not n.end_date:
                n.end_date = deadline_in_title(title, it.get("posted"))
            if self.use_detail and details < MAX_DETAIL:
                details += 1
                try:
                    body, page_title = self.detail_text(it)
                except Exception:
                    body, page_title = "", ""
                if title.endswith("…") and page_title.startswith(title[:-1].strip()[:10]):
                    n.title = title = page_title           # 목록에서 잘린 제목 → 상세페이지 제목
                if not n.end_date:                         # 상세페이지의 '마감일 2026-12-21' 표시
                    m = re.search(r"(?:마감일|마감일자|접수마감)\s*[:：]?\s*(20\d{2}[.-]\d{1,2}[.-]\d{1,2})", body)
                    n.end_date = ymd(m.group(1)) if m else None
                if not n.end_date:
                    s, e = extract_period(body)
                    if plausible(s, e, it.get("posted")):
                        n.start_date, n.end_date = n.start_date or s, e
                n.summary = summarize(body, title)
            if not n.end_date or n.end_date < date.today():
                continue                                   # 마감일을 모르거나 이미 마감
            if n.key in known:
                continue
            out.append(n)
        return out

    use_detail = True
    founder_only = False                                   # 소상공인·일자리 등 섞인 종합기관이면 True

    def detail_text(self, it):
        soup = self.get(it["url"], it.get("method", "GET"), it.get("data"))
        page_title = clean_text(soup.title.get_text()) if soup.title else ""
        page_title = re.split(r"\s+[>|]\s+", page_title)[0]
        for t in soup(["script", "style", "header", "footer", "nav"]):
            t.decompose()
        return clean_text(soup.get_text(" ")), page_title


UI_WORDS = re.compile(r"로그인|로그아웃|마이페이지|회원가입|전체메뉴|사이트맵|게시물 알림|더보기")


def summarize(body: str, title: str, limit=300) -> str:
    """상세페이지 글자에서 제목(마지막 등장) 뒤의 본문 앞부분만 짧게. 메뉴 글자가 섞이면 버림."""
    i = body.rfind(title[:15])
    text = body[i + len(title):] if i >= 0 else ""
    text = re.sub(r"^(작성자|등록일|조회수?|첨부파일|분류|상세)\S*\s*\S*\s*", "", text.strip())
    text = text[:limit].strip()
    return "" if UI_WORDS.search(text) else text


def plausible(start, end, posted) -> bool:
    """본문에서 찾은 기간이 말이 되는지 (엉뚱한 날짜를 잡는 경우 방지)."""
    if not end:
        return False
    base = posted or date.today()
    if end < base - timedelta(days=3) or end > base + timedelta(days=200):
        return False
    return not start or (start <= end and (end - start).days <= 200)


def deadline_in_title(title: str, posted: Optional[date]) -> Optional[date]:
    """제목의 '(~9.11)', '~12.15.', '(~11/2(월)까지)' 같은 마감 표시."""
    m = re.search(r"~\s*(\d{1,2})\s*[./]\s*(\d{1,2})", title)
    if not m:
        return None
    base = posted or date.today()
    mo, dy = int(m.group(1)), int(m.group(2))
    cands = []
    for y in (base.year - 1, base.year, base.year + 1):   # 연도가 없으니 기준일에 가장 가까운 해로
        try:
            cands.append(date(y, mo, dy))
        except ValueError:
            pass
    if not cands:
        return None
    if posted:                                             # 게시일이 있으면 그 이후 가장 가까운 날짜
        after = [d for d in cands if d >= posted - timedelta(days=3)]
        return min(after) if after else None
    return min(cands, key=lambda d: abs((d - base).days))


def ymd(text) -> Optional[date]:
    m = re.search(r"(20\d{2})[.\-/](\d{1,2})[.\-/](\d{1,2})", text or "")
    return date(*map(int, m.groups())) if m else None


# ───────────────────────── 사이트별 수집기 ─────────────────────────

class DaeguWomenCollector(WebCollector):
    name = "달구벌여성창업플랫폼"
    region = "대구"
    LIST = "https://w-startup.daegu.go.kr/business?sca=%EB%AA%A8%EC%A7%91%EC%A4%91"

    def list_items(self):
        soup = self.get(self.LIST)
        items, seen = [], set()
        for box in soup.select("div.board_box, div.board_box2"):
            a = box.find("a", href=True)
            t = box.select_one(".bl_title")
            if not (a and t):
                continue
            url = urljoin(self.LIST, a["href"].split("?")[0])
            if url in seen:
                continue
            seen.add(url)
            txt = clean_text(box.get_text(" "))
            end = re.search(r"마감일자\s*(20\d{2}-\d{2}-\d{2})", txt)
            reg = re.search(r"등록일자\s*(20\d{2}-\d{2}-\d{2})", txt)
            tag = box.select_one(".li_tag")
            items.append(dict(title=t.get_text(" "), url=url, category=clean_text(tag.get_text()) if tag else "",
                              end=parse_date(end.group(1)) if end else None,
                              posted=parse_date(reg.group(1)) if reg else None))
        return items


class UlsanHubCollector(WebCollector):
    name = "울산 스타트업 허브"
    region = "울산"
    LIST = "https://www.ulsanstartuphub.kr/board?category=notice"

    def list_items(self):
        soup = self.get(self.LIST)
        items = []
        for row in soup.select("div.notice_item"):
            m = re.search(r"location\.href='([^']+)'", row.get("onclick", ""))
            t = row.select_one(".notice_item_title")
            if not (m and t):
                continue
            d = row.select_one(".notice_item_date")
            items.append(dict(title=t.get_text(" "), url=urljoin(self.LIST, m.group(1)),
                              posted=ymd(d.get_text() if d else "")))
        return items


class WbizCollector(WebCollector):
    name = "여성기업종합정보포털"
    LIST = "https://www.wbiz.or.kr/notice/biz.do"
    DETAIL = "https://www.wbiz.or.kr/notice/bizDetail.do"

    def list_items(self):
        soup = self.get(self.LIST)
        items = []
        for a in soup.find_all("a", onclick=re.compile(r"fnViewArticle")):
            m = re.search(r"fnViewArticle\('(\d+)',\s*'(\w+)'", a["onclick"])
            row = a.find_parent("li") or a.find_parent("tr")
            if not m:
                continue
            ntt, bbs = m.groups()
            items.append(dict(title=a.get_text(" "), posted=ymd(row.get_text(" ") if row else ""),
                              url=f"{self.DETAIL}?bbsId={bbs}&nttId={ntt}",
                              method="POST", data={"bbsId": bbs, "nttId": ntt, "pageIndex": "1"}))
        return items


class GoyangCollector(WebCollector):
    name = "고양산업진흥원"
    region = "경기 고양"
    LISTS = ["https://www.gipa.or.kr/community/01_1.php", "https://www.gipa.or.kr/business/03_3.php"]

    def list_items(self):
        items = []
        for lst in self.LISTS:
            soup = self.get(lst)
            for tr in soup.select("tr"):
                a = tr.find("a", href=re.compile(r"admin_mode=read"))
                if not a:
                    continue
                title = re.sub(r"^\[(일반|유관기관|공지)\]\s*", "", clean_text(a.get_text(" ")))
                if "[유관기관]" in a.get_text():
                    continue                               # 다른 기관 소식은 제외
                items.append(dict(title=title, url=urljoin(lst, a["href"]), posted=ymd(tr.get_text(" "))))
        return items


class SuwonCollector(WebCollector):
    name = "수원도시재단"
    region = "경기 수원"
    LIST = "https://www.sscf2016.or.kr/entry_list.do?mn_key=04010000&brd_key=0"

    def list_items(self):
        soup = self.get(self.LIST)
        items = []
        for tr in soup.select("tr"):
            a = tr.find("a", onclick=re.compile(r"fn_goViewPage"))
            if not a:
                continue
            if re.search(r"\b마감\s*$", clean_text(tr.get_text(" "))):
                continue                                   # 상태가 '마감'
            ref = re.search(r"fn_goViewPage\('([^']+)','(\d+)'", a["onclick"])
            if not ref:
                continue
            url = (f"https://www.sscf2016.or.kr{ref.group(1)}?mn_key=04010000&srch_page=1"
                   f"&ACV_CNT_BOARD_NUM={ref.group(2)}")
            items.append(dict(title=a.get_text(" "), url=url))
        return items


class KovwaCollector(WebCollector):
    name = "한국여성벤처협회"
    LIST = "https://www.kovwa.or.kr/94"
    use_detail = False                                     # 본문이 스크립트로 불러와져서 제목의 '(~마감일)'만 사용

    def list_items(self):
        soup = self.get(self.LIST)
        items, seen = [], set()
        for a in soup.find_all("a", href=re.compile(r"bmode=view")):
            title = clean_text(a.get_text(" "))
            if not title or a["href"] in seen:
                continue
            seen.add(a["href"])
            row = a.find_parent("li") or a.find_parent("tr") or a.parent
            items.append(dict(title=title, url=urljoin(self.LIST, a["href"]),
                              posted=ymd(row.get_text(" ") if row else "")))
        return items


class TableBoardCollector(WebCollector):
    """흔한 표(tr) 형태 게시판: 링크 주소 모양(LINK)과 같은 줄의 날짜만 있으면 됨."""
    LISTS: list = []
    LINK = ""

    def list_items(self):
        items, seen = [], set()
        for lst in self.LISTS:
            soup = self.get(lst)
            for tr in soup.select("tr"):
                a = tr.find("a", href=re.compile(self.LINK))
                if not a:
                    continue
                url = urljoin(lst, a["href"])
                if url in seen:
                    continue
                seen.add(url)
                items.append(dict(title=a.get_text(" "), url=url, posted=ymd(tr.get_text(" "))))
        return items


class KibwaCollector(TableBoardCollector):
    name = "IT여성기업인협회"
    LISTS = ["https://kibwa.org/board/board_list?code=support", "https://kibwa.org/board/board_list?code=notice"]
    LINK = r"board_view\?code="


class WomenInventorCollector(TableBoardCollector):
    name = "한국여성발명협회"
    LISTS = ["https://www.inventor.or.kr/bbs/board.php?bo_table=notice"]
    LINK = r"bo_table=notice&wr_id="


class SbaCollector(WebCollector):
    name = "서울경제진흥원"
    region = "서울"
    founder_only = True
    use_detail = False                                     # 목록에 접수기간이 있음
    LIST = "https://www.sba.seoul.kr/Pages/BusinessApply/OngoingList.aspx"

    browser_ua = True

    def list_items(self):
        soup = self.get(self.LIST)
        items = []
        for tr in soup.select("tr.grid_list"):
            name = tr.select_one("span[id*='new_name']")
            td = tr.find("td", onclick=re.compile(r"PostingDetail"))
            if not (name and td):
                continue
            ref = re.search(r"(PostingDetail\.aspx\?[^'&]*(?:&amp;|&)mid=[\w-]+)", td["onclick"])
            st = tr.select_one("span[id*='receipt_start']")
            en = tr.select_one("span[id*='receipt_end']")
            items.append(dict(title=name.get_text(" "),
                              url=urljoin(self.LIST, ref.group(1).replace("&amp;", "&")) if ref else self.LIST,
                              start=ymd(st.get_text()) if st else None, end=ymd(en.get_text()) if en else None))
        return items


class DjbeaCollector(WebCollector):
    name = "대전일자리경제진흥원"
    region = "대전"
    founder_only = True
    use_detail = False
    LIST = "https://www.djbea.or.kr/menu?menuKey=pMjBgg9LPT"

    def list_items(self):
        soup = self.get(self.LIST)
        items = []
        for box in soup.select("div.b-cont"):
            a = box.select_one("a.lnk_pbnc_view")
            if not a or "진행중" not in box.get_text():
                continue
            txt = clean_text(box.get_text(" "))
            rcpt = re.search(r"접수기간\s*(20\d\d-\d\d-\d\d)[^~]*~\s*(20\d\d-\d\d-\d\d)", txt)
            url = ("https://www.djbea.or.kr/mps/bizTskPbnc/view?tsk_pbnc_id=" + a.get("data-id", "")
                   + "&menuKey=pMjBgg9LPT")
            items.append(dict(title=a.get_text(" "), url=url,
                              start=ymd(rcpt.group(1)) if rcpt else None, end=ymd(rcpt.group(2)) if rcpt else None))
        return items


class IncheonTpCollector(WebCollector):
    name = "인천테크노파크"
    region = "인천"
    browser_ua = True
    founder_only = True
    LIST = "https://www.itp.or.kr/intro.asp?tmid=13"

    def list_items(self):
        soup = self.get(self.LIST)
        items = []
        for tr in soup.select("tr"):
            a = tr.find("a", href=re.compile(r"fncShow"))
            m = re.search(r"fncShow\('(\d+)'\)", a["href"]) if a else None
            if not m:
                continue
            items.append(dict(title=a.get_text(" "), url=f"https://www.itp.or.kr/intro.asp?tmid=13&seq={m.group(1)}",
                              posted=ymd(tr.get_text(" "))))
        return items


class BepaCollector(WebCollector):
    name = "부산경제진흥원"
    region = "부산"
    founder_only = True
    LISTS = ["https://www.bepa.kr/kor/view.do?no=1502", "https://www.bepa.kr/kor/view.do?no=1508"]

    def list_items(self):
        items = []
        for lst in self.LISTS:
            soup = self.get(lst)
            for tr in soup.select("tr"):
                a = tr.find("a", href=re.compile(r"view=view"))
                if not a or "종료" in tr.get_text():
                    continue
                href = re.sub(r"&pageIndex.*", "", a["href"])
                items.append(dict(title=a.get_text(" "), url=urljoin(lst, href), posted=ymd(tr.get_text(" "))))
        return items


WEB_COLLECTORS = [DaeguWomenCollector, UlsanHubCollector, WbizCollector,
                  GoyangCollector, SuwonCollector, KovwaCollector,
                  KibwaCollector, WomenInventorCollector,
                  SbaCollector, DjbeaCollector, IncheonTpCollector, BepaCollector]
