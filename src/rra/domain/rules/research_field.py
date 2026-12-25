"""과제 분야(경영/기술) 짐작 — 순수 함수 (ADR 0122).

`guess_field(FieldSignals)` 는 강한 신호부터 하나씩 보고, 갈리는 첫 신호로 정한다:
1. 사용자가 확정한 실용화 계획 체크 — 가·나·다·라는 경영, 마·바·사는 기술 쪽. 많은 쪽.
2. 확정한 과제유형 — 개발연구만 기술 쪽(기초·응용은 가르지 못한다).
3. 제안부서 이름 — "경영"·"기술" 가운데 하나만 들어 있을 때.
4. 과제 글의 낱말 — 서로 다른 낱말 수가 `WORD_MARGIN` 이상 벌어질 때.
어느 것으로도 못 가르면 None(짐작하지 않는다). 짐작은 화면의 제안일 뿐이다 — 순서와 보고서에는
사용자가 확인한 값만 쓴다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from rra.domain.models.research_field import FieldGuess, FieldMark, ResearchField

MANAGEMENT_CHECKS: frozenset[str] = frozenset(
    {"strategy_plan", "regulation", "feasibility", "negotiation"}
)
TECHNOLOGY_CHECKS: frozenset[str] = frozenset({"facility_method", "rolling_stock", "software"})
MANAGEMENT_WORDS: tuple[str, ...] = tuple(
    "경영 수요 요금 운임 조직 인력 재무 원가 수익 마케팅 고객 정책 제도 계약 협상 타당성 "
    "이용객 만족도 규제 예산".split()
)
TECHNOLOGY_WORDS: tuple[str, ...] = tuple(
    "센서 영상 감지 검측 진단 계측 궤도 선로 레일 차량 전차선 신호 배수 교량 터널 분기기 설비 장치 "
    "알고리즘 진동 부품 소재 구조물 시제품 제어".split()
)
WORD_MARGIN = 2


@dataclass(frozen=True)
class FieldSignals:
    utilization: Sequence[str] = ()  # 확정한 실용화 계획 체크 key
    task_type: str = ""  # 확정한 과제유형 key
    department: str = ""  # 제안부서
    text: str = ""  # 과제 글


def _more(management: int, technology: int, margin: int = 1) -> ResearchField | None:
    if management - technology >= margin:
        return "management"
    if technology - management >= margin:
        return "technology"
    return None


def guess_field(signals: FieldSignals) -> FieldGuess | None:
    checks = set(signals.utilization)
    found = _more(len(checks & MANAGEMENT_CHECKS), len(checks & TECHNOLOGY_CHECKS))
    if found:
        return FieldGuess(field=found, why="체크한 실용화 계획 항목")
    if signals.task_type == "development":
        return FieldGuess(field="technology", why="과제유형(개발연구)")
    found = _more(int("경영" in signals.department), int("기술" in signals.department))
    if found:
        return FieldGuess(field=found, why="제안부서 이름")
    found = _more(
        sum(w in signals.text for w in MANAGEMENT_WORDS),
        sum(w in signals.text for w in TECHNOLOGY_WORDS),
        WORD_MARGIN,
    )
    return FieldGuess(field=found, why="과제 글의 낱말") if found else None


def mark_applies(mark: FieldMark | None, project_id: str, created_at: str) -> bool:
    """저장된 확인값이 **이** 과제의 것인가 — id 가 같아도 만든 시각이 다르면 아니다."""
    return (
        mark is not None
        and mark.project_id == project_id
        and mark.project_created_at == (created_at or "")
    )
