"""출처 — 자료의 조각을 가리키고, 사람이 읽는 글로 푼다 (ADR 0137). 순수 함수."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from rra.domain.models.final_report import Ref
from rra.domain.models.final_report_work import SourceEntry
from rra.domain.models.source_doc import SourceBlock, SourceDoc
from rra.domain.rules.report_layout import POINTER

_NUMBERING = re.compile(
    r"^\s*(?:제\s*\d+\s*[장절항]|\d+(?:[.\-]\d+)*[.)]?|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩIVX]+\s*[.\-]|[가-하][.)]"
    r"|부록\s*(?:\d+|[A-Z])?\s*[:.]?)\s+"
)
_SPACES = re.compile(r"\s+")


def one_line(text: str) -> str:
    return _SPACES.sub(" ", text or "").strip()


def bare_title(text: str) -> str:
    """제목에서 번호를 뗀 글 — "제 2 장 점검 현황" → "점검 현황". 번호뿐이면 그대로."""
    line = one_line(text)
    return _NUMBERING.sub("", line, count=1).strip() or line


def key_of(source: str, block: str) -> str:
    return f"{source}:{block}"


def split_key(key: str) -> tuple[str, str]:
    source, _, block = key.partition(":")
    return source, block


def ref_of(source: str, block: SourceBlock) -> Ref:
    heading = block.text if block.kind == "heading" else (block.path[-1] if block.path else None)
    shown = one_line(heading or "")[:200] or None
    return Ref(source=source, block=block.id, page=block.page, heading=shown)


def known(refs: Iterable[Ref], docs: Mapping[str, SourceDoc]) -> list[Ref]:
    """자료에 있는 조각만, 같은 것은 한 번."""
    ids = {sid: {b.id for b in doc.blocks} for sid, doc in docs.items()}
    out: dict[tuple[str, str], Ref] = {}
    for r in refs:
        if r.block in ids.get(r.source, ()):
            out.setdefault((r.source, r.block), r)
    return list(out.values())


def shown(refs: Iterable[Ref], sources: Iterable[SourceEntry]) -> list[str]:
    """화면·한글 파일·공유에 보일 출처 — "<자료 이름> 12쪽" · "<자료 이름> 「점검 현황」".
    조각 번호와 원문은 없다."""
    names = {s.id: s.title or s.name for s in sources}
    out: list[str] = []
    for r in refs:
        name = names.get(r.source, "뺀 자료")
        if r.page is not None:
            text = f"{name} {r.page}쪽"
        elif r.heading:
            text = f"{name} 「{r.heading}」"
        else:
            text = name
        if text not in out:
            out.append(text)
    return out


def strip_pointers(text: str) -> str:
    return one_line(POINTER.sub(" ", text))
