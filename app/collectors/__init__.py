"""공고 수집기 모음.

새 출처(사이트)를 추가하려면:
  1) 이 폴더에 파일을 하나 만들고 Collector를 상속한 클래스를 작성
  2) 아래 ALL_COLLECTORS 목록에 추가
"""
from .kstartup import KStartupCollector
from .bizinfo import BizinfoCollector
from .mss import MssCollector
from .web import WEB_COLLECTORS
from .seis import SeisCollector

ALL_COLLECTORS = [KStartupCollector, BizinfoCollector, MssCollector, SeisCollector] + WEB_COLLECTORS
