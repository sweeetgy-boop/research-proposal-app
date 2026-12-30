"""연구보고서 만들기 (ADR 0137) — 올리기·목차·뒤에서 도는 쓰기·저장.

- 문서(`WorkDoc` kind `final_report`): `content` 는 내용(`FinalReport`), `meta["final_report"]` 는
  올린 파일 목록·목차·확인할 숫자·빠진 것(`ReportWork`). 원본과 읽은 조각은 `SourceStorePort`.
- 쓰기는 `TaskRunner` 로 뒤에서 돈다. **장마다 저장**한다. 저장 직전에 최신 문서를 다시 읽고, 쓰는
  사이 그 장이 바뀌었으면(사람이 고쳤으면) 덮지 않고 건너뛴다. 읽기부터 저장까지 기다리는 곳이 없다.
- 다시 켜졌을 때 스스로 잇지 않는다. 끊긴 작업은 "중단됨"으로 보이고, 같은 [쓰기]를 누르면 아직 쓰지
  않은 장부터 잇는다 — 앱이 되풀이해 죽을 때 아무도 보지 않는 AI 호출이 쌓이지 않게.
- 로그에는 번호와 건수만 남긴다.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any
from weakref import WeakValueDictionary

from pydantic import ValidationError

from rra.application.ports import DocNotFound, DocUnreadable, RunClaim, TaskRunner
from rra.application.ports.clock import NewToken, Stamp
from rra.application.ports.final_report_renderer import FinalReportRendererPort, RenderedReport
from rra.application.ports.source_store import SourceStoreError, SourceStorePort
from rra.application.services.project_manager import DocConflict, DocLocked, ProjectManager
from rra.application.usecases.compose_report import Again, ComposeReport, placeable
from rra.application.usecases.plan_report import PlanReport
from rra.application.usecases.read_sources import ReadSources
from rra.application.usecases.report_calls import Budget, CallLimit, together
from rra.application.usecases.sort_numbers import Sorted, SortNumbers
from rra.domain.models.final_report import (
    Appendix,
    Chapter,
    FigureBlock,
    FinalReport,
    Paragraph,
    Reference,
    ReportSummary,
)
from rra.domain.models.final_report_settings import FinalReportSettings
from rra.domain.models.final_report_work import (
    ACTIVE_JOB,
    META_KEY,
    Displaced,
    GoneSource,
    JobKind,
    Missing,
    NumberConflict,
    ReportJob,
    ReportPlan,
    ReportWork,
    Saved,
    SavedBy,
    SourceEntry,
    SourceUnit,
)
from rra.domain.models.project import WorkDoc
from rra.domain.models.source_doc import SourceBlock, SourceDoc, SourceFile, SourceRead
from rra.domain.rules import (
    citation_check,
    doc_lock,
    number_conflicts,
    number_marks,
    number_objects,
    report_edit,
    report_front,
    report_layout,
    report_marks,
    report_status,
    report_writing,
    source_outline,
)
from rra.domain.rules.project_docs import DocRejected
from rra.domain.rules.report_swap import Apart
from rra.domain.rules.source_refs import one_line

logger = logging.getLogger("rra.final_report")
KIND = "final_report"
CAP = "final_report.sources"
JOB_ID_BYTES = 6
SAVE_TRIES = 5

BUSY = "지금 이 보고서를 쓰고 있습니다. 끝나거나 멈춘 뒤에 다시 해 주십시오."
KEPT_BY_HAND = "직접 고친 장은 그대로 두었습니다. 다시 쓰려면 그 장을 골라 주십시오."
KEPT_AROUND = "직접 고친 부록·실용화 추진제안서·요약문은 그대로 두었습니다."
KEPT_OLD = "쓸 수 있는 글을 받지 못해 전의 글을 그대로 두었습니다."
TOO_MANY = "지금 쓰는 보고서가 많습니다. 잠시 뒤 다시 해 주십시오."
NO_OUTLINE = "목차를 먼저 확정해 주십시오."
NO_SOURCES = "자료를 먼저 올려 주십시오."
NO_ANSWER = "AI 의 답을 받지 못해 멈췄습니다: {why}. 이어서 쓰면 남은 장부터 씁니다."
NO_TEXT = "자료로 확인되는 글이 남지 않음"
NOT_ALL = "{n}곳을 다 쓰지 못했습니다: {why}. 이어서 쓰면 그곳부터 다시 씁니다."
NO_NUMBERS = (
    "문단 {n}곳은 AI 의 답을 받지 못해 다시 쓰지 못했습니다: {why}. 고른 숫자로 다시 쓰기를 한 번 "
    "더 눌러 주십시오."
)
NOT_TOLD = "어느 항목의 숫자인지 AI 의 답을 받지 못했습니다"
ONLY_OTHERS = "바꿀 문장이 없습니다. 값만 같고 다른 것을 센 수여서 표시를 뗐습니다."
NOTHING_TO_REWRITE = "다시 쓸 문단이 없습니다."
BY_HAND_ONLY = (
    "앱이 다시 쓸 수 있는 문단은 없습니다. 고르지 않은 숫자로 표시한 {n}곳을 직접 고쳐 주십시오."
)
LIMIT_REACHED = "한 번에 쓸 수 있는 양을 넘어 멈췄습니다. 이어서 쓰면 남은 장부터 씁니다."
INTERRUPTED = "앱이 다시 켜져 중단됐습니다. 이어서 쓰면 남은 장부터 씁니다."
UNREADABLE = "보고서 내용을 읽지 못했습니다. 관리자에게 알려 주십시오."
STORE_FAILED = "올린 자료를 읽거나 저장하지 못했습니다. 잠시 뒤 다시 해 주십시오."


class ReportRejected(ValueError):
    """받지 않음 — 글은 화면에 그대로 보인다."""


class ReportBusy(ReportRejected):
    """쓰는 중이라 지금은 할 수 없다."""


def _unfinished(job: ReportJob | None) -> list[str]:
    """지난번에 쓰려다 끝내지 못한 장."""
    if job is None or job.kind != "write" or job.status not in ("failed", "stopped", "interrupted"):
        return []
    return [c for c in job.chapters if c not in (*job.done, *job.skipped)]


class _Unfinished(Exception):
    """다 쓰지 못하고 끝났다 — 글은 화면에 그대로 보인다."""


class TooMany(ReportRejected):
    """기다리는 보고서가 많다 — 잠시 뒤 다시 하면 된다."""


class ReadBusy(ReportRejected):
    """읽는 파일이 많아 차례가 오지 않았다 — 잠시 뒤 다시 하면 된다."""


@dataclass(frozen=True)
class Opened:
    doc: WorkDoc
    report: FinalReport
    work: ReportWork


@dataclass(frozen=True)
class OutlineView:
    plan: ReportPlan | None
    units: list[SourceUnit]
    left: list[SourceUnit]  # 어디에도 쓰지 않은 자료
    left_objects: list[tuple[str, SourceBlock, str]]  # 놓이지 않은 표·그림 (번호, 조각, 제목)
    objects: list[tuple[str, SourceBlock, str]]


def open_doc(doc: WorkDoc) -> Opened:
    try:
        return Opened(
            doc,
            report_edit.read(doc.content),
            ReportWork.model_validate(doc.meta.get(META_KEY) or {}),
        )
    except ValidationError:  # 까닭에 저장된 글이 섞이므로 그대로 보내지 않는다
        raise ReportRejected(UNREADABLE) from None


def job_key(doc_id: str) -> str:
    return f"final_report:{doc_id}"


Change = Callable[[Opened], tuple[FinalReport, ReportWork] | None]


class FinalReportDesk:
    def __init__(
        self,
        *,
        settings: FinalReportSettings,
        projects: ProjectManager,
        store: SourceStorePort,
        read: ReadSources,
        plan: PlanReport,
        compose: ComposeReport,
        renderer: FinalReportRendererPort,
        runner: TaskRunner,
        clock: Stamp,
        new_token: NewToken,
        sorter: SortNumbers | None = None,
    ):
        self._sorter = sorter
        self.settings, self.projects, self.store = settings, projects, store
        self._read, self._plan, self._compose = read, plan, compose
        self._renderer, self._runner = renderer, runner
        self._clock, self._new_token = clock, new_token
        self._slots = asyncio.Semaphore(settings.writing.max_jobs)
        self._uploads: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
        self._last_source: dict[str, int] = {}
        self._earlier: tuple[tuple[str, int], report_edit.Earlier] | None = None
        self._started: set[str] = set()  # 뒤에서 돌거나 차례를 기다리는 문서

    # ── 문서 ─────────────────────────────────────────────
    def create(self, owner: str, project_id: str, *, title: str, kind: str, field: str) -> WorkDoc:
        report = FinalReport.model_validate(
            {"report_kind": kind, "field": field, "front": {"title": title}}
        )
        report.front.organization = self.settings.organization
        return self.projects.create_doc(
            owner,
            kind=KIND,
            title=title or "연구보고서",
            project_id=project_id,
            content=report.model_dump(mode="json"),
            meta=doc_lock.with_needs({META_KEY: _dump(ReportWork())}, CAP),
        )

    def _open(self, owner: str, doc_id: str) -> Opened:
        doc = self.projects.get_doc(owner, doc_id)
        if doc.kind != KIND:
            raise DocNotFound(doc_id)
        return open_doc(doc)

    def _save(
        self,
        owner: str,
        now: Opened,
        report: FinalReport,
        work: ReportWork,
        base: int,
        by: SavedBy,
        job: str = "",
        fresh: Collection[str] = (),
        seen: Sequence[NumberConflict] | None = None,
    ) -> WorkDoc:
        """fresh: 앱이 새로 쓴 자리(`report_marks`). seen: 되돌린 판의 숫자 목록."""
        if report_layout.duplicate_ids(report):  # 번호와 가리키기가 어긋나고 한글 파일도 못 만든다
            raise ReportRejected(report_edit.TWICE)
        report, work = number_marks.mark(
            now.report, report, now.work, work, edited=by == "edit", fresh=fresh, seen=seen
        )
        title = one_line(report.front.title)[:200] or now.doc.title
        if by not in ("edit", "restore"):
            wrote = report_marks.carried(now.report, report, work.wrote, fresh)
            work = work.model_copy(update={"wrote": wrote})
        if report != now.report or work != now.work:
            work = work.model_copy(
                update={"saved": Saved(version=now.doc.version + 1, by=by, job=job)}
            )
        return self.projects.save_doc(
            owner,
            now.doc.id,
            base_version=base,
            title=title,
            content=report.model_dump(mode="json"),
            meta={**now.doc.meta, META_KEY: _dump(work)},
            # 한 작업이 장마다 저장한 중간 판은 쌓지 않는다. 쓰기 바로 앞의 판과 사람이 저장한 판은
            # 까닭(`saved`)이 달라 남는다
            fold=bool(job) and now.work.saved == Saved(version=now.doc.version, by=by, job=job),
        ).doc

    def _apply(
        self,
        owner: str,
        doc_id: str,
        change: Change,
        by: SavedBy,
        job: str = "",
        fresh: Collection[str] = (),
    ) -> WorkDoc:
        """최신 문서에 바꿀 것만 얹어 저장한다. 다른 프로세스가 끼어들면 다시 읽는다."""
        for left in range(SAVE_TRIES, 0, -1):
            now = self._open(owner, doc_id)
            made = change(now)
            if made is None:
                return now.doc
            try:
                return self._save(owner, now, *made, now.doc.version, by, job, fresh)
            except DocConflict:
                if left == 1:
                    raise
        raise DocConflict(BUSY)

    def save(
        self, owner: str, doc_id: str, *, base_version: int, content: Mapping[str, Any]
    ) -> WorkDoc:
        """사람이 고친 내용."""
        now = self._open(owner, doc_id)
        report = self.guarded(now.doc, content)
        return self._save(owner, now, report, now.work, base_version, "edit")

    def guarded(self, doc: WorkDoc, content: Mapping[str, Any]) -> FinalReport:
        """받을 수 있게 고친 내용 — 출처는 지금 판에서, 실행 취소로 되돌아온 것은 저장된 앞 판에서
        잇는다."""
        current = report_edit.read(doc.content)
        return report_edit.guard(current, content, self.settings, self.earlier(doc))

    def earlier(self, doc: WorkDoc) -> report_edit.Earlier:
        """저장된 앞 판 (`OwnSavePort`) — 쓸 때 읽고, 같은 판을 고치는 동안은 다시 읽지 않는다."""
        key = (doc.id, doc.version)
        if self._earlier is None or self._earlier[0] != key:

            def load() -> Iterable[FinalReport]:
                versions = self.projects.doc_versions(doc.user, doc.id)
                return (report_edit.read(d.content) for d in reversed(versions))

            self._earlier = (key, report_edit.Earlier(load))
        return self._earlier[1]

    def versions(self, owner: str, doc_id: str) -> list[tuple[WorkDoc, str]]:
        """저장된 판과 그 이름 — 새것부터. 지금 판도 넣는다."""
        self._open(owner, doc_id)
        found = [open_doc(d) for d in self.projects.doc_versions(owner, doc_id)]
        labels = report_status.version_labels([(o.doc.version, o.work.saved) for o in found])
        return [(o.doc, label) for o, label in zip(found, labels, strict=True)][::-1]

    async def restore(self, owner: str, doc_id: str, *, base_version: int, version: int) -> WorkDoc:
        """그 판의 내용과 목차를 새 버전으로 저장한다(지우는 버전이 없어 되돌리기도 되돌릴 수 있다).
        올린 자료·고른 숫자·빠진 글 목록은 지금 것을 둔다."""
        async with self._lock(doc_id):  # 자료를 올리거나 빼는 사이가 아니게
            self._idle(owner, doc_id)
            now = self._open(owner, doc_id)
            old = open_doc(self.projects.get_doc(owner, doc_id, version=version))
            have = {s.id for s in now.work.sources}
            outline = old.work.outline
            work = now.work.model_copy(
                update={
                    "outline": source_outline.without_sources(outline, have) if outline else None,
                    "last_parts": _last_parts(now),
                    "wrote": old.work.wrote,
                    "dismissed": {},  # 되돌린 글은 다시 본다
                    "others": old.work.others,
                    "moved": old.work.moved,
                    "outline_draft": None,  # 되돌린 판의 확정한 목차가 보이게
                    "missing": [m for m in old.work.missing if not m.source or m.source in have],
                }
            )
            return self._save(
                owner, now, old.report, work, base_version, "restore",
                seen=old.work.number_conflicts,
            )  # fmt: skip

    def _idle(self, owner: str, doc_id: str) -> None:
        if self.writing(owner, doc_id):
            raise ReportBusy(BUSY)

    def writing(self, owner: str, doc_id: str) -> bool:
        return self._runner.is_running(job_key(doc_id)) or self.store.alive(owner, doc_id)

    def closed(self, owner: str, doc_id: str) -> str:
        """편집 화면이 지금 고칠 수 없는 까닭 (`OwnSavePort`)."""
        return BUSY if self.writing(owner, doc_id) else ""

    # ── 자료 ─────────────────────────────────────────────
    def _lock(self, doc_id: str) -> asyncio.Lock:
        lock = self._uploads.get(doc_id)
        if lock is None:
            lock = self._uploads[doc_id] = asyncio.Lock()
        return lock

    async def add_source(self, owner: str, doc_id: str, name: str, data: bytes) -> WorkDoc:
        """파일 하나를 읽어 더한다. 못 읽으면 ReportRejected(까닭) — 문서는 그대로다."""
        self._room(self._open(owner, doc_id).work, data)
        self._idle(owner, doc_id)
        name = one_line(name.replace("\\", "/").rsplit("/", 1)[-1])[:200] or "이름 없는 파일"
        [result] = await self._read([SourceFile(name=name, data=data)])
        if result.read is None:
            raise (ReadBusy if result.code == "busy" else ReportRejected)(result.message)
        async with self._lock(doc_id):  # 같은 문서에 한꺼번에 올려도 목록이 어긋나지 않게
            now = self._open(owner, doc_id)
            self._room(now.work, data)
            sha = hashlib.sha256(data).hexdigest()
            sid, images = self._same_source(now.work, sha, result.read.doc), []
            sid = sid or self._new_source(doc_id, now.work)
            keeping = asyncio.ensure_future(
                asyncio.to_thread(
                    self._keep, owner, doc_id, sid, name, data, result.read, images
                )  # fmt: skip
            )
            try:
                entry, doc = await asyncio.shield(keeping)
                docs = {**await self.docs(owner, doc_id, now.work), sid: doc}
                found = await asyncio.to_thread(self._look, docs)
                self._idle(owner, doc_id)

                def change(latest: Opened) -> tuple[FinalReport, ReportWork]:
                    work = latest.work
                    return latest.report, work.model_copy(
                        update={
                            "sources": [*work.sources, entry],
                            "next_source": max(work.next_source, int(sid.removeprefix("src")) + 1),
                            "gone": [g for g in work.gone if g.id != sid],
                            "outline_draft": None,
                            **self._looked(latest, found),
                        }
                    )

                return self._apply(owner, doc_id, change, "source")
            except BaseException:  # 끊었거나 적지 못했다 — 흔적을 남기지 않는다
                await self._undo(owner, doc_id, sid, keeping, images)
                raise

    @staticmethod
    def _same_source(work: ReportWork, sha: str, doc: SourceDoc) -> str:
        """뺐던 같은 파일이면 그 번호 — 본문에 남은 출처가 다시 원문을 가리킨다."""
        found = (g.id for g in work.gone if g.sha == sha and g.reader == doc.reader_version)
        return next(found, "")

    def _new_source(self, doc_id: str, work: ReportWork) -> str:
        """올리기마다 새 번호. 끊긴 올리기의 번호도 이 앱이 도는 동안 다시 쓰지 않는다."""
        n = max(work.next_source, self._last_source.get(doc_id, 0) + 1)
        self._last_source[doc_id] = n
        return f"src{n}"

    async def _undo(
        self, owner: str, doc_id: str, sid: str, keeping: asyncio.Future, images: list[str]
    ) -> None:
        # 스레드는 끊기지 않는다 — 다 쓴 뒤에 지운다. 그동안 이 문서의 다음 올리기는 기다린다
        while not keeping.done():
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.wait({keeping})
        if not keeping.cancelled():
            keeping.exception()  # 못 쓴 까닭은 이미 위로 갔다
        try:
            self.store.drop_source(owner, doc_id, sid)
            for sha in images:  # 이 올리기가 새로 넣은 그림뿐이라 다른 곳이 쓰지 않는다
                self.store.drop_image(owner, doc_id, sha)
        except (SourceStoreError, DocNotFound):  # 문서를 지웠으면 폴더째 없다
            logger.warning("final_report.undo_failed doc=%s", doc_id)

    def _room(self, work: ReportWork, data: bytes) -> None:
        cfg = self.settings
        if not data:
            raise ReportRejected("빈 파일입니다.")
        if len(data) > cfg.max_file_bytes:
            raise ReportRejected(f"파일 하나는 {_mb(cfg.max_file_bytes)}까지 올릴 수 있습니다.")
        if len(work.sources) >= cfg.max_sources:
            raise ReportRejected(f"자료는 {cfg.max_sources}개까지 올릴 수 있습니다.")
        if sum(s.size for s in work.sources) + len(data) > cfg.max_total_bytes:
            raise ReportRejected(
                f"보고서 하나에 올리는 파일은 모두 {_mb(cfg.max_total_bytes)}까지입니다."
            )
        sha = hashlib.sha256(data).hexdigest()
        if any(s.sha == sha for s in work.sources):
            raise ReportRejected("이미 올린 파일입니다.")

    def _keep(
        self,
        owner: str,
        doc_id: str,
        sid: str,
        name: str,
        data: bytes,
        read: SourceRead,
        new_images: list[str],
    ) -> tuple[SourceEntry, SourceDoc]:
        """그림을 sha256 이름으로 바꾸고 보관함에 넣는다. new_images 에 새로 넣은 그림을 적는다."""
        shas: dict[str, str] = {}
        for key, image in read.images.items():
            shas[key] = hashlib.sha256(image.data).hexdigest()
            if self.store.put_image(owner, doc_id, shas[key], image.data):
                new_images.append(shas[key])
        blocks = [
            b.model_copy(
                update={"figure": b.figure.model_copy(update={"image": shas.get(b.figure.image)})}
            )
            if b.figure is not None and b.figure.image
            else b
            for b in read.doc.blocks
        ]
        doc = read.doc.model_copy(update={"blocks": blocks})
        self.store.put_source(owner, doc_id, sid, name, data, doc)
        kinds = [b.kind for b in blocks]
        entry = SourceEntry(
            id=sid,
            name=name,
            title=one_line(doc.title)[:300],
            format=doc.format,
            pages=doc.page_count,
            sha=hashlib.sha256(data).hexdigest(),
            size=len(data),
            blocks=len(blocks),
            tables=kinds.count("table"),
            figures=kinds.count("figure"),
            issues=[i.message for i in doc.issues],
        )
        return entry, doc

    def _look(self, docs: Mapping[str, SourceDoc]) -> dict[str, Any]:
        return {
            "number_conflicts": number_conflicts.find(docs)
            if self.settings.numbers.enabled
            else [],
            "found": report_front.find(docs, self.settings),
        }

    def _looked(self, now: Opened, found: Mapping[str, Any]) -> dict[str, Any]:
        new = number_conflicts.keep_choices(found["number_conflicts"], now.work.number_conflicts)
        return {**found, "number_conflicts": self._ranked(now.report, new)}

    def _ranked(self, report: FinalReport, found: Sequence[NumberConflict]) -> list[NumberConflict]:
        """본문이 쓴 숫자부터 보인다. 상한을 넘은 것은 숨기지만 버리지 않는다."""
        said = [
            (p.text, [(r.source, r.block) for r in p.refs])
            for _, p in report_layout.paragraphs(report)
        ]
        return number_conflicts.arrange(found, said, self.settings.numbers.max_conflicts)

    async def drop_source(self, owner: str, doc_id: str, source: str) -> WorkDoc:
        async with self._lock(doc_id):
            now = self._open(owner, doc_id)
            self._idle(owner, doc_id)
            if all(s.id != source for s in now.work.sources):
                raise DocNotFound(doc_id)
            docs = await self.docs(owner, doc_id, now.work)
            gone = docs.pop(source, None)
            found = await asyncio.to_thread(self._look, docs)
            units = source_outline.all_units(docs, self.settings.outline)

            def change(latest: Opened) -> tuple[FinalReport, ReportWork]:
                if source in report_front.used_sources(latest.report):
                    raise ReportRejected(
                        "본문이 근거로 쓰고 있는 자료입니다. 그 문단과 표를 지운 뒤에 빼 주십시오."
                    )
                work = latest.work
                keep = [s for s in work.sources if s.id != source]
                was = next(s for s in work.sources if s.id == source)
                reader = gone.reader_version if gone is not None else 0
                outline = work.outline and _without(work.outline, {u.id for u in units}, docs)
                return latest.report, work.model_copy(
                    update={
                        "sources": keep,
                        "gone": [
                            *work.gone[-self.settings.max_sources * 2 :],
                            GoneSource(id=source, sha=was.sha, reader=reader),
                        ],
                        "outline_draft": None,
                        "outline": outline,
                        "missing": [m for m in work.missing if m.source != source],
                        **self._looked(latest, found),
                    }
                )

            doc = self._apply(owner, doc_id, change, "drop_source")
            await asyncio.to_thread(self._forget, owner, doc_id, source, gone, docs)
            return doc

    def _forget(
        self,
        owner: str,
        doc_id: str,
        source: str,
        gone: SourceDoc | None,
        left: Mapping[str, SourceDoc],
    ) -> None:
        """뺀 자료의 파일과 그림. 다른 자료나 이 문서의 어느 버전이라도 쓰는 그림은 남긴다."""
        self.store.drop_source(owner, doc_id, source)
        mine = _images(gone) - {i for d in left.values() for i in _images(d)} if gone else set()
        if not mine:
            return
        for version in self.projects.doc_versions(owner, doc_id):
            mine -= {
                i for i in mine if i in json.dumps(version.content, ensure_ascii=False)
            }  # fmt: skip
        for sha in mine:
            self.store.drop_image(owner, doc_id, sha)

    async def docs(self, owner: str, doc_id: str, work: ReportWork) -> dict[str, SourceDoc]:
        def load() -> dict[str, SourceDoc]:
            out = {}
            for entry in work.sources:
                doc = self.store.source(owner, doc_id, entry.id)
                if doc is None:
                    raise SourceStoreError("missing")
                out[entry.id] = doc
            return out

        return await asyncio.to_thread(load)

    # ── 목차 ─────────────────────────────────────────────
    async def outline(self, owner: str, doc_id: str) -> OutlineView:
        now = self._open(owner, doc_id)
        docs = await self.docs(owner, doc_id, now.work)
        units = source_outline.all_units(docs, self.settings.outline)
        plan = now.work.outline_draft or now.work.outline
        objects = source_outline.objects_of(docs)

        def named(keys: Iterable[str]) -> list[tuple[str, SourceBlock, str]]:
            return [
                (k, objects[k], report_writing.object_title(objects[k], docs[k.split(":")[0]]))
                for k in keys
            ]

        left, left_objects = (
            source_outline.leftovers(plan, units, docs) if plan is not None else ([], [])
        )
        shown = [u for u in units if source_outline.has_content(u, docs)]
        return OutlineView(plan, shown, left, named(left_objects), named(objects))

    async def propose(self, owner: str, doc_id: str) -> WorkDoc:
        now = self._open(owner, doc_id)
        self._idle(owner, doc_id)
        if not now.work.sources:
            raise ReportRejected(NO_SOURCES)
        docs = await self.docs(owner, doc_id, now.work)
        units = source_outline.all_units(docs, self.settings.outline)
        # 파일 이름은 AI 에 보내지 않는다
        names = {s.id: s.title or f"자료 {n}" for n, s in enumerate(now.work.sources, 1)}
        plan = await self._plan(units, docs, names, now.report.front.title)
        sources = [s.id for s in now.work.sources]

        def change(latest: Opened) -> tuple[FinalReport, ReportWork]:
            if [s.id for s in latest.work.sources] != sources:
                raise ReportRejected("그 사이 올린 자료가 바뀌었습니다. 다시 해 주십시오.")
            work, last = latest.work, _last_parts(latest)
            made = source_outline.renewed(plan, work.outline, last)
            last = source_outline.last_parts(last, source_outline.plan_ids(made))
            return latest.report, work.model_copy(
                update={"outline_draft": made, "last_parts": last}
            )

        return self._apply(owner, doc_id, change, "propose")

    async def confirm(
        self, owner: str, doc_id: str, *, base_version: int, plan: ReportPlan
    ) -> WorkDoc:
        now = self._open(owner, doc_id)
        self._idle(owner, doc_id)
        docs = await self.docs(owner, doc_id, now.work)
        units = source_outline.all_units(docs, self.settings.outline)
        work, last = now.work, _last_parts(now)
        before = source_outline.plan_ids(work.outline)
        plan = source_outline.only_known(
            plan, {*before, *source_outline.plan_ids(work.outline_draft)}
        )
        plan = source_outline.check(plan, units, docs, self.settings.outline, last)
        homes = _homes(source_outline.placed(plan, units, docs))
        report = report_edit.follow_plan(now.report, plan, work.outline, homes)
        work = work.model_copy(
            update={
                "outline": plan,
                "outline_draft": None,
                "last_parts": source_outline.last_parts(last, source_outline.plan_ids(plan)),
                "displaced": _displaced(work, now.report, report),
            }
        )
        return self._save(owner, now, report, work, base_version, "outline")

    def drop_displaced(self, owner: str, doc_id: str, item: str) -> WorkDoc:
        """빠진 글을 옮겨 적은 뒤 목록에서 지운다."""

        def change(latest: Opened) -> tuple[FinalReport, ReportWork]:
            left = [d for d in latest.work.displaced if d.id != item]
            if len(left) == len(latest.work.displaced):
                raise DocNotFound(doc_id)
            return latest.report, latest.work.model_copy(update={"displaced": left})

        return self._apply(owner, doc_id, change, "displaced")

    # ── 숫자·앞붙이 ───────────────────────────────────────
    def choose_number(
        self, owner: str, doc_id: str, number: str, *, base_version: int, value: str | None
    ) -> WorkDoc:
        now = self._open(owner, doc_id)
        self._idle(owner, doc_id)  # 쓰는 가운데 바꾸면 앞뒤 장이 다른 숫자를 쓴다
        found = next((c for c in now.work.number_conflicts if c.id == number), None)
        if found is None:
            raise DocNotFound(doc_id)
        if value is not None and value not in [s.value for s in found.sides]:
            raise ReportRejected("자료에 적힌 숫자 가운데에서 골라 주십시오.")
        conflicts = [
            c.model_copy(
                update={
                    "chosen": value,
                    "cleared": value is None and (c.cleared or c.chosen is not None),
                }
            )
            if c.id == number
            else c
            for c in now.work.number_conflicts
        ]
        work = now.work.model_copy(update={"number_conflicts": conflicts})
        report = report_status.ask_again(now.report, number)
        return self._save(owner, now, report, work, base_version, "number")

    def accept_found(
        self, owner: str, doc_id: str, *, base_version: int, ids: Sequence[str]
    ) -> WorkDoc:
        """자료에서 찾은 값 가운데 사용자가 맞다고 한 것만 넣는다."""
        now = self._open(owner, doc_id)
        by_id = {f.id: f for f in now.work.found}
        if any(i not in by_id for i in ids):
            raise ReportRejected("찾은 값의 목록이 바뀌었습니다. 새로 불러와 주십시오.")
        chosen = [by_id[i] for i in dict.fromkeys(ids)]
        singles = [f.key for f in chosen if f.key not in ("researchers", "advisors")]
        if len(singles) != len(set(singles)):
            raise ReportRejected("한 칸에는 값을 하나만 골라 주십시오.")
        front, refs = report_front.accept(now.report.front, now.report.front_refs, chosen)
        report = now.report.model_copy(update={"front": front, "front_refs": refs})
        return self._save(owner, now, report, now.work, base_version, "front")

    # ── 뒤에서 도는 쓰기 ────────────────────────────────────
    def write(self, owner: str, doc_id: str, chapters: Sequence[str] | None = None) -> ReportJob:
        """바로 돌아온다. chapters 가 없으면 아직 쓰지 않은 장 모두."""
        now = self._open(owner, doc_id)
        if now.work.outline is None:
            raise ReportRejected(NO_OUTLINE)
        every = {c.id: c for c in now.report.chapters}
        mine: list[str] = []
        if chapters is None:
            left = [c for c in now.report.chapters if c.status != "written"]
            # 목차가 바뀌어 다시 쓸 장이라도 사람이 고친 글이 있으면 고르지 않는 한 덮지 않는다
            touched = _touched(now)
            mine = [c.id for c in left if c.id in touched]
            todo = [c.id for c in left if c.id not in touched]
            # 골라 다시 쓰다 끝내지 못한 장 — 있던 글을 두었으므로 "다 쓴 장"으로 보인다
            again = [
                every[c]
                for c in _unfinished(self.progress(owner, doc_id))
                if c in every and every[c].status == "written"
            ]
            mine += [c.id for c in again if c.id in touched]
            todo += [c.id for c in again if c.id not in touched]
            todo = [c for c in every if c in todo]
        else:
            if any(c not in every for c in chapters):
                raise ReportRejected("목차에 없는 장입니다. 새로 불러와 주십시오.")
            todo = [c for c in every if c in set(chapters)]
        return self._start(owner, doc_id, "write", todo, mine)

    def rewrite_numbers(self, owner: str, doc_id: str) -> ReportJob:
        """고른 숫자에 걸린 문단만 다시 쓴다."""
        now = self._open(owner, doc_id)
        if not report_status.rewritable(now.report, now.work):
            left = number_marks.left_places(now.report, now.work)
            n = len({(p.paragraph, p.sentence) for places in left.values() for p in places})
            raise ReportRejected(BY_HAND_ONLY.format(n=n) if n else NOTHING_TO_REWRITE)
        return self._start(owner, doc_id, "numbers", [])

    def _start(
        self, owner: str, doc_id: str, kind: JobKind, chapters: list[str], kept: Sequence[str] = ()
    ) -> ReportJob:
        if self._runner.is_running(job_key(doc_id)):
            raise ReportBusy(BUSY)
        cfg = self.settings.writing
        self._started = {d for d in self._started if self._runner.is_running(job_key(d))}
        if len(self._started) >= cfg.max_jobs + cfg.max_waiting:
            raise TooMany(TOO_MANY)
        claim = self.store.claim(owner, doc_id)
        if claim is None:
            raise ReportBusy(BUSY)
        now = self._clock()
        job = ReportJob(
            id=self._new_token(JOB_ID_BYTES),
            kind=kind,
            chapters=chapters,
            skipped=list(kept),
            message=KEPT_BY_HAND if kept else "",
            started_at=now,
            updated_at=now,
        )
        try:
            self.store.save_job(owner, doc_id, job)
            self._runner.submit(job_key(doc_id), self._execute(owner, doc_id, job, claim))
            self._started.add(doc_id)
        except BaseException:
            claim.release()
            raise
        return job

    def progress(self, owner: str, doc_id: str) -> ReportJob | None:
        job = self.store.job(owner, doc_id)
        if job is None or job.status not in ACTIVE_JOB or self.writing(owner, doc_id):
            return job
        job = job.model_copy(
            update={"status": "interrupted", "current": "", "message": INTERRUPTED}
        )
        self.store.save_job(owner, doc_id, job)
        logger.warning("final_report.interrupted doc=%s", doc_id)
        return job

    def stop(self, owner: str, doc_id: str) -> ReportJob | None:
        """지금 쓰던 장은 버리고 멈춘다. 끝낸 장은 남는다."""
        job = self.progress(owner, doc_id)
        if job is None or job.status not in ACTIVE_JOB:
            return job
        job = job.model_copy(update={"status": "stopping", "updated_at": self._clock()})
        self.store.save_job(owner, doc_id, job)
        self._runner.cancel(job_key(doc_id))
        return job

    async def _execute(self, owner: str, doc_id: str, job: ReportJob, claim: RunClaim) -> None:
        run = _Run(self, owner, doc_id, job, Budget(self.settings.writing.max_calls))
        try:
            async with self._slots:
                run.note(status="running")
                if job.kind == "numbers":
                    await self._numbers(run)
                else:
                    await self._chapters(run)
            run.end("done")
        except CallLimit:
            run.end("stopped", LIMIT_REACHED)
        except _Unfinished as exc:
            run.end("failed", str(exc))
        except asyncio.CancelledError:
            stopped = run.stopping()
            run.end(
                "stopped" if stopped else "interrupted", "멈췄습니다." if stopped else INTERRUPTED
            )
            if not stopped:
                raise
        except (DocNotFound, DocUnreadable, DocLocked):  # 쓰는 사이 문서를 지웠다
            logger.info("final_report.gone doc=%s", doc_id)
        except (DocRejected, ReportRejected) as exc:  # 저장하지 못한 장 — 문구는 화면에 그대로
            logger.warning("final_report.failed doc=%s error=%s", doc_id, type(exc).__name__)
            run.end("failed", str(exc))
        except Exception as exc:  # noqa: BLE001 — 사유 이름만. 글을 로그에 남기지 않는다
            logger.warning("final_report.failed doc=%s error=%s", doc_id, type(exc).__name__)
            message = (
                STORE_FAILED
                if isinstance(exc, SourceStoreError)
                else "쓰는 가운데 오류가 났습니다. 이어서 쓰면 남은 장부터 씁니다."
            )
            run.end("failed", message)
        finally:
            claim.release()

    async def _chapters(self, run: _Run) -> None:
        owner, doc_id = run.owner, run.doc_id
        now = self._open(owner, doc_id)
        docs = await self.docs(owner, doc_id, now.work)
        outline = now.work.outline
        if outline is None:
            return
        units = source_outline.all_units(docs, self.settings.outline)
        spots = source_outline.placed(outline, units, docs)
        self._apply(owner, doc_id, lambda o: _set_missing(
            o, report_writing.lost_objects(docs, spots.values()), lost=True
        ), "write", run.job.id)  # fmt: skip
        lost: list[str] = []  # 다 쓰지 못한 장마다 까닭 하나
        silent = 0  # 답을 하나도 받지 못한 장이 이어진 수
        used = {u.id for p in spots.values() for u in p.units} | set(outline.practical)
        left = report_writing.not_moved(docs, units, used)
        self._apply(owner, doc_id, lambda o: _changed(o, _merge_missing(o.work, {""}, left)),
                    "write", run.job.id)  # fmt: skip
        await asyncio.sleep(0)  # 큰 문서의 저장은 0.1초쯤 — 다른 요청에 차례를 준다
        plans, homes = {c.id: c for c in outline.chapters}, _homes(spots)
        for cid in run.job.chapters:
            await asyncio.sleep(0)
            if run.stopping():
                raise asyncio.CancelledError
            now = self._open(owner, doc_id)
            before = _chapter(now.report, cid)
            if before is None or cid not in plans:
                run.note(skipped=[*run.job.skipped, cid])
                continue
            steps = await asyncio.to_thread(self._compose.steps, plans[cid], spots, docs)
            run.note(current=cid, step=0, steps=steps)
            result = await self._compose.chapter(
                plans[cid], spots, docs, now.work.number_conflicts, run.budget, run.step
            )
            kept: list[str] = []

            def change(
                latest: Opened,
                before: Chapter = before,
                result: Any = result,
                kept: list[str] = kept,
            ) -> tuple[FinalReport, ReportWork] | None:
                kept.clear()
                current = _chapter(latest.report, before.id)
                if current != before:  # 쓰는 사이 사람이 고쳤다
                    kept.append(before.id)
                    return None
                was = {s.id: s.blocks for s in before.sections if s.blocks}
                if not result.ok and was:  # 못 썼으면 있던 글을 지우지 않는다
                    note = _kept_old(before.id, before.title)
                    return latest.report, _merge_missing(latest.work, {before.id}, [note])
                # 절 하나만 못 썼으면 그 절만 있던 글을 둔다
                sections = [
                    s.model_copy(update={"blocks": was[s.id]})
                    if s.id in result.empty and s.id in was
                    else s
                    for s in result.chapter.sections
                ]
                notes = [
                    _kept_old(s.id, s.title) for s in sections if s.id in result.empty & set(was)
                ]
                places = {before.id, *(s.id for s in (*before.sections, *sections))}
                chapter = result.chapter.model_copy(update={"sections": sections})
                report = report_edit.replace_chapter(latest.report, chapter, homes)
                work = _merge_missing(latest.work, places, [*result.missing, *notes])
                lost = _displaced(work, latest.report, report)
                return report, work.model_copy(update={"displaced": lost})

            self._apply(owner, doc_id, change, "write", run.job.id, fresh={cid})
            if kept:
                run.note(skipped=[*run.job.skipped, cid])
            elif result.ok and not result.why:
                run.note(done=[*run.job.done, cid])
            else:
                run.note(failed=[*run.job.failed, cid])
                lost.append(result.why or NO_TEXT)
            silent = silent + 1 if result.silent else 0
            if silent >= self.settings.writing.stop_after_silent:
                # 다음 장도 답이 없을 것이다 — 기다리게 하지 않는다
                raise _Unfinished(NO_ANSWER.format(why=result.why))
        if why := await self._around(run, docs, spots, units, outline):
            lost.append(why)
        if lost:
            raise _Unfinished(NOT_ALL.format(n=len(lost), why=lost[0]))

    async def _around(
        self,
        run: _Run,
        docs: Mapping[str, SourceDoc],
        spots: Mapping[str, source_outline.Placed],
        units: Sequence[SourceUnit],
        outline: ReportPlan,
    ) -> str:
        """본문이 모두 끝난 뒤 — 부록·참고문헌·실용화 추진제안서·요약문. 사람이 고친 것은 둔다.
        AI 의 답을 받지 못한 것이 있으면 그 까닭을 돌려준다."""
        now = self._open(run.owner, run.doc_id)
        touched = _touched(now)
        if any(c.status != "written" and c.id not in touched for c in now.report.chapters):
            return ""
        run.note(current="around", step=0, steps=0)
        page = self.settings.layout.page
        appendices = [
            Appendix(
                id=a.id,
                title=a.title,
                blocks=report_writing.source_blocks(spots[a.id], docs, page, a.id),
            )
            for a in outline.appendices
        ]
        by_id = {u.id: u for u in units}
        chosen = tuple(by_id[u] for u in outline.practical if u in by_id)
        conflicts = now.work.number_conflicts
        practical = await self._compose.practical(
            source_outline.Placed("practical", chosen, ()), spots, docs, conflicts, run.budget
        )
        summary, dropped, unsaid = await self._compose.summary(now.report, run.budget, docs)
        before = report_marks.places(now.report)
        wrote: set[str] = set()
        kept_by_hand: list[str] = []

        def change(latest: Opened) -> tuple[FinalReport, ReportWork]:
            report, work = latest.report, latest.work
            here = report_marks.places(report)
            # 앞서 고쳤거나, 쓰는 사이 고친 자리
            mine = _touched(latest) | {k for k in {*before, *here} if before.get(k) != here.get(k)}
            wrote.clear()
            used = report_front.used_sources(report)
            auto = report_front.references(docs, work.sources, used, self.settings)
            new: dict[str, Any] = {"references": _merged(report.references, auto, mine)}
            fresh: dict[str, list[Any]] = {}  # 새로 넣는 것
            have = {a.id: a for a in report.appendices}
            made_now = [a for a in appendices if a.id not in mine]
            fresh |= {a.id: a.blocks for a in made_now}
            planned = {a.id for a in appendices}
            new["appendices"] = [
                *(have.get(a.id, a) if a.id in mine else a for a in appendices
                  if a.id not in mine or a.id in have),
                *(a for a in report.appendices if a.id in mine and a.id not in planned),
            ]  # fmt: skip
            kept = practical.empty and bool(report.practical)
            if "practical" not in mine and not kept:
                new["practical"] = [b for b in practical.blocks if isinstance(b, Paragraph)]
                fresh["practical"] = new["practical"]
            parts = {}
            for key in ReportSummary.model_fields:
                there, made = getattr(report.summary, key), getattr(summary, key)
                keep = f"summary.{key}" in mine or not made
                parts[key] = there if keep else made
                if not keep:
                    fresh[f"summary.{key}"] = made
            new["summary"] = ReportSummary(**parts)
            new = _fitted(report, new, fresh)
            wrote.update(fresh)
            if mine & {*planned, "practical", *(f"summary.{k}" for k in parts)}:
                kept_by_hand.append(KEPT_AROUND)
            places = {"practical", *(f"summary.{k}" for k in ReportSummary.model_fields)}
            report = report.model_copy(update=new)
            return report, _merge_missing(work, places, [*practical.missing, *dropped])

        self._apply(run.owner, run.doc_id, change, "write", run.job.id, fresh=wrote)
        await asyncio.sleep(0)
        # 숫자 목록의 차례(본문이 쓴 것부터)는 글이 다 정해진 뒤에 — 오래 걸려 스레드에서 센다
        now = self._open(run.owner, run.doc_id)
        ranked = await asyncio.to_thread(self._ranked, now.report, now.work.number_conflicts)

        def order(latest: Opened) -> tuple[FinalReport, ReportWork] | None:
            if latest.work.number_conflicts != now.work.number_conflicts:
                return None
            return _changed(latest, latest.work.model_copy(update={"number_conflicts": ranked}))

        self._apply(run.owner, run.doc_id, order, "write", run.job.id)
        # 고르기 앞에 미리 가려 둔다 — 고르자마자 옳은 자리에만 표시가 붙는다
        await self._sort(run, docs, chosen_only=False)
        if kept_by_hand:
            run.note(message=f"{run.job.message} {KEPT_AROUND}".strip())
        return practical.why or unsaid

    async def _sort(
        self, run: _Run, docs: Mapping[str, SourceDoc], *, chosen_only: bool
    ) -> tuple[set[tuple[str, str, str]], bool]:
        """값만 같은 수가 어느 항목의 것인지 AI 에 묻고, 다른 대상의 것은 적어 둔다. (끝내 알 수
        없는 (문단, 문장, 항목 id), 답이 없어서인가). 자료에서부터 같은 항목임이 확실하던 것은 묻지
        못했어도 여느 때처럼 바꾼다."""
        now = self._open(run.owner, run.doc_id)
        found = await asyncio.to_thread(
            number_marks.unclear, now.report, now.work, chosen_only=chosen_only
        )
        if not found:
            return set(), False
        got = Sorted() if self._sorter is None else await self._sorter(found, docs, run.budget)
        if got.other:

            def change(latest: Opened) -> tuple[FinalReport, ReportWork] | None:
                return _changed(latest, number_marks.with_others(latest.work, got.other))

            by: SavedBy = "write" if run.job.kind == "write" else "numbers"
            self._apply(run.owner, run.doc_id, change, by, run.job.id)
        known = {id(u) for u in (*got.same, *got.other)}
        left = {
            (u.paragraph, u.sentence, u.conflict.id)
            for u in found
            if id(u) not in known and not u.conflict.sure
        }
        return left, got.silent

    async def _numbers(self, run: _Run) -> None:
        docs = await self.docs(
            run.owner, run.doc_id, self._open(run.owner, run.doc_id).work
        )
        unsure, unasked = await self._sort(run, docs, chosen_only=True)
        waiting = {pid for pid, _, _ in unsure} if unasked else set()
        now = self._open(run.owner, run.doc_id)
        conflicts = number_conflicts.picked(now.work.number_conflicts)
        targets = report_status.number_targets(now.report, now.work)
        units = source_outline.all_units(docs, self.settings.outline)
        spots = source_outline.placed(now.work.outline or ReportPlan(), units, docs)
        objects = placeable(spots, docs, self.settings.layout.page)
        titles = {s.id: (c.title, s.title) for c in now.report.chapters for s in c.sections}
        run.note(steps=len(targets))
        open_ids = {c.id for c in conflicts if c.chosen is None}
        left, silent = 0, 0
        lost: list[str] = []

        async def ask(where: str, paragraph: Paragraph, ids: Sequence[str]) -> Again | None:
            if paragraph.origin == "user" or open_ids & set(ids) or paragraph.id in waiting:
                return None
            return await self._compose.again(
                paragraph, where, *titles.get(where, ("", "")), objects, docs, conflicts,
                ids, run.budget, Apart(
                    frozenset(number_marks.skipped(paragraph, now.work)),
                    frozenset((s, i) for pid, s, i in unsure if pid == paragraph.id),
                ),
            )  # fmt: skip

        size = self.settings.writing.concurrency
        answers: list[Again | None] = []
        for n, (_, paragraph, ids) in enumerate(targets):
            if run.stopping():
                raise asyncio.CancelledError
            if n >= len(answers):
                answers += await together(ask(*t) for t in targets[n : n + size])
            got, made, notes = answers[n], None, ()
            rest = False
            if paragraph.id in waiting:  # 어느 항목의 수인지 묻지 못했다 — 다음에 다시 묻는다
                lost.append(NOT_TOLD)
                run.step()
                continue
            unset = [i for i in ids if i in open_ids]
            if unset:  # 고르지 않음으로 되돌린 숫자 — AI 없이 그 문장만 비운다
                made = report_status.emptied(
                    paragraph, unset, conflicts, report_edit.all_ids(now.report)
                )
            elif got is not None:
                made, notes, rest = got.paragraph, got.notes, got.left
                silent = silent + 1 if got.why else 0
                if got.why:  # 답이 없었을 뿐이다 — 그대로 두고 다음에 다시 쓴다
                    lost.append(got.why)
                    if silent >= self.settings.writing.stop_after_silent:
                        raise _Unfinished(NO_NUMBERS.format(n=len(lost), why=got.why))
                    run.step()
                    continue
            run.step()
            if made is None or rest:  # 되풀이해 부르지 않는다 — 직접 고칠 자리로 남긴다
                left += 1
                made = report_status.left_to_hand(
                    made or paragraph, ids, conflicts, number_marks.skipped(paragraph, now.work)
                )

            def change(
                latest: Opened,
                old: Paragraph = paragraph,
                new: Paragraph | list[Paragraph] = made,
                notes: Sequence[Missing] = notes,
            ) -> tuple[FinalReport, ReportWork] | None:
                if all(p != old for _, p in report_layout.paragraphs(latest.report)):
                    return None
                work = latest.work
                if notes:
                    more = [m for m in notes if m not in work.missing]
                    work = work.model_copy(update={"missing": [*work.missing, *more]})
                return report_edit.replace_paragraphs(latest.report, {old.id: new}), work

            self._apply(run.owner, run.doc_id, change, "numbers", run.job.id)
        if not targets:  # 표시하던 수가 모두 다른 대상의 것이었다
            run.note(message=ONLY_OTHERS)
        if left:
            run.note(message=f"문단 {left}곳은 다시 쓰지 못했습니다. 직접 고쳐 주십시오.")
        if lost:
            raise _Unfinished(NO_NUMBERS.format(n=len(lost), why=lost[0]))

    # ── 점검·파일 ─────────────────────────────────────────
    async def check(self, owner: str, doc_id: str) -> citation_check.CitationReport:
        now = self._open(owner, doc_id)
        docs = await self.docs(owner, doc_id, now.work)
        cfg = self.settings.writing
        return await asyncio.to_thread(
            citation_check.report_check, now.report, docs, cfg.quote_chars, cfg.mark_shared_words
        )

    async def render(self, owner: str, doc_id: str) -> RenderedReport:
        """한글 파일 — 저장된 지금 버전 그대로. 출처는 참고문헌 번호와 쪽으로만 나온다."""
        now, layout = self._open(owner, doc_id), self.settings.layout
        more = report_status.file_notices(now.report, now.work)
        # 자료의 표는 고치지 않고, 고른 숫자와 다르다는 것을 그 아래에 적는다
        report = number_objects.noted(now.report, number_objects.lines(now.report, now.work))

        def make() -> RenderedReport:
            images = {}
            for block in report_layout.reading_blocks(report):
                if isinstance(block, FigureBlock) and block.image and block.image not in images:
                    data = self.store.image(owner, doc_id, block.image)
                    if data is not None:
                        images[block.image] = data
            numbered = report_layout.number(report, layout)
            made = self._renderer.render(report, layout, numbered, images)
            return replace(made, notices=(*made.notices, *more))

        return await asyncio.to_thread(make)

    def _entry(self, doc: WorkDoc, source: str) -> SourceEntry:
        found = next((s for s in open_doc(doc).work.sources if s.id == source), None)
        if found is None:
            raise DocNotFound(doc.id)
        return found

    def block(
        self, owner: str, doc: WorkDoc, source: str, block: str
    ) -> tuple[SourceEntry, SourceBlock]:
        entry = self._entry(doc, source)
        read = self.store.source(owner, doc.id, source)
        found = read.block(block) if read is not None else None
        if found is None:
            raise DocNotFound(doc.id)
        return entry, found

    def original(self, owner: str, doc: WorkDoc, source: str) -> tuple[SourceEntry, bytes]:
        entry = self._entry(doc, source)
        data = self.store.original(owner, doc.id, source)
        if data is None:
            raise DocNotFound(doc.id)
        return entry, data

    def image(self, owner: str, doc: WorkDoc, sha: str) -> bytes | None:
        """그 문서의 지금 내용에 놓인 그림만."""
        report = report_edit.read(doc.content)
        shown = {
            b.image for b in report_layout.reading_blocks(report) if isinstance(b, FigureBlock)
        }
        return self.store.image(owner, doc.id, sha) if sha in shown else None


class _Run:
    """도는 작업 하나의 기록."""

    def __init__(
        self, desk: FinalReportDesk, owner: str, doc_id: str, job: ReportJob, budget: Budget
    ):
        self._desk, self.owner, self.doc_id, self.job = desk, owner, doc_id, job
        self.budget = budget

    def note(self, **changes: Any) -> None:
        stopping = self.stopping() and "status" not in changes
        self.job = self.job.model_copy(
            update={
                **changes,
                **({"status": "stopping"} if stopping else {}),
                "calls": self.budget.used,
                "updated_at": self._desk._clock(),
            }
        )
        self._desk.store.save_job(self.owner, self.doc_id, self.job)

    def step(self) -> None:
        self.note(step=self.job.step + 1)

    def stopping(self) -> bool:
        """멈춤은 다른 프로세스에서도 온다 — 파일을 본다."""
        saved = self._desk.store.job(self.owner, self.doc_id)
        return saved is not None and saved.id == self.job.id and saved.status == "stopping"

    def end(self, status: str, message: str = "") -> None:
        try:
            self.note(status=status, current="", message=message or self.job.message)
        except (DocNotFound, SourceStoreError):
            return
        logger.info(
            "final_report.end doc=%s kind=%s status=%s done=%d skipped=%d failed=%d calls=%d",
            self.doc_id, self.job.kind, status, len(self.job.done), len(self.job.skipped),
            len(self.job.failed), self.budget.used,
        )  # fmt: skip


def _images(doc: SourceDoc) -> set[str]:
    return {b.figure.image for b in doc.blocks if b.figure is not None and b.figure.image}


def _dump(work: ReportWork) -> dict[str, Any]:
    return work.model_dump(mode="json", exclude_defaults=True)


def _mb(size: int) -> str:
    return f"{size // (1024 * 1024)}MB"


def _chapter(report: FinalReport, cid: str) -> Chapter | None:
    return next((c for c in report.chapters if c.id == cid), None)


def _last_parts(now: Opened) -> dict[str, int]:
    """이 문서에서 지금까지 쓴 목차 번호 — 편집에서 만든 것까지."""
    work = now.work
    return source_outline.last_parts(
        work.last_parts,
        [
            *report_edit.all_ids(now.report),
            *source_outline.plan_ids(work.outline),
            *source_outline.plan_ids(work.outline_draft),
        ],
    )


def _homes(spots: Mapping[str, source_outline.Placed]) -> dict[str, str]:
    """표·그림의 새 번호 → 목차에서 정한 절(부록)."""
    return {report_writing.object_id(o): p.section for p in spots.values() for o in p.objects}


def _displaced(work: ReportWork, before: FinalReport, new: FinalReport) -> list[Displaced]:
    """본문에서 빠진 사람 글을 목록에 더한다 — work 는 옛 목차를 든 것."""
    out = list(work.displaced)
    n = max((int(d.id.removeprefix("d")) for d in out), default=0)
    names = {s.id: s.title or s.name for s in work.sources}
    planned = source_outline.plan_ids(work.outline)
    titles = source_outline.plan_titles(work.outline)
    for title, text in report_edit.displaced(before, new, planned, names, titles):
        out.append(Displaced(id=f"d{(n := n + 1)}", title=title, text=text))
    return out


def _fitted(
    report: FinalReport, new: dict[str, Any], fresh: Mapping[str, list[Any]]
) -> dict[str, Any]:
    """새로 넣는 부록·실용화·요약문의 번호가 그대로 두는 자리와도, 서로도 겹치지 않게."""
    summary = new["summary"]
    empty = {k: [] for k in ReportSummary.model_fields if f"summary.{k}" in fresh}
    stays: dict[str, Any] = {"practical": []} if "practical" in new else {}
    stays["appendices"] = [a for a in new["appendices"] if a.id not in fresh]
    stays["summary"] = summary.model_copy(update=empty)
    taken = report_edit.all_ids(report.model_copy(update=stays))
    taken |= {a.id for a in new.get("appendices", ())}
    done = {k: report_edit.fit(v, taken) for k, v in fresh.items()}
    out = {**new, "summary": summary.model_copy(update={k: done[f"summary.{k}"] for k in empty})}
    out["appendices"] = [
        a.model_copy(update={"blocks": done.get(a.id, a.blocks)}) for a in new["appendices"]
    ]
    if "practical" in new:
        out["practical"] = done["practical"]
    return out


def _kept_old(where: str, name: str) -> Missing:
    return Missing(kind="chapter", reason=KEPT_OLD, name=name, where=where)


def _without(plan: ReportPlan, units: set[str], docs: Mapping[str, SourceDoc]) -> ReportPlan:
    """뺀 자료를 목차에서도 뺀다."""
    objects = set(source_outline.objects_of(docs))
    return plan.model_copy(
        update={
            "chapters": [
                c.model_copy(
                    update={
                        "sections": [
                            s.model_copy(
                                update={
                                    "units": [u for u in s.units if u in units],
                                    "objects": [o for o in s.objects if o in objects],
                                }
                            )
                            for s in c.sections
                        ]
                    }
                )
                for c in plan.chapters
            ],
            "appendices": [
                a.model_copy(update={"units": [u for u in a.units if u in units]})
                for a in plan.appendices
            ],
            "practical": [u for u in plan.practical if u in units],
        }
    )


def _merge_missing(work: ReportWork, places: set[str], new: Sequence[Missing]) -> ReportWork:
    kept = [m for m in work.missing if m.where not in places or m.kind in ("table", "figure")]
    return work.model_copy(update={"missing": [*kept, *new]})


def _changed(now: Opened, work: ReportWork) -> tuple[FinalReport, ReportWork] | None:
    return (now.report, work) if work != now.work else None


def _set_missing(
    now: Opened, found: list[Missing], *, lost: bool
) -> tuple[FinalReport, ReportWork] | None:
    kept = [m for m in now.work.missing if (m.kind in ("table", "figure")) != lost]
    made = [*found, *kept]
    if made == now.work.missing:
        return None
    return now.report, now.work.model_copy(update={"missing": made})


def _touched(now: Opened) -> set[str]:
    """사람이 고친 자리 — 글에 붙은 표시(origin)와 앱이 쓴 내용의 지문으로 안다."""
    report = now.report
    out = report_marks.touched(report, now.work.wrote)
    out |= {c.id for c in report.chapters if report_edit.edited(c)}
    out |= {a.id for a in report.appendices if report_edit.by_hand(a.blocks)}
    parts = {"practical": report.practical}
    parts |= {f"summary.{k}": getattr(report.summary, k) for k in ReportSummary.model_fields}
    return out | {k for k, blocks in parts.items() if report_edit.by_hand(blocks)}


def _merged(
    mine: Sequence[Reference], auto: Sequence[Reference], touched: Collection[str]
) -> list[Reference]:
    """있던 줄(사람이 고쳤을 수 있다)은 두고 없는 것만 더한다. 사람이 지운 줄은 다시 넣지 않는다."""
    out, used = list(mine), {r.id for r in mine}
    texts = {source_outline.tight(r.text) for r in mine}
    sources = {r.source_id for r in mine if r.source_id}
    n = 0
    for ref in auto:
        gone = report_marks.ref_key(ref) in touched
        if source_outline.tight(ref.text) in texts or ref.source_id in sources or gone:
            continue
        while f"r{(n := n + 1)}" in used:
            pass
        used.add(f"r{n}")
        out.append(ref.model_copy(update={"id": f"r{n}"}))
    return out
