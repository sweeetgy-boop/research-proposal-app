"""연구보고서 본문 쓰기 — 근거 묶기와 문단 검증 (ADR 0137). 순수 함수.

AI 에는 절 하나에 배정한 자료 조각만 보낸다. 답의 문단은 **그 문단이 적은 조각의 글로만** 검사한다.
- 묶음 밖의 표식, 지어낸 수·이름·출처(`invented_claims`), 자료에 없는 결과형 표현, 근거와 말이
  이어지지 않는 문장, 옛 표 번호를 옮긴 문장은 떨어진다. 한 번 다시 쓰게 하고, 그래도 떨어지면 그
  문장만 뺀 뒤 무엇이 왜 빠졌는지 남긴다.
- 자료에 있는 것을 다르게 적었을지 모르는 문장은 남기고 표시한다(`report_checks`).
- 자료마다 숫자가 다른 항목을 말한 문장은 쓰지 않고 "확인 필요" 자리를 둔다.
- 표·그림은 AI 를 거치지 않는다. 원본 그대로 처음 가리킨 문단 뒤에, 가리킨 문단이 없으면 절 끝에
  둔다.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from rra.domain.models.final_report import (
    Block,
    CheckNote,
    FigureBlock,
    FinalReport,
    Paragraph,
    Ref,
    ReportCell,
    TableBlock,
)
from rra.domain.models.final_report_settings import PageSettings, WritingSettings
from rra.domain.models.final_report_work import Missing, NumberConflict, SourceUnit
from rra.domain.models.source_doc import SourceBlock, SourceDoc
from rra.domain.rules import (
    citation_check,
    computed_numbers,
    edit_measures,
    number_conflicts,
    planned_lines,
    report_checks,
    trust,
)
from rra.domain.rules import invented_claims as claims
from rra.domain.rules.doc_refs import has_internal_id
from rra.domain.rules.foreign_script import foreign_script_chars
from rra.domain.rules.llm_output import clean_sentence
from rra.domain.rules.report_checks import Doubt
from rra.domain.rules.report_compare import Item
from rra.domain.rules.report_layout import POINTER
from rra.domain.rules.source_outline import OBJECT_KINDS, TEXT_KINDS, Placed
from rra.domain.rules.source_refs import (
    book_names,
    join_sources,
    key_of,
    one_line,
    ref_of,
    sources_of,
    split_key,
    strip_pointers,
)

MAX_SENTENCE = 600
_SENTENCE = re.compile(r"(?<=[^\d\s][.!?])\s+")
_CODE = re.compile(r"\s*[\[(<]\s*/?\s*(?:p|refs?\s*[=:]?)?\s*\"?p\d+(?:\s*,\s*p\d+)*\"?\s*[\])>]")
# "표 2-1"·"<그림 3>". "대표 3명"·"표 2개" 는 번호가 아니다
_OLD_NUMBER = re.compile(
    r"[<\[(]?\s*(?<![가-힣A-Za-z])(표|그림)\s*(\d+(?:\s*[-.–]\s*\d+)*)(?!\d|\s*(?:개|장|건|점|가지))"
    r"\s*[>\])]?"
)
# "세부 결과는 {{표:…}}와 같다" — 표를 가리킬 뿐 새로 말하는 것이 없다
_POINTING = re.compile(
    r"\}\}(?:와|과|에|에서|로|으로|을|를)?\s*(?:같|정리|나타|보인|보여|제시|요약|참[고조]|실)[^.]{0,12}\.?\s*$"
)
_WORDS = re.compile(r"[가-힣]{2,}")
_WORDY = re.compile(r"[가-힣A-Za-z0-9%℃]")

REASONS: dict[str, str] = {
    "no_refs": "근거로 삼은 자료를 적지 않았습니다.",
    "several_refs": "한 문장에 본문의 여러 문단을 이었습니다.",
    "unknown_ref": "올린 자료에 없는 근거를 적었습니다.",
    "source": "자료에 없는 출처가 들어 있습니다.",
    "korean_number": "자료에 없는 수가 들어 있습니다.",
    "number": "자료에 없는 수가 들어 있습니다.",
    "org": "자료에 없는 기관·회사 이름이 들어 있습니다.",
    "person": "자료에 없는 사람 이름이 들어 있습니다.",
    "latin_name": "자료에 없는 영문 이름이 들어 있습니다.",
    "url": "자료에 없는 인터넷 주소가 들어 있습니다.",
    "policy_name": "자료에 없는 정책·법령·사업 이름이 들어 있습니다.",
    "superlative": "자료에 없는 내세우는 말이 들어 있습니다.",
    "cut": "자료의 문장을 가운데에서 잘라 뜻이 달라졌습니다.",
    "old_number": "자료의 옛 표·그림 번호가 남았습니다.",
    "pointer": "없는 표·그림을 가리킵니다.",
    "number_choice": "고르지 않은 쪽의 숫자를 썼습니다.",
    "foreign": "다른 나라 글자가 섞였습니다.",
    "format": "글이 아닌 표시가 섞였습니다.",
    "long_sentence": "문장이 너무 길어 확인하지 못했습니다.",
}


def reason_text(code: str) -> str:
    return REASONS.get(code, "자료에 없는 내용입니다.")


# ── 1. 표와 그림 ───────────────────────────────────────────
def object_id(key: str) -> str:
    """ "src1:b0014" → "o-src1-b0014". 같은 자료면 늘 같다."""
    return "o-" + key.replace(":", "-")


def pointer(block: SourceBlock, key: str) -> str:
    word = "표" if block.kind == "table" else "그림"
    return "{{" + word + ":" + object_id(key) + "}}"


def object_title(block: SourceBlock, doc: SourceDoc) -> str:
    caption = doc.block(block.caption) if block.caption else None
    if caption is None:
        return ""
    return one_line(caption.label.title if caption.label is not None else caption.text)


def object_block(key: str, doc: SourceDoc, page: PageSettings) -> TableBlock | FigureBlock | None:
    """자료의 표·그림 → 새 보고서의 블록 (글자 그대로). 그림을 옮기지 못했으면 None."""
    source, bid = split_key(key)
    block = doc.block(bid)
    if block is None:
        return None
    title, refs = object_title(block, doc), [ref_of(source, block)]
    if block.table is not None:
        rows: list[list[ReportCell]] = [[] for _ in range(block.table.rows)]
        for cell in sorted(block.table.cells, key=lambda c: (c.row, c.col)):
            if cell.row < len(rows):
                made = ReportCell(
                    text=cell.text,
                    rowspan=cell.row_span,
                    colspan=cell.col_span,
                    header=cell.row == 0,
                )
                rows[cell.row].append(made)
        return TableBlock(id=object_id(key), title=title, rows=rows, refs=refs)
    fig = block.figure
    if fig is None or not fig.image or not fig.width or not fig.height:
        return None
    # 150 dpi 로 본 크기를 본문 폭과 쪽의 절반 높이 안에 맞춘다
    wide, high = fig.width * 25.4 / 150, fig.height * 25.4 / 150
    fit = min(1.0, page.text_width_mm / wide, page.text_height_mm * 0.5 / high)
    return FigureBlock(
        id=object_id(key),
        title=title,
        image=fig.image,
        width_mm=round(wide * fit, 1),
        height_mm=round(high * fit, 1),
        refs=refs,
    )


# ── 2. 근거 ────────────────────────────────────────────────
@dataclass(frozen=True)
class Passage:
    code: str  # AI 에 보이는 짧은 표식 "p3" — 이 절 안에서만
    source: str
    block: str
    text: str  # AI 에 보이는 글 (표는 줄마다)
    allowed: tuple[str, ...]  # 검사에 쓰는 글
    ref: Ref
    pointer: str = ""  # 표·그림이면 본문에서 가리키는 글
    title: str = ""
    chapter: str = ""  # 요약문의 근거일 때 — 그 문단의 장
    quoted: tuple[str, ...] = ()  # 그 문단에서 원본 자료를 온 문장 그대로 옮긴 것
    more: tuple[Ref, ...] = ()  # 쓴 본문을 근거로 삼을 때(요약문) — 그 문단의 나머지 출처
    origin: tuple[str, ...] = ()  # 요약문: 그 문단이 바탕으로 삼은 자료의 글
    marked: tuple[tuple[str, str], ...] = ()  # 요약문: 그 문단에 붙은 (문장, 까닭)


@dataclass(frozen=True)
class Bundle:
    passages: tuple[Passage, ...]

    def by_code(self) -> dict[str, Passage]:
        return {p.code: p for p in self.passages}


_UNIT_IN_HEAD = re.compile(r"[(（\[]\s*(?:단위\s*[:：]\s*)?([^()（）\[\]]{1,12})\s*[)）\]]")
_UNIT_WORDS = (("건수", "건"), ("횟수", "회"), ("개소", "개소"), ("인원", "명"), ("비율", "%"),
               ("비중", "%"), ("율", "%"), ("금액", "원"), ("대수", "대"))  # fmt: skip
_NUMBER_CELL = re.compile(r"[-−]?[\d,]+(?:\.\d+)?")


def _unit(head: str) -> str:
    if m := _UNIT_IN_HEAD.search(head):
        return m[1].strip()
    bare = head.strip()
    return next((u for word, u in _UNIT_WORDS if bare.endswith(word)), "")


def table_text(block: SourceBlock, title: str) -> tuple[str, tuple[str, ...]]:
    """(AI 에 보이는 글, 검사에 쓰는 글 — 줄·칸 이름의 단위를 붙인 숫자까지)."""
    table = block.table
    if table is None:
        return "", ()
    rows: dict[int, list[str]] = {}
    grid = {(c.row, c.col): one_line(c.text) for c in table.cells}
    units: list[str] = []
    for (r, c), text in sorted(grid.items()):
        rows.setdefault(r, []).append(text or "-")
        if r and c and _NUMBER_CELL.fullmatch(text):
            heads = [grid.get((0, c), ""), grid.get((r, 0), ""), title]
            if unit := next((u for h in heads if (u := _unit(h))), ""):
                units.append(f"{text}{unit}")
    lines = [" | ".join(cells) for _, cells in sorted(rows.items())]
    return "\n".join(lines), (" ".join(grid.values()), title, " ".join(units))


def _norm(number: str) -> str:
    return re.sub(r"\s*[-.–]\s*", ".", number)


def _labels(source: str, doc: SourceDoc) -> dict[tuple[str, str], str]:
    """(표|그림, 옛 번호) → 조각."""
    out: dict[tuple[str, str], str] = {}
    for b in doc.blocks:
        if b.kind == "caption" and b.label is not None and b.label.number and b.targets:
            word = "표" if b.label.kind == "table" else "그림"
            out.setdefault((word, _norm(b.label.number)), key_of(source, b.targets[0]))
    return out


def _repoint(text: str, labels: Mapping[tuple[str, str], str], ids: Mapping[str, str]) -> str:
    """자료의 "표 2-1" → 새 보고서에서 그 표를 가리키는 글. 옮기지 않은 표면 "자료의 표"."""

    def swap(m: re.Match[str]) -> str:
        key = labels.get((m[1], _norm(m[2])))
        if key is None:
            return m[0]
        lead = " " if m[0][:1].isspace() else ""
        return lead + ids.get(key, f"자료의 {m[1]}")

    return _OLD_NUMBER.sub(swap, text)


def passages(spot: Placed, docs: Mapping[str, SourceDoc], objects: Iterable[str]) -> list[Passage]:
    """절 하나의 근거 — 자료 차례대로. objects: 새 보고서에 실제로 놓이는 표·그림."""
    blocks = {sid: {b.id: b for b in doc.blocks} for sid, doc in docs.items()}
    ids: dict[str, str] = {}
    for key in objects:
        sid, bid = split_key(key)
        if (block := blocks.get(sid, {}).get(bid)) is not None:
            ids[key] = pointer(block, key)
    labels = {sid: _labels(sid, doc) for sid, doc in docs.items()}
    out: list[Passage] = []
    seen: set[str] = set()

    def add(source: str, block: SourceBlock) -> None:
        key = key_of(source, block.id)
        if key in seen:
            return
        seen.add(key)
        code, ref = f"p{len(out) + 1}", ref_of(source, block)
        if block.kind in TEXT_KINDS:
            kept = planned_lines.drop_planned(block.text)
            text = _repoint(one_line(kept if isinstance(kept, str) else ""), labels[source], ids)
            if text:
                out.append(Passage(code, source, block.id, text, (strip_pointers(text),), ref))
        elif key in ids:
            title = object_title(block, docs[source])
            text, allowed = table_text(block, title)
            allowed = allowed or (title,)
            out.append(Passage(code, source, block.id, text, allowed, ref, ids[key], title))

    here = set(spot.objects)
    for unit in spot.units:
        for bid in unit.blocks:
            block = blocks[unit.source].get(bid)
            if block is None:
                continue
            if block.kind in OBJECT_KINDS and key_of(unit.source, bid) not in here:
                continue  # 다른 절로 옮긴 표
            if block.kind in (*TEXT_KINDS, *OBJECT_KINDS):
                add(unit.source, block)
    for key in spot.objects:
        sid, bid = split_key(key)
        if (found := blocks.get(sid, {}).get(bid)) is not None:
            add(sid, found)
    return out


def without_lost_numbers(
    found: Sequence[Passage], conflicts: Sequence[NumberConflict]
) -> list[Passage]:
    """고르지 않은 쪽 숫자를 말한 문장을 뺀 근거. 표는 그대로 둔다 — 본문에 놓이는 표이고, 그 수를
    쓴 문장은 `check` 가 거른다."""
    out = []
    for p in found:
        text = p.text
        if not p.pointer:
            text = number_conflicts.without_lost(p.text, (p.source, p.block), conflicts)
        if text == p.text:
            out.append(p)
        elif text:
            out.append(replace(p, text=text, allowed=(strip_pointers(text),)))
    return out


def pieces(text: str, limit: int) -> list[str]:
    """문장 끝에서 나눈 글 — 한 문장이 상한보다 길 때만 낱말 사이에서 나눈다."""
    if len(text) <= limit:
        return [text]
    out: list[str] = []
    for part in _SENTENCE.split(text):
        while len(part) > limit:
            at = part.rfind(" ", limit // 2, limit)
            at = at if at > 0 else limit
            out.append(part[:at].strip())
            part = part[at:].strip()
        if out and len(out[-1]) + len(part) < limit:
            out[-1] = f"{out[-1]} {part}".strip()
        else:
            out.append(part)
    return [t for t in out if t]


def _table_pieces(text: str, limit: int) -> list[str]:
    """줄 사이에서 나눈 표 — 나뉜 곳마다 머리 줄을 되풀이한다."""
    head, *rows = text.split("\n")
    out, size = [[head]], len(head)
    for row in rows:
        if size + len(row) > limit and len(out[-1]) > 1:
            out.append([head])
            size = len(head)
        out[-1].append(row)
        size += len(row)
    return ["\n".join(lines) for lines in out]


def split_long(found: Sequence[Passage], limit: int) -> list[Passage]:
    """묶음 하나보다 긴 조각을 여럿으로 — 뒤를 자르지 않고 나눠 보낸다. 출처(조각 번호)는 같다."""
    out: list[Passage] = []
    for p in found:
        if len(p.text) <= limit:
            out.append(p)
        elif p.pointer:
            out += [replace(p, text=t) for t in _table_pieces(p.text, limit)]
        else:
            parts = pieces(p.text, limit)
            out += [replace(p, text=t, allowed=(strip_pointers(t),)) for t in parts]
    return [replace(p, code=f"p{n}") for n, p in enumerate(out, 1)]


def bundles(found: Sequence[Passage], cfg: WritingSettings) -> tuple[list[Bundle], list[Passage]]:
    """(보낼 묶음들, 상한을 넘어 보내지 못한 것). found 는 `split_long` 을 지난 것."""
    out: list[list[Passage]] = []
    size = 0
    for n, p in enumerate(found):
        if not out or size + len(p.text) > cfg.chunk_chars:
            if len(out) >= cfg.max_calls_per_section:
                return [Bundle(tuple(b)) for b in out], list(found[n:])
            out.append([])
            size = 0
        out[-1].append(p)
        size += len(p.text)
    return [Bundle(tuple(b)) for b in out], []


# ── 3. 묻는 글 ─────────────────────────────────────────────
_TAG = re.compile(r"<(?=\s*/?\s*[A-Za-z])")


def _safe(text: str) -> str:
    """자료의 글이 묶음의 표시(`<p id=…>`)를 닫거나 흉내 내지 못하게."""
    return _TAG.sub("‹", trust.escape_untrusted(text))


def _passage_lines(found: Iterable[Passage]) -> list[str]:
    """여러 자료의 조각이 섞였으면 어느 자료의 것인지 적는다 — 두 조사의 내용을 하나로 잇지 않게."""
    found, lines = list(found), []
    books = book_names(p.source for p in found)
    for p in found:
        of = f' from="{books[p.source]}"' if len(books) > 1 else ""
        text = _safe(p.text)
        if p.pointer:
            title = _safe(p.title)
            lines.append(f'<p id="{p.code}"{of} point="{p.pointer}">{title}\n{text}</p>')
        else:
            lines.append(f'<p id="{p.code}"{of}>{text}</p>')
    return lines


def _near(conflicts: Iterable[NumberConflict], bundle: Bundle) -> list[NumberConflict]:
    mine = {(p.source, p.block) for p in bundle.passages}
    return [
        c for c in conflicts if any((r.source, r.block) in mine for s in c.sides for r in s.refs)
    ]


def write_prompt(
    chapter: str,
    section: str,
    bundle: Bundle,
    conflicts: Sequence[NumberConflict],
    cfg: WritingSettings,
    only: Sequence[str] | None = None,
    summary: bool = False,
    instead: str = "",
) -> str:
    """only: 숫자를 고른 뒤 그 항목의 문장만 다시 쓸 때. 빈 목록이면 항목 없이 문단 하나만.
    summary: 한 줄에 한 문장씩 쓰는 요약문. instead: 이 문장 하나만 바꿔 쓴다."""
    parts = [f"[장] {_safe(one_line(chapter))}\n[절] {_safe(one_line(section))}"]
    if instead:
        parts.append(
            "[이 문장 하나만 고른 숫자로 고쳐 쓴다 — □ 가 그 숫자의 자리다. 나머지 내용과 말은 "
            f"그대로 두고, 문장을 더하지 않는다]\n{_safe(instead)}"
        )
    elif only:
        lines = _safe("\n".join(f"- {item}" for item in only))
        parts.append(f"[이 항목을 말하는 문단 하나만 쓴다]\n{lines}")
    elif only is not None:
        parts.append("[문단 하나만 쓴다]")
    chosen = [f"- {c.item}: {c.chosen}" for c in _near(conflicts, bundle) if c.chosen is not None]
    if chosen:
        head = "[정한 숫자 — 자료마다 다르지만 이것으로 쓴다]\n"
        parts.append(head + _safe("\n".join(chosen)))
    parts.append("[자료]\n" + "\n".join(_passage_lines(bundle.passages)))
    if summary:
        parts.append(f"문장은 {cfg.max_summary_sentences}개까지, 한 줄에 한 문장씩 쓴다.")
    else:
        size = cfg.max_paragraph_chars
        parts.append(f"문단은 {cfg.max_paragraphs}개까지, 하나에 {size}자까지 쓴다.")
    return "\n\n".join(parts)


# 버릴 만큼 틀리지는 않았지만 한 번 다시 쓰게 할 것 — 무엇을 말하는지 그 글로는 알 수 없다
UNCLEAR = frozenset(("dangling", "whose"))


def faults(checked: Checked) -> list[str]:
    """다시 쓰게 할 까닭."""
    unclear = [d.code for _, found in checked.checks for d in found if d.code in UNCLEAR]
    return [reason_text(r) for _, r in checked.dropped] + [report_checks.DOUBTS[c] for c in unclear]


def again_prompt(prompt: str, failed: Sequence[Checked]) -> str:
    lines = []
    for n, c in enumerate(failed, 1):
        why = " ".join(dict.fromkeys(faults(c)))
        lines.append(f'{n}. "{_safe(c.raw)}" — {why}')
    head = "[다시 쓸 문단 — 까닭을 고쳐 같은 차례로 이것만 다시 쓴다]\n"
    return f"{prompt}\n\n{head}" + "\n".join(lines)


# ── 4. 답 검사 ─────────────────────────────────────────────
@dataclass(frozen=True)
class Answer:
    text: str
    refs: tuple[str, ...]


def read_answers(data: Any, cfg: WritingSettings) -> list[Answer] | None:
    if not isinstance(data, Mapping) or not isinstance(data.get("paragraphs"), list):
        return None
    out = []
    for item in data["paragraphs"]:  # 부탁한 수보다 많아도 받는다 — 뒤를 말없이 버리지 않는다
        if not isinstance(item, Mapping) or not isinstance(item.get("text"), str):
            continue
        refs = item.get("refs")
        codes = tuple(r for r in refs if isinstance(r, str)) if isinstance(refs, list) else ()
        if text := _clean(item["text"]):
            out += [Answer(t, codes) for t in pieces(text, cfg.max_paragraph_chars * 2)]
    return out


def _clean(text: str) -> str:
    """기호와 표식을 뗀 글. 표·그림을 가리키는 글은 그대로 둔다."""
    held: list[str] = []

    def hold(m: re.Match[str]) -> str:
        held.append("{{" + m[1] + ":" + m[2] + "}}")
        return f"⟦{len(held) - 1}⟧"

    out = clean_sentence(_CODE.sub("", POINTER.sub(hold, re.sub("[⟦⟧“”]", "", text))))
    return one_line(re.sub(r"⟦(\d+)⟧", lambda m: held[int(m[1])], out))


@dataclass(frozen=True)
class Checked:
    raw: str
    kept: tuple[str, ...] = ()
    refs: tuple[Ref, ...] = ()
    sources: tuple[str, ...] = ()  # 인용을 가릴 원문
    dropped: tuple[tuple[str, str], ...] = ()  # (문장, 까닭)
    waiting: tuple[tuple[str, tuple[str, ...]], ...] = ()  # (문장, 확인할 숫자 id)
    checks: tuple[tuple[str, tuple[Doubt, ...]], ...] = ()  # (남긴 문장, 견주어 볼 까닭)
    evidence: tuple[tuple[str, str], ...] = ()  # 가리킨 조각의 (key, 글)
    chapter: str = ""  # 요약문: 근거로 삼은 본문의 장
    quoted: tuple[str, ...] | None = None  # 요약문: 인용할 온 문장. None 이면 sources 와 견준다
    # 견주는 AI 가 같다고 한 의심 — 재어 볼 때 본다
    cleared: tuple[tuple[str, tuple[Doubt, ...]], ...] = ()


def _refs_of(cited: Iterable[Passage]) -> tuple[Ref, ...]:
    out: dict[tuple[str, str], Ref] = {}
    for p in cited:
        for ref in (p.ref, *p.more):
            out.setdefault((ref.source, ref.block), ref)
    return tuple(out.values())


def check(
    answer: Answer,
    bundle: Bundle,
    conflicts: Sequence[NumberConflict],
    cfg: WritingSettings,
) -> Checked:
    known = bundle.by_code()
    points = {p.pointer: p for p in bundle.passages if p.pointer}
    # 자료의 글이 다른 절의 표를 가리키면 그 가리킴도 쓸 수 있다
    pointed = set(points) | {m[0] for p in bundle.passages for m in POINTER.finditer(p.text)}
    raw = answer.text
    if not answer.refs:
        return Checked(raw, dropped=((raw, "no_refs"),))
    if any(c not in known for c in answer.refs):
        return Checked(raw, dropped=((raw, "unknown_ref"),))
    cited = {c: known[c] for c in answer.refs}
    for m in POINTER.finditer(raw):  # 가리킨 표는 근거이기도 하다
        if (found := points.get(m[0])) is not None:
            cited.setdefault(found.code, found)
    allowed = [t for p in cited.values() for t in p.allowed if t]
    blocks = [(p.source, p.block) for p in cited.values()]
    by_source: dict[str, list[str]] = {}
    for p in cited.values():
        by_source.setdefault(p.source, []).extend(t for t in p.allowed if t)
    kept: list[str] = []
    dropped: list[tuple[str, str]] = []
    waiting: list[tuple[str, tuple[str, ...]]] = []
    checks: list[tuple[str, tuple[Doubt, ...]]] = []
    lost = False  # 바로 앞 문장이 빠졌다
    for sentence in _SENTENCE.split(raw):
        before, lost = lost, True
        if any(m[0] not in pointed for m in POINTER.finditer(sentence)):
            dropped.append((sentence, "pointer"))
            continue
        bare = strip_pointers(sentence)
        wait, wrong = number_conflicts.involved(bare, blocks, conflicts)
        if wait:
            waiting.append((sentence, tuple(wait)))
        elif wrong:
            dropped.append((sentence, "number_choice"))
        elif (why := sentence_problem(bare, allowed)) is not None:
            dropped.append((sentence, why))
        else:
            kept.append(sentence)
            lost = False
            found = doubts(bare, allowed, cfg)
            if bare != sentence and _POINTING.search(sentence):  # 표를 가리키는 말은 자료에 없다
                found = [d for d in found if d.code != "far"]
            if before and report_checks.linking(bare):
                found.insert(0, Doubt("orphan", sure=False))
            if (both := report_checks.mixed(bare, by_source)) is not None:
                found.append(both)
            if (vague := report_checks.whose(bare, allowed)) is not None:
                found.insert(0, vague)
            found += [Doubt(c) for c in number_conflicts.doubt(bare, blocks, conflicts)]
            if found:
                checks.append((sentence, tuple(found)))
    return Checked(
        raw,
        tuple(kept),
        _refs_of(cited.values()),
        tuple(p.text for p in cited.values() if not p.pointer),
        tuple(dropped),
        tuple(waiting),
        tuple(checks),
        tuple((key_of(p.source, p.block), f"{p.title} {p.text}".strip()) for p in cited.values()),
    )


def check_summary(
    answer: Answer, bundle: Bundle, conflicts: Sequence[NumberConflict], cfg: WritingSettings
) -> Checked:
    """요약문의 문장 — 본문 문단 하나에서만 나온다. 앞 문장을 받는 말은 그 문장이 같은 문단에서
    나와 바로 앞에 놓였을 때만 풀린다."""
    if len(set(answer.refs)) > 1:
        return Checked(answer.text, dropped=((answer.text, "several_refs"),))
    made = check(answer, bundle, conflicts, cfg)
    marks = dict(made.checks)
    ground = next((p for p in bundle.passages if p.code in answer.refs), None)
    evidence = made.evidence
    for sentence in made.kept if ground else ():
        have = {d.code for d in marks.get(sentence, ())}
        more = [d for d in report_checks.against_origin(sentence, ground.origin)
                if d.code not in have]  # fmt: skip
        if any(not d.sure for d in more):  # 견주는 AI 도 원문을 보아야 가릴 수 있다
            evidence = (*evidence, *_origin_evidence(ground))
        more += report_checks.carried(sentence, ground.text, ground.marked)
        if more:
            marks[sentence] = (*marks.get(sentence, ()), *more)
    for n, sentence in enumerate(made.kept):
        if report_checks.dangling(sentence) and (not n or made.dropped):
            marks[sentence] = (Doubt("dangling", sentence), *marks.get(sentence, ()))
    return replace(
        made,
        evidence=tuple(dict(evidence).items()),
        checks=tuple((s, marks[s]) for s in made.kept if marks.get(s)),
        chapter=ground.chapter if ground else "",
        quoted=ground.quoted if ground else (),
    )


def _origin_evidence(ground: Passage) -> list[tuple[str, str]]:
    keys = [key_of(r.source, r.block) for r in (ground.ref, *ground.more)]
    return [(k, t) for k, t in zip(keys, ground.origin, strict=False) if t]


def without_repeats(checked: Iterable[Checked], said: set[str]) -> list[Checked]:
    """요약문의 앞 칸이나 앞 문장에 이미 있는 문장을 뺀다. said 에 남긴 문장을 더한다."""
    out = []
    for c in checked:
        kept = []
        for s in c.kept:
            if (bare := _bare(s)) not in said:
                said.add(bare)
                kept.append(s)
        if kept or not c.kept:
            marks = tuple((s, d) for s, d in c.checks if s in kept)
            out.append(replace(c, kept=tuple(kept), checks=marks))
    return out


def joined(checked: Sequence[Checked], limit: int, chapters: Sequence[str] = ()) -> list[Checked]:
    """한 문장씩 검사한 요약문을 장마다 문단 하나로 잇는다 — 장의 차례대로."""
    order = {c: n for n, c in enumerate(chapters)}
    out: list[Checked] = []
    for c in sorted(checked, key=lambda c: order.get(c.chapter, -1)):
        last = out[-1] if out else None
        if last is None or last.chapter != c.chapter or len(last.raw) + len(c.raw) > limit:
            out.append(c)
            continue
        refs = {(r.source, r.block): r for r in (*last.refs, *c.refs)} if c.kept else {}
        out[-1] = Checked(
            f"{last.raw} {c.raw}",
            last.kept + c.kept,
            tuple(refs.values()) or last.refs,
            tuple(dict.fromkeys(last.sources + c.sources)),
            last.dropped + c.dropped,
            last.waiting + c.waiting,
            _told_once(last.checks + c.checks),
            tuple(dict((*last.evidence, *c.evidence)).items()),
            c.chapter,
            None if c.quoted is None else tuple(dict.fromkeys((last.quoted or ()) + c.quoted)),
            last.cleared + c.cleared,
        )
    return out


def _told_once(checks: tuple[tuple[str, tuple[Doubt, ...]], ...]) -> tuple:
    """견주지 못했다는 표시는 문단에 한 번만."""
    out, told = [], False
    for sentence, found in checks:
        left = tuple(d for d in found if not told or d.code != "uncompared")
        told = told or any(d.code == "uncompared" for d in found)
        if left:
            out.append((sentence, left))
    return tuple(out)


def not_compared(checked: Checked, sentences: Collection[str]) -> Checked:
    """견주는 AI 의 답을 받지 못한 문장이 있는 문단 — 문단에 한 번, 그 첫 문장에 표시한다. 규칙이
    찾은 것이 없어도 아무도 견주지 않은 글임을 알린다. sentences 는 `to_compare` 가 준 글."""
    first = next((k for k in checked.kept if strip_pointers(k) in sentences), None)
    if first is None:
        return checked
    old = dict(checked.checks)
    old[first] = (Doubt("uncompared"), *old.get(first, ()))
    return replace(checked, checks=tuple((k, old[k]) for k in checked.kept if old.get(k)))


def to_compare(checked: Sequence[Checked]) -> list[tuple[int, Item]]:
    """AI 에 견주게 할 문장 — (문단의 차례, 문장과 근거). 앞 문장을 늘 함께 준다: 대상이나 수가 앞
    문장에 있으면 그 문장만으로는 달라진 것을 알 수 없다. 원문 그대로인 문장은 앞 문장을 받는 말로
    시작하거나 두 자료를 이은 문단에 있을 때만 묻는다."""
    out = []
    before = ""
    for n, c in enumerate(checked):
        doubted = {strip_pointers(s): d for s, d in c.checks}
        several = len({s for k, _ in c.evidence for s in sources_of(split_key(k)[0])}) > 1
        for at, sentence in enumerate(map(strip_pointers, c.kept if c.evidence else ())):
            linked = report_checks.linking(sentence)
            last = before if at or linked else ""  # 앞 문단의 문장은 그것을 받을 때만
            moved = bool(last) and (linked or several)
            if moved or not _whole_sentence(sentence, [t for _, t in c.evidence]):
                look = tuple(d.code for d in doubted.get(sentence, ()) if not d.sure)
                if report_checks.blames(sentence, [t for _, t in c.evidence]):
                    look = (*look, "cause")
                out.append((n, Item(sentence, c.evidence, last, look)))
            before = sentence
    return out


def settle(checked: Checked, sentence: str, answer: Sequence[Doubt], keep: bool = False) -> Checked:
    """견주는 AI 의 답을 얹는다 — 같다고 했으면(빈 답) 의심은 지우고 확실한 것만 남긴다. 다르다고
    했으면 모두 남긴다. keep: 같다고 해도 의심을 지우지 않는다(요약문). sentence 는 `to_compare` 가
    준 글."""
    old = dict(checked.checks)
    for kept in checked.kept:
        if strip_pointers(kept) == sentence:
            was = old.get(kept, ())
            if POINTER.search(kept):  # 표·그림을 가리키는 말은 원문에 없는 것이 당연하다
                answer = [d for d in answer if d.code != "ai_new"]
            sure = tuple(d for d in was if d.sure)
            rest = tuple(d for d in was if not d.sure)
            if rest and not answer:
                checked = replace(checked, cleared=(*checked.cleared, (kept, rest)))
            old[kept] = (*sure, *answer, *(rest if answer or keep else ()))
    return replace(checked, checks=tuple((k, old[k]) for k in checked.kept if old.get(k)))


def sentence_problem(text: str, allowed: Sequence[str]) -> str | None:
    """근거 글로만 본 문장의 문제 — 없으면 None. 겹치는 낱말이 없다는 것만으로는 버리지 않는다:
    "밤일" 을 "야간작업" 으로 옮긴 문장도 그렇다. `doubts` 가 의심으로 두고 견주는 AI 가 본다."""
    if len(text) > MAX_SENTENCE:
        return "long_sentence"
    whole = " ".join(allowed)
    if foreign_script_chars(text) and not foreign_script_chars(whole):
        return "foreign"
    if has_internal_id(text) or re.search(r"</?[a-z]", text):
        return "format"
    if _OLD_NUMBER.search(text):
        return "old_number"
    if _whole_sentence(text, allowed):
        return None  # 원문의 온 문장 그대로 — 인용 표시가 따로 붙는다
    if _cut(text, allowed):
        return "cut"
    return _invented(text, allowed)


# "시범 설치 계획을" — 계획의 이름이 아니라 자료에 있는 일의 계획이다
_VERBAL = re.compile(
    r"(?:할|될|하는|되는|려는|하기로\s*한|(?<![마가])을|[둘볼줄쓸낼뺄댈갈올킬릴힐칠꿀뀔팔펼밀끌틀]|만들|옮길|맡길)$"
)
_PLAN_NAME = re.compile(r"([가-힣]+)\s*(계획|방안|대책|사업|전략)")


# 버리는 검사는 위의 것만 보고, 표시는 이름처럼 쓰는 다른 말도 본다
_PLAN_MARK = re.compile(
    r"([가-힣]+)\s*(계획|방안|대책|사업|전략|프로젝트|로드맵|프로그램|캠페인|시책|마스터플랜|이니셔티브)"
)


def unfounded(text: str, allowed: Sequence[str]) -> str | None:
    """제목처럼 짧은 글에 자료에 없는 것이 있는가 — 낱말이 얼마나 겹치는지는 보지 않는다."""
    if foreign_script_chars(text) and not foreign_script_chars(" ".join(allowed)):
        return "foreign"
    if has_internal_id(text) or re.search(r"</?[a-z]", text):
        return "format"
    return _invented(text, allowed)


def _invented(text: str, allowed: Sequence[str]) -> str | None:
    return _judged(text, allowed)[0]


UNSURE_TARGET = f"{report_checks.DOUBTS['computed']} 무엇의 값인지 확인하십시오."


def _target(found: computed_numbers.Found, text: str, allowed: Sequence[str]) -> str:
    """셈한 비율·배수가 바탕의 수와 같은 것을 말하는가. 다른 셈과 같은 값을 달리 적은 것은 본다고
    알 수 있는 것이 없다."""
    m, a, b = found
    if m.unit not in _RATES and "pct" not in (a.unit, b.unit) or (a is b and a.value == m.value):
        return "yes"
    return report_checks.same_target(text, m.shown, (a.shown, b.shown), allowed)


_RATES = ("pct", "배", "분수")


def _computed(text: str, allowed: Sequence[str]) -> list[computed_numbers.Found]:
    """셈한 수 — 다른 것의 비율을 가져다 셈한 것은 빼므로 자료에 없는 수로 남는다."""
    found = computed_numbers.found(text, allowed)
    return [f for f in found if _target(f, text, allowed) != "no"]


def _judged(
    text: str, allowed: Sequence[str]
) -> tuple[str | None, list[computed_numbers.Found], str, list[str]]:
    """(버릴 까닭, 자료의 수로 셈한 수, 견준 글, 견준 자료). `_made_up` 을 있는 그대로 먼저 보고,
    걸리면 그 까닭을 풀 수 있는 꼴로 바꾸어 다시 본다. 공용 검사는 바꾸지 않고 여기서만 푼다 —
    설명되지 않는 수와 없는 출처·이름은 그대로 걸린다."""
    said, given = text, list(allowed)
    found: list[computed_numbers.Found] = []
    why = _made_up(said, given)
    if why in _BY_NUMBER:
        said, given = report_checks.aligned(said, given)
        why = _made_up(said, given)
    if why in _BY_NUMBER and (found := _computed(said, given)):
        why = _made_up(computed_numbers.without(said, found), given)
    rest = computed_numbers.without(said, found)
    if why == "superlative":  # "최댓값은 78dB" — 자랑이 아니라 잰 값이다
        rest = report_checks.without_extremes(rest, given)
        why = _made_up(rest, given)
    if why == "org":  # "용접부" 는 부서가 아니라 부위다
        why = _made_up(_PART.sub(lambda m: f"{m[1]} 부위" if claims.is_part(m[0]) else m[0], rest),
                       given)  # fmt: skip
    return why, found, said, given


_BY_NUMBER = ("number", "korean_number")
_PART = re.compile(r"([가-힣]+)부(?=(?:에서|에는|에도|에|의|를|는|가|와|도|로|만)?(?![가-힣]))")


def _made_up(text: str, allowed: Sequence[str]) -> str | None:
    """자료 어디에도 없는 수·이름·출처. 자료에 있는 수를 다른 꼴로 적은 것("두 번" → "2회")은
    아니다 — 그런 것은 `report_checks` 가 표시한다."""
    allowed = [*allowed, report_checks.plain_counts(" ".join(allowed))]
    if any(why == "number" for why, _ in edit_measures.wrong(text, allowed)):
        return "number"
    hay = claims.squash(" ".join(allowed))
    there = [n for t in allowed for n in edit_measures.measures(t)]
    known = {n.raw for n in there} | {(n.value, n.unit) for n in there}
    said = edit_measures.IDIOM.sub(" ", text)
    if "%" in hay:  # "절반이 넘는 57%" — 비율을 말로 옮긴 것
        said = said.replace("절반", " ")
    out = list(said)

    def half(m: edit_measures.Measure) -> bool:  # "절반" 은 자료의 "50명" 이 아니다
        return m.shown == "절반"

    for m in edit_measures.measures(said):
        if m.raw in known and not half(m) or (m.value, m.unit) in known:  # "1.5km" → "1,500m"
            out[m.start : m.end] = " " * (m.end - m.start)

    def plain(m: re.Match[str]) -> str:
        """ "실시할 계획"은 이름이 아니라 말이고, 앞말이 자료에 있으면 지어낸 이름이 아니다."""
        known = _VERBAL.search(m[1]) or m[1][:2] in hay or claims.stem(m[1])[-2:] in hay
        return f"{m[1]} 일" if known else m[0]

    said = _PLAN_NAME.sub(plain, "".join(out))
    return claims.invented(said, allowed)


def doubts(text: str, allowed: Sequence[str], cfg: WritingSettings) -> list[Doubt]:
    """버리지 않고 사람이 원문과 견주게 할 까닭 (`report_checks.DOUBTS` 의 key)."""
    if _whole_sentence(text, allowed):
        return []
    out = report_checks.doubts(text, allowed)
    _, found, said, given = _judged(text, allowed)
    if not found and any(d.code == "number" for d in out):  # 숫자만 우연히 같고 단위가 다르다
        said, given = report_checks.aligned(text, allowed)
        found = _computed(said, given)
    if found:
        rest = {d.code for d in report_checks.doubts(computed_numbers.without(said, found), given)}
        out = [d for d in out if d.code not in ("number", "bound") or d.code in rest]
    if found := [f for f in found if not computed_numbers.rewritten(f)]:
        mine = [computed_numbers.as_written(m, [text]) for m, _, _ in found]
        base = [computed_numbers.as_written(x, allowed) for _, a, b in found for x in (a, b)]
        sure = all(_target(f, said, given) == "yes" for f in found)
        out.insert(
            0,
            Doubt(
                "computed",
                ", ".join(dict.fromkeys(mine)),
                ", ".join(dict.fromkeys(base)),
                label="" if sure else UNSURE_TARGET,
            ),
        )
    if (name := _plan_names(text, allowed)) is not None:
        out.append(Doubt("plan_name", name))
    if not out and (
        _support(text, allowed) < cfg.mark_shared_words or report_checks.thin(text, allowed)
    ):
        out.append(Doubt("far", text, " ".join(allowed), sure=False))
    if cfg.same_value_mark and (written := _written_otherwise(text, allowed, out)) is not None:
        out.append(written)
    return out


def _plan_names(text: str, allowed: Sequence[str]) -> str | None:
    """자료에 없는 계획·사업의 이름. 앞이나 뒤 두 글자만 자료에 있는 이름은 버리지 않는 대신
    꼭 알린다."""
    hay = claims.squash(" ".join(allowed))
    for m in _PLAN_MARK.finditer(text):
        name = claims.stem(m[1])
        if len(name) > 2 and name not in hay and not _VERBAL.search(m[1]):
            return m[0]
    return None


def _written_otherwise(text: str, allowed: Sequence[str], out: Sequence[Doubt]) -> Doubt | None:
    """값은 같은데 원문과 다른 글자로 적은 수. 글자로만 보면 자료에 없는 수라서 버릴 것을 같은
    값이라 남겼으면, 말로 적은 수라도 꼭 알린다. 셈한 값은 그 표시가 이미 말한다."""
    codes = {d.code for d in out}
    if "number" in codes:
        return None
    found = report_checks.rewritten(text, allowed)
    if found is None and "computed" not in codes:
        found = report_checks.reworded(text, allowed)
        if found is None and _made_up(text, allowed) in _BY_NUMBER:
            found = Doubt("written", text)
    return found


def _bare(text: str) -> str:
    return claims.squash(text).rstrip(".!?")


def _whole_sentence(text: str, allowed: Sequence[str]) -> bool:
    """근거 글 **하나** 안의 온 문장과 같은가. 앞이나 뒤가 잘린 것은 온 문장이 아니다."""
    want = _bare(text)
    return bool(want) and any(want == _bare(s) for t in allowed for s in _SENTENCE.split(t))


def _cut(text: str, allowed: Sequence[str]) -> bool:
    """원문의 낱말이나 수 가운데에서 잘라 낸 글인가 — "…않았다고 보기는 어렵다" → "…않았다",
    "312곳" → "12곳". 어절 사이에서 끊은 것은 아니다."""
    want = _bare(text)
    if len(want) < 5:
        return False
    found = [
        m
        for t in allowed
        for m in re.finditer(r"\s*".join(map(re.escape, want)), one_line(t))
    ]  # fmt: skip
    return bool(found) and all(_WORDY.match(m.string, m.end()) or _tail(m) for m in found)


def _tail(m: re.Match[str]) -> bool:
    before = m.string[: m.start()]
    return bool(before) and (
        _WORDY.match(before[-1]) is not None or re.search(r"\d[.,]$", before) is not None
    )


def _support(text: str, allowed: Sequence[str]) -> float:
    """근거 글과 이어지는 정도 — 활용한 말까지 센 것과 내용 낱말만 센 것 가운데 큰 쪽."""
    return max(shared_words(text, allowed), report_checks.share(text, allowed))


def shared_words(text: str, allowed: Sequence[str]) -> float:
    """문장의 낱말 가운데 근거 글에 (어간이) 있는 비율."""
    hay = claims.squash(" ".join(allowed))
    words = [w for w in (claims.stem(x) for x in _WORDS.findall(text)) if len(w) >= 2]
    if not words:
        return 1.0
    return sum(w[:2] in hay if len(w) <= 3 else w[:3] in hay for w in words) / len(words)


# ── 5. 블록으로 ────────────────────────────────────────────
@dataclass
class Written:
    blocks: list[Block] = field(default_factory=list)
    missing: list[Missing] = field(default_factory=list)


def _readable(text: str) -> str:
    """화면에 보일 문장 — `{{표:…}}` 는 "표" 로."""
    return " ".join(POINTER.sub(r"\1", text).split())[:200]


def dropped_lines(checked: Checked, where: str) -> list[Missing]:
    return [
        Missing(kind="sentence", reason=reason_text(why), name=_readable(text), where=where)
        for text, why in checked.dropped
    ]


def block_name(prefix: str, n: int) -> str:
    """문단의 번호 — 편집에서 긴 번호로 더한 절이면 짧은 지문으로 줄인다(번호는 40자까지)."""
    name = f"{prefix}-{n}"
    if len(name) <= 36:  # 겹치는 번호를 푸는 꼬리가 붙을 자리
        return name
    return f"p-{hashlib.sha256(prefix.encode()).hexdigest()[:16]}-{n}"


def to_paragraphs(
    checked: Checked, prefix: str, start: int, cfg: WritingSettings
) -> list[Paragraph]:
    out: list[Paragraph] = []
    refs = list(checked.refs)
    if checked.kept:
        marks = (cfg.quote_open, cfg.quote_close)
        if checked.quoted is None:
            text, quoted = citation_check.mark_quotes(
                " ".join(checked.kept), checked.sources, cfg.quote_chars, marks
            )
        else:  # 요약문은 우리 글을 줄인 것이다 — 원본 자료를 온 문장 그대로 옮긴 것만 인용이다
            text, quoted = _whole_quotes(checked.kept, checked.quoted, marks)
        out.append(
            Paragraph(
                id=block_name(prefix, start),
                text=text,
                refs=refs,
                quote=quoted,
                checks=notes_of(text, checked.checks, marks),
            )
        )
    needs = list(dict.fromkeys(i for _, ids in checked.waiting for i in ids))
    if needs:
        pid = block_name(prefix, start + len(out))
        out.append(Paragraph(id=pid, refs=refs, needs=[f"number:{i}" for i in needs]))
    return out


def _whole_quotes(
    kept: Sequence[str], quoted: Collection[str], marks: tuple[str, str]
) -> tuple[str, bool]:
    def shown(sentence: str) -> str:
        if _bare(sentence) not in quoted:
            return sentence
        body = sentence.rstrip(".!?")
        return f"{marks[0]}{body}{marks[1]}{sentence[len(body) :]}"

    return " ".join(map(shown, kept)), any(_bare(s) in quoted for s in kept)


def notes_of(
    text: str, checks: Iterable[tuple[str, tuple[Doubt, ...]]], marks: tuple[str, str]
) -> list[CheckNote]:
    """견주어 볼 문장 — 따옴표를 넣은 뒤의 글자 그대로 적는다(화면이 그 문장을 찾는다)."""
    gap = f"[{re.escape(''.join(marks))}]*"
    out = []
    for sentence, found_doubts in checks:
        found = re.search(gap.join(map(re.escape, sentence)), text)
        shown = found[0] if found else sentence
        out.append(CheckNote(text=shown, reason=report_checks.reason(found_doubts)))
    return out


def assemble(
    section: str,
    checked: Sequence[Checked],
    objects: Sequence[TableBlock | FigureBlock],
    cfg: WritingSettings,
) -> Written:
    """문단 사이에 표·그림을 놓는다 — 처음 가리킨 문단 뒤, 가리킨 문단이 없으면 절 끝."""
    out = Written()
    left = {o.id: o for o in objects}
    count = 1
    for c in checked:
        made = to_paragraphs(c, f"p-{section}", count, cfg)
        count += len(made)
        out.blocks.extend(made)
        out.missing += dropped_lines(c, section)
        for m in POINTER.finditer(" ".join(p.text for p in made)):
            if (found := left.pop(m[2], None)) is not None:
                out.blocks.append(found)
    out.blocks.extend(left.values())
    return out


def fill(paragraph: Paragraph, checked: Checked, cfg: WritingSettings) -> Paragraph | None:
    """숫자를 고른 뒤 다시 쓴 글을 "확인 필요" 자리에 넣는다. 쓸 글이 없으면 None."""
    made = to_paragraphs(replace(checked, waiting=()), "p-x", 1, cfg)
    return made[0].model_copy(update={"id": paragraph.id}) if made else None


def passages_of(
    keys: Iterable[str], docs: Mapping[str, SourceDoc], objects: Iterable[str]
) -> list[Passage]:
    """정해진 조각만 — 문단 하나를 다시 쓸 때."""
    units = []
    shown = []
    for key in keys:
        source, bid = split_key(key)
        units.append(SourceUnit(id=key, source=source, title="", blocks=[bid]))
        shown.append(key)
    known = set(objects)
    spot = Placed("", tuple(units), tuple(k for k in shown if k in known))
    return passages(spot, docs, known)


def _quoted_whole(text: str) -> tuple[str, ...]:
    """온 문장이 인용인 것 — "“…하였다”." """
    found = (re.fullmatch(r"“([^“”]+)”[.!?]?", s) for s in _SENTENCE.split(text))
    return tuple(_bare(m[1]) for m in found if m)


_BACK = re.compile(
    r"(?:이에|이를|이는|이로|이러한|이와|이런|이처럼|그러나|그러므로|따라서|또한|반면|해당|"
    r"(?:이|그|위|앞)(?:의)? )"
)


def _is_blank(p: Paragraph | None) -> bool:
    return p is not None and bool(p.needs) and not p.text.strip()


def _origin(ref: Ref, docs: Mapping[str, SourceDoc]) -> str:
    doc = docs.get(ref.source)
    block = doc.block(ref.block) if doc is not None else None
    if block is None:
        return ""
    if block.kind in OBJECT_KINDS:
        return " ".join(table_text(block, object_title(block, doc))[1])
    return one_line(block.text)


def summary_passages(
    report: FinalReport,
    chapters: Iterable[str],
    limit: int,
    skip: Collection[str] = (),
    docs: Mapping[str, SourceDoc] | None = None,
) -> list[Passage]:
    """요약문의 근거 — 다 쓴 본문의 문단. 길면 절마다 앞 문단부터 고르게 담는다. 그 문단이 바탕으로
    삼은 자료를 이름으로 삼는다 — 요약문에서도 자료의 구별을 잃지 않게. skip: 넣지 않을 절.
    docs: 있으면 그 문단이 바탕으로 삼은 원문도 함께 담는다(AI 에 보내지 않고 검사에만 쓴다)."""
    want = set(chapters)
    rows = [
        (n, c.id, p, _is_blank(before))
        for c in report.chapters
        if c.id in want
        for section in c.sections
        if section.id not in skip
        for every in [[b for b in section.blocks if isinstance(b, Paragraph)]]
        for n, (before, p) in enumerate(zip([None, *every], every, strict=False))
        if p.text and p.refs and p.origin != "source"
    ]
    size, kept = 0, []
    for _n, i, cid, p, after_blank in sorted(
        ((n, i, *row) for i, (n, *row) in enumerate(rows)), key=lambda r: r[:2]
    ):
        every = _SENTENCE.split(p.text)
        # 비워 둔 문단을 받는 말("이에 따른 …")은 요약에서 엉뚱한 것을 가리키게 된다
        while after_blank and every and _BACK.match(every[0]):
            every = every[1:]
        # 표를 가리키는 표시만 지운다. 문장째 빼면 뒤 문장의 "이러한 경향" 이 받을 것이 없어진다
        text = " ".join(
            strip_pointers(t)
            for t in every
            if not _POINTING.search(t) or re.search(r"\d", strip_pointers(t))
        )
        if not text or size + len(text) > limit:
            continue
        size += len(text)
        kept.append((i, cid, p, re.sub("[“”]", "", text)))
    return [
        Passage(
            f"p{k}",
            join_sources(p.refs),
            p.id,
            text,
            (text,),
            p.refs[0],
            more=tuple(p.refs[1:]),
            chapter=cid,
            quoted=_quoted_whole(p.text),
            origin=tuple(_origin(r, docs) for r in p.refs) if docs else (),
            marked=tuple((n.text, n.reason) for n in p.checks),
        )  # fmt: skip
        for k, (_, cid, p, text) in enumerate(sorted(kept, key=lambda r: r[0]), 1)
    ]


def source_blocks(
    spot: Placed, docs: Mapping[str, SourceDoc], page: PageSettings, prefix: str
) -> list[Block]:
    """부록 — AI 를 거치지 않고 자료의 글을 그대로."""
    out: list[Block] = []
    for unit in spot.units:
        doc = docs[unit.source]
        for bid in unit.blocks:
            key, block = key_of(unit.source, bid), doc.block(bid)
            if block is None:
                continue
            if block.kind in TEXT_KINDS and block.text.strip():
                text = " ".join(t for t in (block.marker, one_line(block.text)) if t)
                refs = [ref_of(unit.source, block)]
                pid = block_name(f"p-{prefix}", len(out) + 1)
                out.append(Paragraph(id=pid, text=text, refs=refs, origin="source"))
            elif block.kind in OBJECT_KINDS and key in spot.objects:
                if (made := object_block(key, doc, page)) is not None:
                    out.append(made)
    return out


_LOST: dict[str, str] = {
    "vector_format": "다른 프로그램의 그림 형식이라 옮기지 못했습니다.",
    "damaged": "그림 자료가 깨져 있습니다.",
    "too_large": "그림이 너무 큽니다.",
    "over_budget": "그림이 너무 많아 옮기지 못했습니다.",
    "linked": "그림이 파일 안에 들어 있지 않습니다.",
    "chart": "문서 프로그램에서 그린 차트라 옮기지 못했습니다.",
    "drawing": "문서 프로그램의 도형으로 그린 그림이라 옮기지 못했습니다.",
    "embedded_object": "다른 프로그램의 개체라 옮기지 못했습니다.",
    "not_found": "제목은 있지만 표나 그림을 찾지 못했습니다.",
}
_LOST_TAIL = " 원본을 보고 직접 넣어 주십시오."


_NOTE = {"footnote": "각주", "endnote": "미주"}
_PUT = "필요하면 목차에 넣거나 직접 적어 주십시오."


def not_moved(
    docs: Mapping[str, SourceDoc], units: Sequence[SourceUnit], used: Collection[str]
) -> list[Missing]:
    """새 보고서로 옮기지 않은 자료의 글 — 첫 제목 앞, 요약문처럼 앱이 새로 쓰는 자리, 목차에 넣지
    않은 것, 각주. used: 목차에 쓴 단위."""
    out: list[Missing] = []
    last: tuple[str, str] | None = None  # 바로 앞 단위의 (파일, 까닭) — 이어지면 한 줄로
    for unit in units:
        blocks = [b for i in unit.blocks if (b := docs[unit.source].block(i)) is not None]
        texts = [b for b in blocks if b.kind in TEXT_KINDS and b.text.strip()]
        if unit.id in used or unit.role == "reference" or not texts:
            last = None if unit.id in used else last
            continue
        if unit.role != "skip":
            reason, name = f"목차에 넣지 않은 글입니다. {_PUT}", unit.title
        elif blocks[0].kind != "heading" and not unit.path:
            reason, name = f"첫 제목 앞의 글이라 표지로 보고 옮기지 않았습니다. {_PUT}", ""
        else:
            top = unit.path[0] if unit.path else unit.title
            reason = f"“{top}” 아래의 글이라 옮기지 않았습니다. {_PUT}"
            name = top
        if last == (unit.source, reason) and unit.role == "skip":
            continue
        last = (unit.source, reason)
        out.append(
            Missing(
                kind="text",
                reason=reason,
                name=(name or one_line(texts[0].text))[:80],
                source=unit.source,
                block=texts[0].id,
            )
        )
    for sid, doc in docs.items():
        for note in doc.asides:
            if (word := _NOTE.get(note.kind)) and note.text.strip():
                reason = f"{word}라 본문에 옮기지 않았습니다. 필요하면 직접 적어 주십시오."
                name = one_line(note.text)[:80]
                out.append(
                    Missing(kind="text", reason=reason, name=name, source=sid, block=note.near)
                )
    return out


def lost_objects(docs: Mapping[str, SourceDoc], spots: Iterable[Placed]) -> list[Missing]:
    """자료에서 옮기지 못한 표·그림 — 이름과 까닭, 새 보고서에서 놓일 자리."""
    where = {
        key_of(u.source, b): spot.section for spot in spots for u in spot.units for b in u.blocks
    }
    return [
        Missing(
            kind=x.kind,
            reason=_LOST.get(x.reason, "옮기지 못했습니다.") + _LOST_TAIL,
            name=one_line(x.name) or ("이름 없는 표" if x.kind == "table" else "이름 없는 그림"),
            source=sid,
            block=x.block,
            where=where.get(key_of(sid, x.block), "") if x.block else "",
        )
        for sid, doc in docs.items()
        for x in doc.lost
    ]
