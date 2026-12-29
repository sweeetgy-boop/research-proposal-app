"""RunManager — 재개·단계 기록·동시성·manifest. FakeLLM·InMemory 저장소만 (모델·파일 없음)."""

import asyncio
import json

import pytest

from rra.adapters import system
from rra.application.ports import RunBusy, RunNotFound
from rra.application.services import QueueFull, RunManager, RunNotResumable
from rra.application.usecases.generate_proposal import GenerateProposal
from rra.domain.models import Chunk
from rra.domain.models.run import plan_steps
from rra.domain.rules.lint import LintRules
from tests.fakes import (
    FakeLLM,
    FakePromptLibrary,
    FakeRunLog,
    FakeSlot,
    FakeTaskRunner,
    InMemoryRepository,
    InMemoryRunStore,
)

KEYS = ["background", "problem", "prior_work", "objective"]
USER = "local"


def sentence(text, ev=()):
    return json.dumps([{"text": text, "evidence": list(ev)}], ensure_ascii=False)


ANSWERS = [
    sentence("배경 문장"),
    sentence("문제 문장"),
    sentence("선행연구 문장", ["alio:1#0"]),
    sentence("목표 문장"),
]


@pytest.fixture
def repo(docs, chunks):
    r = InMemoryRepository()
    r.seed(docs, chunks)
    return r


def build(repo, llm, *, store=None, slot=None, log=None, required=None, **kw):
    rules = LintRules(required_sections=required or KEYS, evidence_required=["prior_work"])
    gen = GenerateProposal(llm, repo, FakePromptLibrary(), rules, KEYS)
    store = store or InMemoryRunStore()
    return RunManager(
        gen,
        store,
        slot or FakeSlot(),
        log or FakeRunLog(),
        FakeTaskRunner(),
        model="local-14b",
        clock=lambda: "2026-01-01T00:00:00+00:00",
        new_token=system.new_token,
        **kw,
    ), store


async def run_to_end(mgr, req):
    state = await mgr.submit(USER, req)
    return await mgr.wait(USER, state.run_id)


async def test_happy_path_records_every_step(repo, req):
    mgr, store = build(repo, FakeLLM(ANSWERS))
    seen = []
    state = await mgr.submit(USER, req, on_step=lambda st, step: seen.append(step.name))
    assert state.status == "queued"
    final = await mgr.wait(USER, state.run_id)

    assert final.status == "drafted" and final.progress == (7, 7)  # + draft_review(건너뜀)
    assert seen == ["retrieve", *(f"section:{k}" for k in KEYS), "finalize"]
    prior = final.step("section:prior_work")
    assert (prior.sentences, prior.evidence, len(prior.prompt_hash)) == (1, ["alio:1#0"], 16)
    assert store.drafts[(USER, state.run_id)].section("prior_work").sentences[0].evidence == [
        "alio:1#0"
    ]
    assert not store.claimed  # 끝나면 락을 푼다


async def test_failure_mid_run_then_resume_only_redoes_missing_sections(repo, req):
    llm = FakeLLM(list(ANSWERS), fail_at={2})  # 세 번째 섹션(prior_work)에서 LLM 실패
    mgr, store = build(repo, llm)
    interrupted = await run_to_end(mgr, req)

    assert interrupted.status == "interrupted"
    assert interrupted.step("section:prior_work").status == "error"
    assert interrupted.step("section:prior_work").error == "TimeoutError"  # 메시지는 남기지 않음
    assert set(store.sections[(USER, interrupted.run_id)]) == {"background", "problem"}

    calls_before = len(llm.calls)
    searches_before = len(repo.calls)
    await mgr.resume(USER, interrupted.run_id)
    done = await mgr.wait(USER, interrupted.run_id)

    assert done.status == "drafted"
    assert len(llm.calls) - calls_before == 2  # prior_work·objective 만 다시 호출
    assert len(repo.calls) == searches_before  # 검색은 다시 하지 않는다 (스냅샷 재사용)
    draft = store.drafts[(USER, done.run_id)]
    assert [s.key for s in draft.sections] == KEYS
    assert draft.section("background").sentences[0].text == "배경 문장"


async def test_resumed_draft_equals_uninterrupted_draft(repo, req):
    whole, whole_store = build(repo, FakeLLM(list(ANSWERS)))
    a = await run_to_end(whole, req)
    broken, broken_store = build(repo, FakeLLM(list(ANSWERS), fail_at={1}))
    b = await run_to_end(broken, req)
    await broken.resume(USER, b.run_id)
    await broken.wait(USER, b.run_id)
    da = whole_store.drafts[(USER, a.run_id)]
    db = broken_store.drafts[(USER, b.run_id)]
    assert [s.model_dump() for s in da.sections] == [s.model_dump() for s in db.sections]
    assert da.retrieved_ids == db.retrieved_ids


async def test_resume_keeps_the_original_evidence_set_even_if_db_changed(repo, req, docs):
    llm = FakeLLM(
        [
            sentence("배경"),
            sentence("문제"),
            sentence("새 문서 인용", ["new:1#0"]),
            sentence("새 문서 인용", ["new:1#0"]),  # 전부 폐기 → 교정 재요청도 같은 답
            sentence("목표"),
        ],
        fail_at={2},
    )
    mgr, store = build(repo, llm)
    st = await run_to_end(mgr, req)
    # 중단 사이에 ingest 가 새 문서를 넣었다
    repo.seed([], [Chunk(chunk_id="new:1#0", doc_id="new:1", ordinal=0, text="새 자료")])
    await mgr.resume(USER, st.run_id)
    done = await mgr.wait(USER, st.run_id)
    # 스냅샷에 없던 id 는 인용할 수 없다 → 근거 필수 섹션이 빈칸. 빈 초안 금지(ADR 0027)로 run 은
    # drafted 로 남고 실패 섹션 목록(dropped)·경고로 알린다
    assert done.status == "drafted"
    assert {p["code"] for p in done.problems} == {"generation_failed"}
    assert [(f.key, f.reason) for f in done.failed_sections] == [("prior_work", "dropped")]
    assert done.step("section:prior_work").dropped == 1


async def test_lint_failure_is_a_state_not_an_exception(repo, req):
    answers = [
        sentence("배경"),
        "자유 텍스트",
        "재요청도 자유 텍스트",
        sentence("x"),  # prior_work: 근거 없음 → 폐기 → 교정 재요청
        sentence("x2"),  # 재요청도 근거 없음 → 폐기 (실패 섹션 dropped)
        sentence("y"),
    ]
    mgr, _ = build(repo, FakeLLM(answers))
    final = await run_to_end(mgr, req)
    assert final.status == "drafted"  # 빈 초안 금지(ADR 0027): 한 섹션 실패는 경고 + 실패 목록
    assert {"section": "problem", "code": "generation_failed", "severity": "warning"}.items() <= (
        final.problems[0].items()
    )
    # prior_work 는 근거 없는 문장("x")이 전부 폐기된 것 — 함께 실패 목록에 남는다
    assert [(f.key, f.reason) for f in final.failed_sections] == [
        ("problem", "json"),
        ("prior_work", "dropped"),
    ]
    assert (
        final.step("section:problem").retries == 1 and final.step("section:background").retries == 0
    )


async def test_manifest_has_no_raw_text(repo, req):
    log = FakeRunLog()
    mgr, _ = build(repo, FakeLLM(list(ANSWERS), fail_at={3}), log=log)
    st = await run_to_end(mgr, req)
    last = log.records[-1][1]
    dumped = json.dumps(last, ensure_ascii=False)
    for secret in ("궤도", "센서", "배경 문장", "선행연구 문장", "127.0.0.1", "응답 없음"):
        assert secret not in dumped
    assert last["run_id"] == st.run_id and last["status"] == "interrupted"
    assert last["query_hash"] and "alio:1#0" in last["retrieved"]
    assert last["model"] == "local-14b"
    assert {s["name"]: s["error"] for s in last["steps"]}["section:objective"] == "TimeoutError"


async def test_concurrent_submits_run_one_at_a_time(repo, req):
    slot = FakeSlot()
    mgr, _ = build(repo, FakeLLM(ANSWERS * 2), slot=slot)
    a = await mgr.submit(USER, req)
    b = await mgr.submit(USER, req)
    ra, rb = await asyncio.gather(mgr.wait(USER, a.run_id), mgr.wait(USER, b.run_id))
    assert ra.status == rb.status == "drafted"
    assert slot.max_active == 1


async def test_queue_limit(repo, req):
    mgr, _ = build(repo, FakeLLM(ANSWERS * 3), max_queued=2)
    await mgr.submit(USER, req)
    await mgr.submit(USER, req)
    with pytest.raises(QueueFull):
        await mgr.submit(USER, req)


async def test_dead_process_is_reported_as_interrupted_and_resumable(repo, req):
    store = InMemoryRunStore()
    mgr, _ = build(repo, FakeLLM(list(ANSWERS)), store=store)
    # 다른 프로세스가 running 으로 남기고 죽은 상황: 상태는 running, 락은 없음
    st = store.create(USER, req, ["retrieve", *(f"section:{k}" for k in KEYS), "finalize"], "t")
    st.status = "running"
    store.save_state(st)

    assert (await mgr.status(USER, st.run_id)).status == "interrupted"
    await mgr.resume(USER, st.run_id)
    assert (await mgr.wait(USER, st.run_id)).status == "drafted"


async def test_live_run_elsewhere_is_not_resumable(repo, req):
    store = InMemoryRunStore()
    mgr, _ = build(repo, FakeLLM(list(ANSWERS)), store=store)
    st = store.create(USER, req, plan_steps(KEYS), "t")
    st.status = "interrupted"
    store.save_state(st)
    store.claim(USER, st.run_id)  # 다른 프로세스가 막 이어서 돌리기 시작함
    with pytest.raises(RunBusy):
        await mgr.resume(USER, st.run_id)


async def test_finished_run_is_not_resumable(repo, req):
    mgr, _ = build(repo, FakeLLM(list(ANSWERS)))
    st = await run_to_end(mgr, req)
    with pytest.raises(RunNotResumable):
        await mgr.resume(USER, st.run_id)


async def test_users_are_isolated_and_bad_ids_rejected(repo, req):
    mgr, _ = build(repo, FakeLLM(list(ANSWERS)))
    st = await run_to_end(mgr, req)
    with pytest.raises(RunNotFound):
        await mgr.status("other", st.run_id)
    with pytest.raises(RunNotFound):
        await mgr.get_draft(USER, "../local/" + st.run_id)


async def test_partial_draft_and_citations(repo, req):
    mgr, _ = build(repo, FakeLLM(list(ANSWERS), fail_at={3}))
    st = await run_to_end(mgr, req)
    view = await mgr.get_draft(USER, st.run_id)
    assert [s.key for s in view.sections] == ["background", "problem", "prior_work"]
    assert [(c.id, c.doc_id, c.title) for c in view.citations] == [
        ("alio:1#0", "alio:1", "궤도 상태 자동 감지 연구")
    ]


async def test_cancel_marks_interrupted_and_releases_lock(repo, req):
    class SlowLLM(FakeLLM):
        async def complete(self, prompt, **kw):
            await asyncio.sleep(3600)

    mgr, store = build(repo, SlowLLM())
    st = await mgr.submit(USER, req)
    await asyncio.sleep(0.01)
    assert mgr.cancel(USER, st.run_id)
    assert mgr.runner.cancelled == [st.run_id]
    with pytest.raises(asyncio.CancelledError):
        await mgr.wait(USER, st.run_id)
    final = store.load_state(USER, st.run_id)
    assert final.status == "interrupted" and not store.claimed
    assert final.step("section:background").error == "CancelledError"


async def test_parse_status_and_raw_length_are_recorded_per_section(repo, req, caplog):
    import logging

    bad = [
        "```python\n[]\n```",
        '```\n[{"text": "선행", "evidence": ["alio:1#0"]',
        '{"text": "목표"}',
    ]
    answers = [sentence("배경")]
    for b in bad:  # 형식 오류는 1회 재요청되므로 같은 오류를 두 번 준다
        answers += [b, b]
    log = FakeRunLog()
    mgr, _ = build(repo, FakeLLM(answers), log=log)
    with caplog.at_level(logging.WARNING, logger="rra.runs"):
        final = await run_to_end(mgr, req)
    got = {s.name: (s.parse, s.raw_chars) for s in final.steps if s.name.startswith("section:")}
    assert got == {
        "section:background": ("ok", len(answers[0])),
        "section:problem": ("fence", len(bad[0])),
        "section:prior_work": ("json", len(bad[1])),
        "section:objective": ("schema", len(bad[2])),
    }
    steps = {s["name"]: s for s in log.records[-1][1]["steps"]}
    assert steps["section:prior_work"]["parse"] == "json"
    assert steps["section:prior_work"]["raw_chars"] == len(bad[1])
    assert (
        steps["section:prior_work"]["retries"] == 1 and steps["section:background"]["retries"] == 0
    )
    assert "선행" not in json.dumps(log.records[-1][1], ensure_ascii=False)  # 원문은 없음
    assert "reason=fence" in caplog.text and "선행" not in caplog.text
    assert final.step("retrieve").parse is None  # section 이 아닌 step 에는 없다


# ── 양식 개정: 확정·예전 run ─────────────────────────────────
from rra.application.services import ConfirmRejected  # noqa: E402
from rra.domain.rules.lint import ChoiceSpec  # noqa: E402

CHOICE_KEYS = ["task_type", "utilization"]


def build_form(repo, llm, store=None):
    rules = LintRules(
        template="v2",
        required_sections=CHOICE_KEYS,
        choices={
            "task_type": ChoiceSpec(options="task_types"),
            "utilization": ChoiceSpec(options="utilization", max=10),
        },
    )
    gen = GenerateProposal(llm, repo, FakePromptLibrary(), rules, CHOICE_KEYS)
    store = store or InMemoryRunStore()
    mgr = RunManager(
        gen,
        store,
        FakeSlot(),
        FakeRunLog(),
        FakeTaskRunner(),
        clock=lambda: "t",
        new_token=system.new_token,
    )
    return mgr, store


def choice(ids, text="사유"):
    return json.dumps({"choices": ids, "sentences": [{"text": text, "evidence": []}]})


async def test_confirm_validates_against_options_and_counts(repo, req):
    mgr, store = build_form(repo, FakeLLM([choice(["applied"]), choice(["software"])]))
    final = await run_to_end(mgr, req)
    assert final.status == "drafted" and final.template == "v2"

    view = await mgr.get_draft(USER, final.run_id)
    assert view.sections[0].choices == ["applied"] and view.confirmation is None
    assert list(view.choice_options["task_type"]) == ["basic", "applied", "development"]

    with pytest.raises(ConfirmRejected):
        await mgr.confirm(USER, final.run_id, {"task_type": ["basic", "applied"]})  # 단일
    with pytest.raises(ConfirmRejected):
        await mgr.confirm(USER, final.run_id, {"utilization": ["evil"]})
    with pytest.raises(ConfirmRejected):
        await mgr.confirm(USER, final.run_id, {"title": ["x"]})  # 선택형 아님
    with pytest.raises(ConfirmRejected):
        await mgr.confirm(USER, final.run_id, {})

    await mgr.confirm(USER, final.run_id, {"task_type": ["basic"]})
    conf = await mgr.confirm(USER, final.run_id, {"utilization": ["manual", "software"]})
    assert conf.choices == {"task_type": ["basic"], "utilization": ["manual", "software"]}
    view = await mgr.get_draft(USER, final.run_id)
    assert view.confirmation.choices["task_type"] == ["basic"]  # 제안(applied)과 따로 보관


async def test_confirm_needs_a_finished_run(repo, req):
    mgr, store = build_form(repo, FakeLLM())
    st = store.create(USER, req, plan_steps(CHOICE_KEYS), "t")
    st.template = "v2"
    store.save_state(st)
    with pytest.raises(ConfirmRejected):
        await mgr.confirm(USER, st.run_id, {"task_type": ["basic"]})


async def test_manifest_records_template_and_confirmed_keys_only(repo, req):
    log = FakeRunLog()
    mgr, store = build_form(repo, FakeLLM([choice(["applied"]), choice(["software"])]))
    mgr.run_log = log
    final = await run_to_end(mgr, req)
    await mgr.confirm(USER, final.run_id, {"task_type": ["development"]})
    last = log.records[-1][1]
    assert last["template"] == "v2" and last["confirmed"] == ["task_type"]
    assert "development" not in json.dumps(last)
    assert req.goal not in json.dumps(log.records, ensure_ascii=False)


async def test_legacy_run_is_readable_but_not_resumable_or_confirmable(repo, req):
    """양식 개정 전 run: template 없음, 예전 섹션 키로 저장됨."""
    from rra.domain.models import Section, Sentence

    mgr, store = build_form(repo, FakeLLM())
    old_keys = ["background", "prior_work", "expected"]
    st = store.create(USER, req, plan_steps(old_keys), "t")
    st.status = "interrupted"
    store.save_state(st)
    for k in old_keys[:2]:
        store.save_section(USER, st.run_id, Section(key=k, sentences=[Sentence(text=k)]))

    view = await mgr.get_draft(USER, st.run_id)
    assert view.legacy and [s.key for s in view.sections] == ["background", "prior_work"]
    assert view.choice_options == {}
    with pytest.raises(RunNotResumable, match="--reuse-input"):
        await mgr.resume(USER, st.run_id)
    with pytest.raises(ConfirmRejected):
        await mgr.confirm(USER, st.run_id, {"task_type": ["basic"]})

    # 예전 입력으로 새 run 을 만든다
    old_req = await mgr.load_request(USER, st.run_id)
    mgr.generate.llm = FakeLLM([choice(["applied"]), choice(["software"])])
    fresh = await run_to_end(mgr, old_req)
    assert fresh.status == "drafted" and fresh.run_id != st.run_id
    assert not mgr.is_legacy(fresh)


async def test_warnings_alone_leave_the_run_done(repo, req):
    rules = LintRules(
        sections=["policy_importance", "title"],
        required_sections=["title"],
        requires_input={"policy_importance": ["policy_basis"]},
    )
    llm = FakeLLM([sentence("제목")])
    gen = GenerateProposal(llm, repo, FakePromptLibrary(), rules, rules.order)
    mgr = RunManager(
        gen,
        InMemoryRunStore(),
        FakeSlot(),
        FakeRunLog(),
        FakeTaskRunner(),
        clock=lambda: "t",
        new_token=system.new_token,
    )
    final = await run_to_end(mgr, req)
    assert final.status == "drafted"
    assert final.step("section:policy_importance").parse == "skipped"
    assert final.problems[0]["severity"] == "warning"
    assert len(llm.calls) == 1


async def test_run_log_is_recorded_at_start_each_section_and_end(repo, req):
    """보안 I: 생성 시작(queued)·섹션 완료마다·종료(done) 시점에 manifest 를 남긴다."""
    log = FakeRunLog()
    mgr, _ = build(repo, FakeLLM(ANSWERS), log=log)
    st = await run_to_end(mgr, req)
    statuses = [m["status"] for _, m in log.records]
    assert statuses[0] == "queued" and statuses[-1] == "drafted"
    assert all(rid == st.run_id for rid, _ in log.records)
    # retrieve + 섹션 N + finalize 마다 한 번씩 (running 상태) 기록된다
    assert statuses.count("running") >= len(KEYS) + 1
    done_steps = [[s["name"] for s in m["steps"] if s["status"] == "done"] for _, m in log.records]
    assert done_steps[-1] == ["retrieve", *(f"section:{k}" for k in KEYS), "finalize"]
    from rra.adapters.logging import check_manifest

    for _, m in log.records:
        check_manifest(m)  # 파일 어댑터의 허용목록을 전부 통과한다


# ── 빈 초안 금지 (ADR 0027) ─────────────────────────────────
async def test_partial_failure_keeps_the_run_drafted_with_failed_sections(repo, req):
    """한 섹션의 로컬 작성이 두 번 다 깨져도 성공한 섹션은 초안으로 남고(drafted), 실패 섹션은
    빈칸 + 목록·사유. missing 오류는 generation_failed 경고로 바뀐다. manifest 에도 키·사유만."""
    broken = '```\n[{"text": "문제", "evidence": []'  # 잘린 JSON — 재요청도 같은 응답
    answers = [sentence("배경"), broken, broken, sentence("선행", ["alio:1#0"]), sentence("목표")]
    log = FakeRunLog()
    mgr, store = build(repo, FakeLLM(answers), log=log)
    final = await run_to_end(mgr, req)
    assert final.status == "drafted"
    assert [(f.key, f.reason) for f in final.failed_sections] == [("problem", "json")]
    codes = {(p["section"], p["code"], p["severity"]) for p in final.problems}
    assert ("problem", "generation_failed", "warning") in codes
    assert not any(p["severity"] == "error" for p in final.problems)
    assert store.load_version(USER, final.run_id, 1) is not None  # v1 저장 → 검토·편집 가능
    view = await mgr.get_draft(USER, final.run_id)
    assert [s.key for s in view.sections if not s.sentences] == ["problem"]
    manifest = log.records[-1][1]
    assert manifest["failed_sections"] == [{"key": "problem", "reason": "json"}]
    assert manifest["status"] == "drafted"
    check = await mgr.render_check(USER, final.run_id)
    assert any("생성 실패 섹션 1개" in n for n in check.notes)
    assert any(p.code == "generation_failed" for p in check.unresolved)


async def test_every_section_failing_is_still_invalid(repo, req):
    broken = "```python\n[]\n```"
    mgr, _ = build(repo, FakeLLM([broken] * 8))
    final = await run_to_end(mgr, req)
    assert final.status == "invalid"
    assert {f.key for f in final.failed_sections} == set(KEYS)


async def test_empty_required_section_counts_as_failed_and_rewrite_clears_it(repo, req):
    # 필수 섹션의 빈 목록은 교정 재요청 1회(EMPTY_HINT) → 그래도 비면 실패 섹션(empty)
    answers = [sentence("배경"), "[]", "[]", sentence("선행", ["alio:1#0"]), sentence("목표")]
    mgr, store = build(repo, FakeLLM(answers))
    final = await run_to_end(mgr, req)
    assert final.status == "drafted"
    assert [(f.key, f.reason) for f in final.failed_sections] == [("problem", "empty")]
    assert final.step("section:problem").retries == 1
    assert "sentences 가 비어 있었음" in mgr.generate.llm.calls[2]
    # U3 다시 쓰기로 채우면 실패 목록에서 빠지고 경고도 사라진다
    mgr.generate.llm.responses.append(sentence("문제 다시 씀"))
    await mgr.rewrite_section(USER, final.run_id, "problem")
    version = await mgr.apply_rewrite(USER, final.run_id, "problem")
    state = await mgr.status(USER, final.run_id)
    assert version.version == 2 and state.failed_sections == []
    assert not any(p["code"] == "generation_failed" for p in state.problems)


# ── 실용화 계획은 제안값으로 채우지 않는다 (ADR 0123) ──────────
async def test_finalize_never_fills_utilization_from_the_proposal(repo, req):
    from rra.domain.rules.utilization import UNCHECKED_NOTICE
    from tests.fakes import FakeRenderer

    mgr, store = build_form(repo, FakeLLM([choice(["applied"]), choice(["software"])]))
    mgr.renderer = FakeRenderer()
    rid = (await run_to_end(mgr, req)).run_id
    check = await mgr.render_check(USER, rid)
    assert check.unchecked == UNCHECKED_NOTICE and check.notes.count(UNCHECKED_NOTICE) == 1
    done = await mgr.finalize(USER, rid)  # 막지 않는다
    assert done.state.status == "finalized"
    assert done.confirmation.choices == {"task_type": ["applied"]}  # 과제유형은 종전 그대로
    assert done.check.unchecked and store.load_confirmation(USER, rid) == done.confirmation


async def test_already_confirmed_utilization_is_kept_and_can_be_cleared(repo, req):
    from tests.fakes import FakeRenderer

    mgr, store = build_form(repo, FakeLLM([choice(["applied"]), choice(["software"])]))
    mgr.renderer = FakeRenderer()
    rid = (await run_to_end(mgr, req)).run_id
    old = {"task_type": ["applied"], "utilization": ["software", "commercialization"]}
    await mgr.confirm(USER, rid, old)
    done = await mgr.finalize(USER, rid)
    assert done.confirmation.choices == old and done.check.unchecked == ""
    again = await mgr.finalize(USER, rid)  # 다시 내려받아도 그대로
    assert again.confirmation.choices == old
    await mgr.reopen(USER, rid)
    cleared = await mgr.confirm(USER, rid, {"utilization": []})
    assert cleared.choices == {"task_type": ["applied"]}
    with pytest.raises(ConfirmRejected):
        await mgr.confirm(USER, rid, {"task_type": []})  # 다른 칸은 비울 수 없다


async def test_add_confirmed_only_adds(repo, req):
    mgr, store = build_form(repo, FakeLLM([choice(["applied"]), choice(["software"])]))
    rid = (await run_to_end(mgr, req)).run_id
    await mgr.confirm(USER, rid, {"utilization": ["commercialization", "software"]})
    assert await mgr.add_confirmed(USER, rid, "utilization", ["software", "regulation"]) == [
        "regulation"
    ]
    saved = store.load_confirmation(USER, rid)
    assert saved.choices["utilization"] == ["regulation", "software", "commercialization"]
    assert await mgr.add_confirmed(USER, rid, "utilization", ["software"]) == []
    assert store.load_confirmation(USER, rid) == saved  # 더할 것이 없으면 저장하지 않는다


async def test_stored_commercialization_proposal_is_hidden_everywhere(repo, req):
    """이 규칙 이전의 초안에는 AI 가 고른 "차"가 들어 있다 — 점검·초안 화면·검토에서 모두 뺀다."""
    from rra.application.usecases.review_draft import ReviewDraft
    from rra.entrypoints.views import _choices

    mgr, store = build_form(repo, FakeLLM([choice(["applied"]), choice(["software"])]))
    rid = (await run_to_end(mgr, req)).run_id
    version = store.load_version(USER, rid, 1)
    old = [
        s.model_copy(update={"choices": ["software", "commercialization"]})
        if s.key == "utilization"
        else s
        for s in version.sections
    ]
    store.save_version(USER, rid, version.model_copy(update={"sections": old}))
    for sec in old:
        store.save_section(USER, rid, sec)
    check = await mgr.submit_check(USER, rid)
    (item,) = [i for i in check.items if i.key == "choices_confirmed"]
    rows = {r["key"]: r for r in item.extra["choices"]}
    assert rows["utilization"]["proposed"] == ["software"]
    assert "commercialization" in {o["id"] for o in rows["utilization"]["options"]}
    assert (rows["utilization"]["min"], rows["task_type"]["min"]) == (0, 1)
    view = await mgr.get_draft(USER, rid)
    sec = next(s for s in view.sections if s.key == "utilization")
    assert sec.choices == ["software", "commercialization"]  # 저장된 초안은 고치지 않는다
    assert [c["id"] for c in _choices(sec, view)["proposed"]] == ["software"]
    reviewer = ReviewDraft(FakeLLM([]), FakePromptLibrary(), mgr.generate.rules)
    assert reviewer._choices_view(None, view.sections)["utilization"]["proposed"] == ["software"]


async def test_optional_choice_is_not_counted_as_unconfirmed(repo, req):
    """비워 둔 실용화 계획은 점검의 미확정이 아니다 — 알림은 마무리 화면에서 한 번만."""
    from tests.fakes import FakeRenderer

    mgr, _ = build_form(repo, FakeLLM([choice(["applied"]), choice(["software"])]))
    mgr.renderer = FakeRenderer()
    rid = (await run_to_end(mgr, req)).run_id

    async def item():
        items = (await mgr.submit_check(USER, rid)).items
        return next(i for i in items if i.key == "choices_confirmed")

    before = await item()
    assert (before.ok, before.count, before.extra["unconfirmed"]) == (False, 1, ["task_type"])
    await mgr.finalize(USER, rid)
    after = await item()
    assert (after.ok, after.count, after.detail) == (True, 0, "확정됨")
    assert after.extra["unconfirmed"] == [] and after.target is None


async def test_nothing_to_confirm_is_an_empty_confirmation(repo, req):
    """비워 둘 수 있는 선택형뿐인 양식 — 하나도 체크하지 않아도 마무리된다."""
    from tests.fakes import FakeRenderer

    keys = ["utilization"]
    rules = LintRules(
        template="v2",
        required_sections=keys,
        choices={"utilization": ChoiceSpec(options="utilization", max=10)},
    )
    gen = GenerateProposal(FakeLLM([choice(["software"])]), repo, FakePromptLibrary(), rules, keys)
    store = InMemoryRunStore()
    mgr = RunManager(
        gen,
        store,
        FakeSlot(),
        FakeRunLog(),
        FakeTaskRunner(),
        clock=lambda: "t",
        new_token=system.new_token,
    )
    mgr.renderer = FakeRenderer()
    rid = (await run_to_end(mgr, req)).run_id
    done = await mgr.finalize(USER, rid)
    assert done.state.status == "finalized" and done.confirmation.choices == {}


async def test_confirm_messages_have_no_internal_names(repo, req):
    mgr, _ = build_form(repo, FakeLLM([choice(["applied"]), choice(["software"])]))
    rid = (await run_to_end(mgr, req)).run_id
    for bad in (
        {"task_type": ["basic", "applied"]},
        {"task_type": ["evil"]},
        {"utilization": ["evil"]},
        {"strategy_alignment": ["x"]},
        {"title": ["x"]},
    ):
        with pytest.raises(ConfirmRejected) as err:
            await mgr.confirm(USER, rid, bad)
        text = str(err.value)
        for name in ("task_type", "utilization", "strategy", "title", "evil"):
            assert name not in text, text
    with pytest.raises(ConfirmRejected, match="'과제유형': 1~1개"):
        await mgr.confirm(USER, rid, {"task_type": []})


async def test_review_prompt_hides_a_stored_commercialization_proposal(repo, req):
    from rra.application.usecases.review_draft import ReviewContext, ReviewDraft

    mgr, store = build_form(repo, FakeLLM([choice(["applied"]), choice(["software"])]))
    rid = (await run_to_end(mgr, req)).run_id
    sections = [
        s.model_copy(update={"choices": ["software", "commercialization"]})
        if s.key == "utilization"
        else s
        for s in store.load_version(USER, rid, 1).sections
    ]
    reviewer = ReviewDraft(FakeLLM([]), FakePromptLibrary(), mgr.generate.rules)
    ctx = ReviewContext(
        run_id=rid,
        round_no=1,
        version=store.load_version(USER, rid, 1),
        snapshot=store.load_snapshot(USER, rid),
        request=req,
    )
    (sent,) = reviewer.build_inputs(ctx, sections, set(), set())
    assert "software" in sent.prompt and "commercialization" not in sent.prompt
