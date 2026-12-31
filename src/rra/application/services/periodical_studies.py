"""연구 칸 — 후보 찾기, 담당자의 고르기, 고른 것의 글 (ADR 0152). `PeriodicalDesk` 가 부른다.

후보와 고른 것은 호의 옆 작업 자리(`StudyWork`)에만 있다. 글을 쓸 때 고른 것만 호에 들어간다.
이미 쓴 글은 다시 쓰라고 하지 않는 한 그대로 둔다 — 사람이 고친 글도 있기 때문이다.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field

from rra.application.ports.clock import Stamp
from rra.application.ports.periodical_store import PeriodicalStorePort, PeriodicalUnreadable
from rra.application.ports.periodical_studies import Place, StudyEditorPort
from rra.application.ports.periodical_writer import CostCapReached, Spending, WriterFailed
from rra.domain.models.periodical import Issue, NewsItem
from rra.domain.models.periodical_content import Research, StudyEntry
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.models.periodical_studies import Candidate, Seat, StudyQuery, StudyWork
from rra.domain.rules import periodical_research as research
from rra.domain.rules import periodical_seats as rules

logger = logging.getLogger("rra.periodical")

NO_SPOTS = "대표 소식이 있는 쪽이 없습니다. 먼저 글을 써 주십시오."
ALL_FOUND = "모든 자리의 후보를 이미 찾았습니다. 바꾸려면 그 자리의 [다시 찾기]를 눌러 주십시오."
NOTHING_CHOSEN = "먼저 연구 후보를 골라 주십시오."
NO_SEAT = "없는 자리입니다. 화면을 새로 고쳐 주십시오."
NO_WORDS = "검색어를 하나 이상 넣어 주십시오."
NO_QUERY = "검색어를 만들지 못한 자리가 있습니다: {names}"
CAPPED = "비용 상한에 닿아 찾지 못한 자리가 있습니다: {names}"
UNTOLD = "{name}: 초록으로 확인되는 글을 받지 못한 연구 {n}건을 뺐습니다."
FAILED = "{name}: 글을 쓰지 못했습니다."
SHORT = "{name}: 두 건보다 적어 연구 칸을 찍지 않습니다."


class StudyRejected(Exception):
    """받을 수 없는 부탁 — 글은 화면에 보이는 말이다."""

    def __init__(self, text: str, code: str = "study"):
        super().__init__(text)
        self.code = code


@dataclass(frozen=True)
class SeatView:
    """담당자에게 보이는 자리 하나."""

    slot: str
    label: str
    seat: Seat | None
    stale: bool
    notes: Mapping[str, tuple[bool, tuple[str, ...]]] = field(default_factory=dict)


Note = Callable[..., None]
Read = Callable[[NewsItem], Awaitable[str]]


class StudyBoard:
    def __init__(
        self,
        *,
        store: PeriodicalStorePort,
        editor: StudyEditorPort,
        settings: PeriodicalSettings,
        clock: Stamp,
    ):
        self._store, self._editor, self._cfg, self._clock = store, editor, settings, clock

    # ── 읽기 ─────────────────────────────────────────────
    def view(self, issue: Issue) -> list[SeatView]:
        work, taken = self._store.work(issue.id), self._taken(issue)
        out = []
        for spot in rules.spots(issue.content):
            seat = work.seat(spot.slot)
            used = taken | rules.picked_keys(work, spot.slot)
            out.append(
                SeatView(
                    slot=spot.slot,
                    label=spot.label,
                    seat=seat,
                    stale=seat is not None and rules.stale(seat, spot),
                    notes=rules.notes(seat, issue.period, used) if seat else {},
                )
            )
        return out

    def _taken(self, issue: Issue) -> set[str]:
        """다른 호에 실은 연구."""
        others = []
        for issue_id in self._store.ids():
            if issue_id != issue.id:
                try:
                    others.append(self._store.get(issue_id))
                except PeriodicalUnreadable:  # 깨진 호 하나가 막지 않게
                    continue
        return set(research.taken(others))

    # ── 고르기 ────────────────────────────────────────────
    def pick(self, issue: Issue, slot: str, picks: Sequence[str]) -> None:
        """부르는 쪽이 호를 쥐고 있어야 한다. 빈 `picks` 는 그 칸을 뺀다는 뜻이다."""
        work = self._store.work(issue.id)
        seat = work.seat(slot)
        if seat is None or slot not in {s.slot for s in rules.spots(issue.content)}:
            raise StudyRejected(NO_SEAT, "unknown_item")
        if why := rules.wrong_picks(work, seat, picks, issue.period, self._cfg.studies):
            raise StudyRejected(why, "picks")
        done = seat.model_copy(update={"picks": list(picks), "chosen": True})
        self._store.save_work(issue.id, rules.with_seat(work, done))

    def pick_first(self, issue: Issue) -> dict[str, int]:
        """자리마다 규칙의 맨 앞 것을 고른다 — 사람이 고르지 않는 시험에서만. 자리 → 고른 수."""
        out = {}
        taken = self._taken(issue)
        for spot in rules.spots(issue.content):
            work = self._store.work(issue.id)
            if seat := work.seat(spot.slot):
                used = taken | rules.picked_keys(work, spot.slot)
                picks = rules.first_picks(seat, issue.period, used, self._cfg.studies)
                self.pick(issue, spot.slot, picks)
                out[spot.slot] = len(picks)
        return out

    # ── 찾기 ─────────────────────────────────────────────
    def ready(self, issue: Issue, slot: str, query: StudyQuery | None, replace: bool) -> None:
        spots = {s.slot for s in rules.spots(issue.content)}
        if not spots:
            raise StudyRejected(NO_SPOTS, "no_content")
        if slot and slot not in spots:
            raise StudyRejected(NO_SEAT, "unknown_item")
        if query is not None and not (query.ko or query.en):
            raise StudyRejected(NO_WORDS, "no_words")
        if not slot and not replace and not self._left(issue):
            raise StudyRejected(ALL_FOUND, "nothing_left")

    def _left(self, issue: Issue) -> list[rules.Spot]:
        """아직 찾지 않았거나 대표 소식이 바뀐 자리."""
        work = self._store.work(issue.id)
        return [
            s
            for s in rules.spots(issue.content)
            if (seat := work.seat(s.slot)) is None or not seat.at or rules.stale(seat, s)
        ]

    async def look(
        self,
        issue: Issue,
        *,
        slot: str = "",
        query: StudyQuery | None = None,
        replace: bool = False,
        read: Read,
        spending: Spending,
        note: Note,
    ) -> tuple[str, list[str]]:
        """자리마다 찾아 하나씩 저장한다 — (끝났다는 말, 알릴 말)."""
        spots = rules.spots(issue.content)
        if slot:
            spots = [s for s in spots if s.slot == slot]
        elif not replace:
            spots = self._left(issue)
        note(message="검색어를 만들고 있습니다.", total=len(spots), done=0)
        places = await self._places(issue, spots, read)
        queries = (
            {slot: query}
            if slot and query is not None
            else await self._editor.queries(places, spending=spending)
        )
        told, taken, count, left = [], self._taken(issue), 0, []
        for n, place in enumerate(places):
            note(message=f"{place.label}: 연구를 찾고 있습니다.", done=n)
            own = queries.get(place.slot)
            if own is None:
                left.append(place.label)
                continue
            try:
                seat = await self._editor.look(
                    place, own, issue.period, taken=taken, spending=spending
                )
            except CostCapReached:
                if not n:
                    raise
                told.append(CAPPED.format(names=", ".join(p.label for p in places[n:])))
                break
            seat = seat.model_copy(update={"at": self._clock()})
            self._store.save_work(issue.id, rules.merged(self._store.work(issue.id), seat))
            count += len(seat.candidates)
            logger.info(
                "periodical.studies issue=%s slot=%s found=%d kept=%d failed=%d",
                issue.id, place.slot, seat.found, len(seat.candidates), len(seat.failed),
            )  # fmt: skip
        if left:
            told.append(NO_QUERY.format(names=", ".join(left)))
        return f"연구 후보 {count}건을 찾았습니다. 자리마다 골라 주십시오.", told

    async def _places(self, issue: Issue, spots: Sequence[rules.Spot], read: Read) -> list[Place]:
        known = issue.known
        out = []
        for s in spots:
            items = [known[i] for i in s.items if i in known]
            texts = {i.id: await read(i) for i in items}
            out.append(Place(s.slot, s.label, s.title, s.body, items, texts))
        return out

    # ── 고른 것의 글 ──────────────────────────────────────
    def ready_to_tell(self, issue: Issue, slot: str) -> None:
        work = self._store.work(issue.id)
        spots = {s.slot for s in rules.spots(issue.content)}
        if not any(s.chosen and s.slot in spots and slot in ("", s.slot) for s in work.seats):
            raise StudyRejected(NOTHING_CHOSEN, "no_picks")

    async def tell(
        self, issue: Issue, *, slot: str = "", replace: bool = False, spending: Spending, note: Note
    ) -> tuple[Issue, dict[str, str], list[str]]:
        """(고른 연구를 넣은 호, 연구의 번호 → 초록, 알릴 말). 저장은 부르는 쪽이 한다."""
        work, told = self._store.work(issue.id), []
        read: dict[str, str] = {}
        spots = [
            s
            for s in rules.spots(issue.content)
            if slot in ("", s.slot) and (seat := work.seat(s.slot)) and seat.chosen
        ]
        wrote = 0
        for n, spot in enumerate(spots):
            seat = work.seat(spot.slot)
            note(message=f"{spot.label}: 고른 연구의 글을 쓰고 있습니다.", total=len(spots), done=n)
            chosen = [c for i in seat.picks for c in seat.candidates if c.id == i]
            kept = {} if replace else self._written(issue, spot.slot)
            new = [c for c in chosen if research.key(c.item.study) not in kept]
            got, items = {}, []
            if new:
                try:
                    got, items = await self._told(issue, spot, seat, new, spending, told)
                except CostCapReached:
                    if not wrote:
                        raise
                    told.append(CAPPED.format(names=", ".join(s.label for s in spots[n:])))
                    break
                except WriterFailed:
                    told.append(FAILED.format(name=spot.label))
                    continue
            issue, names = rules.entered(issue, items)
            texts = {research.key(c.item.study): c.text for c in chosen}
            read |= {names[k]: t for k, t in texts.items() if k in names}
            box = self._box(seat.query.topic, chosen, kept, got, names)
            if box.entries and len(box.entries) < research.LEAST:
                told.append(SHORT.format(name=spot.label))
            content = rules.with_box(issue.content, spot.slot, box if box.entries else None)
            issue = issue.model_copy(update={"content": content})
            wrote += 1
        return rules.tidy(issue), read, told

    def _written(self, issue: Issue, slot: str) -> dict[str, StudyEntry]:
        """연구의 번호 → 이미 있는 글. 사람이 고친 것도 그대로 남는다."""
        box = rules.box_at(issue.content, slot)
        items = {i.id: i.study for i in issue.studies if i.study}
        rows = box.entries if box else []
        return {research.key(items[e.item]): e for e in rows if e.item in items and e.title.text}

    async def _told(
        self,
        issue: Issue,
        spot: rules.Spot,
        seat: Seat,
        new: Sequence[Candidate],
        spending: Spending,
        told: list[str],
    ) -> tuple[dict[str, StudyEntry], list[NewsItem]]:
        place = Place(spot.slot, spot.label, spot.title, spot.body, ())
        got = await self._editor.tell(place, seat.query.topic, new, issue.period, spending=spending)
        if got.dropped:
            told.append(UNTOLD.format(name=spot.label, n=len(got.dropped)))
        by_id = {i.id: research.key(i.study) for i in got.items if i.study}
        return {by_id[e.item]: e for e in got.research.entries}, list(got.items)

    @staticmethod
    def _box(
        topic: str,
        chosen: Sequence[Candidate],
        kept: Mapping[str, StudyEntry],
        got: Mapping[str, StudyEntry],
        names: Mapping[str, str],
    ) -> Research:
        """고른 차례대로 — 이미 쓴 글과 새 글을 잇는다."""
        rows = []
        for c in chosen:
            key = research.key(c.item.study)
            e = kept.get(key) or got.get(key)
            if e is not None:
                one = rules.renamed(Research(entries=[e]), {e.item: names[key]})
                rows.append(one.entries[0].model_copy(update={"id": f"s{len(rows) + 1}"}))
        return Research(topic=topic, entries=rows)

    def mark_told(self, issue: Issue) -> None:
        """저장한 뒤 — 글이 들어간 후보를 적어 둔다."""
        work = self._store.work(issue.id)
        items = {i.id: research.key(i.study) for i in issue.studies if i.study}
        for slot, box in research.boxes(issue.content) if issue.content else ():
            seat = work.seat(slot)
            if seat is None:
                continue
            have = {items.get(e.item) for e in box.entries}
            told = [i for i in seat.picks if _key_of(seat, i) in have]
            work = rules.with_seat(work, seat.model_copy(update={"written": told}))
        self._store.save_work(issue.id, work)


def _key_of(seat: Seat, candidate: str) -> str:
    studies = (c.item.study for c in seat.candidates if c.id == candidate)
    return next((research.key(s) for s in studies if s), "")


def words_of(topic: str, ko: Collection[str], en: Collection[str]) -> StudyQuery:
    """담당자가 고친 검색어."""
    clean = {"ko": ko, "en": en}
    rows = {k: [" ".join(w.split()) for w in v if w.strip()] for k, v in clean.items()}
    return StudyQuery(topic=" ".join(topic.split()), **rows)


__all__ = ["SeatView", "StudyBoard", "StudyRejected", "StudyWork", "words_of"]
