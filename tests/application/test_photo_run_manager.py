"""현황 사진 × RunManager (ADR 0086, 계약 3·6·7절) — 제안서 만들기·v1 표시 정리·묶음 동작(새 버전)·
임시 저장 거절·이어받기·복원·최종 검토 이후 수정·마무리·run 기록. FakeLLM·메모리 저장소만.

사진 파일이 밖으로 나가지 않음: 생성·다시 쓰기·검토 내내 사진 저장소 대역이 파일 읽기를 거부하고,
가짜 LLM 이 받은 프롬프트 전체에 설명 글은 있고 사진 id·경로는 없다."""

from __future__ import annotations

import json

import pytest

from rra.adapters import system
from rra.adapters.logging.file_run_log import check_manifest
from rra.application.services import RunManager
from rra.application.services.run_manager import manifest
from rra.application.usecases.generate_proposal import GenerateProposal
from rra.application.usecases.photos import PhotoProblemError
from rra.application.usecases.review_draft import ReviewDraft
from rra.domain.models import Chunk, Document, ProposalRequest
from rra.domain.models.photo import Photo, PhotoGroup
from rra.domain.models.review import EditRequest, SentenceEdit
from rra.domain.rules.lint import ChoiceSpec, LintRules
from rra.entrypoints.views import diff_payload, draft_payload, version_payload
from rra.entrypoints.views_photos import photos_diff
from tests.fakes import (
    FakeLLM,
    FakePhotoStore,
    FakePromptLibrary,
    FakeRenderer,
    FakeRunLog,
    FakeSlot,
    FakeTaskRunner,
    InMemoryRepository,
    InMemoryRunStore,
    PhotoFileLeak,
)

USER = "local"
KEYS = ["tech_importance", "objective", "method", "task_type", "utilization"]


def js(*texts):
    return json.dumps([{"text": t, "evidence": []} for t in texts], ensure_ascii=False)


ANSWERS = [
    js(
        "선로 배수 불량으로 노반 침하가 반복됨 (사진 1).",
        "사진 1에서 보듯 침하 범위가 넓음.",  # 문장 성분 → 버림
        "전국 120개 구간에서 침하가 생김 (사진 1).",  # 설명·입력에 없는 수치 → 표시를 뗀다
    ),
    js("배수 개선 공법을 개발함 (사진 7)."),  # 없는 번호 → 표시를 지운다
    js("현장 시험으로 효과를 확인함.", "결과를 정리함."),  # 사진 2 표시를 앱이 붙인다
    json.dumps({"choices": ["applied"], "sentences": [{"text": "응용 사유", "evidence": []}]}),
    json.dumps({"choices": ["software"], "sentences": [{"text": "프로그램", "evidence": []}]}),
]


@pytest.fixture
def repo():
    r = InMemoryRepository()
    r.seed(
        [Document(doc_id="alio:1", source="alio", doc_type="internal_report", title="t", body="b")],
        [Chunk(chunk_id="alio:1#0", doc_id="alio:1", ordinal=0, text="배수 불량 사례")],
    )
    return r


def make(repo, *, review=None):
    rules = LintRules(
        sections=KEYS,
        required_sections=KEYS[:3],
        titles={k: k for k in KEYS},
        choices={
            "task_type": ChoiceSpec(options="task_types"),
            "utilization": ChoiceSpec(options="utilization", max=10),
        },
    )
    llm = FakeLLM(list(ANSWERS))
    gen = GenerateProposal(llm, repo, FakePromptLibrary(), rules, KEYS)
    reviewer = (
        ReviewDraft(FakeLLM([review]), FakePromptLibrary(), rules, provider="fake", model="r")
        if review is not None
        else None
    )
    store = FakePhotoStore(forbid_load=True)
    log = FakeRunLog()
    renderer = FakeRenderer()
    mgr = RunManager(
        gen,
        InMemoryRunStore(),
        FakeSlot(),
        log,
        FakeTaskRunner(),
        clock=lambda: "2026-12-15T10:00:00+00:00",
        renderer=renderer,
        reviewer=reviewer,
        photo_store=store,
        new_token=system.new_token,
    )
    return mgr, store, log, llm, renderer


def groups(store):
    a, b = store.put(USER), store.put(USER, width=1500, height=2000)
    c, d, e = store.put(USER), store.put(USER), store.put(USER)
    return [
        PhotoGroup(
            id="pgside01",
            caption="노반 침하 현황",
            photos=[Photo(id=a, label="배수로"), Photo(id=b, label="노반", width=9, height=9)],
        ),
        PhotoGroup(
            id="pgseq001",
            kind="sequence",
            caption="점검 절차",
            section="method",
            photos=[Photo(id=c, label="진입", note="2명"), Photo(id=d), Photo(id=e)],
        ),
    ]


def request(photos):
    return ProposalRequest(
        current_state="선로 배수 불량으로 노반 침하가 반복됨",
        root_cause="배수로 막힘",
        limitation="점검 주기가 길다",
        goal="배수 개선",
        photos=photos,
    )


async def generated(repo, review=None):
    mgr, store, log, llm, renderer = make(repo, review=review)
    req = request(groups(store))
    state = await mgr.wait(USER, (await mgr.submit(USER, req)).run_id)
    return mgr, store, log, llm, renderer, state


async def test_v1_settles_refs_and_keeps_files_inside(repo):
    mgr, store, log, llm, _r, state = await generated(repo)
    assert state.status == "drafted"
    v1 = mgr.store.load_version(USER, state.run_id, 1)
    assert [g.section for g in v1.photos] == ["tech_importance", "method"]  # 비운 항목 → 기본
    assert v1.photos[0].photos[1].width == 1500  # 화면이 보낸 크기가 아니라 저장소 기록
    tech = [s.text for s in v1.section("tech_importance").sentences]
    assert tech == [
        "선로 배수 불량으로 노반 침하가 반복됨 (사진 1).",
        "전국 120개 구간에서 침하가 생김.",
    ]
    assert v1.section("objective").sentences[0].text == "배수 개선 공법을 개발함."
    assert v1.section("method").sentences[-1].text.endswith("(사진 2).")  # 앱이 붙임
    assert state.photo_refs == {
        "unknown": 1,
        "unsupported": 1,
        "dropped": 1,
        "attached": 1,
        "unreferenced": 0,
    }
    assert state.photos == {"groups": 2, "photos": 5}
    # 프롬프트: 사진을 넣는 항목에만 구획(설명·이름표), 사진 id·경로는 어디에도 없다
    tech_prompt, obj_prompt, method_prompt = llm.calls[0], llm.calls[1], llm.calls[2]
    assert "[현황 사진 설명]" in tech_prompt and "노반 침하 현황" in tech_prompt
    assert "(가) 배수로" in tech_prompt and "(사진 1)" in tech_prompt
    assert "[현황 사진 설명]" not in obj_prompt
    assert "점검 절차" in method_prompt and "① 진입 · 2명" in method_prompt
    ids = [p.id for g in v1.photos for p in g.photos]
    for prompt in llm.calls:
        assert not any(i in prompt for i in ids)
        assert "data/photos" not in prompt and "/v1/photos" not in prompt
    assert store.loads == 0  # 파일은 한 번도 읽지 않았다 (forbid_load)
    m = log.records[-1][1]
    check_manifest(m)
    assert m["photos"] == {"groups": 2, "photos": 5} and m["photo_refs"]["dropped"] == 1
    view = draft_payload(await mgr.get_draft(USER, state.run_id))
    assert [g["number"] for g in view["photos"]] == [1, 2]
    assert view["photos"][1]["grid"]["per_row"] == 3


async def test_review_gets_captions_only(repo):
    review = json.dumps({"sentences": []})
    mgr, store, _log, _llm, _r, state = await generated(repo, review=review)
    await mgr.wait(USER, state.run_id)
    sent = mgr.reviewer.llm.calls[0]
    assert "[현황 사진 설명]" in sent and "점검 절차" in sent
    assert not any(p.id in sent for g in request(groups(store)).photos for p in g.photos)
    assert store.loads == 0


async def test_submit_refuses_missing_caption_and_missing_file(repo):
    mgr, store, *_ = make(repo)
    good = groups(store)
    with pytest.raises(PhotoProblemError) as err:
        await mgr.submit(USER, request([good[0].model_copy(update={"caption": ""})]))
    assert err.value.problem.code == "photo_caption" and "사진 1" in err.value.problem.detail
    gone = good[0].model_copy(update={"photos": [Photo(id="f" * 32)]})
    with pytest.raises(PhotoProblemError) as err:
        await mgr.submit(USER, request([gone]))
    assert err.value.problem.code == "photo_missing"
    assert mgr.list_runs(USER) == []  # 제안서를 만들기 전에 거절


async def test_no_photos_flow_is_unchanged(repo):
    mgr, store, log, llm, renderer = make(repo)
    state = await mgr.wait(USER, (await mgr.submit(USER, request([]))).run_id)
    v1 = mgr.store.load_version(USER, state.run_id, 1)
    assert v1.photos == [] and state.photos is None and state.photo_refs is None
    assert all("[현황 사진 설명]" not in p for p in llm.calls)
    m = log.records[-1][1]
    check_manifest(m)
    assert m["photos"] is None and m["photo_placements"] == []


async def test_group_actions_make_versions_and_renumber(repo):
    mgr, store, log, _llm, _r, state = await generated(repo)
    rid = state.run_id
    new = PhotoGroup(
        id="pgadd001",
        caption="배수로 막힘",
        section="tech_importance",
        after=0,
        photos=[Photo(id=store.put(USER))],
    )
    change = await mgr.add_photo_group(USER, rid, new, base_version=1, insert_ref=True)
    v2 = change.version
    assert change.created and v2.version == 2 and v2.note.startswith("사진 추가")
    # 새 묶음은 항목 맨 앞 → 사진 1, 원래 1·2 는 2·3 으로
    tech = [s.text for s in v2.section("tech_importance").sentences]
    assert tech[0] == "선로 배수 불량으로 노반 침하가 반복됨 (사진 2) (사진 1)."
    assert change.ref == {
        "number": 1,
        "inserted": True,
        "sentence_id": "s:tech_importance:0",
        "removed": 0,
    }
    assert v2.section("method").sentences[-1].text.endswith("(사진 3).")
    # 같은 내용으로 바꾸면 새 버전 없음
    same = await mgr.update_photo_group(USER, rid, v2.photos[-1], base_version=2)
    assert not same.created and same.version.version == 2
    # 기준 버전이 다르면 거절
    from rra.application.services.run_manager import VersionConflict

    with pytest.raises(VersionConflict):
        await mgr.delete_photo_group(USER, rid, "pgside01", base_version=1)
    # 삭제 → 표시 정리·재번호
    gone = await mgr.delete_photo_group(USER, rid, "pgside01", base_version=2)
    v3 = gone.version
    assert [g.id for g in v3.photos] == ["pgseq001", "pgadd001"]
    tech = [s.text for s in v3.section("tech_importance").sentences]
    assert tech[0] == "선로 배수 불량으로 노반 침하가 반복됨 (사진 1)."
    assert v3.section("method").sentences[-1].text.endswith("(사진 2).")
    # 표시 빼기
    out = await mgr.photo_ref(USER, rid, "pgseq001", "remove", base_version=3)
    assert out.ref["removed"] == 1 and "(사진 2)" not in out.version.section("method").text
    # 비교·버전 응답
    diff = diff_payload(v2, v3, [])
    assert {
        "number": 2,
        "change": "removed",
        "caption": "노반 침하 현황",
        "change_label": "삭제",
    } in diff["photos_changed"]
    assert version_payload(v3, run_id=rid)["photos"][0]["caption_line"] == "사진 1. 배수로 막힘"
    # 복원 → 그 버전의 묶음으로
    back = await mgr.revert(USER, rid, 1)
    assert [g.id for g in back.photos] == ["pgside01", "pgseq001"]
    assert photos_diff(v2, back)  # 바뀐 묶음이 보인다
    check_manifest(log.records[-1][1])


async def test_unsaved_edits_block_photo_changes(repo):
    mgr, store, *_rest, state = await generated(repo)
    await mgr.save_working(
        USER, state.run_id, {"sections": [{"key": "objective", "text": "새 글"}]}
    )
    with pytest.raises(PhotoProblemError) as err:
        await mgr.delete_photo_group(USER, state.run_id, "pgside01", base_version=1)
    assert err.value.problem.code == "photo_unsaved_edits"
    data = await mgr.run_photos(USER, state.run_id)
    assert data["editable"] is False


async def test_text_edit_carries_photos_and_position(repo):
    mgr, store, *_rest, state = await generated(repo)
    rid = state.run_id
    moved = (await mgr.run_photos(USER, rid))["groups"][1].model_copy(update={"after": 2})
    v2 = (await mgr.update_photo_group(USER, rid, moved, base_version=1)).version
    assert v2.photos[1].after == 2
    edits = EditRequest(
        base_version=2,
        sentences=[SentenceEdit(sentence_id="s:method:0", action="delete")],
    )
    v3 = await mgr.apply_edits(USER, rid, edits)
    assert [g.id for g in v3.photos] == ["pgside01", "pgseq001"]
    assert v3.photos[1].after == 1  # 앞 문장이 지워져 "결과를 정리함." 뒤 = 1


async def test_stale_edits_count_photo_changes(repo):
    mgr, store, *_rest, state = await generated(repo)
    rid = state.run_id
    st = await mgr.status(USER, rid)
    st.final_reviewed_version = 1
    mgr.store.save_state(st)
    group = mgr.store.load_version(USER, rid, 1).photos[0]
    await mgr.update_photo_group(
        USER, rid, group.model_copy(update={"caption": "노반 침하 현황 (우기)"}), base_version=1
    )
    assert (await mgr.status(USER, rid)).stale_edits == 1


async def test_finalize_passes_files_to_renderer_only(repo):
    mgr, store, log, _llm, renderer, state = await generated(repo)
    rid = state.run_id
    with pytest.raises(PhotoFileLeak):  # 렌더 전까지는 파일 읽기를 막아 둔 상태
        store.load(USER, rid, mgr.store.load_version(USER, rid, 1).photos[0].photos[0].id)
    store.forbid_load = False
    st = await mgr.status(USER, rid)
    st.status, st.review_skipped = "final_reviewed", True
    st.final_reviews = 1
    mgr.store.save_state(st)
    result = await mgr.finalize(USER, rid)
    assert result.state.status == "finalized"
    numbers = [n for n, _ids, _sizes in renderer.calls[-1]["photos"]]
    assert numbers == [1, 2]
    assert all(all(size > 0 for size in sizes) for _n, _i, sizes in renderer.calls[-1]["photos"])
    assert [p["number"] for p in result.state.photo_placements] == [1, 2]
    m = manifest(result.state, None)
    check_manifest(m)
    assert m["photo_placements"][1]["kind"] == "sequence"


async def test_rewrite_prompt_gets_only_that_sections_captions(repo):
    mgr, store, _log, llm, _r, state = await generated(repo)
    mgr.generate.llm.responses = [js("배수 상태를 현장에서 확인함.")]
    view = await mgr.rewrite_section(USER, state.run_id, "method")
    prompt = mgr.generate.llm.calls[-1]
    assert "점검 절차" in prompt and "노반 침하 현황" not in prompt  # 그 항목 묶음만
    assert "(사진 2)" in prompt  # 번호는 버전 기준
    assert view.candidate.sentences
    assert store.loads == 0


async def test_a_taken_group_number_is_replaced_by_a_fresh_one(repo):
    """번호는 pg + 16진수 8자 — 저장된 묶음의 번호 꼴이라 자릿수가 바뀌면 안 된다."""
    mgr, store, _log, _llm, _r, state = await generated(repo)
    asked = []
    mgr._new_token = lambda size: asked.append(size) or "ab" * size
    new = PhotoGroup(
        id="pgside01", caption="다른 사진", section="method", photos=[Photo(id=store.put(USER))]
    )
    change = await mgr.add_photo_group(USER, state.run_id, new, base_version=1, insert_ref=False)
    assert asked == [4] and "pgabababab" in [g.id for g in change.version.photos]
