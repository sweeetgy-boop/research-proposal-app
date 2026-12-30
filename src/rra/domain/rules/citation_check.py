"""인용 표시와 출처 점검 (ADR 0137) — 순수 함수.

- 원문과 이어서 같은 글이 정한 글자 수(빈칸 제외)를 넘으면 앱이 그 구절을 “ ” 로 묶는다. 낱말
  가운데에서 시작하거나 끝나지 않는다. AI 가 붙인 “ ” 는 믿지 않고 떼어 낸 뒤 다시 본다.
- 점검(`report_check`)은 **출처가 없는 문단과 그대로 옮긴 구절**을 찾을 뿐이다. 표절인지는
  말하지 않는다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from rra.domain.models.final_report import FinalReport, Paragraph
from rra.domain.models.source_doc import SourceDoc
from rra.domain.rules import report_checks, report_layout
from rra.domain.rules.report_layout import POINTER

_MARKS = "“”"
_WORD = re.compile(r"\S+")
_JUNK = "\"'‘’「」『』.,;:!?"


def _flat(text: str) -> tuple[str, list[int]]:
    """빈칸과 따옴표를 뺀 글과, 글자마다 원래 자리."""
    kept = [(ch, i) for i, ch in enumerate(text) if not ch.isspace() and ch not in _MARKS]
    return "".join(ch for ch, _ in kept), [i for _, i in kept]


def grams(texts: Iterable[str], size: int) -> set[str]:
    out: set[str] = set()
    for text in texts:
        flat, _ = _flat(text)
        out.update(flat[i : i + size] for i in range(len(flat) - size + 1))
    return out


def same_runs(text: str, known: set[str], size: int) -> list[tuple[int, int]]:
    """원문과 size 자 이상 이어서 같은 자리들 — 온 낱말로 줄인 (시작, 끝)."""
    flat, at = _flat(text)
    runs: list[list[int]] = []
    for i in range(len(flat) - size + 1):
        if flat[i : i + size] in known:
            if runs and i <= runs[-1][1]:
                runs[-1][1] = i + size
            else:
                runs.append([i, i + size])
    out = []
    for a, b in runs:
        start, end = at[a], at[b - 1] + 1
        words = [m.span() for m in _WORD.finditer(text) if m.start() >= start]
        # 끝 낱말은 어미가 달라도 앞부분이 같다 — 온 낱말까지만 묶는다
        inside = [w for w in words if w[1] <= end or not text[w[0] : w[1]].strip(_JUNK + _MARKS)]
        inside = [w for w in inside if w[1] <= end]
        if inside:
            out.append((inside[0][0], inside[-1][1]))
    return out


_SENTENCE_GAP = re.compile(r"(?<=[^\d\s][.!?])\s+")


def _by_sentence(text: str, start: int, end: int) -> Iterable[tuple[int, int]]:
    """한 인용이 문장을 넘지 않게 나눈 자리들 — 부호가 앞 문장에서 열려 뒤 문장에서 닫히면 문장
    하나를 고치거나 뺄 때 한쪽만 남는다."""
    for gap in _SENTENCE_GAP.finditer(text, start, end):
        yield start, gap.start()
        start = gap.end()
    yield start, end


def mark_quotes(
    text: str, sources: Iterable[str], size: int, marks: tuple[str, str] = ("“", "”")
) -> tuple[str, bool]:
    """(“ ” 를 붙인 글, 인용이 있는가)."""
    clean = "".join(ch for ch in text if ch not in _MARKS)
    known = grams(sources, size)
    pieces: list[str] = []
    last, quoted = 0, False
    runs = same_runs(clean, known, size)
    for start, end in (part for run in runs for part in _by_sentence(clean, *run)):
        span = clean[start:end]
        if POINTER.search(span) or len(_flat(span)[0]) < max(8, size // 2):
            continue
        tail = ""
        while span and span[-1] in ".,;":  # 마침표는 밖에
            span, tail = span[:-1], span[-1] + tail
        pieces += [clean[last:start], marks[0], span, marks[1], tail]
        last, quoted = end, True
    return "".join([*pieces, clean[last:]]), quoted


@dataclass(frozen=True)
class Unsourced:
    paragraph: str
    where: str  # 장·절 id, summary.<key> …
    text: str


@dataclass(frozen=True)
class Copied:
    paragraph: str
    where: str
    text: str  # 원문과 같은 구절


@dataclass(frozen=True)
class Mismatched:
    """직접 고쳐 쓴 글이 그 문단에 남은 출처와 이어지지 않는다."""

    paragraph: str
    where: str
    text: str


@dataclass(frozen=True)
class CitationReport:
    paragraphs: int
    unsourced: tuple[Unsourced, ...]
    copied: tuple[Copied, ...]
    mismatched: tuple[Mismatched, ...] = ()


def _outside_quotes(text: str) -> str:
    return re.sub(r"“[^”]*”", " ¶ ", text)


def _filled(report: FinalReport, where: str, text: str) -> bool:
    """사용자가 확인한 제목·기간을 그대로 옮긴 칸 — 쓴 글이 아니라 출처를 찾지 않는다."""
    key = where.removeprefix("summary.")
    return key in ("title", "period") and text.strip() == getattr(report.front, key).strip()


def report_check(
    report: FinalReport, docs: Mapping[str, SourceDoc], size: int, least_shared: float = 0.0
) -> CitationReport:
    """least_shared: 직접 고친 문단의 낱말 가운데 출처의 글에 있는 비율이 이보다 적으면 알린다."""
    unsourced: list[Unsourced] = []
    copied: list[Copied] = []
    strayed: list[Mismatched] = []
    bodies: list[tuple[str, Paragraph, str]] = []
    total = 0
    for where, p in report_layout.paragraphs(report):
        if not p.text.strip():
            continue
        total += 1
        if not p.refs and not _filled(report, where, p.text):
            unsourced.append(Unsourced(p.id, where, p.text[:300]))
        if p.origin == "user" and (found := texts_of(p.refs, docs)):
            if report_checks.share(p.text, found) < least_shared:
                strayed.append(Mismatched(p.id, where, p.text[:300]))
        if p.origin != "source":  # 부록에 원문을 그대로 실은 것은 옮긴 것임이 분명하다
            bodies.append((where, p, _outside_quotes(p.text)))
    mine = grams((t for _, _, t in bodies), size)
    shared: set[str] = set()
    for doc in docs.values():
        for block in doc.blocks:
            flat, _ = _flat(block.text)
            shared.update(
                g for i in range(len(flat) - size + 1) if (g := flat[i : i + size]) in mine
            )
    for where, p, text in bodies:
        copied += [Copied(p.id, where, text[a:b]) for a, b in same_runs(text, shared, size)]
    return CitationReport(total, tuple(unsourced), tuple(copied), tuple(strayed))


def texts_of(refs: Sequence, docs: Mapping[str, SourceDoc]) -> list[str]:
    out = []
    for r in refs:
        block = docs[r.source].block(r.block) if r.source in docs else None
        if block is not None:
            out.append(block.text)
            if block.table is not None:
                out.append(" ".join(c.text for c in block.table.cells))
    return out
