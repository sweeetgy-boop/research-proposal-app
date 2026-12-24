"""제안서 산출내역을 연구계획서의 연구개발비로 옮길 때의 안내 (ADR 0117) — 순수 함수.

연구계획서의 총괄표·소요명세서는 **당해연도(1차년도)** 금액이다. 제안서 산출내역은 연구기간 전체를
한 번에 적으므로, 둘이 같은 기간인지 확인할 수 없으면 고쳐 달라고 알린다. 값은 바꾸지 않는다.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from rra.domain.rules import plan_budget as pb

CARRIED = "연구개발비는 제안서 산출내역의 값을 그대로 옮겼습니다."
CARRIED_CHECK = (
    "제안서 산출내역(연구기간 {months}개월 기준)을 그대로 옮겼습니다 — 당해연도 기준으로 고쳐 "
    "주십시오."
)
CARRIED_MONTHS = (
    "연구개발비는 제안서 산출내역에서 옮겼습니다 — 산출내역에 연구기간이 비어 있어 과제의 1차년도 "
    "{months}개월로 계산했습니다."
)
FAILED = "제안서 산출내역을 옮기지 못해 연구개발비 칸을 비워 두었습니다 — 직접 넣어 주십시오."
FULL_YEAR = 12


def carry_notice(months_text: Any, started_on: date | None, due_on: date | None) -> str:
    """옮긴 뒤의 안내 한 줄. 산출내역의 개월 수가 1차년도의 달 수와 같으면(과제 날짜가 없으면 12개월
    이하면) 옮겼다는 사실만, 아니면 당해연도 기준으로 고쳐 달라고. 연구기간 칸이 비었으면
    연구계획서는 1차년도의 달 수로 계산하므로(`plan_budget.compute`) 그렇게 알린다."""
    months, _ = pb.parse_months(months_text)
    first_year = pb.first_year_months(started_on, due_on)
    if not str(months_text or "").strip() and first_year is not None:
        return CARRIED_MONTHS.format(months=first_year)
    if months is None:
        return CARRIED
    if started_on is None or due_on is None:
        same_year = months <= FULL_YEAR
    else:
        same_year = months == first_year
    return CARRIED if same_year else CARRIED_CHECK.format(months=months)
