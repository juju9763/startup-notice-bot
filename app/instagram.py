"""Instagram Graph API로 캐러셀(여러 장) 게시.

필요한 것 (.env):
  IG_USER_ID          인스타 비즈니스 계정 ID
  IG_ACCESS_TOKEN     장기 액세스 토큰
  PUBLIC_IMAGE_BASE_URL  카드 이미지가 올라가 있는 공개 주소
    → 인스타 API는 내 컴퓨터 파일을 직접 받지 않고 '인터넷 주소'로만 이미지를 받음.
"""
import time
from typing import List

import requests

from app import config

GRAPH = "https://graph.facebook.com/v21.0"


def is_configured() -> bool:
    return all([config.IG_USER_ID, config.IG_ACCESS_TOKEN, config.PUBLIC_IMAGE_BASE_URL])


def _post(path, **params):
    params["access_token"] = config.IG_ACCESS_TOKEN
    r = requests.post(f"{GRAPH}/{path}", data=params, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"Instagram API 오류: {r.text}")
    return r.json()


def _wait_ready(container_id, tries=20):
    for _ in range(tries):
        r = requests.get(f"{GRAPH}/{container_id}", params={
            "fields": "status_code", "access_token": config.IG_ACCESS_TOKEN}, timeout=30).json()
        status = r.get("status_code")
        if status == "FINISHED":
            return
        if status == "ERROR":
            raise RuntimeError(f"이미지 처리 실패: {r}")
        time.sleep(3)
    raise RuntimeError("이미지 처리 시간 초과")


def was_published(caption: str) -> bool:
    """최근 게시물에 같은 캡션이 있는지 확인 (오류 응답이 와도 게시되는 경우가 있음)."""
    try:
        time.sleep(15)
        r = requests.get(f"{GRAPH}/{config.IG_USER_ID}/media", params={
            "fields": "caption", "limit": 10, "access_token": config.IG_ACCESS_TOKEN}, timeout=30).json()
        return any((m.get("caption") or "")[:100] == caption[:100] for m in r.get("data", []))
    except Exception:
        return False


def publish_carousel(image_urls: List[str], caption: str) -> str:
    """이미지 주소 목록 + 캡션 → 게시물 ID."""
    uid = config.IG_USER_ID
    if len(image_urls) == 1:                 # 한 장짜리는 캐러셀이 아닌 일반 게시물
        single = _post(f"{uid}/media", image_url=image_urls[0], caption=caption)
        _wait_ready(single["id"])
        return _post(f"{uid}/media_publish", creation_id=single["id"])["id"]
    children = []
    for url in image_urls:
        c = _post(f"{uid}/media", image_url=url, is_carousel_item="true")
        children.append(c["id"])
    for cid in children:
        _wait_ready(cid)
    carousel = _post(f"{uid}/media", media_type="CAROUSEL", children=",".join(children), caption=caption)
    _wait_ready(carousel["id"])
    return _post(f"{uid}/media_publish", creation_id=carousel["id"])["id"]
