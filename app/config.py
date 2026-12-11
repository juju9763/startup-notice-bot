import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

BRAND_NAME = os.getenv("BRAND_NAME", "창업공고 알림")
BRAND_HANDLE = os.getenv("BRAND_HANDLE", "@startup_notice")

DATA_GO_KR_KEY = os.getenv("DATA_GO_KR_KEY", "")
BIZINFO_KEY = os.getenv("BIZINFO_KEY", "")

IG_USER_ID = os.getenv("IG_USER_ID", "")
IG_ACCESS_TOKEN = os.getenv("IG_ACCESS_TOKEN", "")
PUBLIC_IMAGE_BASE_URL = os.getenv("PUBLIC_IMAGE_BASE_URL", "").rstrip("/")

OUTPUT_DIR = ROOT / "output"
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "notices.db"
FONT_PATH = os.getenv("FONT_PATH", "/System/Library/Fonts/AppleSDGothicNeo.ttc")
