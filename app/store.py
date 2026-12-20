"""수집한 공고 저장 + 이미 올린 공고 기록 (중복 게시 방지)."""
import json
import re
import sqlite3
from datetime import date, datetime, timedelta
from typing import List

from app import config
from app.models import Notice, merge_families


def _conn():
    config.DATA_DIR.mkdir(exist_ok=True)
    c = sqlite3.connect(config.DB_PATH)
    c.execute("""CREATE TABLE IF NOT EXISTS notices (
        key TEXT PRIMARY KEY,
        data TEXT NOT NULL,
        collected_at TEXT NOT NULL,
        posted_at TEXT
    )""")
    return c


def save(notices: List[Notice]) -> int:
    """새 공고만 저장. 같은 공고(제목 기준)가 다른 출처에 또 있으면 건너뜀. 새로 저장된 개수 반환."""
    added = 0
    with _conn() as c:
        for n in notices:
            if not n.title or not n.key:
                continue
            cur = c.execute(
                "INSERT OR IGNORE INTO notices (key, data, collected_at) VALUES (?, ?, ?)",
                (n.key, json.dumps(n.to_dict(), ensure_ascii=False), datetime.now().isoformat()),
            )
            added += cur.rowcount
    return added


NOT_FOR_FOUNDERS = re.compile(r"주관기관|수행기관|운영기관|위탁|청중|심사위원|평가위원|설명회 개최|워킹그룹")
FOUNDER = re.compile(r"창업|예비창업|스타트업|업력|초기기업")


def priority(n: Notice) -> int:
    """창업자에게 중요한 공고일수록 높은 점수. 같은 점수면 마감 빠른 순."""
    from app import headline
    score = 0
    if FOUNDER.search(n.title):
        score += 3                                      # 제목부터 창업 대상
    elif FOUNDER.search(n.target):
        score += 2
    if n.region in ("전국", "") or len(n.others) >= 3:
        score += 2                                      # 전국 대상이거나 여러 지역에서 모집
    if headline.money_phrase(n.summary) or headline.money_phrase(n.title):
        score += 1                                      # 지원 금액이 명확
    d = n.d_day()
    if d is not None and 3 <= d <= 14:
        score += 1                                      # 지금 준비하면 딱 좋은 시기
    return score


def _rank(items, per_kind=2):
    """중요도 순으로 정렬하되, 같은 종류(창업/인건비/수출…)가 몰리지 않게 종류별 최대 per_kind 건씩 먼저 뽑음."""
    ranked = sorted(items, key=lambda n: (-priority(n), n.end_date or date.max))
    picked, rest, count = [], [], {}
    for n in ranked:
        kind = n.category or "창업"
        if count.get(kind, 0) < per_kind:
            picked.append(n)
            count[kind] = count.get(kind, 0) + 1
        else:
            rest.append(n)
    return picked + rest


def pending(limit=3, min_days_left=3) -> List[Notice]:
    """아직 안 올린 공고 중, 마감까지 여유가 있는 것부터 (마감 빠른 순)."""
    with _conn() as c:
        rows = c.execute("SELECT data FROM notices WHERE posted_at IS NULL").fetchall()
    today = date.today()
    items = [Notice.from_dict(json.loads(r[0])) for r in rows]
    items = [n for n in items if n.end_date is None or (n.end_date - today).days >= min_days_left]
    items = merge_families(items)                     # 같은 사업 여러 지역 → 1건
    return _rank(items)[:limit]


def recent(hours=24, limit=12) -> List[Notice]:
    """최근 수집된 공고 중 아직 마감 안 된 것 (모음 게시물용, 마감 빠른 순)."""
    since = (datetime.now() - timedelta(hours=hours)).isoformat()
    with _conn() as c:
        rows = c.execute("SELECT data FROM notices WHERE collected_at >= ?", (since,)).fetchall()
    today = date.today()
    items = [Notice.from_dict(json.loads(r[0])) for r in rows]
    items = [n for n in items if n.end_date is None or n.end_date >= today]
    items = merge_families(items)
    return _rank(items)[:limit]


def digest_candidates(limit=8, min_days_left=1, repeat_days=14, per_group=3) -> List[Notice]:
    """요약 게시물용: 지금 접수 중인 공고를 중요도 순으로. 최근 며칠 안에 소개한 공고는 제외."""
    from app import digest, headline
    cutoff = (datetime.now() - timedelta(days=repeat_days)).isoformat()
    with _conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS digest_log (key TEXT PRIMARY KEY, shown_at TEXT NOT NULL)")
        rows = c.execute("SELECT data FROM notices WHERE key NOT IN "
                         "(SELECT key FROM digest_log WHERE shown_at >= ?)", (cutoff,)).fetchall()
    today = date.today()
    items = [Notice.from_dict(json.loads(r[0])) for r in rows]
    items = [n for n in items
             if (n.end_date is None or (n.end_date - today).days >= min_days_left)
             and (n.start_date is None or n.start_date <= today)]
    items = [n for n in items if not NOT_FOR_FOUNDERS.search(n.title)]
    items = merge_families(items)
    BONUS = {"투자·액셀러레이팅": 2, "입주공간": 1, "인건비·인력": 1, "자금·사업화": 1, "교육·네트워크": 0}

    def score(n):
        s = priority(n) + BONUS[digest.digest_group(n)[0]]
        if headline.money_phrase(n.summary) or headline.money_phrase(n.title):
            s += 2                                    # 지원 금액이 구체적
        if re.search(r"대ㆍ중견|대·중견|대기업", n.target or ""):
            s -= 3                                    # 창업자 대상이 아님
        return s
    items.sort(key=lambda n: (-score(n), n.end_date or date.max))
    picked, count = [], {}
    for n in items:                                   # 한 그룹이 몰리지 않게
        g = digest.digest_group(n)[0]
        if count.get(g, 0) < (1 if g == "교육·네트워크" else per_group):
            picked.append(n)
            count[g] = count.get(g, 0) + 1
        if len(picked) >= limit:
            break
    return picked


def mark_digested(items):
    now = datetime.now().isoformat()
    with _conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS digest_log (key TEXT PRIMARY KEY, shown_at TEXT NOT NULL)")
        for n in items:
            for x in [n] + list(n.others):
                c.execute("INSERT OR REPLACE INTO digest_log (key, shown_at) VALUES (?, ?)", (x.key, now))


def mark_posted(n: Notice):
    """올린 공고 + 같이 묶인 다른 지역 공고를 모두 '게시됨'으로 표시."""
    now = datetime.now().isoformat()
    with _conn() as c:
        for x in [n] + list(n.others):
            c.execute("UPDATE notices SET posted_at=? WHERE key=?", (now, x.key))


def known_keys() -> set:
    with _conn() as c:
        return {r[0] for r in c.execute("SELECT key FROM notices")}
