"""RunManager 별첨 훅·본문 예산 메서드 (ADR 0116). FakeLLM·메모리 저장소·가짜 렌더러만.

- 별첨: 원천이 없으면 렌더 결과 바이트 그대로, 원천 예외·붙이기 실패는 마무리를 막지 않고 알림만,
  세 자리(마무리의 두 갈래·다시 만들기) 모두에서 붙는다.
- `set_budget`: 양식 칸 budget 만 바꿔 저장 — 버전·상태 불변, 생성이 잡고 있으면 RunBusy.

별첨의 내용·예산 값은 지어낸 것이다. 이 틀은 별첨이 무엇에 관한 표인지 모른다.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from pydantic import ValidationError

from rra.adapters import system
from rra.adapters.logging.file_run_log import check_manifest
from rra.application.ports import RunBusy, RunNotFound
from rra.application.ports.renderer import RenderRejected
from rra.application.services import RunManager, run_manager
from rra.application.services.run_manager import KEEP, FinalizeRejected, manifest
from rra.application.usecases.generate_proposal import GenerateProposal
from rra.application.usecases.render_check import APPENDIX_FAILED, APPENDIX_FAILED_UNNAMED
from rra.domain.models import Budget, Chunk, Document, ProposalRequest
from rra.domain.models.appendix import MAX_APPENDICES, Appendix, Column, Note, Table
from rra.domain.models.review import EditRequest, SectionEdit
from rra.domain.rules.lint import ChoiceSpec, LintRules
from rra.entrypoints.views import render_check_payload
from tests.fakes import (
    FakeLLM,
    FakePromptLibrary,
    FakeRenderer,
    FakeRunLog,
    FakeSlot,
    FakeTaskRunner,
    InMemoryRepository,
    InMemoryRunStore,
)

USER, OTHER = "local", "someone-else"
KEYS = ["objective", "method", "task_type", "utilization"]
NOW = "2026-12-24T09:00:00+00:00"
MARK = b"\n--APPENDIX--"


def js(*texts):
    return json.dumps([{"text": t, "evidence": []} for t in texts], ensure_ascii=False)


ANSWERS = [
    js("지어낸 목적 문장."),
    js("지어낸 방법 문장."),
    json.dumps({"choices": ["applied"], "sentences": [{"text": "응용 사유", "evidence": []}]}),
    json.dumps({"choices": ["software"], "sentences": [{"text": "프로그램", "evidence": []}]}),
]


def appendix(title: str = "시험 산출내역(안)") -> Appendix:
    table = Table(columns=[Column(title="구분"), Column(title="금액")], rows=[["가", "1,200"]])
    return Appendix(title=title, blocks=[table, Note(text="※ 지어낸 값")])


class FakeAppendixRenderer:
    """AppendixRendererPort 대역 — 바이트 뒤에 제목을 붙인다. `refuse` 의 제목이 끼면 거절한다."""

    def __init__(self, refuse: tuple[str, ...] = (), *, always_fail: bool = False):
        self.refuse, self.always_fail = set(refuse), always_fail
        self.calls: list[list[str]] = []

    def attach(self, data, appendices):
        titles = [a.title for a in appendices]
        self.calls.append(titles)
        if self.always_fail or self.refuse & set(titles):
            raise RenderRejected("붙일 수 없음")
        return data + MARK + "|".join(titles).encode()


class Source:
    def __init__(self, items=(), *, error: Exception | None = None):
        self.items, self.error = list(items), error
        self.calls: list[tuple[str, str]] = []

    async def appendices(self, user, run_id):
        self.calls.append((user, run_id))
        if self.error is not None:
            raise self.error
        return list(self.items)


@pytest.fixture
def repo():
    r = InMemoryRepository()
    r.seed(
        [Document(doc_id="alio:1", source="alio", doc_type="internal_report", title="t", body="b")],
        [Chunk(chunk_id="alio:1#0", doc_id="alio:1", ordinal=0, text="지어낸 자료")],
    )
    return r


def make(repo, *, appendix_renderer=None):
    rules = LintRules(
        sections=KEYS,
        required_sections=KEYS[:2],
        titles={k: k for k in KEYS},
        choices={
            "task_type": ChoiceSpec(options="task_types"),
            "utilization": ChoiceSpec(options="utilization", max=10),
        },
    )
    gen = GenerateProposal(FakeLLM(list(ANSWERS)), repo, FakePromptLibrary(), rules, KEYS)
    log, renderer = FakeRunLog(), FakeRenderer()
    mgr = RunManager(
        gen,
        InMemoryRunStore(),
        FakeSlot(),
        log,
        FakeTaskRunner(),
        clock=lambda: NOW,
        renderer=renderer,
        appendix_renderer=appendix_renderer,
        new_token=system.new_token,
    )
    return mgr, log, renderer


def request(**over) -> ProposalRequest:
    base = {"current_state": "현황", "root_cause": "원인", "limitation": "한계", "goal": "목표"}
    return ProposalRequest(**{**base, **over})


async def drafted(repo, *, appendix_renderer=None, **req):
    mgr, log, renderer = make(repo, appendix_renderer=appendix_renderer)
    state = await mgr.wait(USER, (await mgr.submit(USER, request(**req))).run_id)
    assert state.status == "drafted"
    return mgr, log, renderer, state.run_id


async def ready(repo, **kw):
    """최종 검토를 건너뛴(검토 모델 없음) 마무리 직전 상태."""
    mgr, log, renderer, rid = await drafted(repo, **kw)
    st = await mgr.status(USER, rid)
    st.status, st.review_skipped, st.final_reviews = "final_reviewed", True, 1
    mgr.store.save_state(st)
    return mgr, log, renderer, rid


# ── 원천이 없으면 아무것도 달라지지 않는다 ──────────────────
async def test_no_source_means_the_rendered_bytes_go_out_untouched(repo):
    plain_mgr, _log, _r, plain_rid = await ready(repo)  # 별첨 붙이는 쪽이 없는 종전 조립
    plain = await plain_mgr.finalize(USER, plain_rid)

    adapter = FakeAppendixRenderer()
    mgr, log, renderer, rid = await ready(repo, appendix_renderer=adapter)
    result = await mgr.finalize(USER, rid)
    expected = renderer.render(
        (await _draft(mgr, rid)), confirmation=result.confirmation, proposer=None
    )
    assert result.data == expected and MARK not in result.data
    assert (result.appendices, result.appendix_failed) == ([], [])
    assert adapter.calls == []  # 붙이는 쪽을 부르지도 않는다
    assert result.check == plain.check  # 점검 결과도 종전과 같다
    payload = render_check_payload(result.check)
    assert "appendices" not in payload and "appendix_failed" not in payload
    assert (await mgr.render(USER, rid)) == expected  # 다시 만들기도 그대로
    assert await mgr.render_check(USER, rid) == plain.check
    check_manifest(manifest(result.state, None))
    assert set(log.records[-1][1]) == set(_plain_manifest_keys(plain_mgr, plain.state))


def _plain_manifest_keys(mgr, state):
    return manifest(state, None).keys() | set()


async def _draft(mgr, rid):
    from rra.domain.models import Draft

    view = await mgr.get_draft(USER, rid)
    return Draft(
        run_id=rid,
        request=mgr.store.load_request(USER, rid),
        sections=view.sections,
        template=view.state.template,
    )


async def test_sources_with_nothing_to_attach_also_leave_the_bytes_untouched(repo):
    adapter = FakeAppendixRenderer()
    mgr, _log, renderer, rid = await ready(repo, appendix_renderer=adapter)
    empty = Source([])
    mgr.add_appendix_source("alpha", empty, label="가짜 별첨")
    result = await mgr.finalize(USER, rid)
    assert MARK not in result.data and adapter.calls == []
    assert empty.calls == [(USER, rid)]  # 물어는 봤다
    assert (result.appendices, result.appendix_failed) == ([], [])
    assert "appendices" not in render_check_payload(result.check)


# ── 붙이기: 세 자리 모두 ───────────────────────────────────
async def test_finalize_attaches_and_reports_titles(repo):
    adapter = FakeAppendixRenderer()
    mgr, _log, _r, rid = await ready(repo, appendix_renderer=adapter)
    mgr.add_appendix_source("alpha", Source([appendix("첫째")]), label="가짜 별첨 가")
    mgr.add_appendix_source("beta", Source([appendix("둘째"), appendix("셋째")]), label="나")
    result = await mgr.finalize(USER, rid)
    assert result.data.endswith(MARK + "첫째|둘째|셋째".encode())  # 건 순서·원천 안의 순서대로
    assert adapter.calls == [["첫째", "둘째", "셋째"]]
    assert result.appendices == ["첫째", "둘째", "셋째"] and result.appendix_failed == []
    assert result.state.status == "finalized"
    assert result.check.appendices == ["첫째", "둘째", "셋째"]
    payload = render_check_payload(result.check)
    assert payload["appendices"] == ["첫째", "둘째", "셋째"] and payload["appendix_failed"] == []
    assert not any("별첨" in n for n in payload["notes"])  # 붙였으면 알림 없음


async def test_all_three_places_attach(repo, monkeypatch):
    adapter = FakeAppendixRenderer()
    mgr, _log, renderer, rid = await ready(repo, appendix_renderer=adapter)
    mgr.add_appendix_source("alpha", Source([appendix("붙임")]), label="가짜 별첨")
    tail = MARK + "붙임".encode()
    # ① 마무리 — 그림·사진이 없는 갈래
    plain = await mgr.finalize(USER, rid)
    assert plain.data.endswith(tail) and plain.data.count(MARK) == 1
    # ② 다시 만들기 (마무리된 뒤)
    again = await mgr.render(USER, rid)
    assert again.endswith(tail) and again == plain.data
    # ③ 마무리 — 그림·사진이 있는 갈래 (render_with_figures)
    from tests.adapters.test_hwpx_figures import figure

    monkeypatch.setattr(mgr, "_figure_files", lambda *_a: [(figure(), b"\x89PNG", "image/png")])
    used: list[str] = []
    original = renderer.render_with_figures

    def spy(*a, **kw):
        used.append("with_figures")
        return original(*a, **kw)

    monkeypatch.setattr(renderer, "render_with_figures", spy)
    with_figures = await mgr.finalize(USER, rid)  # 마무리된 것을 다시 마무리 = 다시 내려받기
    assert used == ["with_figures"]
    assert with_figures.data.endswith(tail) and with_figures.appendices == ["붙임"]
    assert adapter.calls == [["붙임"]] * 3


# ── 실패해도 마무리는 된다 ─────────────────────────────────
async def test_source_error_drops_only_that_source_and_leaves_a_notice(repo):
    adapter = FakeAppendixRenderer()
    mgr, _log, _r, rid = await ready(repo, appendix_renderer=adapter)
    mgr.add_appendix_source("alpha", Source(error=RuntimeError("비밀 내용")), label="가짜 별첨 가")
    mgr.add_appendix_source("beta", Source([appendix("둘째")]), label="가짜 별첨 나")
    mgr.add_appendix_source("gamma", Source(error=KeyError("x")))  # 화면 이름을 안 준 원천
    mgr.add_appendix_source("delta", Source(["Appendix 가 아님"]), label="가짜 별첨 라")
    result = await mgr.finalize(USER, rid)
    assert result.state.status == "finalized"  # 마무리는 된다
    assert result.data.endswith(MARK + "둘째".encode()) and result.appendices == ["둘째"]
    assert result.appendix_failed == ["가짜 별첨 가", "", "가짜 별첨 라"]
    notes = result.check.notes
    assert notes[:3] == [
        APPENDIX_FAILED.format(title="가짜 별첨 가"),
        APPENDIX_FAILED_UNNAMED,
        APPENDIX_FAILED.format(title="가짜 별첨 라"),
    ]
    assert notes[0].startswith("별첨 '가짜 별첨 가'을(를) 붙이지 못했습니다")
    assert "비밀 내용" not in repr(result.check) and "alpha" not in repr(result.check)
    payload = render_check_payload(result.check)
    assert payload["appendix_failed"] == ["가짜 별첨 가", "가짜 별첨 라"]  # 이름 없는 것은 알림만
    assert payload["count"] == result.check.count >= 3


async def test_attach_failure_sends_the_proposal_without_the_appendix(repo):
    adapter = FakeAppendixRenderer(always_fail=True)
    mgr, _log, renderer, rid = await ready(repo, appendix_renderer=adapter)
    mgr.add_appendix_source("alpha", Source([appendix("붙임")]), label="가짜 별첨")
    result = await mgr.finalize(USER, rid)
    assert result.state.status == "finalized" and MARK not in result.data
    assert result.data == renderer.render(await _draft(mgr, rid), confirmation=result.confirmation)
    assert (result.appendices, result.appendix_failed) == ([], ["붙임"])
    assert result.check.notes[0] == APPENDIX_FAILED.format(title="붙임")
    assert await mgr.render(USER, rid) == result.data  # 다시 만들기도 별첨 없이 나간다


async def test_one_bad_appendix_does_not_take_the_others_down(repo):
    adapter = FakeAppendixRenderer(refuse=("나쁨",))
    mgr, _log, _r, rid = await ready(repo, appendix_renderer=adapter)
    mgr.add_appendix_source(
        "alpha", Source([appendix("좋음 1"), appendix("나쁨"), appendix("좋음 2")]), label="가"
    )
    result = await mgr.finalize(USER, rid)
    assert result.data.endswith(MARK + "좋음 1|좋음 2".encode())
    # 하나씩 다시 붙일 때도 늘 별첨 없는 원본에 — 같은 별첨이 겹쳐 붙지 않는다
    assert result.data.count(MARK) == 1
    assert [result.data.count(t.encode()) for t in ("좋음 1", "좋음 2", "나쁨")] == [1, 1, 0]
    assert (result.appendices, result.appendix_failed) == (["좋음 1", "좋음 2"], ["나쁨"])
    assert result.check.notes[0] == APPENDIX_FAILED.format(title="나쁨")


async def test_retrying_one_by_one_with_the_real_adapter_never_doubles_a_title(repo):
    from rra.adapters.rendering.hwpx_appendix import HwpxAppendix
    from rra.adapters.sources.alio.extract.hwpx import section_lines
    from tests.adapters.test_hwpx_appendix import base, read

    class Picky(HwpxAppendix):
        def attach(self, data, appendices):
            if any(a.title == "나쁨" for a in appendices):
                raise RenderRejected("붙일 수 없음")
            return super().attach(data, appendices)

    mgr, _log, renderer, rid = await ready(repo, appendix_renderer=Picky())
    original = base("generate")
    renderer.render = lambda *_a, **_kw: original
    mgr.add_appendix_source(
        "alpha", Source([appendix("좋음 1"), appendix("나쁨"), appendix("좋음 2")]), label="가"
    )
    result = await mgr.finalize(USER, rid)
    assert result.appendices == ["좋음 1", "좋음 2"]
    lines = section_lines(read(result.data)[0].encode("utf-8"))
    assert [ln for ln in lines if ln.startswith("별첨  ") or ln.startswith("별첨 ")] == [
        "별첨 1  좋음 1",
        "별첨 2  좋음 2",
    ]


# ── 원천을 기다리는 사이 (끼어들기·시간 상한) ─────────────────
class Meanwhile(Source):
    """물어보는 동안 다른 요청이 끼어든 것처럼 `act` 를 하는 원천."""

    def __init__(self, act, items=()):
        super().__init__(items)
        self.act = act

    async def appendices(self, user, run_id):
        await asyncio.sleep(0)
        await self.act()
        return await super().appendices(user, run_id)


async def test_an_edit_saved_while_waiting_goes_into_the_file(repo):
    """기다리는 사이 편집이 저장되면 파일·버전·상태가 모두 그 새 버전이다 (파일 v1·현재 v2 금지)."""
    adapter = FakeAppendixRenderer()
    mgr, _log, renderer, rid = await ready(repo, appendix_renderer=adapter)
    changed = SectionEdit(section="objective", texts=["기다리는 사이 고친 지어낸 문장."])
    edit = EditRequest(sections=[changed], base_version=1)

    async def save_edit():
        if (await mgr.status(USER, rid)).draft_version == 1:
            await mgr.apply_edits(USER, rid, edit)

    drafts = []
    original = renderer.render

    def spy(draft, **kw):
        drafts.append(draft)
        return original(draft, **kw)

    renderer.render = spy
    mgr.add_appendix_source("alpha", Meanwhile(save_edit, [appendix("붙임")]), label="가짜 별첨")
    result = await mgr.finalize(USER, rid)
    state = await mgr.status(USER, rid)
    assert (result.version, state.draft_version, state.status) == (2, 2, "finalized")
    text = {s.key: [x.text for x in s.sentences] for s in drafts[-1].sections}
    assert text["objective"] == ["기다리는 사이 고친 지어낸 문장."]
    assert result.appendices == ["붙임"]
    # 다시 만들기도 기다린 뒤의 내용으로 만든다
    assert (await mgr.render(USER, rid)) == result.data


async def test_a_review_started_while_waiting_refuses_the_finalize(repo):
    """기다리는 사이 검토가 시작되면 상태 오류가 아니라 마무리 거절 — 검토 상태를 덮지 않는다."""
    adapter = FakeAppendixRenderer()
    mgr, _log, renderer, rid = await ready(repo, appendix_renderer=adapter)

    async def start_review():
        st = await mgr.status(USER, rid)
        st.status = "final_reviewing"
        mgr.store.save_state(st)
        mgr.runner.is_running = lambda _rid: True  # 도는 중 (중단으로 바로잡히지 않게)

    renders = []
    renderer.render = lambda *_a, **_kw: renders.append(1) or b""
    mgr.add_appendix_source("alpha", Meanwhile(start_review, [appendix("붙임")]), label="가")
    with pytest.raises(FinalizeRejected, match="검토"):
        await mgr.finalize(USER, rid)
    assert (await mgr.status(USER, rid)).status == "final_reviewing"
    assert renders == [] and adapter.calls == []


async def test_reopened_while_waiting_refuses_the_re_render(repo):
    mgr, _log, _r, rid = await ready(repo, appendix_renderer=FakeAppendixRenderer())
    await mgr.finalize(USER, rid)

    async def reopen():
        await mgr.reopen(USER, rid)

    mgr.add_appendix_source("alpha", Meanwhile(reopen, [appendix("붙임")]), label="가")
    with pytest.raises(RenderRejected):
        await mgr.render(USER, rid)


async def test_nothing_can_cut_in_between_the_state_check_and_the_save(repo, monkeypatch):
    """원천의 답을 받은 뒤 저장까지 이벤트 루프로 돌아가지 않는다 — 다른 요청이 끼어들 틈이 없다.
    자료 DB 조회(실제로 기다리는 유일한 일)를 진짜처럼 기다리게 만들어 본다."""
    mgr, _log, _r, rid = await ready(repo, appendix_renderer=FakeAppendixRenderer())
    view = await mgr.get_draft(USER, rid)
    first = view.sections[0]
    cited = first.model_copy(
        update={
            "sentences": [first.sentences[0].model_copy(update={"evidence": ["alio:1#0"]})],
        }
    )
    mgr.store.save_section(USER, rid, cited)
    slow = repo.get_document

    async def get_document(doc_id):
        await asyncio.sleep(0)
        return await slow(doc_id)

    monkeypatch.setattr(repo, "get_document", get_document)
    cut_in: list[str] = []

    async def mark():
        asyncio.get_running_loop().call_soon(cut_in.append, "끼어듦")

    mgr.add_appendix_source("alpha", Meanwhile(mark, [appendix("붙임")]), label="가")
    assert (await mgr.finalize(USER, rid)).state.status == "finalized"
    assert cut_in == []  # 루프로 한 번이라도 돌아갔으면 이미 불렸다
    await asyncio.sleep(0)
    assert cut_in == ["끼어듦"]
    cut_in.clear()
    await mgr.render(USER, rid)
    assert cut_in == []
    # 이 시험이 헛돌지 않는지: 근거 제목을 찾는 조회는 정말로 기다린다
    asyncio.get_running_loop().call_soon(cut_in.append, "조회")
    assert (await mgr.get_draft(USER, rid)).citations
    assert "조회" in cut_in


async def test_a_run_that_cannot_be_finalized_does_not_ask_the_sources(repo):
    mgr, _log, _r, rid = await drafted(repo, appendix_renderer=FakeAppendixRenderer())
    source = Source([appendix("붙임")])
    mgr.add_appendix_source("alpha", source, label="가")
    working = {"sections": {"objective": ["고쳐 쓰는 중인 문장."]}, "base_version": 1}
    assert await mgr.save_working(USER, rid, working)
    with pytest.raises(FinalizeRejected, match="임시 편집"):
        await mgr.finalize(USER, rid)
    with pytest.raises(RenderRejected):
        await mgr.render(USER, rid)
    assert source.calls == []


async def test_a_slow_source_is_dropped_after_the_time_limit(repo, monkeypatch):
    assert run_manager.APPENDIX_SOURCE_TIMEOUT_SEC == 5.0
    monkeypatch.setattr(run_manager, "APPENDIX_SOURCE_TIMEOUT_SEC", 0.02)
    mgr, _log, _r, rid = await ready(repo, appendix_renderer=FakeAppendixRenderer())
    cancelled: list[bool] = []

    async def forever():
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.append(True)
            raise

    mgr.add_appendix_source("slow", Meanwhile(forever, [appendix("늦음")]), label="늦은 별첨")
    mgr.add_appendix_source("beta", Source([appendix("둘째")]), label="나")
    check = await asyncio.wait_for(mgr.render_check(USER, rid), 5)  # GET render-check 도 같다
    assert (check.appendices, check.appendix_failed) == (["둘째"], ["늦은 별첨"])
    result = await asyncio.wait_for(mgr.finalize(USER, rid), 5)
    assert result.state.status == "finalized"
    assert (result.appendices, result.appendix_failed) == (["둘째"], ["늦은 별첨"])
    assert result.check.notes[0] == APPENDIX_FAILED.format(title="늦은 별첨")
    assert cancelled == [True, True]  # 기다리던 일은 거둔다


async def test_without_an_adapter_or_over_the_cap_the_extra_is_reported(repo):
    mgr, _log, _r, rid = await ready(repo)  # 붙이는 쪽이 조립되지 않았다
    mgr.add_appendix_source("alpha", Source([appendix("붙임")]), label="가짜 별첨")
    result = await mgr.finalize(USER, rid)
    assert MARK not in result.data and result.appendix_failed == ["붙임"]

    adapter = FakeAppendixRenderer()
    mgr, _log, _r, rid = await ready(repo, appendix_renderer=adapter)
    many = [appendix(f"별첨 {n}") for n in range(MAX_APPENDICES + 2)]
    mgr.add_appendix_source("alpha", Source(many), label="가짜 별첨")
    result = await mgr.finalize(USER, rid)
    assert result.appendices == [a.title for a in many[:MAX_APPENDICES]]
    assert result.appendix_failed == [a.title for a in many[MAX_APPENDICES:]]


async def test_add_appendix_source_refuses_duplicates_and_empty_names(repo):
    mgr, *_ = make(repo)
    mgr.add_appendix_source("alpha", Source())
    with pytest.raises(ValueError, match="이미"):
        mgr.add_appendix_source("alpha", Source())
    with pytest.raises(ValueError):
        mgr.add_appendix_source("", Source())


async def test_render_check_before_finalize_lists_planned_appendices(repo):
    adapter = FakeAppendixRenderer()
    mgr, _log, _r, rid = await ready(repo, appendix_renderer=adapter)
    base = await mgr.render_check(USER, rid)
    alpha = Source([appendix("붙임")])
    mgr.add_appendix_source("alpha", alpha, label="가짜 별첨 가")
    mgr.add_appendix_source("beta", Source(error=OSError()), label="가짜 별첨 나")
    await mgr.submit_check(USER, rid)  # 제출 전 점검(칸 길이만 쓴다)은 원천을 묻지 않는다
    assert alpha.calls == []
    check = await mgr.render_check(USER, rid)
    assert alpha.calls == [(USER, rid)]
    assert check.appendices == ["붙임"] and check.appendix_failed == ["가짜 별첨 나"]
    assert check.notes == [APPENDIX_FAILED.format(title="가짜 별첨 나"), *base.notes]
    assert (check.unresolved, check.overflow) == (base.unresolved, base.overflow)
    assert adapter.calls == []  # 점검은 붙여 보지 않는다


async def test_someone_elses_run_is_not_reachable_through_the_hook(repo):
    adapter = FakeAppendixRenderer()
    mgr, _log, _r, rid = await ready(repo, appendix_renderer=adapter)
    source = Source([appendix("붙임")])
    mgr.add_appendix_source("alpha", source, label="가짜 별첨")
    with pytest.raises(RunNotFound):
        await mgr.finalize(OTHER, rid)
    with pytest.raises(RunNotFound):
        await mgr.render(OTHER, rid)
    assert source.calls == []  # 남의 것이면 원천을 묻기 전에 끝난다


# ── set_budget ───────────────────────────────────────────
async def snapshot(mgr, rid):
    st = await mgr.status(USER, rid)
    return (st.status, st.draft_version, st.updated_at, mgr.store.list_versions(USER, rid))


async def test_set_budget_changes_only_the_form_field(repo):
    mgr, log, _r, rid = await drafted(repo, title_hint="지어낸 가제", department="시험연구처")
    before, records = await snapshot(mgr, rid), len(log.records)
    old = mgr.store.load_request(USER, rid)
    got = await mgr.set_budget(USER, rid, account="시험연구비", amount_thousand_krw=12_000)
    assert got.budget == Budget(account="시험연구비", amount_thousand_krw=12_000)
    stored = mgr.store.load_request(USER, rid)
    assert stored == got
    assert stored.model_dump(exclude={"budget"}) == old.model_dump(exclude={"budget"})
    assert await snapshot(mgr, rid) == before  # 상태·버전·수정 시각 그대로, 새 버전 없음
    assert len(log.records) == records  # run 기록도 새로 쓰지 않는다
    history = mgr.store.load_notes(USER, rid)["request_history"]
    assert history == [{"at": NOW, "fields": ["budget"], "mode": "budget", "version": 1}]
    assert not mgr.store.claimed  # 잡았던 것을 놓는다


async def test_set_budget_keeps_what_is_not_given(repo):
    mgr, _log, _r, rid = await drafted(
        repo, budget=Budget(account="처음 과목", amount_thousand_krw=500)
    )
    got = await mgr.set_budget(USER, rid, amount_thousand_krw=700)  # 예산과목 그대로
    assert (got.budget.account, got.budget.amount_thousand_krw) == ("처음 과목", 700)
    got = await mgr.set_budget(USER, rid, account="바꾼 과목")  # 금액 그대로
    assert (got.budget.account, got.budget.amount_thousand_krw) == ("바꾼 과목", 700)
    got = await mgr.set_budget(USER, rid, account="바꾼 과목", amount_thousand_krw=KEEP)
    assert got.budget.amount_thousand_krw == 700
    got = await mgr.set_budget(USER, rid, amount_thousand_krw=None)  # None = 금액 칸을 비운다
    assert (got.budget.account, got.budget.amount_thousand_krw) == ("바꾼 과목", None)
    got = await mgr.set_budget(USER, rid, amount_thousand_krw=0)  # 0 은 값이다
    assert got.budget.amount_thousand_krw == 0
    got = await mgr.set_budget(USER, rid, account="", amount_thousand_krw=None)
    assert got.budget is None and mgr.store.load_request(USER, rid).budget is None
    assert len(mgr.store.load_notes(USER, rid)["request_history"]) == 5  # KEEP 한 번은 변화 없음


async def test_set_budget_with_no_change_writes_nothing(repo):
    mgr, _log, _r, rid = await drafted(repo, budget=Budget(account="과목", amount_thousand_krw=1))
    await mgr.set_budget(USER, rid)
    await mgr.set_budget(USER, rid, account=" 과목 ", amount_thousand_krw=1)  # 공백만 다르다
    assert mgr.store.load_notes(USER, rid) is None


async def test_set_budget_validates_like_the_budget_model(repo):
    mgr, _log, _r, rid = await drafted(repo)
    with pytest.raises(ValidationError):
        await mgr.set_budget(USER, rid, amount_thousand_krw=-1)
    with pytest.raises(ValueError):
        await mgr.set_budget(USER, rid, account="가" * 5000)
    assert mgr.store.load_request(USER, rid).budget is None  # 거절하면 저장하지 않는다
    assert not mgr.store.claimed


async def test_set_budget_refuses_other_peoples_and_missing_runs(repo):
    mgr, _log, _r, rid = await drafted(repo)
    with pytest.raises(RunNotFound):
        await mgr.set_budget(OTHER, rid, amount_thousand_krw=1)
    with pytest.raises(RunNotFound):
        await mgr.set_budget(USER, "../../etc", amount_thousand_krw=1)
    with pytest.raises(RunNotFound):
        await mgr.set_budget(USER, "20991231-000000-abcdef", amount_thousand_krw=1)
    assert mgr.store.load_request(USER, rid).budget is None


async def test_set_budget_state_table(repo):
    """초안 전(중단됨)·초안·수정 중(임시 편집 있음)·최종 검토 끝·마무리 뒤 모두 된다. 생성·검토가
    잡고 있을 때만 RunBusy."""

    async def at(status: str, **flags):
        mgr, _log, _r, rid = await drafted(repo)
        st = await mgr.status(USER, rid)
        st.status = status
        for k, v in flags.items():
            setattr(st, k, v)
        mgr.store.save_state(st)
        return mgr, rid

    for status, flags in (
        ("interrupted", {"draft_version": 0}),  # 초안 전에 멈춘 것
        ("failed", {"draft_version": 0}),
        ("drafted", {}),
        ("editing", {}),
        ("final_reviewed", {"final_reviews": 1}),
        ("finalized", {"final_reviews": 1}),
    ):
        mgr, rid = await at(status, **flags)
        got = await mgr.set_budget(USER, rid, account="시험 과목", amount_thousand_krw=9)
        assert got.budget.amount_thousand_krw == 9, status
        after = await mgr.status(USER, rid)
        assert after.status == status, status  # 상태를 바꾸지 않는다
        version = mgr.store.load_notes(USER, rid)["request_history"][-1]["version"]
        assert version == after.draft_version

    # 임시 편집이 있어도 되고, 임시 편집은 그대로 남는다
    mgr, _log, _r, rid = await drafted(repo)
    working = {"sections": {"objective": ["고쳐 쓰는 중인 문장."]}, "base_version": 1}
    assert await mgr.save_working(USER, rid, working)
    await mgr.set_budget(USER, rid, amount_thousand_krw=3)
    assert (await mgr.load_working(USER, rid))["sections"] == working["sections"]


async def test_set_budget_is_busy_while_generation_or_a_rewrite_holds_the_run(repo):
    mgr, *_ = make(repo)
    state = await mgr.submit(USER, request())  # 생성이 시작됐다 — 아직 끝나지 않음
    assert state.status == "queued"
    with pytest.raises(RunBusy):
        await mgr.set_budget(USER, state.run_id, amount_thousand_krw=1)
    done = await mgr.wait(USER, state.run_id)
    assert done.status == "drafted" and mgr.store.load_request(USER, state.run_id).budget is None
    await mgr.set_budget(USER, state.run_id, amount_thousand_krw=1)  # 끝난 뒤에는 된다

    claim = mgr.store.claim(USER, state.run_id)  # 검토·다시 쓰기가 잡고 있는 것과 같다
    with pytest.raises(RunBusy):
        await mgr.set_budget(USER, state.run_id, amount_thousand_krw=2)
    claim.release()
    assert mgr.store.load_request(USER, state.run_id).budget.amount_thousand_krw == 1


async def test_budget_set_this_way_reaches_the_rendered_form_and_the_check(repo):
    """본문 금액은 요청의 budget 칸으로 간다 — 렌더러·제출 전 점검·다른 기능이 읽는 그 값."""
    mgr, _log, renderer, rid = await ready(repo)
    await mgr.set_budget(USER, rid, account="시험연구비", amount_thousand_krw=45_000)
    result = await mgr.finalize(USER, rid)
    assert result.state.status == "finalized"
    assert (await mgr.load_request(USER, rid)).budget.amount_thousand_krw == 45_000
    mgr.line_limits = {"budget.amount_thousand_krw": 3}
    check = await mgr.render_check(USER, rid)
    assert [(o.slot, o.chars) for o in check.overflow] == [("budget.amount_thousand_krw", 6)]
    # 마무리된 뒤에도 바꿀 수 있고(양식 칸), 상태는 마무리된 그대로다
    await mgr.set_budget(USER, rid, amount_thousand_krw=46_000)
    assert (await mgr.status(USER, rid)).status == "finalized"
