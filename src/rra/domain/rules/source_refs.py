"""출처 — 자료의 조각을 가리키고, 사람이 읽는 글로 푼다 (ADR 0137). 순수 함수."""

from __future__ import annotations

import re
from collections.abc import Iterable

from rra.domain.models.final_report import Ref
from rra.domain.models.source_doc import SourceBlock
from rra.domain.rules.report_layout import POINTER

_NUMBERING = re.compile(
    r"^\s*(?:제\s*\d+\s*[장절항]|\d+(?:[.\-]\d+)*[.)]?|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩIVX]+\s*[.\-]|[가-하][.)]"
    r"|부록\s*(?:\d+|[A-Z]|[가-하](?=[.):\s]))?\s*[:.)]?)\s+"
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


def join_sources(refs: Iterable[Ref]) -> str:
    """여러 자료를 근거로 쓴 글의 자료 이름 — "src1+src2"."""
    return "+".join(dict.fromkeys(r.source for r in refs))


def sources_of(name: str) -> list[str]:
    return name.split("+")


def book_names(names: Iterable[str]) -> dict[str, str]:
    """AI 에 보일 자료 이름표 — "자료 1", 두 자료로 쓴 본문이면 "자료 1·자료 2"."""
    names = list(dict.fromkeys(names))
    found = dict.fromkeys(s for name in names for s in sources_of(name))
    one = {s: f"자료 {n}" for n, s in enumerate(found, 1)}
    return {name: "·".join(one[s] for s in sources_of(name)) for name in names}


def strip_pointers(text: str) -> str:
    return one_line(POINTER.sub(" ", text))
