"""창업공고 인스타 자동화 실행 파일.

사용법:
  .venv/bin/python main.py sample    샘플 공고로 카드뉴스 + 모음 게시물 만들어보기 (API 키 불필요)
  .venv/bin/python main.py collect   API에서 새 공고 수집만
  .venv/bin/python main.py run       수집 → 모음 게시물 1개 + 공고별 카드뉴스 → (설정돼 있으면) 인스타 업로드
"""
import json
import logging
import os
import sys
from datetime import date

from app import config, store, cardnews, caption, instagram, digest, hosting
from app.collectors import ALL_COLLECTORS
from app.models import Notice

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("main")


def collect():
    total = 0
    for cls in ALL_COLLECTORS:
        c = cls()
        if not c.is_configured():
            log.info(f"- {c.name}: API 키가 없어서 건너뜀")
            continue
        try:
            notices = c.fetch()
        except Exception as e:                       # 한 곳이 실패해도 나머지는 계속
            log.warning(f"- {c.name}: 수집 실패 → {e}")
            continue
        added = store.save(notices)
        total += added
        log.info(f"- {c.name}: {len(notices)}건 확인, 새 공고 {added}건 저장")
    return total


def today_dir():
    return config.OUTPUT_DIR / date.today().isoformat()


def make_post(n: Notice):
    folder = today_dir() / n.key[:40]
    paths = cardnews.render(n, folder)
    text = caption.build(n)
    (folder / "caption.txt").write_text(text, encoding="utf-8")
    log.info(f"  카드뉴스 생성: {folder}")
    return folder, paths, text


def make_digest(notices):
    folder = today_dir() / "_오늘의공고모음"
    paths = digest.render(notices, folder)
    text = digest.caption(notices)
    (folder / "caption.txt").write_text(text, encoding="utf-8")
    (folder / "단톡방용.txt").write_text(digest.text(notices), encoding="utf-8")
    log.info(f"  모음 게시물 생성 ({min(len(notices), digest.MAX_ITEMS)}건): {folder}")
    return folder, paths, text


def publish(folder, paths, text):
    if os.getenv("DRY_RUN"):
        log.info("  (DRY_RUN: 이미지 올리기·인스타 게시는 건너뜀)")
        return
    if not instagram.is_configured():
        log.info("  (인스타 설정 전이라 업로드는 건너뜀 — 폴더의 이미지를 직접 올려도 돼요)")
        return
    urls = hosting.upload(folder, paths)
    post_id = instagram.publish_carousel(urls, text)
    log.info(f"  인스타 게시 완료: {post_id}")


def sample():
    items = [Notice.from_dict(d) for d in
             json.loads((config.DATA_DIR / "sample_notices.json").read_text(encoding="utf-8"))]
    make_digest(items)
    for n in items:
        make_post(n)


PAUSE_UNTIL = date(2026, 12, 18)    # 인스타 차단이 풀리길 기다리는 중. 이 날짜부터 다시 게시


def run(per_run=0):                 # 당분간 요약 1개만. 안 막히면 1씩 올리기
    if date.today() < PAUSE_UNTIL and not os.getenv("DRY_RUN"):
        log.info(f"게시 쉬는 중: {PAUSE_UNTIL}부터 다시 시작")
        return
    collect()
    items = store.digest_candidates(limit=10)     # 지금 접수 중인 중요 공고 (최근 소개한 건 제외)
    if items and not os.getenv("SKIP_DIGEST"):
        folder, paths, text = make_digest(items)
        try:
            publish(folder, paths, text)
            if not os.getenv("DRY_RUN"):
                store.mark_digested(items)
        except Exception as e:
            log.error(f"요약 게시 실패: {e}")
            if instagram.was_published(text):         # 오류가 나도 실제로 올라간 경우 → 같은 공고를 또 올리지 않게
                store.mark_digested(items)
    for n in store.pending(limit=per_run):
        folder, paths, text = make_post(n)
        try:
            publish(folder, paths, text)
        except Exception as e:                      # 인스타가 막으면 멈추고 지금까지 기록은 저장
            log.error(f"게시 중단: {e}")
            if instagram.was_published(text):       # 오류가 나도 실제로는 올라간 경우 → 중복 방지
                store.mark_posted(n)
            break
        store.mark_posted(n)


def preview(per_day=3):
    """실제 공고로 오늘 올릴 게시물만 만들어보기 (업로드·게시 기록 안 함)."""
    collect()
    fresh = store.recent()
    if fresh:
        make_digest(fresh)
    for n in store.pending(limit=per_day):
        make_post(n)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "sample"
    {"sample": sample, "collect": collect, "run": run, "preview": preview}[cmd]()
