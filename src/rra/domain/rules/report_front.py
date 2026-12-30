"""앞붙이 값과 참고문헌을 자료에서 찾는다 (ADR 0137) — 순수 함수.

"이름 : 값" 줄과 표의 이름 칸 옆에서만 찾는다. 찾은 것은 제안이다 — 사용자가 확인해야 들어간다.
이름표는 설정(`front_labels`·`role_labels`)에 있다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence

from rra.domain.models.final_report import Advisor, FinalReport, Front, Ref, Reference, Researcher
from rra.domain.models.final_report_settings import FinalReportSettings
from rra.domain.models.final_report_work import FoundValue, SourceEntry
from rra.domain.models.source_doc import SourceBlock, SourceDoc
from rra.domain.rules import report_layout, source_outline
from rra.domain.rules.source_refs import one_line, ref_of

# 앞의 빈칸·글머리와 이름 뒤의 빈칸은 되돌아가 세지 않는다 — 빈칸만 긴 줄에서 시간이 줄 길이의
# 제곱으로 늘지 않게
_PAIR = re.compile(
    r"^[\s○●▪■□·*\-]*+(?P<name>[가-힣A-Za-z][가-힣A-Za-z ]{1,19}?)\s*+[:：]\s*+(?P<value>\S.*)$"
)
_PERSON = re.compile(r"^(?P<name>[가-힣]{2,4}|[가-힣] [가-힣]{1,2}|[A-Z][A-Za-z.\- ]{2,40}?)"
                     r"\s*(?:[(（](?P<where>[^()（）]{2,60})[)）])?$")  # fmt: skip
_YEAR = re.compile(r"(?:19|20)\d{2}")
_HANGUL = re.compile(r"[가-힣]")
_MARKER = re.compile(r"^\s*(?:\[\d+\]|\(?\d+[.)]|[○●▪■□·*\-])\s*")


def _tight(text: str) -> str:
    return "".join(text.split())


def pairs(source: str, doc: SourceDoc) -> Iterable[tuple[str, str, Ref]]:
    """(이름, 값, 자리)."""
    for block in doc.blocks:
        if block.kind in ("paragraph", "list_item"):
            for line in block.text.splitlines():
                if m := _PAIR.match(line):
                    yield _tight(m["name"]), one_line(m["value"]), ref_of(source, block)
        elif block.table is not None:
            yield from _beside(source, block)


def _beside(source: str, block: SourceBlock) -> Iterable[tuple[str, str, Ref]]:
    rows: dict[int, list] = {}
    for cell in block.table.cells if block.table else ():
        rows.setdefault(cell.row, []).append(cell)
    for row in rows.values():
        row.sort(key=lambda c: c.col)
        for a, b in zip(row, row[1:], strict=False):
            if a.text.strip() and b.text.strip():
                yield _tight(a.text), one_line(b.text), ref_of(source, block)


def find(docs: Mapping[str, SourceDoc], cfg: FinalReportSettings) -> list[FoundValue]:
    out: list[FoundValue] = []
    seen: set[tuple[str, str, str]] = set()

    def add(key: str, label: str, value: str, ref: Ref, role: str = "") -> None:
        mark = (key, role, _tight(value))
        if value and mark not in seen:
            seen.add(mark)
            found = FoundValue(
                id=f"v{len(out) + 1}", key=key, label=label, value=value, role=role, ref=ref
            )
            out.append(found)

    fields = {_tight(n): f for f in cfg.front_labels for n in f.names}
    roles = {_tight(n): r for r in cfg.role_labels for n in r.names}
    for sid, doc in docs.items():
        if doc.title and doc.blocks:
            first = next((b for b in doc.blocks if one_line(b.text) == one_line(doc.title)), None)
            add("title", cfg.title_label, one_line(doc.title), ref_of(sid, first or doc.blocks[0]))
        for name, value, ref in pairs(sid, doc):
            if (label := fields.get(name)) is not None and len(value) <= label.max_chars:
                add(label.key, label.label, value, ref)
            elif (role := roles.get(name)) is not None:
                for person in people(value):
                    add(role.to, role.role, person, ref, role.role)
    return out


def people(value: str) -> list[str]:
    """ "가나다(가 연구실), 라마바" → 사람마다. 하나라도 이름 꼴이 아니면 아무도 뽑지 않는다."""
    parts = [one_line(p) for p in re.split(r"[,，·、]|(?<=[)）])\s+", value) if p.strip()]
    return parts if parts and all(_PERSON.match(p) for p in parts) else []


def accept(
    front: Front, refs: Mapping[str, Sequence[Ref]], found: Iterable[FoundValue]
) -> tuple[Front, dict[str, list[Ref]]]:
    """사용자가 확인한 값을 넣는다."""
    values = front.model_dump()
    kept = {k: list(v) for k, v in refs.items()}
    for item in found:
        if item.key in ("researchers", "advisors"):
            m = _PERSON.match(item.value)
            if m is None:
                continue
            name, where = one_line(m["name"]), one_line(m["where"] or "")
            person = (
                Researcher(role=item.role, name=name, affiliation=where)
                if item.key == "researchers"
                else Advisor(organization=where, name=name)
            ).model_dump()
            if person not in values[item.key]:
                values[item.key].append(person)
                kept.setdefault(item.key, []).append(item.ref)
        elif isinstance(values.get(item.key), str):
            values[item.key] = item.value
            kept[item.key] = [item.ref]
    return Front.model_validate(values), kept


# ── 참고문헌 ───────────────────────────────────────────────
UNTITLED = "(자료의 제목을 찾지 못했습니다 — 직접 적어 주십시오)"


def references(
    docs: Mapping[str, SourceDoc],
    entries: Sequence[SourceEntry],
    used: Iterable[str],
    cfg: FinalReportSettings,
) -> list[Reference]:
    """본문이 근거로 삼은 자료와 그 자료의 참고문헌. 자료에 없는 값(기관·연도)은 적지 않는다."""
    names = {e.id: e for e in entries}
    orgs = {_tight(n) for n in cfg.reference_labels.organization}
    dates = {_tight(n) for n in cfg.reference_labels.date}
    texts: list[tuple[str, str | None]] = []
    chosen = [sid for sid in docs if sid in set(used)]
    for sid in chosen:
        entry, found = names.get(sid), list(pairs(sid, docs[sid]))
        org = next((v for n, v, _ in found if n in orgs and len(v) <= 80), "")
        year = next((m[0] for n, v, _ in found if n in dates and (m := _YEAR.search(v))), "")
        # 파일 이름은 쓰지 않는다 — 참고문헌은 한글 파일과 공유받은 사람에게 나간다
        title = one_line(docs[sid].title) or (entry.title if entry else "") or UNTITLED
        texts.append((", ".join(t for t in (org, title, year) if t) + ".", sid))
    for sid in chosen:
        blocks = {b.id: b for b in docs[sid].blocks}
        for unit in source_outline.units_of(sid, docs[sid], cfg.outline):
            if unit.role != "reference":
                continue
            for bid in unit.blocks:
                if blocks[bid].kind in source_outline.TEXT_KINDS:
                    texts.append((_MARKER.sub("", one_line(blocks[bid].text)), None))
    out: dict[str, Reference] = {}
    for text, sid in texts:
        if len(text) > 3 and _tight(text) not in out:
            lang = "ko" if _HANGUL.search(text) else "en"
            out[_tight(text)] = Reference(
                id=f"r{len(out) + 1}", text=text[:500], source_id=sid, lang=lang
            )
    return list(out.values())


def used_sources(report: FinalReport) -> list[str]:
    """본문이 근거로 삼은 자료 — 처음 나온 차례."""
    found: dict[str, None] = {}
    for _, p in report_layout.paragraphs(report):
        found.update((r.source, None) for r in p.refs)
    for b in report_layout.reading_blocks(report):
        found.update((r.source, None) for r in b.refs)
    return list(found)
