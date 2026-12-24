"""유사과제 연구비 참고 유스케이스 (ADR 0118) — 가짜 엔진·가짜 저장소. 자료는 지어낸 것이다."""

from __future__ import annotations

import logging
from datetime import date
from types import SimpleNamespace

import pytest

from rra.application.services.project_manager import DocConflict
from rra.application.services.scoped_repository import PublicOnlyRepository
from rra.application.usecases.budget import BudgetDesk
from rra.application.usecases.budget_reference import MAX_CHOSEN, ReferenceFinder
from rra.domain.models import Document, OverlapAlert
from rra.domain.models.request import SimilarChoice
from rra.domain.rules import budget_estimate, budget_reference
from tests.application.test_budget_desk import BUDGET, OWNER, RUN, SETTINGS, FakeProjects, FakeRuns

GUEST, STAFF = "guest-team", "staff-aaaaaaaaaaaa"  # 저장소의 소유자 키 꼴
TITLES = {
    "a": "가람 침목 시험",
    "b": "나루 신호 시험",
    "c": "다솜 전차선 시험",
    "d": "라온 승강장 시험",
}


def document(key: str, won: int, visibility: str = "public") -> Document:
    return Document(
        doc_id=f"own:{key}",
        source="own",
        doc_type="rnd_project",
        title=TITLES[key],
        project_period=(date(2024, 1, 1), date(2024, 12, 31)),
        visibility=visibility,
        raw={"budget_krw": won},
    )


def alert(key: str, verdict: str | None = "same") -> OverlapAlert:
    return OverlapAlert(
        doc_id=f"own:{key}",
        title=TITLES[key],
        tier="own",
        similarity=0.9,
        blocking=False,
        judgment=verdict,
        judged_by="argon" if verdict else None,
    )


class Repo:
    def __init__(self, *docs: Document):
        self.docs = {d.doc_id: d for d in docs}

    async def get_document(self, doc_id):
        return self.docs.get(doc_id)


class Projects(FakeProjects):
    conflicts = 0

    def get_doc(self, user, doc_id):
        return self.docs[doc_id]

    def save_doc(self, user, doc_id, *, base_version, content=None, meta=None):
        if self.conflicts:
            self.conflicts -= 1
            raise DocConflict("다른 창에서 먼저 저장했습니다.")
        doc = self.docs[doc_id]
        assert base_version == doc.version
        changed = {k: v for k, v in (("content", content), ("meta", meta)) if v is not None}
        self.docs[doc_id] = doc.model_copy(update={**changed, "version": doc.version + 1})
        return SimpleNamespace(doc=self.docs[doc_id], saved=True)


class Runs(FakeRuns):
    async def load_request(self, user, run_id):
        return self.req


def make(alerts, *docs, choices=(), owner=OWNER, during=None):
    runs = Runs()
    runs.req = runs.req.model_copy(
        update={"similar_choices": [SimilarChoice(doc_id=d, choice=c) for d, c in choices]}
    )
    projects = Projects()
    desk = BudgetDesk(projects=projects, runs=runs, settings=SETTINGS)
    seen = []

    async def overlap(req, principal):
        seen.append(principal)
        if during is not None:
            during(projects)
        if isinstance(alerts, Exception):
            raise alerts
        return alerts

    repo = Repo(*docs)
    finder = ReferenceFinder(
        desk=desk,
        overlap=overlap,
        repository=lambda p: PublicOnlyRepository(repo) if p.kind == "guest" else repo,
        is_own=lambda d: True,
        clock=lambda: "2027-01-02T00:00:00+00:00",
    )
    doc = projects.create_doc(
        owner,
        kind="budget_estimate",
        content=budget_estimate.new_content(SETTINGS, has_amount=False),
        meta={"run_id": RUN},
    )
    return SimpleNamespace(finder=finder, doc=doc, projects=projects, desk=desk, seen=seen)


def shown(doc) -> list[tuple[str, int | None, bool]]:
    ref = budget_reference.read_reference(doc.meta)
    return [(i.title, i.amount, i.similar) for i in ref.items]


async def test_result_is_saved_next_to_the_untouched_estimate():
    m = make(
        [alert("a"), alert("b", "partial"), alert("c")],
        document("a", 10_000_000),
        document("b", 20_000_000),
        document("c", 60_000_000),
    )
    found = await m.finder.find(OWNER, m.doc)
    assert found.ok and found.doc.version == 2
    ref = budget_reference.read_reference(found.doc.meta)
    assert (ref.stats.min, ref.stats.max, ref.stats.median) == (10_000, 60_000, 20_000)
    assert ref.found_at.startswith("2027-01-02")
    assert found.doc.content == m.doc.content  # 금액 칸·계산·본문 기준은 그대로
    assert found.doc.meta["run_id"] == RUN  # 다른 meta 칸도 남는다


async def test_proposer_choices_beat_the_ai_verdict():
    m = make(
        [alert("a"), alert("b", "different"), alert("c")],
        *(document(k, 10_000_000) for k in "abc"),
        choices=[("own:a", "unrelated"), ("own:b", "similar")],
    )
    found = await m.finder.find(OWNER, m.doc)
    assert shown(found.doc) == [(TITLES["b"], 10_000, True), (TITLES["c"], 10_000, True)]


async def test_a_chosen_project_missing_from_the_table_is_read_separately():
    m = make(
        [alert("a")],
        document("a", 10_000_000),
        document("d", 40_000_000),
        choices=[("own:d", "similar"), ("own:gone", "similar")],
    )
    found = await m.finder.find(OWNER, m.doc)
    assert shown(found.doc) == [(TITLES["a"], 10_000, True), (TITLES["d"], 40_000, True)]


async def test_guest_documents_never_receive_internal_projects():
    alerts = [alert("a"), alert("b")]  # 엔진이 internal 번호를 돌려줘도
    docs = [document("a", 10_000_000), document("b", 20_000_000, "internal")]
    m = make(alerts, *docs, owner=GUEST, choices=[("own:b", "similar")])
    found = await m.finder.find(GUEST, m.doc)
    assert m.seen[0].kind == "guest"  # 엔진 범위도 문서 주인 기준
    assert shown(found.doc) == [(TITLES["a"], 10_000, True)]
    assert TITLES["b"] not in str(found.doc)
    m = make(alerts, *docs, owner=STAFF)
    found = await m.finder.find(STAFF, m.doc)
    assert len(shown(found.doc)) == 2 and m.seen[0].kind == "staff"


async def test_engine_failure_keeps_the_previous_result():
    m = make([alert("a")], document("a", 10_000_000))
    first = (await m.finder.find(OWNER, m.doc)).doc

    async def broken(req, principal):
        raise RuntimeError("가짜 오류")

    m.finder.overlap = broken
    again = await m.finder.find(OWNER, first)
    assert not again.ok and again.message == budget_reference.FAILED
    assert m.projects.docs[first.id] == first  # 저장하지 않았다


async def test_unreadable_request_and_empty_table_are_explained():
    m = make([])
    found = await m.finder.find(OWNER, m.doc)
    assert found.ok
    assert (
        budget_reference.view(budget_reference.read_reference(found.doc.meta))["headline"]
        == budget_reference.NO_ROWS
    )

    async def gone(user, run_id):
        raise ValueError(run_id)

    m.desk.runs.load_request = gone
    found = await m.finder.find(OWNER, found.doc)
    assert not found.ok and found.message == budget_reference.NO_REQUEST


async def test_input_saved_while_searching_is_kept():
    def save_meanwhile(projects):
        (doc,) = projects.docs.values()
        content = budget_estimate.build_content(SETTINGS, doc.content, {"budget": BUDGET})
        projects.docs[doc.id] = doc.model_copy(update={"content": content, "version": 2})

    m = make([alert("a")], document("a", 10_000_000), during=save_meanwhile)
    m.projects.conflicts = 1  # 저장 직전에 한 번 더 바뀐 경우 — 다시 읽어 얹는다
    found = await m.finder.find(OWNER, m.doc)
    assert found.doc.version == 3
    assert found.doc.content["budget"]["equipment"][0]["item"] == "센서"
    assert shown(found.doc) == [(TITLES["a"], 10_000, True)]


async def test_repeated_conflicts_are_reported():
    m = make([alert("a")], document("a", 10_000_000))
    m.projects.conflicts = 3
    with pytest.raises(DocConflict):
        await m.finder.find(OWNER, m.doc)


async def test_people_cannot_write_the_reference_and_saving_keeps_it():
    m = make([alert("a")], document("a", 10_000_000))
    forged = {"budget_reference": {"found_at": "위조"}, "reference": {"found_at": "위조"}}
    assert "위조" not in str(m.desk.guard(m.doc, {**m.doc.content, **forged}))
    doc = (await m.finder.find(OWNER, m.doc)).doc
    # 산출내역 저장은 내용만 바꾼다(이 PR 앞의 코드도 같다) — meta 는 그대로 남는다
    saved = m.projects.save_doc(
        OWNER, doc.id, base_version=doc.version, content=m.desk.guard(doc, {"budget": BUDGET})
    ).doc
    assert saved.meta == doc.meta and saved.content["budget"]["equipment"]
    # 별첨·연구계획서가 읽는 값에는 참고가 없다
    estimate = m.desk.estimate_for_run(OWNER, RUN)
    assert TITLES["a"] not in estimate.content.model_dump_json()


async def test_a_chosen_project_is_enough_when_the_table_is_empty():
    m = make([], document("d", 40_000_000), choices=[("own:d", "similar")])
    found = await m.finder.find(OWNER, m.doc)
    ref = budget_reference.read_reference(found.doc.meta)
    assert ref.status == "found" and shown(found.doc) == [(TITLES["d"], 40_000, True)]


async def test_limits_on_reading_are_reported():
    many = [(f"own:x{i}", "similar") for i in range(MAX_CHOSEN + 3)]
    row = alert("a").model_copy(update={"merged_ids": [f"own:m{i}" for i in range(41)]})
    m = make([row], document("a", 10_000_000), choices=many)
    ref = budget_reference.read_reference((await m.finder.find(OWNER, m.doc)).doc.meta)
    assert ref.chosen_unread == 3 and ref.items[0].others_hidden == 2
    assert any("외 3건" in n for n in budget_reference.view(ref)["notes"])


async def test_failure_log_has_no_exception_text(caplog):
    m = make(RuntimeError("비밀 글 가람"))
    with caplog.at_level(logging.WARNING, logger="rra.budget.reference"):
        await m.finder.find(OWNER, m.doc)
    assert "error=RuntimeError" in caplog.text and "비밀 글" not in caplog.text
