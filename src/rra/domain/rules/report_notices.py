"""연구보고서 한글 파일을 내보낼 때의 알림과 출처 표기 (ADR 0138) — 순수 함수.

알림은 막지 않는다. 문구는 이 표 한 곳에 있고 화면은 그대로 보인다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from rra.domain.models.final_report import Ref, Reference
from rra.domain.rules.report_layout import ordered_references

_MESSAGES: dict[str, str] = {
    "needs_check": "숫자를 고르지 않아 비워 둔 문단이 {n}곳 있습니다. 고르면 채워집니다.",
    "broken_pointer": "본문에서 가리킨 표·그림이 없어진 자리가 {n}곳 있습니다. "
    "그 자리에 “(없어진 표)”처럼 적혔습니다.",
    "figure_missing": "넣지 못한 그림이 {n}개 있습니다. 제목만 넣었습니다: {names}",
    "figure_shrunk": "본문 폭이나 쪽 높이보다 커서 줄여 넣은 그림이 {n}개 있습니다.",
    "table_shape": "칸의 자리가 맞지 않아 빈칸을 더하거나 합친 칸을 줄인 표가 {n}개 있습니다. "
    "원본과 견주어 확인해 주십시오: {names}",
    "table_too_wide": "칸이 너무 많아 표로 넣지 못하고 글로 적은 표가 {n}개 있습니다: {names}",
    "quote_without_source": "출처를 적지 못한 인용 문단·표·그림이 {n}곳 있습니다. "
    "참고문헌에 그 자료가 있는지 확인해 주십시오.",
    "blank_fields": "빈칸으로 둔 항목이 {n}개 있습니다: {names}",
    "fixed_text": "규정 견본의 정해진 문구는 앱이 넣지 않습니다. 직접 적어 주십시오: {names}",
    "logo": "표지에 로고를 넣지 않았습니다. 점선 상자 자리에 로고를 넣고 상자를 지워 주십시오.",
    "cover_title_small": "제목이 길어 표지의 제목 글자를 줄였습니다.",
    "pages_estimated": "목차의 쪽 번호는 앱이 어림한 값입니다. 한/글에서 연 뒤 목차·표목차·"
    "그림목차마다 [차례 새로 고침]을 하고 확인해 주십시오.",
    "pages_unknown": "쪽을 어림하지 못해 목차의 쪽 번호를 비웠습니다. 한/글에서 연 뒤 목차·"
    "표목차·그림목차마다 [차례 새로 고침]을 해 주십시오.",
    "font_name": "글꼴은 이름만 적었습니다({names}). 이 글꼴이 없는 컴퓨터에서는 다른 글꼴로 "
    "보이고 쪽이 달라질 수 있습니다.",
}
CODES = tuple(_MESSAGES)
MAX_NAMES = 12


@dataclass(frozen=True)
class RenderNotice:
    code: str
    message: str
    count: int = 0
    names: tuple[str, ...] = ()


def notice(code: str, count: int = 0, names: Iterable[str] = ()) -> RenderNotice:
    """`names` 는 문서 주인에게 보일 이름(표·그림 번호, 빈칸 이름). 많으면 앞의 몇 개만 적는다."""
    every = tuple(dict.fromkeys(names))
    shown = ", ".join(every[:MAX_NAMES])
    if len(every) > MAX_NAMES:
        shown += f" 외 {len(every) - MAX_NAMES}개"
    count = count or len(every)
    return RenderNotice(code, _MESSAGES[code].format(n=count, names=shown), count, every)


def reference_numbers(references: list[Reference]) -> dict[str, int]:
    """올린 파일 id → 참고문헌 목록의 번호."""
    out: dict[str, int] = {}
    for n, ref in enumerate(ordered_references(references), 1):
        if ref.source_id:
            out.setdefault(ref.source_id, n)
    return out


def citation(refs: Sequence[Ref], numbers: Mapping[str, int]) -> str:
    """옮긴 글·표·그림의 출처 — "[2, 14쪽; 3, 분석 방법]". 참고문헌에 없는 자료는 뺀다.
    쪽을 모르면 제목으로, 그것도 모르면 번호만."""
    parts: list[str] = []
    for ref in refs:
        n = numbers.get(ref.source)
        if n is None:
            continue
        where = f"{ref.page}쪽" if ref.page else (ref.heading or "").strip()
        text = f"{n}, {where}" if where else str(n)
        if text not in parts:
            parts.append(text)
    return f"[{'; '.join(parts)}]" if parts else ""
