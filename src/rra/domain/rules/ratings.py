"""문서 한 줄 평가 규칙 (ADR 0131) — 순수 함수. 파일·현재 시각·비밀 보관을 모른다."""

from __future__ import annotations

import hashlib
import hmac
import math

from rra.domain.models.project import kind_label
from rra.domain.models.rating import (
    MIN_SHOWN,
    RatingAnswer,
    RatingBox,
    RatingRow,
    RatingsSettings,
    RatingTally,
    RatingTotals,
)

UNKNOWN_CHOICE = "고를 수 없는 답입니다."


class RatingRejected(ValueError):
    """받지 않는 답 — 메시지는 화면 문구."""


def mark_of(secret: bytes, source: str, doc_id: str) -> str:
    """이미 물은 문서라는 표시 — 서버 비밀로 만든 문서 번호의 지문(HMAC). 비밀이 없으면 문서 번호를
    알아도 견줄 수 없다. 답·사람·시각은 들어가지 않는다."""
    return hmac.new(secret, f"rating:{source}:{doc_id}".encode(), hashlib.sha256).hexdigest()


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


def _merge(a: RatingTally, b: RatingTally) -> RatingTally:
    keys = [*a.counts, *(k for k in b.counts if k not in a.counts)]
    return RatingTally(
        counts={k: a.counts.get(k, 0) + b.counts.get(k, 0) for k in keys},
        hours_count=a.hours_count + b.hours_count,
        hours_sum=round(a.hours_sum + b.hours_sum, 1),
    )


def _settle(box: RatingBox, batch: int) -> RatingBox:
    """모인 답이 한 묶음이 되면 보이는 합계로 옮긴다 — 건수와 시간을 따로 본다."""
    shown, waiting = box.shown, box.waiting
    if sum(waiting.counts.values()) >= batch:
        shown = _merge(shown, RatingTally(counts=waiting.counts))
        waiting = waiting.model_copy(update={"counts": {}})
    if waiting.hours_count >= batch:
        moved = RatingTally(hours_count=waiting.hours_count, hours_sum=waiting.hours_sum)
        shown = _merge(shown, moved)
        waiting = RatingTally(counts=waiting.counts)
    return RatingBox(shown=shown, waiting=waiting)


def add(totals: RatingTotals, kind: str, answer: RatingAnswer, *, batch: int) -> RatingTotals:
    """그 종류에 답 하나를 더한 새 합계 (받은 것은 바꾸지 않는다). 보이는 합계는 답이 `batch` 건
    모일 때만 바뀐다 — 두 번 견줘도 답 한 건이 드러나지 않는다."""
    one = RatingTally(
        counts={answer.choice: 1},
        hours_count=0 if answer.hours is None else 1,
        hours_sum=answer.hours or 0,
    )
    box = totals.get(kind, RatingBox())
    grown = RatingBox(shown=box.shown, waiting=_merge(box.waiting, one))
    return {**totals, kind: _settle(grown, max(batch, MIN_SHOWN))}


def summarize(settings: RatingsSettings, totals: RatingTotals) -> list[RatingRow]:
    """관리자 화면 — 종류별로 보이는 합계만. 모이는 중인 답은 있다는 것도 내지 않는다. 종류를 모두
    더한 수도 내지 않는다."""
    kinds = [*settings.kinds, *sorted(k for k in totals if k not in settings.kinds)]
    out = []
    for kind in kinds:
        tally = totals.get(kind, RatingBox()).shown
        counts = {c.key: tally.counts.get(c.key, 0) for c in settings.choices}
        total = sum(counts.values())
        visible = total >= settings.min_shown
        average = None
        if visible and tally.hours_count >= settings.min_shown:
            average = round(tally.hours_sum / tally.hours_count, 1)
        out.append(
            RatingRow(
                kind=kind,
                label=kind_label(kind),
                counts=counts if visible else None,
                total=total if visible else None,
                average_hours=average,
            )
        )
    return out


def few_label(settings: RatingsSettings) -> str:
    return f"{settings.min_shown}건 미만"


def update_note(settings: RatingsSettings) -> str:
    return f"수는 답이 {settings.min_shown}건 모일 때마다 갱신됩니다({settings.min_shown}건 단위)."
