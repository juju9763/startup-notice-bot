"""인스타 캡션 + 해시태그 생성."""
from app import config
from app.cardnews import fmt, dday_label
from app.models import Notice, display_title, places_text

BASE_TAGS = ["창업", "창업지원", "창업지원사업", "정부지원사업", "예비창업자",
             "초기창업", "스타트업", "지원사업공고", "창업정보"]

# 공고 내용에 이 단어가 있으면 해시태그 추가
KEYWORD_TAGS = {
    "예비창업패키지": "예비창업패키지",
    "초기창업패키지": "초기창업패키지",
    "청년": "청년창업",
    "여성": "여성창업",
    "사관학교": "청년창업사관학교",
    "바우처": "바우처지원",
    "R&D": "R&D지원",
    "융자": "정책자금",
    "입주": "창업공간",
    "멘토링": "창업멘토링",
    "글로벌": "해외진출",
    "소상공인": "소상공인지원",
}


def hashtags(n: Notice, limit=5):
    tags = BASE_TAGS[:1] + BASE_TAGS[2:3] + BASE_TAGS[4:5]   # 창업, 창업지원사업, 예비창업자
    text = " ".join([n.title, n.category, n.target, n.summary])
    for kw, tag in KEYWORD_TAGS.items():
        if kw in text:
            tags.append(tag)
    for t in n.hashtags:                              # 출처에서 준 태그
        tags.append(t.replace(" ", "").lstrip("#"))
    if n.region and n.region != "전국":
        tags.append(n.region.split(",")[0].strip().replace(" ", "") + "창업")
    tags += BASE_TAGS                                 # 남는 자리는 기본 태그로 채움
    seen, out = set(), []
    for t in tags:
        if t and t not in seen:
            seen.add(t)
            out.append("#" + t)
    return out[:limit]


def build(n: Notice) -> str:
    lines = [
        f"[{dday_label(n)}] {display_title(n)}",
        "",
        (f"📍 모집 지역: {places_text(n, show=30)}" if n.others else f"📍 주관: {n.org or '-'}"),
        f"🎯 대상: {n.target or '공고문 참조'}",
        f"🗓 접수: {fmt(n.start_date)} ~ {fmt(n.end_date)}",
        "",
        "🔗 원문 / 신청",
        n.url or "(원문 링크 없음)",
        "",
        f"※ 출처: {n.source}. 세부 조건은 반드시 원문을 확인하세요.",
        f"매일 새 창업 공고를 정리해요 → {config.BRAND_HANDLE} 팔로우",
        "",
        " ".join(hashtags(n)),
    ]
    return "\n".join(lines)[:2200]   # 인스타 캡션 최대 2,200자
