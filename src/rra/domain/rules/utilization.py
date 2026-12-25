"""실용화 계획(양식 4의 가~차) 체크 규칙 (ADR 0123) — 순수 함수.

- 체크는 사용자가 한 것만 문서에 들어간다. 마무리 때 비어 있어도 AI 제안으로 채우지 않는다
  (`OPTIONAL_CHOICES`) — 비면 한 번 알리고(`UNCHECKED_NOTICE`) 양식의 빈칸 그대로 나간다.
- "차. 실용화계획 있음" 은 결과물의 종류가 아니다 — AI 도 고른 예상 성과도 제안하지 않는다
  (`NOT_PROPOSED`). 사용자가 직접 체크하는 것은 된다. 이 규칙 이전에 저장된 AI 제안에 들어 있어도
  보일 때 뺀다(`proposed`). 저장된 초안과 확정값은 고치지 않는다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from rra.domain.models.outcome_kinds import NOT_LINKED_CHECK

UTILIZATION_KEY = "utilization"
# 하나도 고르지 않아도 되는 선택형 — 빈 목록으로 확정하면 확정값을 비운다
OPTIONAL_CHOICES: frozenset[str] = frozenset({UTILIZATION_KEY})
NOT_PROPOSED: dict[str, frozenset[str]] = {UTILIZATION_KEY: frozenset({NOT_LINKED_CHECK})}
UNCHECKED_NOTICE = (
    "실용화 계획(가~차)에 체크한 항목이 없어 빈칸으로 나갑니다. "
    "AI 제안은 직접 체크해야 문서에 들어갑니다."
)


def proposed(section: str, ids: Iterable[str]) -> list[str]:
    """AI 제안값 가운데 화면·검토에 보일 것."""
    banned = NOT_PROPOSED.get(section, frozenset())
    return [i for i in ids if i not in banned]


def proposable(section: str, options: Mapping[str, str]) -> dict[str, str]:
    """AI 에게 보여 주고 AI 의 답과 견줄 선택지."""
    banned = NOT_PROPOSED.get(section, frozenset())
    return {k: v for k, v in options.items() if k not in banned}


def unchecked(section: str, confirmed: Mapping[str, Iterable[str]]) -> bool:
    return section in OPTIONAL_CHOICES and not list(confirmed.get(section) or [])
