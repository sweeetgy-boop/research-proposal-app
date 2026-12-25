"""앱이 넣은 "예상 성과(안): …" 줄 (ADR 0123) — 순수 함수.

예상 성과(안)에서 고른 것을 제안서·연구계획서에 넣을 때 줄 머리에 늘 이 말이 붙는다. 계획일 뿐
실적도 과제 내용도 아니므로, 문서 글을 근거로 새 글을 쓰는 기능(예상 성과 추천·특허 문서·홍보문·
발표자료·연구계획서 초안)은 이 줄을 근거에서 뺀다. 문서 자체(화면·한글 파일·검토)에는 그대로 있다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

APPLIED_PREFIX = "예상 성과(안):"


def is_planned(line: object) -> bool:
    return isinstance(line, str) and line.strip().startswith(APPLIED_PREFIX)


def drop_planned(value: Any) -> Any:
    """값(글·목록·표 행) 안에서 그 줄만 뺀 값. **줄 단위**다 — 사용자가 여러 줄로 쓴 글의 첫 줄이 이
    말로 시작해도 나머지 줄은 남는다. 글자가 아닌 값과 그런 줄이 없는 글은 그대로다.

    줄바꿈을 한 줄로 합치는 정리(`sanitize`·`flat` …)보다 **먼저** 부른다."""
    if isinstance(value, str):
        lines = value.splitlines()
        if not any(is_planned(ln) for ln in lines):
            return value
        return "\n".join(ln for ln in lines if not is_planned(ln))
    if isinstance(value, Mapping):
        return {k: drop_planned(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return without_planned(value)
    return value


def without_planned(lines: Iterable[Any]) -> list[Any]:
    """목록에서 그 줄을 뺀 것 — 줄을 빼고 빈 글이 된 요소도 뺀다."""
    out = []
    for ln in lines:
        kept = drop_planned(ln)
        if kept is ln or not isinstance(kept, str) or kept.strip():
            out.append(kept)
    return out
