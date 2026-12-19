"""과제 기한 묶기 (ADR 0092) — 여러 곳에서 온 기한을 날짜순 한 목록으로, 다음 기한 고르기.
순수 함수.

과제 폴더 자체가 내는 기한은 완료예정일 하나뿐이다(`own_deadlines`). 규정 기한(착수 보고·중간
보고 …)은 다른 기능이 같은 모양(`Deadline`)으로 더한다. 같은 key 가 두 번 오면 오류다(조용히 덮지
않는다).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date

from rra.domain.models.project import Deadline, Project

DUE_KEY = "due_on"
DUE_LABEL = "완료예정일"


class DeadlineConflict(ValueError):
    """같은 key 의 기한이 두 번 왔다."""


def own_deadlines(project: Project) -> list[Deadline]:
    """과제 폴더가 아는 기한 — 완료예정일(있을 때만)."""
    if project.due_on is None:
        return []
    return [Deadline(key=DUE_KEY, label=DUE_LABEL, date=project.due_on)]


def merge_deadlines(*groups: Iterable[Deadline]) -> list[Deadline]:
    """날짜순(같은 날은 key 순) 한 목록. 같은 key 가 겹치면 DeadlineConflict."""
    seen: dict[str, Deadline] = {}
    for group in groups:
        for item in group:
            if item.key in seen:
                raise DeadlineConflict(f"기한 key 가 겹칩니다: {item.key}")
            seen[item.key] = item
    return sorted(seen.values(), key=lambda d: (d.date, d.key))


def merge_tolerant(
    own: Iterable[Deadline], sources: Mapping[str, Iterable[Deadline]]
) -> tuple[list[Deadline], dict[str, list[str]]]:
    """과제 자체의 기한(`own`)에 기능이 낸 기한(`sources` — {기능 이름: 기한들})을 합친다.
    이미 있는 key 와 겹치는 기한은 버리고(먼저 온 것이 남는다) 버린 key 를 기능 이름별로 돌려준다 —
    한 기능의 잘못이 과제 화면 전체를 막지 않게. 돌려주는 목록은 날짜순."""
    seen: dict[str, Deadline] = {d.key: d for d in own}
    dropped: dict[str, list[str]] = {}
    for name, group in sources.items():
        for item in group:
            if item.key in seen:
                dropped.setdefault(name, []).append(item.key)
            else:
                seen[item.key] = item
    return sorted(seen.values(), key=lambda d: (d.date, d.key)), dropped


def next_deadline(deadlines: Iterable[Deadline], today: date) -> Deadline | None:
    """오늘이거나 오늘 뒤의 기한 가운데 가장 이른 것. 모두 지났으면 None."""
    coming = [d for d in deadlines if d.date >= today]
    return min(coming, key=lambda d: (d.date, d.key)) if coming else None


def days_left(deadline: Deadline, today: date) -> int:
    """오늘부터 남은 날 수 (지났으면 음수)."""
    return (deadline.date - today).days
