"""연구 칸의 자리 — 어디에 두고, 언제 나온 것을 찾고, 무엇을 담당자에게 보이고, 고른 것을 어떻게
넣는가 (ADR 0152). 순수 함수. 후보의 차례와 까닭은 `periodical_choosing`, 실을 수 있는지는
`periodical_research` 가 정한다.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rra.domain.models.periodical import Fit, Issue, KeyDevice, NewsItem, Period, StudyMethod
from rra.domain.models.periodical_content import (
    Content,
    MonthlyContent,
    Research,
    Sentence,
    StudyEntry,
    WeeklyContent,
)
from rra.domain.models.periodical_settings import PeriodicalSettings, StudySettings
from rra.domain.models.periodical_studies import (
    Candidate,
    FoundStudy,
    Seat,
    Span,
    StudyQuery,
    StudyWork,
)
from rra.domain.rules import periodical_choosing as choosing
from rra.domain.rules import periodical_research as research
from rra.domain.rules.periodical_items import nameless
from rra.domain.rules.periodical_names import people
from rra.domain.rules.periodical_numbers import facts_in

SIDES = ("world", "home")
LANES = {("world", "paper"): "overseas", ("home", "paper"): "domestic"}
UNKNOWN = "후보에 없는 연구를 골랐습니다. 화면을 새로 고쳐 주십시오."
ALONE = "연구 칸은 두 건부터 싣습니다. 하나를 더 고르거나 모두 빼 주십시오."
MANY = "해외와 국내에서 {n}건씩까지 고를 수 있습니다."
MANY_WEEKLY = "주간의 한 칸에는 {n}건까지 고를 수 있습니다."
USED = "다른 자리에 실은 연구입니다. 하나만 골라 주십시오."


@dataclass(frozen=True)
class Spot:
    """연구 칸을 둘 자리와 그 쪽의 대표 소식."""

    slot: str
    label: str
    title: str
    body: str
    items: tuple[str, ...]


def spots(content: Content | None) -> list[Spot]:
    """대표 소식이 있는 쪽 — 인포그래픽을 둔 쪽은 뺀다."""
    if content is None:
        return []
    out = []
    if isinstance(content, WeeklyContent) and content.lead.title.sources:
        lead = content.lead
        out.append(_spot("lead.research", "핵심 기사", lead.title, lead.body))
    for p in content.field_pages:
        if p.title.sources and p.infographic is None:
            slot = f"fields.{p.field}.research"
            out.append(_spot(slot, p.label or p.field, p.title, p.body))
    return out


def _spot(slot: str, label: str, title: Sentence, body: Sequence[Sentence]) -> Spot:
    said = " ".join(s.text for s in body)
    return Spot(slot, label, " ".join(title.text.split()), said, tuple(title.sources))


def span(period: Period) -> Span:
    """찾을 기간. 주간은 그 주뿐이고 국가 과제는 찾지 않는다."""
    if period.kind == "weekly":
        return Span(world=period.start, home=period.start, until=period.end, projects=False)
    return Span(**research.since(period), until=period.end)


# ── 찾은 것 → 후보 ────────────────────────────────────────
def as_item(found: FoundStudy, cfg: PeriodicalSettings) -> NewsItem:
    study = found.study
    if study.kind == "project":
        study = study.model_copy(update={"results": research.has_results(found.text)})
    lane = "patent" if study.kind == "patent" else LANES.get((study.side, study.kind), "domestic")
    return nameless(
        NewsItem(
            id="n1",
            source=found.source,
            lane=lane,
            title=found.title,
            outlet=found.outlet,
            published=found.published,
            url=found.url,
            summary=" ".join(found.text.split())[:1000],
            facts=facts_in(found.title, found.text, conditions=cfg.conditions),
            study=study,
        )
    )


def to_judge(
    found: Iterable[FoundStudy], period: Period, taken: Collection[str], cfg: PeriodicalSettings
) -> tuple[list[Candidate], int]:
    """(관련성을 물을 것, 묻지 않고 뺀 수) — 실을 수 없는 것에는 돈을 쓰지 않는다. 종류마다
    돌아가며 뽑아 한 종류가 자리를 다 차지하지 않게 한다."""
    rows: dict[tuple[str, str], list[Candidate]] = {}
    seen: set[str] = set()
    out = 0
    for f in found:
        key = research.key(f.study)
        same = f.title.casefold().replace(" ", "")
        if key in seen or same in seen:
            continue
        seen |= {key, same}
        if not f.text or key in taken or research.too_old(f.study, f.published, period):
            out += 1
            continue
        made = Candidate(id="c1", item=as_item(f, cfg), text=f.text)
        rows.setdefault((f.study.side, f.study.kind), []).append(made)
    kept: list[Candidate] = []
    for side in SIDES:
        own = [r for (s, _), r in rows.items() if s == side]
        turns = [r[n] for n in range(max(map(len, own), default=0)) for r in own if n < len(r)]
        kept += turns[: cfg.studies.judged]
        out += len(turns) - len(turns[: cfg.studies.judged])
    named = [c.model_copy(update={"id": f"c{n}"}) for n, c in enumerate(kept, 1)]
    return named, out


def offered(
    rows: Sequence[Candidate], period: Period, taken: Collection[str], cfg: PeriodicalSettings
) -> list[Candidate]:
    """담당자에게 보일 후보 — 해외·국내마다 고를 차례로 `offered` 건까지. 판정이 갈린 것도 뒤에
    남는다."""
    out: list[Candidate] = []
    for side in SIDES:
        own = [c for c in rows if c.item.study and c.item.study.side == side]
        names = {id(c.item): c for c in own}
        ranked = choosing.offers([c.item for c in own], period, taken)
        out += [names[id(o.item)] for o in ranked][: cfg.studies.offered]
    return out


def notes(
    seat: Seat, period: Period, taken: Collection[str]
) -> dict[str, tuple[bool, tuple[str, ...]]]:
    """후보 → (바로 실을 수 있는가, 걸리는 점)."""
    out = {}
    for c in seat.candidates:
        for o in choosing.offers([c.item], period, taken):
            out[c.id] = (o.usable, o.notes)
    return out


def merged(work: StudyWork, seat: Seat) -> StudyWork:
    """다시 찾은 자리를 넣는다 — 후보마다 새 번호를 받고, 이미 고른 것은 번호 그대로 앞에 남는다."""
    old = work.seat(seat.slot)
    held = [c for c in old.candidates if c.id in old.picks] if old else []
    have = {research.key(c.item.study) for c in held if c.item.study}
    n, fresh = work.next_candidate, []
    for c in seat.candidates:
        if c.item.study and research.key(c.item.study) not in have:
            fresh.append(c.model_copy(update={"id": f"c{n}"}))
            n += 1
    update: dict[str, Any] = {"candidates": [*held, *fresh]}
    if old:
        update |= {"picks": old.picks, "chosen": old.chosen, "written": old.written}
    new = seat.model_copy(update=update)
    return with_seat(work, new).model_copy(update={"next_candidate": n})


def with_seat(work: StudyWork, seat: Seat) -> StudyWork:
    rows = [seat if s.slot == seat.slot else s for s in work.seats]
    return work.model_copy(update={"seats": rows if work.seat(seat.slot) else [*work.seats, seat]})


# ── 고르기 ────────────────────────────────────────────────
def wrong_picks(
    work: StudyWork, seat: Seat, picks: Sequence[str], period: Period, cfg: StudySettings
) -> str:
    """고를 수 없는 까닭. 괜찮으면 빈칸. 모두 빼는 것은 언제나 된다."""
    have = {c.id: c for c in seat.candidates}
    if not set(picks) <= have.keys() or len(set(picks)) != len(picks):
        return UNKNOWN
    if not picks:
        return ""
    if len(picks) < research.LEAST:
        return ALONE
    studies = [s for i in picks if (s := have[i].item.study)]
    if period.kind == "weekly":
        if len(picks) > cfg.weekly:
            return MANY_WEEKLY.format(n=cfg.weekly)
    elif any(sum(s.side == side for s in studies) > cfg.per_side for side in SIDES):
        return MANY.format(n=cfg.per_side)
    if {research.key(s) for s in studies} & picked_keys(work, seat.slot):
        return USED
    for i in picks:
        item = have[i].item
        if item.study and (old := research.too_old(item.study, item.published, period)):
            return old
    return ""


def picked_keys(work: StudyWork, but: str = "") -> set[str]:
    """이 호의 다른 자리에서 고른 연구의 번호."""
    return {
        research.key(c.item.study)
        for s in work.seats
        if s.slot != but
        for c in s.candidates
        if c.id in s.picks and c.item.study
    }


def first_picks(
    seat: Seat, period: Period, taken: Collection[str], cfg: StudySettings
) -> list[str]:
    """규칙의 맨 앞 것 — 사람이 고르지 않는 시험에서만 쓴다. 두 건이 안 되면 비운다."""
    names = {id(c.item): c.id for c in seat.candidates}

    def best(side: str, most: int) -> list[str]:
        own = [c.item for c in seat.candidates if c.item.study and c.item.study.side == side]
        ranked = choosing.offers(own, period, taken)
        return [names[id(i)] for i in choosing.automatic(ranked, most)]

    if period.kind == "weekly":
        got = [*best("home", cfg.weekly), *best("world", cfg.weekly)][: cfg.weekly]
    else:
        got = [*best("world", cfg.per_side), *best("home", cfg.per_side)]
    return got if len(got) >= research.LEAST else []


# ── 넣기 ──────────────────────────────────────────────────
def with_box[C: (WeeklyContent, MonthlyContent)](content: C, slot: str, box: Research | None) -> C:
    if slot == "lead.research":
        lead = content.lead.model_copy(update={"research": box})
        return content.model_copy(update={"lead": lead})
    field = slot.split(".")[1]
    pages = [
        p.model_copy(update={"research": box}) if p.field == field else p
        for p in content.field_pages
    ]
    return content.model_copy(update={"field_pages": pages})


def entered(issue: Issue, chosen: Sequence[NewsItem]) -> tuple[Issue, dict[str, str]]:
    """고른 자료를 호에 넣는다 — (호, 연구의 번호 → 호 안의 번호). 이미 있으면 그 번호를 쓴다."""
    have = {research.key(i.study): i.id for i in issue.studies if i.study}
    rows, n = list(issue.studies), issue.next_item
    for item in chosen:
        if item.study is None:
            continue
        if (key := research.key(item.study)) in have:  # 다시 쓴 글에 맞는 연구 방법으로
            rows = [
                i.model_copy(update={"study": item.study}) if i.id == have[key] else i for i in rows
            ]
            continue
        have[key] = f"n{n}"
        rows.append(item.model_copy(update={"id": f"n{n}"}))
        n += 1
    return issue.model_copy(update={"studies": rows, "next_item": n}), have


def tidy(issue: Issue) -> Issue:
    """글이 더는 가리키지 않는 찾은 연구를 뺀다."""
    used = in_use(issue)
    rows = [i for i in issue.studies if i.id in used or i.origin == "entered"]
    return issue.model_copy(update={"studies": rows})


def box_at(content: Content | None, slot: str) -> Research | None:
    return next((b for at, b in research.boxes(content) if at == slot), None) if content else None


def renamed(box: Research, names: Mapping[str, str]) -> Research:
    """후보의 번호를 호의 번호로."""

    def said(s: Sentence) -> Sentence:
        return s.model_copy(update={"sources": [names[i] for i in s.sources]})

    return box.model_copy(
        update={
            "entries": [
                e.model_copy(
                    update={
                        "item": names[e.item],
                        "title": said(e.title),
                        "body": [said(s) for s in e.body],
                    }
                )
                for e in box.entries
            ]
        }
    )


def in_use(issue: Issue) -> set[str]:
    """글이 가리키는 연구 자료 — 치워 둔 다른 모양의 글까지."""
    every = [c for c in (issue.content, *issue.shelves.values()) if c is not None]
    dumped = " ".join(c.model_dump_json() for c in every)
    return set(re.findall(r'"(n[1-9]\d{0,4})"', dumped))


def stale(seat: Seat, spot: Spot | None) -> bool:
    """후보를 찾은 뒤 대표 소식이 바뀌었다."""
    return spot is None or not set(seat.about) & set(spot.items)


# ── AI 의 답 읽기 ─────────────────────────────────────────
def _line(value: Any, most: int) -> str:
    return " ".join(value.split())[:most].strip() if isinstance(value, str) else ""


def _words(value: Any) -> list[str]:
    rows = value if isinstance(value, list) else []
    said = (_line(w, 61) for w in rows)
    return list(dict.fromkeys(w for w in said if 1 < len(w) <= 60 and not people(w)))[:4]


def query_from(row: Mapping[str, Any]) -> StudyQuery:
    topic = _line(row.get("topic"), 30)
    return StudyQuery(topic=topic, ko=_words(row.get("ko")), en=_words(row.get("en")))


def fit_from(row: Mapping[str, Any], docs: Mapping[str, tuple[str, str, str]]) -> Fit:
    """관련성 판정. `docs` 는 근거로 쓸 수 있는 소식 → (제목, 링크, 글): 구절이 그 글에 그대로
    있을 때만 근거로 남긴다."""
    said = row.get("device")
    device = None
    if isinstance(said, Mapping) and (name := _line(said.get("name"), 60)):
        title, link, text = docs.get(str(said.get("doc") or ""), ("", "", ""))
        quote = _line(said.get("quote"), 300)
        proved = len(quote) >= 4 and quote.casefold() in " ".join(text.split()).casefold()
        device = (
            KeyDevice(device=name, title=title[:300], link=link, quote=quote)
            if proved
            else KeyDevice(device=name)
        )
    same = row.get("same") is True
    return Fit(
        same=same,
        why=_line(row.get("why"), 200),
        device=device,
        clear=row.get("clear") is True,
        pro=_line(row.get("pro"), 200),
        con=_line(row.get("con"), 200),
    )


def method_from(row: Mapping[str, Any], item: NewsItem, text: str) -> NewsItem:
    """초록에 그대로 있는 구절로 확인된 연구 방법만 — 아니면 비운다."""
    study = item.study
    if study is None or study.kind != "paper":
        return item
    method = str(row.get("method") or "")
    basis = _line(row.get("method_basis"), 300)
    if method not in research.METHODS:
        return item
    told: StudyMethod = method  # type: ignore[assignment]
    new = study.model_copy(update={"method": told, "method_basis": basis})
    return item if research.unfounded(new, text) else item.model_copy(update={"study": new})


def entries(rows: Iterable[tuple[NewsItem, Sentence, Sequence[Sentence]]]) -> Iterator[StudyEntry]:
    for n, (item, title, body) in enumerate(rows, 1):
        yield StudyEntry(id=f"s{n}", item=item.id, title=title, body=list(body))
