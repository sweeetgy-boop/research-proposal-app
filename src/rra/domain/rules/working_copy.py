"""④ 임시 저장(작업 사본)을 누가 바꿔도 되는가 (ADR 0143). 순수 함수.

사본은 제안서 하나에 하나라 두 창이 함께 쓴다. 창은 자기가 아는 사본의 표식(`mark`)을 함께
보내고, 저장된 사본이 그것과 다르면 남의 글이므로 덮거나 지우지 않는다. 표식은 글에서 셈하며
파일에 적지 않는다(사본의 꼴은 그대로)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Any

from rra.domain.models.draft import Section

CONFLICT_CODE = "working_conflict"
CONFLICT = "다른 창에서 임시 저장한 글이 있어 덮지 않았습니다."


def mark(copy: Mapping[str, Any] | None) -> str:
    """사본의 글을 가리키는 표식. 사본이 없으면 빈 글. 기준 버전과 시각은 넣지 않는다 —
    그림만 바뀐 새 버전 위로 옮긴 사본은 같은 글이다."""
    if not copy:
        return ""
    text = json.dumps(
        [copy.get("sections") or [], copy.get("note") or ""], ensure_ascii=False, sort_keys=True
    )
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def may_replace(stored: Mapping[str, Any] | None, seen: str | None) -> bool:
    """저장된 사본을 바꾸거나 지워도 되는가. seen = 그 창이 아는 표식("" = 없는 줄 안다),
    None = 견주지 않는다(편집 화면·옛 화면)."""
    return not stored or seen is None or mark(stored) == seen


def same_texts(old: Sequence[Section], new: Sequence[Section]) -> bool:
    """두 버전의 글이 같은가 — 그림·사진·표시만 바뀐 버전이면 쓰던 글을 그대로 얹을 수 있다."""
    return _texts(old) == _texts(new)


def fits(written_on: Sequence[Section] | None, new: Sequence[Section]) -> bool:
    """사본을 새 버전 위로 옮겨도 되는가 — 사본을 쓰기 시작한 버전의 글이 새 버전과 같을 때만.
    그 사이 다른 창이 글을 바꿨으면 옛 번호를 남겨, 저장할 때 409 로 알게 한다."""
    return written_on is not None and same_texts(written_on, new)


def _texts(sections: Sequence[Section]) -> dict[str, list[str]]:
    return {s.key: [x.text for x in s.sentences] for s in sections}
