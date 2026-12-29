"""예상 성과(안)(`expected_outcomes`)를 공유받은 사람에게 보일 것 (ADR 0123) — 순수 함수. **고른
것만** 싣는다. 공유 화면의 항목은 `share_items`, 문서를 그대로 여는 길(`GET /v1/docs/{id}`·
`/v1/outcomes/{id}`)의 내용은 `shared_content` — 둘 다 `read_doc` 한 곳에서 거른 내용을 쓴다.

고르지 않은 후보는 추천일 뿐이라 받은 사람에게 보이지 않는다(전에는 후보가 모두 한 덩어리로 섞여
나갔다). 종류마다 항목 하나 — key 는 종류 key 라 고른 것이 바뀌어도 그 종류에 단 의견이 남는다.
종류 이름은 받을 때 적어 둔 것을 쓴다 — 설정에서 뺐거나 기능을 꺼도 같은 규칙으로 읽는다.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from rra.domain.models.outcomes import NO_SIMILAR, ORIGIN_LABELS, SimilarRef
from rra.domain.models.shares import ShareItem
from rra.domain.rules.outcomes import BRANCH_LABELS, read_content

NONE_KEY = "chosen"
NONE_TITLE = "예상 성과(안)"
NONE_CHOSEN = "고른 성과 없음"
SOURCE_KEY = "basis_source"
PAGE_NOTICE = "예상 성과(안)입니다. 문서 주인이 고른 것만 보이고, 확정된 성과가 아닙니다."
SHARED_NOTICE = (
    "공유받은 예상 성과(안)입니다. 문서 주인이 고른 것만 보이고, 확정된 성과가 아닙니다."
)


# 받은 사람에게 **남길 칸** — 여기 없는 칸(근거 글·검색 기록·버린 수·물은 종류·짐작한 분야·체크와
# 넣은 기록·제안서 번호 …)과 앞으로 더해질 칸은 나가지 않는다. 과제의 구절(`quote`)은 공유하지 않은
# 제안서의 글이라 뺀다
_SOURCE = ("origin", "title")
# basis 는 항목 key 일 뿐 글이 아니다
_FACTS = ("id", "title", "basis", "basis_titles", "department", "target")
_CANDIDATE = (*_FACTS, "branch", "similar", "difference")
_MORE = (*_FACTS, "kind", "kind_label")


def _only(row: Any, names: tuple[str, ...]) -> dict[str, Any]:
    dumped = row.model_dump(mode="json")
    return {k: dumped[k] for k in names if k in dumped}


def shared_content(content: Mapping[str, Any] | None) -> dict[str, Any]:
    """문서 내용 → 받은 사람에게 보일 내용. 다시 걸러도 같다."""
    read = read_content(content)
    first, more = set(read.chosen), set(read.more_chosen)
    candidates = [_only(c, _CANDIDATE) for c in read.candidates if c.id in first]
    others = [_only(c, _MORE) for c in read.more if c.id in more]
    return {
        "source": _only(read.source, _SOURCE),
        "candidates": candidates,
        "chosen": [c["id"] for c in candidates],
        "more": others,
        "more_chosen": [c["id"] for c in others],
    }


def _block(title: str, facts: list[tuple[str, str]]) -> str:
    rows = (
        f"{name}:{text}" if text[0] == "\n" else f"{name}: {text}" for name, text in facts if text
    )
    return "\n".join([f"「{title}」", *rows])


def _similar(refs: list[SimilarRef]) -> str:
    """비슷한 기존 건 — 한 줄에 하나(제목·기관·연도·자료원, 링크는 다음 줄)."""
    if not refs:
        return NO_SIMILAR
    rows = []
    for r in refs:
        line = " · ".join(p for p in (r.title, r.by, str(r.year or ""), r.source_label) if p)
        rows.append(f"\n- {line}" + (f"\n  {r.url}" if r.url else ""))
    return "".join(rows)


def share_items(content: Mapping[str, Any] | None) -> list[ShareItem]:
    read = read_content(content)
    first, more = set(read.chosen), set(read.more_chosen)
    kinds: dict[str, tuple[str, list[str]]] = {}
    for c in read.candidates:
        if c.id in first:
            facts = [
                ("나온 곳", ", ".join(c.basis_titles)),
                ("쓸 부서", c.department),
                ("적용 대상", c.target),
                ("비슷한 기존 건", _similar(c.similar)),
                ("차이점", c.difference if c.similar else ""),
            ]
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
    items = [
        ShareItem(key=key, title=label, text="\n\n".join(rows))
        for key, (label, rows) in kinds.items()
    ] or [ShareItem(key=NONE_KEY, title=NONE_TITLE, text=NONE_CHOSEN)]
    if read.source.title:
        text = f"{ORIGIN_LABELS[read.source.origin]} 「{read.source.title}」"
        items.append(ShareItem(key=SOURCE_KEY, title="바탕 글", text=text))
    return items
