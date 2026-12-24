"""원문공개 확인 — 관리자 목록·켜고 끄기(한 건·여러 건)·알리오 자료로 채우기·처음 상태로
되돌리기 (ADR 0106 덧붙임, ADR 0107, ADR 0112).

    desk = DisclosureDesk(settings=…, admin_repository=parts.repo, disclosure_ok=…, evidence=…,
                          alio_items=…, today=…)
    ok, closed = desk.gates()                  # 종료 단계 고르기 규칙(`rules.ineligible`)에 넘긴다
    listing = await desk.listing()             # 원문공개 칸이 없는 요약문 + 지금 상태 + 알리오 건수
    row = await desk.set_one(doc_id, on)       # 한 건 (잠긴 것을 켜면 PromoInputError)
    result = await desk.set_many(doc_ids, on)  # 여러 건 — 켤 수 없는 것은 건너뛰고 사유별 건수
    fill = await desk.fill(apply=False)        # 미리보기 / apply=True 면 채움
    fill = await desk.fill(apply=True, doc_ids=[…])  # 공시 연도 기준으로 맞춘 것은 고른 것만
    result = await desk.reset_many(doc_ids)    # 처음 상태로 되돌리기(어느 상태에서든)

저장은 두 곳이다 — 켬/끔은 `DisclosureOkPort`(파일 꼴을 바꾸지 않는다), 누가 무엇을 근거로 켰는지는
`DisclosureEvidencePort`(새 파일). 쓰는 순서: 두 파일이 읽히는지 먼저 본 뒤(`_writable` — 깨졌으면
옮기고 이번 쓰기 거절, 아무것도 쓰지 않는다) 켬 목록 → 근거 기록. 중간에 멈추면 켬 목록만 바뀐 채
남을 수 있는데, 그때 그 요약문은 '관리자가 켬'으로 읽힌다(자동 채우기가 건드리지 않는다).

처음 상태로 되돌리기(ADR 0112)는 그 요약문을 켬 목록과 근거 기록에서 지운다(두 파일의 꼴은 그대로)
— 되돌린 기록은 세 번째 저장 `DisclosureResetPort`(새 파일)에 남기고, 채우기는 되돌린 적 있는
요약문을 관리자가 고른 것만 채운다. 되돌릴 때 쓰는 순서는 되돌린 기록 → 켬 목록 → 근거 기록이다.
중간에 멈춰도 켜지는 것이 없고(켬 목록에서 지우는 일뿐이다), 되돌린 기록 없이 처음 상태만 남는 일도
없다(먼저 쓴 기록은 요약문이 처음 상태가 될 때까지 세지 않는다). 골라 채우거나 손으로 **켠** 뒤에는
마지막에 그 되돌린 기록을 지운다(지우기 전에 멈추면 남은 기록은 세지 않는다 — 지금 상태가 이긴다).
되돌린 요약문을 손으로 끄는 것은 아무것도 바꾸지 않는다(기록도 그대로). 되돌린 기록을 읽지 못하는
동안(저장소의 `broken`)의 채우기는 처음 상태인 요약문을 모두 골라야 채운다.

맞출 상대(알리오 항목)는 앱에 이미 들어온 자료뿐이다 — 저장소의 알리오 요약 문서(사내 공시완료
폴더의 요약문이 아닌 것)와 공시 목록 CSV(`AlioItemsPort`). 새로 받지 않는다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from rra.application.ports.promo_disclosure import (
    AlioItemsPort,
    DisclosureEvidencePort,
    DisclosureOkPort,
    DisclosureResetPort,
    SourceDocumentsPort,
)
from rra.domain.models import Document
from rra.domain.models.promo import PromoSettings
from rra.domain.models.promo_disclosure import AlioItem, DisclosureEvidence, Match
from rra.domain.rules import promo as rules
from rra.domain.rules import promo_disclosure as disclosure

logger = logging.getLogger("rra.promo")

SKIP_REASONS: tuple[str, ...] = ("locked", "not_unknown", "missing")
RESET_SKIP_REASONS: tuple[str, ...] = ("not_unknown", "missing")  # 되돌리기는 잠긴 것도 한다


@dataclass(frozen=True)
class DisclosureRow:
    doc: Document
    since: str | None  # 켬 목록의 날짜(잠긴 것은 켜져 있어도 꺼진 것으로 본다 — `state`)
    evidence: DisclosureEvidence | None
    state: disclosure.RowState


@dataclass(frozen=True)
class DisclosureListing:
    rows: list[DisclosureRow]
    broken: bool  # 켬 목록 파일이 깨져 옮겼다
    evidence_broken: bool  # 근거 기록 파일이 깨져 옮겼다
    alio_seen: int  # 앱에 들어온 알리오 항목(같은 공시는 하나로)
    alio_items: int  # 그 가운데 공개 여부를 읽은(맞출 수 있는) 항목
    alio_failed: bool  # 공시 목록 파일을 읽지 못했다
    reset_broken: bool = False  # 되돌린 기록 파일이 깨져 옮겼다

    @property
    def reset_count(self) -> int:
        """되돌린 적 있는(채우기에서 골라야 채우는) 요약문 수."""
        return sum(1 for r in self.rows if r.state.reset_at is not None)

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def on_count(self) -> int:
        return sum(1 for r in self.rows if r.state.on)

    @property
    def hidden_count(self) -> int:
        return sum(1 for r in self.rows if not r.state.on)

    @property
    def auto_on_count(self) -> int:
        return sum(1 for r in self.rows if r.state.on and r.state.source == "alio")

    @property
    def alio_closed_count(self) -> int:
        return sum(1 for r in self.rows if r.state.locked)


@dataclass(frozen=True)
class BulkResult:
    changed: list[DisclosureRow]
    same: int  # 이미 그 상태였던 것
    skipped: dict[str, int]  # 사유(SKIP_REASONS)별 건수
    listing: DisclosureListing


@dataclass(frozen=True)
class FillResult:
    applied: bool
    plan: disclosure.FillPlan
    matches: dict[str, Match]
    docs: dict[str, Document] = field(default_factory=dict)
    listing: DisclosureListing | None = None


class DisclosureDesk:
    def __init__(
        self,
        *,
        settings: PromoSettings,
        admin_repository: Any,  # 저장소 전체(documents_of·get_document)
        disclosure_ok: DisclosureOkPort,
        evidence: DisclosureEvidencePort,
        alio_items: AlioItemsPort | None = None,
        today: Callable[[], date] = date.today,
        reset_marks: DisclosureResetPort | None = None,
    ):
        self.settings = settings
        self.repository = admin_repository
        self.ok = disclosure_ok
        self.evidence = evidence
        self.alio_items = alio_items
        self.today = today
        # 되돌린 기록(ADR 0112) — 없이 조립하면 되돌린 기록을 남기지 않는다(되돌리기 자체는 된다)
        self.reset_marks = reset_marks

    def _marks(self) -> dict[str, str]:
        return self.reset_marks.load() if self.reset_marks is not None else {}

    def _put_marks(self, changes: dict[str, str | None]) -> None:
        if changes and self.reset_marks is not None:
            self.reset_marks.put(changes)

    # ── 종료 단계 고르기 규칙에 넘기는 두 목록 ────────────────
    def gates(self) -> tuple[frozenset[str], frozenset[str]]:
        """(공개 확인이 켜진 요약문, 알리오에서 비공개로 확인된 요약문) — 저장이 깨졌으면 빈
        목록(기본 제외가 그대로 산다)."""
        return frozenset(self.ok.load()), disclosure.locked_ids(self.evidence.load())

    # ── 읽기 ──────────────────────────────────────────────
    async def _documents(self) -> list[Document]:
        repo = self.repository
        if not isinstance(repo, SourceDocumentsPort):
            return []
        return list(
            await repo.documents_of(rules.SUMMARY_SOURCE, limit=self.settings.admin_list_limit)
        )

    async def _alio(self, docs: Sequence[Document]) -> tuple[list[AlioItem], bool]:
        """(맞출 상대 — 같은 공시는 하나로 묶은 것, 공시 목록을 읽지 못했나)."""
        items = [item for d in docs if (item := disclosure.summary_item(d)) is not None]
        failed = False
        if self.alio_items is not None:
            items.extend(await self.alio_items.items())
            failed = bool(getattr(self.alio_items, "failed", False))
        return disclosure.merge_items(items), failed

    def _rows(
        self,
        docs: Sequence[Document],
        on: dict[str, str],
        evidence: dict[str, DisclosureEvidence],
        marks: dict[str, str],
    ) -> list[DisclosureRow]:
        today = self.today()
        rows = [
            DisclosureRow(
                doc,
                on.get(doc.doc_id),
                evidence.get(doc.doc_id),
                disclosure.row_state(
                    on.get(doc.doc_id), evidence.get(doc.doc_id), marks.get(doc.doc_id)
                ),
            )
            for doc in docs
            if rules.ineligible(doc, today) == "unknown_disclosure"
        ]
        rows.sort(
            key=lambda r: (
                not r.state.on,
                r.state.locked,
                -(rules.year_of(r.doc) or 0),
                r.doc.title,
            )
        )
        return rows

    async def _listing(self, docs: Sequence[Document]) -> DisclosureListing:
        on, evidence, marks = self.ok.load(), self.evidence.load(), self._marks()
        items, failed = await self._alio(docs)
        return DisclosureListing(
            rows=self._rows(docs, on, evidence, marks),
            broken=bool(getattr(self.ok, "broken", False)),
            evidence_broken=bool(getattr(self.evidence, "broken", False)),
            alio_seen=len(items),
            alio_items=disclosure.usable_count(items),
            alio_failed=failed,
            reset_broken=bool(getattr(self.reset_marks, "broken", False)),
        )

    async def listing(self) -> DisclosureListing:
        """원문공개 칸이 없어 기본 제외되는 공시 요약문과 지금 상태. 다른 이유(비공개 표시·
        internal·미완료·만료)로 빠지는 요약문은 목록에 없다 — 켜도 나오지 않으므로."""
        return await self._listing(await self._documents())

    # ── 관리자: 켜고 끄기 ─────────────────────────────────
    def _writable(self) -> None:
        """쓰는 흐름의 첫 줄 — 저장 파일(켬 목록·근거 기록·되돌린 기록)이 읽히는지 본다. 깨졌으면
        옮기고 DisclosureStoreBroken(이번 쓰기는 하지 않는다 — 읽기가 먼저 조용히 옮겨 빈 목록 위에
        쓰지 않게)."""
        self.ok.check()
        self.evidence.check()
        if self.reset_marks is not None:
            self.reset_marks.check()

    def _row(self, doc: Document) -> DisclosureRow:
        since = self.ok.load().get(doc.doc_id)
        ev = self.evidence.load().get(doc.doc_id)
        mark = self._marks().get(doc.doc_id)
        return DisclosureRow(doc, since, ev, disclosure.row_state(since, ev, mark))

    async def set_one(self, doc_id: object, on: bool) -> DisclosureRow:
        """한 건 — 원문공개 칸이 없는(그 밖에는 고를 수 있는) 요약문만. 알리오에서 비공개로 확인된
        것은 켤 수 없다. 저장 파일이 깨졌으면 DisclosureStoreBroken(옮기고 이번 쓰기는 거절)."""
        ref = str(doc_id or "").strip()
        repo = self.repository
        doc = await repo.get_document(ref) if repo is not None and ref else None
        if doc is None or rules.ineligible(doc, self.today()) != "unknown_disclosure":
            raise rules.PromoInputError(rules.NOT_UNKNOWN)
        self._writable()
        before = self._row(doc)
        if on and before.state.locked:
            raise rules.PromoInputError(disclosure.LOCKED)
        day = self.today().isoformat()
        mark = self._marks().get(doc.doc_id)
        items = self.ok.set(doc.doc_id, on, day)
        after = disclosure.manual_evidence(on, before.since, before.evidence, day)
        if after != before.evidence:
            self.evidence.put({doc.doc_id: after})
        if disclosure.manual_clears_reset(on, mark):  # 손으로 켰다 — 되돌린 기록을 지운다
            self._put_marks({doc.doc_id: None})
        logger.info("promo.disclosure_ok on=%s count=%d", on, len(items))  # 번호·제목 없음
        return self._row(doc)

    async def set_many(self, doc_ids: Sequence[object], on: bool) -> BulkResult:
        """여러 건을 한 번에 — 켤 수 없는 것(잠김·목록에 없는 요약문·없는 번호)은 그 건만 건너뛰고
        사유별 건수를 돌려준다(전체를 실패시키지 않는다)."""
        wanted = list(dict.fromkeys(str(x or "").strip() for x in doc_ids))
        wanted = [w for w in wanted if w][: disclosure.MAX_BULK]
        self._writable()
        docs = await self._documents()
        index = {d.doc_id: d for d in docs}
        on_now, evidence, marks = self.ok.load(), self.evidence.load(), self._marks()
        today, day = self.today(), self.today().isoformat()
        skipped = dict.fromkeys(SKIP_REASONS, 0)
        changes: dict[str, bool] = {}
        notes: dict[str, DisclosureEvidence | None] = {}
        unmark: dict[str, str | None] = {}
        same = 0
        for ref in wanted:
            doc = index.get(ref)
            if doc is None:
                skipped["missing"] += 1
            elif rules.ineligible(doc, today) != "unknown_disclosure":
                skipped["not_unknown"] += 1
            elif on and disclosure.is_locked(evidence.get(ref)):
                skipped["locked"] += 1
            else:
                since, ev = on_now.get(ref), evidence.get(ref)
                if (since is not None) == on:
                    same += 1
                else:
                    changes[ref] = on
                after = disclosure.manual_evidence(on, since, ev, day)
                if after != ev:
                    notes[ref] = after
                if disclosure.manual_clears_reset(on, marks.get(ref)):
                    unmark[ref] = None  # 손으로 켰다 — 되돌린 기록을 지운다
        if changes:
            self.ok.set_many(changes, day)
        if notes:
            self.evidence.put(notes)
        self._put_marks(unmark)
        logger.info(
            "promo.disclosure_bulk on=%s changed=%d same=%d skipped=%d",
            on,
            len(changes),
            same,
            sum(skipped.values()),
        )
        listing = await self._listing(docs)
        by_id = {r.doc.doc_id: r for r in listing.rows}
        return BulkResult(
            changed=[by_id[ref] for ref in changes if ref in by_id],
            same=same,
            skipped=skipped,
            listing=listing,
        )

    # ── 처음 상태로 되돌리기 (ADR 0112) ────────────────────
    async def reset_many(self, doc_ids: Sequence[object]) -> BulkResult:
        """고른 요약문을 처음 상태(기본 제외·출처 없음·잠금 없음)로 — 켬 목록과 근거 기록에서 지우고
        되돌린 기록을 남긴다. 어느 상태에서든 된다(잠긴 것도). 이미 처음 상태면 `same` 으로 세고,
        이 목록의 요약문이 아닌 번호·없는 번호는 그 건만 건너뛴다. **켜지는 것은 없다** — 잠금이
        풀려도 기본 제외 그대로다. 저장 파일이 깨졌으면 DisclosureStoreBroken(아무것도 쓰지
        않는다)."""
        wanted = list(dict.fromkeys(str(x or "").strip() for x in doc_ids))
        wanted = [w for w in wanted if w][: disclosure.MAX_BULK]
        self._writable()
        docs = await self._documents()
        index = {d.doc_id: d for d in docs}
        on_now, evidence, marks = self.ok.load(), self.evidence.load(), self._marks()
        today, day = self.today(), self.today().isoformat()
        skipped = dict.fromkeys(RESET_SKIP_REASONS, 0)
        changed: list[str] = []
        offs: dict[str, bool] = {}
        drops: dict[str, DisclosureEvidence | None] = {}
        new_marks: dict[str, str | None] = {}
        same = 0
        for ref in wanted:
            doc = index.get(ref)
            if doc is None:
                skipped["missing"] += 1
            elif rules.ineligible(doc, today) != "unknown_disclosure":
                skipped["not_unknown"] += 1
            else:
                step = disclosure.reset_step(
                    on_now.get(ref), evidence.get(ref), marks.get(ref), day
                )
                if not step.changed:
                    same += 1
                    continue
                changed.append(ref)
                if step.drop_on:
                    offs[ref] = False
                if step.drop_evidence:
                    drops[ref] = None
                if step.mark is not None:
                    new_marks[ref] = step.mark
        # 되돌린 기록 먼저 — 중간에 멈춰도 '기록 없는 처음 상태'(다음 채우기가 한 번에 다시
        # 잠근다)가 생기지 않는다. 그다음 켬 목록에서 지우고(꺼질 뿐이다) 근거 기록에서 지운다.
        self._put_marks(new_marks)
        if offs:
            self.ok.set_many(offs, day)
        if drops:
            self.evidence.put(drops)
        logger.info(
            "promo.disclosure_reset changed=%d same=%d skipped=%d",
            len(changed),
            same,
            sum(skipped.values()),
        )  # 건수만 — 번호·제목은 남기지 않는다
        listing = await self._listing(docs)
        by_id = {r.doc.doc_id: r for r in listing.rows}
        return BulkResult(
            changed=[by_id[ref] for ref in changed if ref in by_id],
            same=same,
            skipped=skipped,
            listing=listing,
        )

    # ── 알리오 자료로 채우기 ───────────────────────────────
    async def fill(self, *, apply: bool, doc_ids: Sequence[object] = ()) -> FillResult:
        """원문공개 칸이 없는 요약문을 알리오 항목과 맞춘다 — `apply=False` 는 미리보기(저장 없음),
        `True` 는 확실히 맞는 것만 반영. 다시 불러도 결과가 같다. 연구기간 끝 연도로 맞춘 것은 그냥
        반영하고, **공시 연도 기준으로 맞춘 것과 처음 상태로 되돌린 적 있는 것은 `doc_ids` 로 고른
        것만** 반영한다(나머지는 `plan.pending`). 되돌린 적 있는 것을 골라 반영하면 그 되돌린 기록을
        지운다. 되돌린 기록을 읽지 못하는 동안(깨져 옮긴 뒤 새로 써지기 전)에는 처음 상태인 요약문을
        모두 골라야 채운다(`plan.reset_lost`) — 그동안 골라 채워도 기록 파일을 새로 만들지 않는다
        (안내가 조용히 사라지지 않게. 되돌리기를 하면 새 파일이 생긴다)."""
        if apply:
            self._writable()
        docs = await self._documents()
        index = {d.doc_id: d for d in docs}
        items, _ = await self._alio(docs)
        own = [d for d in docs if disclosure.is_own_summary(d)]
        matches = disclosure.match_all(own, items)
        today = self.today()
        targets = [d.doc_id for d in own if rules.ineligible(d, today) == "unknown_disclosure"]
        chosen = frozenset(str(x or "").strip() for x in doc_ids) & frozenset(targets)
        marks = self._marks()
        plan = disclosure.plan_fill(
            targets,
            matches,
            self.ok.load(),
            self.evidence.load(),
            today.isoformat(),
            chosen,
            frozenset(marks),
            reset_lost=bool(getattr(self.reset_marks, "broken", False)),  # `_marks()` 뒤에 본다
        )
        if apply and plan.changes:
            switches = {**dict.fromkeys(plan.turn_on, True), **dict.fromkeys(plan.turn_off, False)}
            if switches:
                self.ok.set_many(switches, today.isoformat())
            if plan.evidence:
                self.evidence.put(plan.evidence)
            # 골라 채웠다 — 되돌린 기록을 지운다(기록이 있던 것만 — 없는 것을 지우려고 쓰지 않는다)
            self._put_marks({k: None for k in plan.reset_done if k in marks})
        logger.info(
            "promo.disclosure_fill apply=%s targets=%d open=%d closed=%d ambiguous=%d on=%d "
            "locks=%d off=%d pending=%d reset_pending=%d picked=%d",
            apply,
            len(targets),
            len(plan.matched_open),
            len(plan.matched_closed),
            len(plan.ambiguous),
            len(plan.turn_on),
            len(plan.new_locks),
            len(plan.turn_off),
            len(plan.pending),
            len(plan.reset_pending),
            len(chosen),
        )  # 건수만 — 번호·제목은 남기지 않는다
        return FillResult(
            applied=apply,
            plan=plan,
            matches={k: matches[k] for k in targets if k in matches},
            docs={k: index[k] for k in targets},
            listing=await self._listing(docs),
        )
