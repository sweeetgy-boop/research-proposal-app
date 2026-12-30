"""정기 보고서의 자료원 포트 (ADR 0147) — 자료원 하나가 어댑터 하나. 담당자가 누르거나 예약된
때만 부른다.

받은 글은 어디에도 저장하지 않는다(캐시·로그·저장 자료 DB 포함). 어댑터는 날짜를 채우거나 기간으로
거르지 않아도 된다 — 원본 날짜와 정밀도를 그대로 주면 규칙이 거른다.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from rra.domain.models.periodical import NewsItem, Period, SourceFind
from rra.domain.models.periodical_settings import FieldSpec


@runtime_checkable
class PeriodicalSourcePort(Protocol):
    id: str  # 설정 sources[].id
    lanes: tuple[str, ...]

    async def find(self, lane: str, period: Period, fields: Sequence[FieldSpec]) -> SourceFind:
        """그 갈래에서 기간에 나온 것. 연결하지 못하면 예외 대신 `failed` 에 까닭을 적는다 —
        0건과 구분되어야 한다. 설정 `find.seconds_per_source` 안에 스스로 끝내고, 시간이 다 되면
        받은 데까지를 `failed` 의 timeout 과 함께 준다 — 부르는 쪽이 밖에서 끊으면 받은 것이 모두
        사라진다. `items[].lane` 은 물은 갈래다. `outlet` 은 매체·기관·학술지이고
        논문 저자나 담당자의 이름은 어느 칸에도 넣지 않는다."""
        ...

    async def read(self, item: NewsItem) -> str:
        """고른 소식의 글을 다시 읽는다(글을 쓸 때). 못 읽거나 읽지 않기로 했으면 빈 글 — 그러면
        저장된 요약과 facts 만으로 쓴다."""
        ...
