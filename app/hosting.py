"""카드 이미지를 GitHub 공개 저장소에 올려 '인터넷 주소'로 만들기.

인스타 API는 내 컴퓨터 파일을 직접 받지 않고 인터넷 주소의 이미지만 받음.
data/images-repo (github.com/juju9763/startup-notice-images) 에 올리고
raw.githubusercontent.com 주소를 돌려줌. 한글 폴더명 문제를 피하려고 영문 이름으로 저장.
"""
import hashlib
import subprocess
import time
from pathlib import Path
from typing import List

import requests

from app import config

REPO = config.ROOT                       # 이 프로젝트 저장소 자체 (images/ 폴더)
IMAGES = REPO / "images"


def _git(*args):
    subprocess.run(["git", "-c", "user.name=startup-notice-bot",
                    "-c", "user.email=noreply@users.noreply.github.com", *args],
                   cwd=REPO, check=True, capture_output=True)


def _prune(keep_days=10):
    """인스타가 사본을 보관하므로 오래된 이미지 폴더는 지워 저장소가 커지지 않게 함."""
    import shutil
    from datetime import date, timedelta
    limit = (date.today() - timedelta(days=keep_days)).isoformat()
    for d in IMAGES.glob("20??-??-??"):
        if d.name < limit:
            shutil.rmtree(d, ignore_errors=True)


def upload(folder: Path, paths: List[Path]) -> List[str]:
    tag = hashlib.md5(str(folder.name).encode("utf-8")).hexdigest()[:10]
    day = folder.parent.name                       # 예: 2026-12-11
    rel = f"{day}/{tag}"
    dest = IMAGES / rel
    dest.mkdir(parents=True, exist_ok=True)
    names = []
    for i, p in enumerate(paths, 1):
        name = f"{i:02d}.jpg"
        (dest / name).write_bytes(Path(p).read_bytes())
        names.append(name)
    _prune()
    _git("add", "-A", "images")
    if subprocess.run(["git", "status", "--porcelain", "images"], cwd=REPO, capture_output=True, text=True).stdout.strip():
        _git("commit", "-m", f"add {rel}")
        _git("pull", "--rebase", "--autostash", "-q")
        _git("push", "-q")
    urls = [f"{config.PUBLIC_IMAGE_BASE_URL}/{rel}/{n}" for n in names]
    for u in urls:                                 # 공개 주소에서 실제로 보일 때까지 대기
        for _ in range(20):
            if requests.head(u, timeout=15).status_code == 200:
                break
            time.sleep(3)
    return urls
