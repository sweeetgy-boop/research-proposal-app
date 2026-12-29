"""출처 — 자료의 조각을 가리키고, 사람이 읽는 글로 푼다 (ADR 0137). 순수 함수."""

from __future__ import annotations

import re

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


def strip_pointers(text: str) -> str:
    return one_line(POINTER.sub(" ", text))
