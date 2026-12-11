import logging
import xml.etree.ElementTree as ET
from typing import List

import requests

from app.models import Notice

log = logging.getLogger(__name__)


class Collector:
    name = "base"

    def __init__(self):
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "startup-notice-bot/0.1"

    def is_configured(self) -> bool:
        """API 키 등 필요한 설정이 다 있는지."""
        return True

    def fetch(self) -> List[Notice]:
        raise NotImplementedError

    def get_json(self, url, params):
        r = self.session.get(url, params=params, timeout=30)
        if r.status_code in (401, 403) or "SERVICE_KEY" in r.text[:500]:
            raise RuntimeError(f"{self.name}: 인증키가 아직 등록·활성화되지 않음 (승인 직후면 1~2시간 뒤 다시 시도)")
        r.raise_for_status()
        try:
            return r.json()
        except ValueError:
            pass
        try:                                          # XML 응답이면 <item>들을 dict 목록으로
            root = ET.fromstring(r.content)
            return [{c.tag: (c.text or "") for c in it} for it in root.iter("item")]
        except ET.ParseError:
            raise RuntimeError(f"{self.name}: 알 수 없는 응답 → {r.text[:300]}")


def pick(d: dict, *names, default=""):
    """API마다 필드 이름이 조금씩 달라서, 후보 이름 중 값이 있는 첫 번째를 고름."""
    for n in names:
        v = d.get(n)
        if v not in (None, "", []):
            return v
    return default


def find_items(data):
    """공공데이터 응답 안에서 공고 목록(리스트)을 찾아냄 (응답 구조가 API마다 다름)."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in ("data", "items", "item", "jsonArray", "body", "response"):
            if k in data:
                found = find_items(data[k])
                if found:
                    return found
    return []
