"""앱이 넣은 "예상 성과(안): …" 줄 (ADR 0123) — 순수 함수.

예상 성과(안)에서 고른 것을 제안서·연구계획서에 넣을 때 줄 머리에 늘 이 말이 붙는다. 계획일 뿐
실적도 과제 내용도 아니므로, 문서 글을 근거로 새 글을 쓰는 기능(예상 성과 추천·특허 문서·홍보문·
발표자료·연구계획서 초안)은 이 줄을 근거에서 뺀다. 문서 자체(화면·한글 파일·검토)에는 그대로 있다.
"""

from __future__ import annotations

from collections.abc import Iterable

APPLIED_PREFIX = "예상 성과(안):"


def is_planned(line: object) -> bool:
    return isinstance(line, str) and line.strip().startswith(APPLIED_PREFIX)


def without_planned(lines: Iterable[str]) -> list[str]:
    return [ln for ln in lines if not is_planned(ln)]
