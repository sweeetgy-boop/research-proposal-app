"""보고서 화면의 "계획했던 성과" (ADR 0124) — 예상 성과(안)에서 사용자가 **고른 것만** 완료보고서의
네 칸(지식재산권·논문·시제품·기타성과)으로 묶는다.

읽기 전용 참고다 — 보고서 값·한글 파일·홍보문·발표자료에 넣지 않는다(실제 실적은 사용자가 직접
적는다). 어느 종류가 어느 묶음인지는 설정(`config/outcomes.yaml kinds[].report_group`)이고, 설정에서
빠진 종류의 옛 후보는 받을 때의 이름으로 "기타성과"에 둔다.

문서가 여러 개면 모두 합치고, 같은 종류에서 제목이 같은 것은 한 번만 보인다 — 공백·문장부호
차이만 무시하고 숫자 사이 기호는 남긴다("1.5톤"≠"15톤", `promo_disclosure.title_key`). 낱말
겹침으로는 합치지 않는다 — 사용자가 고른 둘을 앱이 하나로 줄이면 고른 것이 사라져 보인다.
순수 함수.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from pydantic import BaseModel, ConfigDict

from rra.domain.models.outcome_kinds import OutcomeKind
from rra.domain.models.outcomes import OutcomesContent
from rra.domain.rules.promo_disclosure import title_key

# 묶음 — key 는 별지 제6호서식의 항목 key(`ReportGroup`), 이름은 화면 문구. 보이는 순서도 이것
GROUP_LABELS: dict[str, str] = {
    "intellectual_property": "지식재산권",
    "papers": "논문",
    "prototype": "시제품",
    "other_outcomes": "기타성과",
}
OTHER_GROUP = "other_outcomes"


class PlannedItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str
    kind_label: str


class PlannedGroup(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    items: tuple[PlannedItem, ...]


def _chosen(content: OutcomesContent) -> list[tuple[str, str, str]]:
    """고른 후보 — (종류 key, 받을 때의 종류 이름, 제목)."""
    first, more = set(content.chosen), set(content.more_chosen)
    return [
        *((c.branch, "", c.title) for c in content.candidates if c.id in first),
        *((c.kind, c.kind_label, c.title) for c in content.more if c.id in more),
    ]


def lost_choice(content: OutcomesContent) -> bool:
    """고른 기록은 있는데 그 후보를 읽지 못한 것이 있나(깨진 줄은 모델이 그 줄만 버린다)."""
    first, more = {c.id for c in content.candidates}, {c.id for c in content.more}
    return not (first.issuperset(content.chosen) and more.issuperset(content.more_chosen))


def planned_outcomes(
    contents: Iterable[OutcomesContent], kinds: Sequence[OutcomeKind]
) -> list[PlannedGroup]:
    """고른 것이 있는 묶음만, 서식의 순서로. 묶음 안은 설정의 종류 순서 → 준 문서의 순서."""
    order = {k.key: n for n, k in enumerate(kinds)}
    known = {k.key: k for k in kinds}
    seen: set[tuple[str, str]] = set()
    found: list[tuple[str, int, PlannedItem]] = []
    for content in contents:
        for key, saved_label, title in _chosen(content):
            mark = (key, title_key(title) or title.strip())
            if not title.strip() or mark in seen:
                continue
            seen.add(mark)
            kind = known.get(key)
            item = PlannedItem(title=title, kind_label=kind.label if kind else saved_label)
            group = kind.report_group if kind else OTHER_GROUP
            found.append((group, order.get(key, len(order)), item))
    found.sort(key=lambda row: row[1])
    groups = [
        PlannedGroup(key=g, label=label, items=tuple(i for at, _, i in found if at == g))
        for g, label in GROUP_LABELS.items()
    ]
    return [g for g in groups if g.items]
