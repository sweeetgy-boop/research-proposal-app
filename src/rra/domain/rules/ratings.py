"""문서 한 줄 평가 규칙 (ADR 0131) — 순수 함수. 파일·현재 시각을 모른다(날짜는 받는다)."""

from __future__ import annotations

import hashlib
import math
from datetime import date

from rra.domain.models.project import kind_label
from rra.domain.models.rating import (
    RatingAnswer,
    RatingRow,
    RatingsSettings,
    RatingTally,
    RatingTotals,
)

UNKNOWN_CHOICE = "고를 수 없는 답입니다."


class RatingRejected(ValueError):
    """받지 않는 답 — 메시지는 화면 문구."""


def mark_of(source: str, doc_id: str) -> str:
    """이미 물은 문서라는 표시 — 문서 번호의 지문. 답·사람·시각은 들어가지 않는다."""
    return hashlib.sha256(f"rating:{source}:{doc_id}".encode()).hexdigest()


def may_ask(settings: RatingsSettings, kind: str, *, is_admin: bool) -> bool:
    """이 문서를 두고 이 사람에게 물을 수 있는가. 문서 주인인지는 부르는 쪽이 문서를 열 때 이미
    확인했다 — 관리자는 남의 문서도 열 수 있어 묻지 않는다."""
    return not is_admin and kind in settings.kinds


def hours_limit_text(settings: RatingsSettings) -> str:
    return f"시간은 0.1부터 {settings.max_hours:g} 사이로 적어 주십시오. 비워 두어도 됩니다."


def check_answer(
    settings: RatingsSettings, choice: str | None, hours: float | None
) -> RatingAnswer | None:
    """선택지·시간 범위 확인. 건너뛰기(choice 없음)는 None. 시간은 소수 첫째 자리까지."""
    if choice is None:
        return None
    if choice not in {c.key for c in settings.choices}:
        raise RatingRejected(UNKNOWN_CHOICE)
    if hours is None:
        return RatingAnswer(choice)
    if not math.isfinite(hours) or hours > settings.max_hours or round(hours, 1) <= 0:
        raise RatingRejected(hours_limit_text(settings))
    return RatingAnswer(choice, round(hours, 1))


def month_of(day: date) -> str:
    return f"{day:%Y-%m}"


def _merge(a: RatingTally, b: RatingTally) -> RatingTally:
    keys = [*a.counts, *(k for k in b.counts if k not in a.counts)]
    return RatingTally(
        counts={k: a.counts.get(k, 0) + b.counts.get(k, 0) for k in keys},
        hours_count=a.hours_count + b.hours_count,
        hours_sum=round(a.hours_sum + b.hours_sum, 1),
    )


def add(totals: RatingTotals, month: str, kind: str, answer: RatingAnswer) -> RatingTotals:
    """그 달·그 종류의 합계에 답 하나를 더한 새 합계 (받은 것은 바꾸지 않는다)."""
    one = RatingTally(
        counts={answer.choice: 1},
        hours_count=0 if answer.hours is None else 1,
        hours_sum=answer.hours or 0,
    )
    rows = dict(totals.get(month, {}))
    rows[kind] = _merge(rows.get(kind, RatingTally()), one)
    return {**totals, month: rows}


def summarize(settings: RatingsSettings, totals: RatingTotals) -> list[RatingRow]:
    """관리자 화면 — 종류별 합계(모든 달). 답이 `min_shown` 보다 적으면 수를 내지 않는다(누구의
    답인지 짐작될 수 있다). 달별 수·전체 합도 내지 않는다 — 빼서 셈하면 가린 수가 나온다."""
    by_kind: dict[str, RatingTally] = {}
    for rows in totals.values():
        for kind, tally in rows.items():
            by_kind[kind] = _merge(by_kind.get(kind, RatingTally()), tally)
    kinds = [*settings.kinds, *sorted(k for k in by_kind if k not in settings.kinds)]
    out = []
    for kind in kinds:
        tally = by_kind.get(kind, RatingTally())
        counts = {c.key: tally.counts.get(c.key, 0) for c in settings.choices}
        total = sum(counts.values())
        shown = total >= settings.min_shown
        average = None
        if shown and tally.hours_count >= settings.min_shown:
            average = round(tally.hours_sum / tally.hours_count, 1)
        out.append(
            RatingRow(
                kind=kind,
                label=kind_label(kind),
                counts=counts if shown else None,
                total=total if shown else None,
                average_hours=average,
            )
        )
    return out


def few_label(settings: RatingsSettings) -> str:
    return f"{settings.min_shown}건 미만"
