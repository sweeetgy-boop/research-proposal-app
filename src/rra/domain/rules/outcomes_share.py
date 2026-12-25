"""예상 성과(안)(`expected_outcomes`)의 공유 본문 (ADR 0123) — 순수 함수. **고른 것만** 싣는다.

고르지 않은 후보는 추천일 뿐이라 받은 사람에게 보이지 않는다(전에는 후보가 모두 한 덩어리로 섞여
나갔다). 종류마다 항목 하나 — key 는 종류 key 라 고른 것이 바뀌어도 그 종류에 단 의견이 남는다.
종류 이름은 받을 때 적어 둔 것을 쓴다 — 설정에서 뺐거나 기능을 꺼도 같은 규칙으로 읽는다.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from rra.domain.models.shares import ShareItem
from rra.domain.rules.outcomes import BRANCH_LABELS, read_content

NONE_KEY = "chosen"
NONE_TITLE = "예상 성과(안)"
NONE_CHOSEN = "고른 성과 없음"


def _block(title: str, facts: list[tuple[str, str]]) -> str:
    return "\n".join([f"「{title}」", *(f"{name}: {text}" for name, text in facts if text)])


def share_items(content: Mapping[str, Any] | None) -> list[ShareItem]:
    read = read_content(content)
    first, more = set(read.chosen), set(read.more_chosen)
    kinds: dict[str, tuple[str, list[str]]] = {}
    for c in read.candidates:
        if c.id in first:
            facts = [("나온 곳", ", ".join(c.basis_titles)), ("차이점", c.difference)]
            row = kinds.setdefault(c.branch, (BRANCH_LABELS[c.branch], []))
            row[1].append(_block(c.title, facts))
    for k in read.more:
        if k.id in more:
            facts = [
                ("나온 곳", ", ".join(k.basis_titles)),
                ("쓸 부서", k.department),
                ("적용 대상", k.target),
            ]
            kinds.setdefault(k.kind, (k.kind_label, []))[1].append(_block(k.title, facts))
    if not kinds:
        return [ShareItem(key=NONE_KEY, title=NONE_TITLE, text=NONE_CHOSEN)]
    return [
        ShareItem(key=key, title=label, text="\n\n".join(rows))
        for key, (label, rows) in kinds.items()
    ]
