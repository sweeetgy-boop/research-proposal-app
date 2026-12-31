"""주간·월간 정기 보고서의 자료원 (ADR 0147) — `PeriodicalSourcePort` 구현. 자료원 하나 = 모듈 하나.

사람이 누를 때만 부른다. 받은 글은 메모리에만 있다 — 파일·캐시·로그·저장 자료 DB 에 남기지 않는다.
담당자·작성자 이름과 전화·메일은 읽자마자 버린다(`_text`). 논문 저자는 받지 않고 발명자는 읽지
않는다. 연구 칸의 후보(`studies`)만은 고른 뒤 글을 쓰려고 초록을 호의 작업 파일에 둔다. 자동 접근을
막는 곳(robots.txt·403·다른 주소로 넘김)은 돌아가지 않고 `failed` 로 알린다.
"""

from rra.adapters.sources.periodical.federal_register import FederalRegisterSource
from rra.adapters.sources.periodical.govuk import GovUkSource
from rra.adapters.sources.periodical.kipris import KiprisPeriodSource
from rra.adapters.sources.periodical.korea_kr import KoreaKrSource
from rra.adapters.sources.periodical.mlit import MlitSource
from rra.adapters.sources.periodical.molit import MolitPressSource
from rra.adapters.sources.periodical.openalex import OpenAlexPeriodSource
from rra.adapters.sources.periodical.orr import OrrSource

__all__ = [
    "FederalRegisterSource",
    "GovUkSource",
    "KiprisPeriodSource",
    "KoreaKrSource",
    "MlitSource",
    "MolitPressSource",
    "OpenAlexPeriodSource",
    "OrrSource",
]
