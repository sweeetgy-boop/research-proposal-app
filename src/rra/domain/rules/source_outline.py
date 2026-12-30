"""올린 자료의 장·절을 모아 새 보고서의 목차를 짠다 (ADR 0137) — 순수 함수.

- 옮기는 단위는 **제목 하나와 그 바로 아래의 글**(`SourceUnit`)이다. 조각 하나하나를 고르게 하면
  앞뒤 말이 끊긴다.
- 표·그림은 그 단위를 따라간다. 다른 절에 두려면 그 절의 `objects` 에 적는다. 한 번만 놓인다.
- 규칙: 첫 장은 서론(설정의 절 셋), 마지막 장은 결론, 자료는 올린 것 안에서만. AI 의 제안은 이
  규칙에 맞게 고쳐 쓰고(`arrange`), 사용자의 목차는 고치지 않고 까닭을 말한다(`check`).
- 어디에도 쓰지 않은 자료는 말없이 빠뜨리지 않는다(`leftovers`).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rra.domain.models.final_report_settings import OutlineSettings
from rra.domain.models.final_report_work import (
    PlanAppendix,
    PlanChapter,
    PlanSection,
    ReportPlan,
    SourceUnit,
    UnitRole,
)
from rra.domain.models.source_doc import SourceBlock, SourceDoc
from rra.domain.rules.source_refs import bare_title, key_of, one_line, split_key

TEXT_KINDS = ("paragraph", "list_item")
OBJECT_KINDS = ("table", "figure")
_PART = re.compile(r"([csa])(\d{1,9})")


class PlanRejected(ValueError):
    """받지 않은 목차 — 글은 화면에 그대로 보인다."""


def tight(text: str) -> str:
    return "".join(text.split())


def _is(title: str, names: Iterable[str]) -> bool:
    key = tight(bare_title(title)).lower()
    return any(key == tight(n).lower() for n in names)


def _starts(title: str, names: Iterable[str]) -> bool:
    key = tight(title).lower()
    return any(key.startswith(tight(n).lower()) for n in names)


# ── 자료 → 단위 ────────────────────────────────────────────
def units_of(source: str, doc: SourceDoc, cfg: OutlineSettings) -> list[SourceUnit]:
    out: list[SourceUnit] = []
    skipping: int | None = None  # 이 단계 아래는 옮기지 않는다 (제출문·목차 …)
    role: UnitRole = "body"
    seen_heading = False
    titled = any(b.kind == "heading" for b in doc.blocks)
    for block in doc.blocks:
        if block.kind == "heading":
            seen_heading = True
            level = block.level or 1
            if skipping is None or level <= skipping:
                role = _role(block.text, cfg)
                skipping = level if role != "body" else None
            out.append(_unit(source, block, role))
            continue
        # 첫 제목 앞은 표지다 — 이름·날짜뿐이라 본문으로 옮기지 않는다 (제목이 없는 파일은 본문)
        cover = titled and not seen_heading
        if not out or (len(out[-1].blocks) >= cfg.unit_blocks and block.kind in TEXT_KINDS):
            out.append(_unit(source, block, "skip" if cover else role, after=out[-1:]))
        last = out[-1]
        last.blocks.append(block.id)
        last.chars += len(block.text)
        if block.table is not None:
            last.chars += sum(len(c.text) for c in block.table.cells)
    return out


def _role(title: str, cfg: OutlineSettings) -> UnitRole:
    if _is(title, cfg.skip_titles):
        return "skip"
    if _is(title, cfg.reference_titles):
        return "reference"
    if _starts(title, cfg.appendix_titles):
        return "appendix"
    return "body"


def _unit(
    source: str, block: SourceBlock, role: Any, after: Sequence[SourceUnit] = ()
) -> SourceUnit:
    head = block.kind == "heading"
    if head:
        title = bare_title(block.text)
    else:
        title = after[0].title if after else "앞머리"
    return SourceUnit(
        id=key_of(source, block.id),
        source=source,
        title=title[:200],
        level=(block.level or 1) if head else (after[0].level if after else 1),
        path=[bare_title(p)[:200] for p in block.path],
        blocks=[block.id] if head else [],
        chars=len(block.text) if head else 0,
        role=role,
        page=block.page,
    )


def all_units(docs: Mapping[str, SourceDoc], cfg: OutlineSettings) -> list[SourceUnit]:
    return [u for sid, doc in docs.items() for u in units_of(sid, doc, cfg)]


def objects_of(docs: Mapping[str, SourceDoc]) -> dict[str, SourceBlock]:
    return {
        key_of(sid, b.id): b
        for sid, doc in docs.items()
        for b in doc.blocks
        if b.kind in OBJECT_KINDS
    }


def has_content(unit: SourceUnit, docs: Mapping[str, SourceDoc]) -> bool:
    """제목 말고 글이나 표·그림이 있는가."""
    doc = docs.get(unit.source)
    kinds = {b.id: b.kind for b in doc.blocks} if doc else {}
    return any(kinds.get(b) not in (None, "heading", "caption") for b in unit.blocks)


# ── 규칙 목차 ──────────────────────────────────────────────
def _hint(title: str, cfg: OutlineSettings) -> int | None:
    """서론의 몇째 절에 들 제목인가."""
    key = tight(title)
    for i, words in enumerate(cfg.intro_hints):
        if any(w in key for w in words):
            return i
    return None


def rule_plan(
    units: Sequence[SourceUnit], docs: Mapping[str, SourceDoc], cfg: OutlineSettings
) -> ReportPlan:
    """AI 없이 짠 목차 — 자료의 장을 차례대로. 이름이 같은 장·절은 하나로 모은다."""
    intro = [PlanSection(id="", title=t) for t in cfg.intro_sections]
    ending: list[str] = []
    chapters: dict[str, PlanChapter] = {}
    sections: dict[tuple[str, ...], PlanSection] = {}
    appendices: list[PlanAppendix] = []
    for unit in units:
        if unit.role == "appendix":
            if unit.level == 1 or not appendices:
                appendices.append(PlanAppendix(id="", title=_appendix_title(unit, cfg)))
            appendices[-1].units.append(unit.id)
            continue
        if unit.role != "body" or not has_content(unit, docs):
            continue
        top = unit.path[0] if unit.path else unit.title
        if _is(top, (*cfg.intro_titles, cfg.intro_title)):
            found = _hint(unit.title, cfg)
            spot = min(found if found is not None else 0, len(intro) - 1)
            intro[spot].units.append(unit.id)
        elif _is(top, (*cfg.conclusion_titles, cfg.conclusion_title)):
            ending.append(unit.id)
        else:
            chapter = chapters.setdefault(tight(top), PlanChapter(id="", title=top))
            way = [*unit.path[1:], unit.title] if unit.path else [unit.title]
            for depth in range(1, len(way) + 1):  # 글이 없는 위 제목도 둔다
                key = (tight(top), *map(tight, way[:depth]))
                if key not in sections:
                    made = PlanSection(id="", title=way[depth - 1], level=min(depth, 5))
                    _insert(chapter.sections, sections, key, made)
                    sections[key] = made
            sections[key].units.append(unit.id)
    plan = ReportPlan(
        chapters=[
            PlanChapter(id="", title=cfg.intro_title, role="intro", sections=intro),
            *chapters.values(),
            PlanChapter(
                id="",
                title=cfg.conclusion_title,
                role="conclusion",
                sections=[PlanSection(id="", title=cfg.conclusion_section, units=ending)],
            ),
        ],
        appendices=appendices,
        by="rule",
    )
    return arrange(plan, units, docs, cfg)


def _insert(
    out: list[PlanSection],
    known: Mapping[tuple[str, ...], PlanSection],
    key: tuple[str, ...],
    made: PlanSection,
) -> None:
    """같은 위 제목 아래의 마지막 자리에 넣는다 — 둘째 자료의 절이 첫째 자료의 절 곁으로 간다."""
    kin = {id(s) for k, s in known.items() if k[: len(key) - 1] == key[:-1]}
    spots = [i for i, s in enumerate(out) if id(s) in kin]
    out.insert(spots[-1] + 1 if spots else len(out), made)


def _appendix_title(unit: SourceUnit, cfg: OutlineSettings) -> str:
    title = one_line(unit.title)
    return title if not _is(title, cfg.appendix_titles) else cfg.appendix_title


# ── 정리·검사 ──────────────────────────────────────────────
def arrange(
    plan: ReportPlan,
    units: Sequence[SourceUnit],
    docs: Mapping[str, SourceDoc],
    cfg: OutlineSettings,
) -> ReportPlan:
    """규칙에 맞게 고친 목차 — 모르는 자료와 두 번 쓴 자료를 빼고, 서론·결론을 제자리에 두고,
    번호(id)를 새로 붙인다. 빈 장은 뺀다(서론·결론은 남긴다)."""
    fresh = _Fresh({u.id for u in units}, set(objects_of(docs)))
    body: list[PlanChapter] = []
    intro = ending = None
    for chapter in plan.chapters:
        sections = [
            s.model_copy(
                update={
                    "title": one_line(s.title)[: cfg.max_title_chars] or chapter.title,
                    "units": fresh.units(s.units),
                    "objects": fresh.objects(s.objects),
                }
            )
            for s in chapter.sections[: cfg.max_sections]
        ]
        made = chapter.model_copy(
            update={"title": one_line(chapter.title)[: cfg.max_title_chars], "sections": sections}
        )
        if made.role == "intro" and intro is None:
            intro = made
        elif made.role == "conclusion" and ending is None:
            ending = made
        elif made.title and any(s.units or s.objects for s in sections):
            body.append(made.model_copy(update={"role": "body"}))
    intro = _intro(intro, cfg)
    ending = ending or PlanChapter(id="", title="", role="conclusion")
    ending = ending.model_copy(
        update={
            "title": cfg.conclusion_title,
            "sections": ending.sections or [PlanSection(id="", title=cfg.conclusion_section)],
        }
    )
    room = cfg.max_chapters - 2
    if len(body) > room:  # 넘친 장의 자료는 leftovers 로 알린다
        body = body[:room]
    out = plan.model_copy(
        update={
            "chapters": [intro, *body, ending],
            "appendices": [
                a.model_copy(
                    update={"units": kept, "title": one_line(a.title)[:120] or cfg.appendix_title}
                )
                for a in plan.appendices
                if (kept := fresh.units(a.units))
            ],
            "practical": fresh.units(plan.practical),
        }
    )
    return with_ids(out)


def _intro(chapter: PlanChapter | None, cfg: OutlineSettings) -> PlanChapter:
    """서론의 절은 늘 설정의 이름과 차례다."""
    slots = [PlanSection(id="", title=t) for t in cfg.intro_sections]
    for n, section in enumerate(chapter.sections if chapter else ()):
        spot = next(
            (i for i, s in enumerate(slots) if tight(s.title) == tight(section.title)), None
        )
        if spot is None:
            found = _hint(section.title, cfg)
            spot = found if found is not None else n
        slot = slots[min(spot, len(slots) - 1)]
        slot.units.extend(section.units)
        slot.objects.extend(section.objects)
    return PlanChapter(id="", title=cfg.intro_title, role="intro", sections=slots)


class _Fresh:
    """한 번씩만 내준다."""

    def __init__(self, units: set[str], objects: set[str]):
        self._units, self._objects = units, objects

    def units(self, ids: Iterable[str]) -> list[str]:
        return self._take(ids, self._units)

    def objects(self, ids: Iterable[str]) -> list[str]:
        return self._take(ids, self._objects)

    @staticmethod
    def _take(ids: Iterable[str], left: set[str]) -> list[str]:
        out = []
        for i in ids:
            if i in left:
                left.discard(i)
                out.append(i)
        return out


def plan_ids(plan: ReportPlan | None) -> list[str]:
    if plan is None:
        return []
    return [
        *(i for c in plan.chapters for i in (c.id, *(s.id for s in c.sections))),
        *(a.id for a in plan.appendices),
    ]


def plan_titles(plan: ReportPlan | None) -> dict[str, str]:
    return {x.id: x.title for c in (plan.chapters if plan else ()) for x in (c, *c.sections)}


def last_parts(last: Mapping[str, int], ids: Iterable[str]) -> dict[str, int]:
    """갈래마다 지금까지 쓴 가장 큰 번호."""
    out = dict(last)
    for i in ids:
        if m := _PART.fullmatch(i):
            out[m[1]] = max(out.get(m[1], 0), int(m[2]))
    return out


def with_ids(plan: ReportPlan, last: Mapping[str, int] | None = None) -> ReportPlan:
    """빈 id 를 채운다 — 이미 있는 id 는 그대로(확정한 뒤 고쳐도 쓴 장을 알아본다).
    last: 이 문서에서 이미 쓴 번호. 지운 장의 번호를 새 장에 주면 옛 글이 새 제목 아래로 간다."""
    counts = last_parts(last or {}, plan_ids(plan))

    def fresh(kind: str) -> str:
        counts[kind] = counts.get(kind, 0) + 1
        return f"{kind}{counts[kind]}"

    return _reid(plan, lambda kind, old, *_: old or fresh(kind))


def _reid(plan: ReportPlan, name: Callable[..., str]) -> ReportPlan:
    """번호를 다시 붙인다 — name(갈래, 지금 번호, 장, 절)."""
    return plan.model_copy(
        update={
            "chapters": [
                c.model_copy(
                    update={
                        "id": name("c", c.id, c),
                        "sections": [
                            s.model_copy(update={"id": name("s", s.id, c, s)}) for s in c.sections
                        ],
                    }
                )
                for c in plan.chapters
            ],
            "appendices": [
                a.model_copy(update={"id": name("a", a.id, a)}) for a in plan.appendices
            ],
        }
    )


def only_known(plan: ReportPlan, known: Collection[str]) -> ReportPlan:
    """앱이 준 적 없는 번호는 비운다 — 새 줄로 본다."""
    return _reid(plan, lambda _kind, old, *_: old if old in known else "")


def renewed(plan: ReportPlan, before: ReportPlan | None, last: Mapping[str, int]) -> ReportPlan:
    """새로 제안한 목차의 번호 — 모두 새로 뽑는다. 확정한 목차와 제목·자료가 모두 같은 절만
    그 번호를 이어 쓴다(쓴 글이 그대로 맞는 자리다)."""
    old: dict[Any, str] = {}
    for c in before.chapters if before else ():
        old.setdefault(("c", tight(c.title)), c.id)
        for s in c.sections:
            old.setdefault(_line(c, s), s.id)
    left = dict(old)

    def same(_kind: str, _old: str, c: Any, s: PlanSection | None = None) -> str:
        if not isinstance(c, PlanChapter):
            return ""
        return left.pop(("c", tight(c.title)) if s is None else _line(c, s), "")

    return with_ids(_reid(plan, same), last)


def without_sources(plan: ReportPlan, keep: Collection[str]) -> ReportPlan:
    """뺀 자료를 가리키는 줄을 지운 목차."""

    def left(keys: Iterable[str]) -> list[str]:
        return [k for k in keys if split_key(k)[0] in keep]

    return plan.model_copy(
        update={
            "chapters": [
                c.model_copy(
                    update={
                        "sections": [
                            s.model_copy(
                                update={"units": left(s.units), "objects": left(s.objects)}
                            )
                            for s in c.sections
                        ]
                    }
                )
                for c in plan.chapters
            ],
            "appendices": [a.model_copy(update={"units": left(a.units)}) for a in plan.appendices],
            "practical": left(plan.practical),
        }
    )


def _line(chapter: PlanChapter, s: PlanSection) -> tuple[Any, ...]:
    return "s", tight(chapter.title), tight(s.title), tuple(s.units), tuple(s.objects)


def check(
    plan: ReportPlan,
    units: Sequence[SourceUnit],
    docs: Mapping[str, SourceDoc],
    cfg: OutlineSettings,
    used_numbers: Mapping[str, int] | None = None,
) -> ReportPlan:
    """사용자가 보낸 목차 — 고치지 않고, 규칙에 어긋나면 PlanRejected."""
    if len(plan.chapters) < 2:
        raise PlanRejected("서론과 결론을 넣은 장이 두 개 이상이어야 합니다.")
    if len(plan.chapters) > cfg.max_chapters:
        raise PlanRejected(f"장은 {cfg.max_chapters}개까지 둘 수 있습니다.")
    first, last = plan.chapters[0], plan.chapters[-1]
    if tight(first.title) != tight(cfg.intro_title):
        raise PlanRejected(f"첫 장은 '{cfg.intro_title}'이어야 합니다.")
    if tight(last.title) != tight(cfg.conclusion_title):
        raise PlanRejected(f"마지막 장은 '{cfg.conclusion_title}'이어야 합니다.")
    want = [tight(t) for t in cfg.intro_sections]
    if [tight(s.title) for s in first.sections if s.level == 1] != want:
        raise PlanRejected(f"서론의 절은 {' → '.join(cfg.intro_sections)} 차례여야 합니다.")
    ids: list[str] = []
    known, objects = {u.id for u in units}, set(objects_of(docs))
    used: set[str] = set()
    for chapter in plan.chapters:
        ids.append(chapter.id)
        if not one_line(chapter.title):
            raise PlanRejected("제목이 빈 장이 있습니다.")
        if len(chapter.sections) > cfg.max_sections:
            raise PlanRejected(f"한 장에 절은 {cfg.max_sections}개까지 둘 수 있습니다.")
        for section in chapter.sections:
            ids.append(section.id)
            if not one_line(section.title):
                raise PlanRejected("제목이 빈 절이 있습니다.")
            _take(section.units, known, used, "자료")
            _take(section.objects, objects, used, "표·그림")
    for appendix in plan.appendices:
        ids.append(appendix.id)
        _take(appendix.units, known, used, "자료")
    _take(plan.practical, known, used, "자료")
    named = [i for i in ids if i]
    if len(named) != len(set(named)):
        raise PlanRejected("목차의 번호가 겹칩니다. 새로 불러온 뒤 다시 고쳐 주십시오.")
    titles = [c.title for c in plan.chapters] + [s.title for c in plan.chapters for s in c.sections]
    if any(len(t) > cfg.max_title_chars for t in titles):
        raise PlanRejected(f"제목은 {cfg.max_title_chars}자까지입니다.")
    roles: list[Any] = ["intro", *["body"] * (len(plan.chapters) - 2), "conclusion"]
    chapters = [c.model_copy(update={"role": r}) for c, r in zip(plan.chapters, roles, strict=True)]
    made = plan.model_copy(update={"chapters": chapters, "by": "user", "note": ""})
    return with_ids(made, used_numbers)


def _take(ids: Iterable[str], known: Collection[str], used: set[str], what: str) -> None:
    for i in ids:
        if i not in known:
            raise PlanRejected(f"올린 자료에 없는 {what}가 들어 있습니다. 새로 불러와 주십시오.")
        if i in used:
            raise PlanRejected(f"같은 {what}를 두 곳에 넣었습니다.")
        used.add(i)


# ── 놓이는 자리 ────────────────────────────────────────────
@dataclass(frozen=True)
class Placed:
    section: str  # 절 id
    units: tuple[SourceUnit, ...]
    objects: tuple[str, ...]  # 자료 차례


def placed(
    plan: ReportPlan, units: Sequence[SourceUnit], docs: Mapping[str, SourceDoc]
) -> dict[str, Placed]:
    """절(부록) id → 쓸 자료와 놓을 표·그림. 다른 절에 적힌 표·그림은 제 단위를 따라가지 않는다."""
    by_id = {u.id: u for u in units}
    objects = objects_of(docs)
    moved = {o for c in plan.chapters for s in c.sections for o in s.objects}
    out: dict[str, Placed] = {}

    def add(section: str, ids: Iterable[str], extra: Iterable[str] = ()) -> None:
        mine = tuple(by_id[i] for i in ids if i in by_id)
        follow = [
            key
            for u in mine
            for b in u.blocks
            if (key := key_of(u.source, b)) in objects and key not in moved
        ]
        out[section] = Placed(section, mine, (*follow, *(o for o in extra if o in objects)))

    for chapter in plan.chapters:
        for section in chapter.sections:
            add(section.id, section.units, section.objects)
    for appendix in plan.appendices:
        add(appendix.id, appendix.units)
    return out


def leftovers(
    plan: ReportPlan, units: Sequence[SourceUnit], docs: Mapping[str, SourceDoc]
) -> tuple[list[SourceUnit], list[str]]:
    """(어디에도 쓰지 않은 자료, 놓이지 않은 표·그림). 표지·목차·참고문헌 자리는 세지 않는다."""
    spots = placed(plan, units, docs)
    used = {u.id for p in spots.values() for u in p.units} | set(plan.practical)
    shown = {o for p in spots.values() for o in p.objects}
    left = [
        u for u in units
        if u.id not in used and u.role in ("body", "appendix") and has_content(u, docs)
    ]  # fmt: skip
    skipped = {
        key_of(u.source, b) for u in units if u.role in ("skip", "reference") for b in u.blocks
    }
    return left, [o for o in objects_of(docs) if o not in shown and o not in skipped]


# ── AI ────────────────────────────────────────────────────
def catalog(
    units: Sequence[SourceUnit],
    docs: Mapping[str, SourceDoc],
    names: Mapping[str, str],
    limit: int,
) -> tuple[str, dict[str, str], bool]:
    """AI 에 보이는 자료 목록 — (글, 짧은 표식 → 단위 id, 잘랐는가). 글은 단위의 첫머리만."""
    codes: dict[str, str] = {}
    lines: list[str] = []
    size, cut, source = 0, False, None
    for unit in units:
        if unit.role not in ("body", "appendix") or not has_content(unit, docs):
            continue
        if unit.source != source:
            source = unit.source
            lines.append(f"[자료: {names.get(source, '')}]")
        blocks = {b.id: b for b in docs[unit.source].blocks}
        mine = [blocks[b] for b in unit.blocks]
        first = next((one_line(b.text)[:90] for b in mine if b.kind in TEXT_KINDS), "")
        things = [
            one_line(blocks[b.caption].text)[:60] if b.caption in blocks else b.kind
            for b in mine
            if b.kind in OBJECT_KINDS
        ]
        code = f"u{len(codes) + 1}"
        where = " > ".join([*unit.path, unit.title])
        line = f"{code} | {'부록 · ' if unit.role == 'appendix' else ''}{where} | {unit.chars}자"
        line += f" | {first}" + (f" | 표·그림: {'; '.join(things[:6])}" if things else "")
        if size + len(line) > limit:
            cut = True
            break
        size += len(line)
        codes[code] = unit.id
        lines.append(line)
    return "\n".join(lines), codes, cut


def read_answer(data: Any, codes: Mapping[str, str]) -> ReportPlan | None:
    """AI 의 답 → 목차(아직 정리 전). 꼴이 아니면 None."""
    if not isinstance(data, Mapping) or not isinstance(data.get("chapters"), list):
        return None

    def ids(value: Any) -> list[str]:
        return (
            [codes[c] for c in value if isinstance(c, str) and c in codes]
            if isinstance(value, list)
            else []
        )

    chapters = []
    for item in data["chapters"]:
        if not isinstance(item, Mapping) or not isinstance(item.get("title"), str):
            continue
        sections = [
            PlanSection(
                id="",
                title=s["title"],
                level=s["level"] if s.get("level") in (1, 2, 3) else 1,
                units=ids(s.get("units")),
            )
            for s in item.get("sections") or ()
            if isinstance(s, Mapping) and isinstance(s.get("title"), str)
        ]
        role = item.get("role")
        chapters.append(
            PlanChapter(
                id="",
                title=bare_title(item["title"]),
                role=role if role in ("intro", "conclusion") else "body",
                sections=[s.model_copy(update={"title": bare_title(s.title)}) for s in sections],
            )
        )
    if not any(s.units for c in chapters for s in c.sections):
        return None
    appendices = [
        PlanAppendix(id="", title=bare_title(a["title"]), units=ids(a.get("units")))
        for a in data.get("appendices") or ()
        if isinstance(a, Mapping) and isinstance(a.get("title"), str)
    ]
    return ReportPlan(
        chapters=chapters, appendices=appendices, practical=ids(data.get("practical")), by="ai"
    )
