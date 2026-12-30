"""연구보고서 한글 파일을 내보낼 때의 알림과 출처 표기 (ADR 0138) — 순수 함수.

알림은 막지 않는다. 문구는 이 표 한 곳에 있고 화면은 그대로 보인다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from rra.domain.models.final_report import Chapter, FinalReport, Paragraph, Ref, Reference
from rra.domain.models.final_report_settings import ReportLayout
from rra.domain.rules.report_layout import (
    Numbered,
    ordered_references,
    paragraphs,
    reading_blocks,
    unknown_bibliographic,
)

_MESSAGES: dict[str, str] = {
    "needs_check": "자료마다 다른 숫자 때문에 비워 둔 문단이 {n}곳 있습니다. "
    "숫자를 고른 뒤 고른 숫자로 다시 쓰기를 누르면 채웁니다.",
    "needs_hand": "고른 숫자로 다시 쓰지 못한 문단이 {n}곳 있습니다. 직접 적어 주십시오.",
    "number_left": "고르지 않은 숫자를 쓴 것으로 보이는 문장이 {n}곳 남아 있습니다. 표시한 문장을 "
    "고른 숫자와 견주어 고쳐 주십시오.",
    "number_open": "자료마다 다른 숫자를 쓴 문장이 {n}곳 있습니다. 어느 숫자가 맞는지 고른 뒤 고른 "
    "숫자로 다시 쓰기를 눌러 주십시오.",
    "number_derived": "고르지 않은 숫자로 셈한 것일 수 있는 문장이 {n}곳 있습니다. 표시한 문장의 "
    "나머지·비율을 고른 숫자로 다시 셈해 주십시오.",
    "number_objects": "고르지 않은 숫자가 든 표·그림이 {n}개 있습니다. 자료의 것이라 고치지 않고 "
    "그 아래에 고른 숫자를 적었습니다.",
    "number_titles": "고르지 않은 숫자가 든 제목이 {n}개 있습니다. 직접 고쳐 주십시오.",
    "checks_left": "원문과 견주어 볼 표시가 {n}곳 남아 있습니다.",
    "untitled": "자료에 제목이 없어 제목을 비워 둔 표·그림이 {n}개 있습니다. 직접 적어 주십시오.",
    "chapter_failed": "다 쓰지 못한 장이 {n}개 있습니다. 지금까지 쓴 것만 넣었습니다: {names}",
    "chapter_empty": "내용이 없는 장·부록이 {n}개 있습니다. 제목만 넣었습니다: {names}",
    "broken_pointer": "본문에서 가리킨 표·그림이 없어진 자리가 {n}곳 있습니다. "
    "그 자리에 “(없어진 표)”처럼 적혔습니다.",
    "figure_missing": "넣지 못한 그림이 {n}개 있습니다. 제목만 넣었습니다: {names}",
    "figure_shrunk": "본문 폭이나 쪽 높이보다 커서 줄여 넣은 그림이 {n}개 있습니다.",
    "table_shape": "칸의 자리가 맞지 않아 빈칸을 더하거나 합친 칸을 줄인 표가 {n}개 있습니다. "
    "원본과 견주어 확인해 주십시오: {names}",
    "table_too_wide": "칸이 너무 많아 표로 넣지 못하고 글로 적은 표가 {n}개 있습니다: {names}",
    "quote_without_source": "출처를 적지 못했거나 일부만 적은 인용 문단·표·그림이 {n}곳 있습니다. "
    "참고문헌에 그 자료가 있는지 확인해 주십시오.",
    "blank_fields": "빈칸으로 둔 항목이 {n}개 있습니다: {names}",
    "people_nameless": "이름이 없는 연구진 줄이 {n}개 있습니다. 적힌 것만 넣었습니다.",
    "unknown_fields": "지금 서식에 없는 서지자료 칸의 값 {n}개를 넣지 못했습니다: {names}",
    "fixed_text": "규정 견본의 정해진 문구는 앱이 넣지 않습니다. 직접 적어 주십시오: {names}",
    "logo": "표지에 로고를 넣지 않았습니다. 점선 상자 자리에 로고를 넣고 상자를 지워 주십시오.",
    "cover_title_small": "제목이 길어 표지의 제목 글자를 줄였습니다.",
    "cover_overflow": "표지의 자리보다 긴 글이 {n}개 있어 넘치거나 잘려 보일 수 있습니다: {names}",
    "spine": "책등은 겉표지 다음 쪽에 띠로 넣었습니다. 표지를 인쇄할 때 옆면에 쓰고 "
    "그 쪽은 빼 주십시오.",
    "pages_estimated": "목차의 쪽 번호는 앱이 어림한 값입니다. 한/글에서 연 뒤 목차·표목차·"
    "그림목차마다 [차례 새로 고침]을 하고 확인해 주십시오.",
    "pages_unknown": "쪽을 어림하지 못해 목차의 쪽 번호를 비웠습니다. 한/글에서 연 뒤 목차·"
    "표목차·그림목차마다 [차례 새로 고침]을 해 주십시오.",
    "font_name": "글꼴은 이름만 적었습니다({names}). 이 글꼴이 없는 컴퓨터에서는 다른 글꼴로 "
    "보이고 쪽이 달라질 수 있습니다.",
}
NUMBER_OPEN = "자료마다 다른 숫자입니다. 어느 숫자가 맞는지 골라 주십시오."
NUMBER_DERIVED = "고르지 않은 숫자로 셈한 값일 수 있습니다. 고른 숫자로 다시 셈해 보십시오."
NUMBER_LEFT = "고르지 않은 숫자가 남아 있습니다. 고른 숫자와 견주어 보십시오."
# 옮겨 온 문장 — 그 숫자가 맞는지는 사람이 안다
NUMBER_MOVED = "고르지 않은 숫자일 수 있습니다. 이 숫자인지 확인해 주십시오."
# 저장할 때 앱이 맞추는 숫자 표시(`number_marks`) → 알림. 나머지 표시와 따로 센다
_NUMBER_MARKS = {
    NUMBER_LEFT: "number_left",
    NUMBER_MOVED: "number_left",
    NUMBER_OPEN: "number_open",
    NUMBER_DERIVED: "number_derived",
}
CODES = tuple(_MESSAGES)
MAX_NAMES = 12
_NAME_CHARS = 60  # 알림에 적는 이름 하나의 길이


@dataclass(frozen=True)
class RenderNotice:
    code: str
    message: str
    count: int = 0
    names: tuple[str, ...] = ()


def notice(code: str, count: int = 0, names: Iterable[str] = ()) -> RenderNotice:
    """`names` 는 문서 주인에게 보일 이름(표·그림 번호, 빈칸 이름). 많으면 앞의 몇 개만 적는다."""
    every = tuple(dict.fromkeys(_short(n) for n in names))
    shown = ", ".join(every[:MAX_NAMES])
    if len(every) > MAX_NAMES:
        shown += f" 외 {len(every) - MAX_NAMES}개"
    count = count or len(every)
    return RenderNotice(code, _MESSAGES[code].format(n=count, names=shown), count, every)


def _short(name: str) -> str:
    flat = " ".join(name[: _NAME_CHARS * 4].split())
    return flat if len(flat) <= _NAME_CHARS else flat[: _NAME_CHARS - 1] + "…"


def reference_numbers(references: list[Reference]) -> dict[str, int]:
    """올린 파일 id → 참고문헌 목록의 번호."""
    out: dict[str, int] = {}
    for n, ref in enumerate(ordered_references(references), 1):
        if ref.source_id:
            out.setdefault(ref.source_id, n)
    return out


@dataclass(frozen=True)
class Citation:
    """옮긴 글의 출처 표기. `missing` 은 참고문헌에 없어 적지 못한 자료의 수."""

    text: str = ""  # "[2, 14쪽; 3, 분석 방법]"
    missing: int = 0

    # 글처럼 쓰면(`if citation(…)`, f"{citation(…)}") 조용히 틀린다 — 바로 드러나게 막는다
    def __bool__(self) -> bool:
        raise TypeError("Citation 은 글이 아니다 — .text 나 .missing 을 쓴다")

    def __str__(self) -> str:
        raise TypeError("Citation 은 글이 아니다 — .text 나 .missing 을 쓴다")


def citation(refs: Sequence[Ref], numbers: Mapping[str, int]) -> Citation:
    """옮긴 글·표·그림의 출처 — 화면과 파일이 함께 쓴다. 쪽을 모르면 제목으로, 그것도 모르면
    번호만. 참고문헌에 없는 자료는 적지 못하고 센다."""
    parts: list[str] = []
    missing: set[str] = set()
    for ref in refs:
        n = numbers.get(ref.source)
        if n is None:
            missing.add(ref.source)
            continue
        where = f"{ref.page}쪽" if ref.page else (ref.heading or "").strip()
        text = f"{n}, {where}" if where else str(n)
        if text not in parts:
            parts.append(text)
    return Citation(f"[{'; '.join(parts)}]" if parts else "", len(missing))


def _empty(p: Paragraph) -> bool:
    return bool(p.needs) and not p.text.strip()


def left_notices(report: FinalReport) -> list[RenderNotice]:
    every = Counter(_NUMBER_MARKS.get(c.reason) for _, p in paragraphs(report) for c in p.checks)
    return [notice(c, every[c]) for c in dict.fromkeys(_NUMBER_MARKS.values()) if every[c]]


def _other_checks(texts: Iterable[Paragraph]) -> int:
    return sum(c.reason not in _NUMBER_MARKS for p in texts for c in p.checks)


def content_notices(
    report: FinalReport, layout: ReportLayout, numbered: Numbered
) -> list[RenderNotice]:
    """보고서의 내용만 보고 알 수 있는 알림 — 파일의 형식과 관계없다."""
    texts = [p for _, p in paragraphs(report)]
    numbers = reference_numbers(report.references)
    unsourced = sum(not p.refs or citation(p.refs, numbers).missing > 0
                    for p in texts if p.quote and p.text.strip())  # fmt: skip
    unsourced += sum(citation(b.refs, numbers).missing > 0
                     for b in reading_blocks(report) if not isinstance(b, Paragraph))  # fmt: skip

    def name(id_: str) -> str:
        return numbered.text(numbered.headings.get(id_, ""))

    failed = [c for c in report.chapters if c.status in ("failed", "writing")]
    empty = [name(c.id) for c in report.chapters if c not in failed and not _written(c)]
    empty += [name(a.id) for a in report.appendices if not any(map(_shown, a.blocks))]
    front = report.front
    people = [(r.name, r.role + r.rank + r.affiliation) for r in front.researchers]
    people += [(p.name, p.part + p.note) for p in front.participation]
    lost = unknown_bibliographic(report, layout)
    found = [
        notice("needs_check", sum(_empty(p) and "hand" not in p.needs for p in texts)),
        notice("needs_hand", sum("hand" in p.needs for p in texts)),
        *left_notices(report),
        notice("checks_left", _other_checks(texts)),
        notice(
            "untitled",
            sum(
                not b.title.strip() for b in reading_blocks(report) if not isinstance(b, Paragraph)
            ),
        ),
        notice("chapter_failed", len(failed), [name(c.id) for c in failed]),
        notice("chapter_empty", len(empty), empty),
        notice("broken_pointer", len(numbered.broken)),
        notice("quote_without_source", unsourced),
        notice("people_nameless", sum(not n.strip() and bool(more.strip()) for n, more in people)),
        notice("unknown_fields", len(lost), lost),
    ]
    return [n for n in found if n.count]


def _shown(block: object) -> bool:
    return not isinstance(block, Paragraph) or bool(block.text.strip() or block.needs)


def _written(chapter: Chapter) -> bool:
    return any(_shown(b) for s in chapter.sections for b in s.blocks)
