"""연구보고서 만들기의 서비스 (ADR 0137) — 진짜 파일 저장소, 가짜 AI, 지어낸 자료."""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import threading
import time
from datetime import date

import pytest

from rra.adapters.fake.final_report import FAIL_MARK, FakeReportLLM
from rra.adapters.final_report.source_store import FileSourceStore
from rra.adapters.runs import AsyncioTaskRunner, FileRunStore
from rra.application.ports import DocNotFound
from rra.application.services import final_report_desk as desk_module
from rra.application.services.final_report_desk import (
    FinalReportDesk,
    ReportBusy,
    ReportRejected,
    open_doc,
)
from rra.application.services.project_manager import DocConflict, ProjectManager
from rra.application.services.run_titles import StoredRuns
from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.compare_report import CompareReport
from rra.application.usecases.compose_report import ComposeReport
from rra.application.usecases.plan_report import PlanReport
from rra.composition import load_settings, projects_config
from rra.config_loader import feature_config
from rra.domain.models.final_report_settings import FinalReportSettings
from rra.domain.models.final_report_work import Missing
from rra.domain.models.source_doc import (
    Aside,
    SourceBlock,
    SourceDoc,
    SourceImage,
    SourceRead,
    SourceResult,
)
from rra.domain.rules import report_layout, report_status
from rra.domain.rules.report_notices import NUMBER_LEFT
from tests.fakes_final_report import FakeFinalReportRenderer
from tests.tools.report_docs import doc, table

ME = "u1"
CFG = feature_config(load_settings(), "final_report", FinalReportSettings)
A = doc(
    "1. 배수로",
    "1.1 해마다의 건수",
    "셋째 해의 막힘 건수는 52건이다.",
    "막힘은 비 온 뒤에 늘었다.",
    "2. 난간",
    "난간은 바닷바람이 닿는 곳에서 먼저 상했다.",
    title="첫째 자료",
)
B = doc(
    "1. 배수로",
    "1.1 해마다의 건수",
    "셋째 해의 막힘 건수는 56건이다.",
    "2. 조명",
    "조명은 켜 둔 시간이 길수록 빨리 어두워졌다.",
    title="둘째 자료",
)


class Reader:
    """읽어 둔 것을 돌려준다 — 파일의 글이 곧 열쇠."""

    def __init__(self, docs):
        self.docs = docs

    async def __call__(self, files):
        await asyncio.sleep(0)
        out = []
        for f in files:
            found = self.docs.get(f.data)
            if found is None:
                out.append(SourceResult(name=f.name, code="scanned", message="글자가 없습니다."))
            else:
                out.append(SourceResult(name=f.name, read=SourceRead(doc=found)))
        return out


class Env:
    def __init__(self, tmp_path, compare: bool = False, **writing):
        self.compare = compare
        self.root = tmp_path / "runs"
        self.cfg = CFG.model_copy(update={"writing": CFG.writing.model_copy(update=writing)})
        self.llm = FakeReportLLM()
        self.docs = {b"a": A, b"b": B}
        self.restart()
        self.pid = self.projects.create_project(ME, "지어낸 과제").id

    def restart(self) -> None:
        """앱을 다시 켠 것 — 같은 폴더, 새 실행기."""
        store = FileRunStore(self.root)
        tokens = iter(f"{i:012d}" for i in range(getattr(self, "used", 0) + 1, 10_000))
        self.used = getattr(self, "used", 0) + 1000
        self.projects = ProjectManager(
            store,
            StoredRuns(store),
            settings=projects_config(load_settings()),
            clock=lambda: "2026-12-30T00:00:00+00:00",
            today=lambda: date(2026, 12, 30),
            new_token=lambda _size: next(tokens),
            known_caps=[desk_module.CAP],
        )
        self.runner = AsyncioTaskRunner()
        ask = ArgonFirst(None, self.llm)
        compare = CompareReport(ask, "", self.cfg.compare) if self.compare else None
        self.desk = FinalReportDesk(
            settings=self.cfg,
            projects=self.projects,
            store=FileSourceStore(store.item_dir),
            read=Reader(self.docs),
            plan=PlanReport(ask, "", self.cfg.outline),
            compose=ComposeReport(ask, "", self.cfg, compare),
            renderer=FakeFinalReportRenderer(),
            runner=self.runner,
            clock=lambda: "2026-12-30T00:00:00+00:00",
            new_token=lambda _size: "job1",
        )

    async def ready(self, *data: bytes) -> str:
        did = self.desk.create(ME, self.pid, title="제목", kind="final", field="technology").id
        for n, one in enumerate(data or (b"a", b"b")):
            await self.desk.add_source(ME, did, f"자료{n}.hwpx", one)
        await self.desk.propose(ME, did)
        view = await self.desk.outline(ME, did)
        await self.desk.confirm(ME, did, base_version=self.version(did), plan=view.plan)
        return did

    def doc(self, did: str):
        return self.projects.get_doc(ME, did)

    def version(self, did: str) -> int:
        return self.doc(did).version

    def report(self, did: str):
        return open_doc(self.doc(did)).report

    async def done(self, did: str):
        while self.runner.is_running(desk_module.job_key(did)):
            await asyncio.sleep(0.002)
        return self.desk.progress(ME, did)

    async def until(self, did: str, test) -> None:
        for _ in range(5000):
            if test(self.desk.store.job(ME, did)):
                return
            await asyncio.sleep(0.001)
        raise AssertionError("기다리던 때가 오지 않았습니다")

    def work(self, did: str):
        return open_doc(self.doc(did)).work

    def number(self, did: str) -> str:
        [found] = self.work(did).number_conflicts
        return found.id

    def edit(self, did: str, change) -> None:
        content = self.doc(did).content
        content = json.loads(json.dumps(content))
        change(content)
        self.desk.save(ME, did, base_version=self.version(did), content=content)


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def texts(report) -> list[str]:
    return [
        b.text for c in report.chapters for s in c.sections for b in s.blocks
        if b.kind == "paragraph"
    ]  # fmt: skip


async def test_the_way_through(env):
    did = await env.ready()
    env.desk.write(ME, did)
    job = await env.done(did)
    report = env.report(did)
    assert job.status == "done" and [c.status for c in report.chapters] == ["written"] * 5
    assert [c.title for c in report.chapters] == ["서론", "배수로", "난간", "조명", "결론"]
    assert "" in texts(report)  # 숫자를 고르기 전의 빈 자리
    assert not any("52건" in t or "56건" in t for t in texts(report))
    env.desk.choose_number(ME, did, env.number(did), base_version=env.version(did), value="56건")
    env.desk.rewrite_numbers(ME, did)
    assert (await env.done(did)).status == "done"
    # 56건을 말하는 자료의 문단은 채워지고, 52건을 말하는 문단에 56건을 지어 넣지 않는다
    after = texts(env.report(did))
    assert any("56건" in t for t in after) and not any("52건" in t for t in after)


async def test_an_unchosen_number_left_anywhere_is_marked_and_told(env):
    """고른 숫자로 다시 쓰기가 닿지 않는 자리(직접 적은 문단)에도 고르지 않은 값이 말없이 남지
    않는다."""
    did = await env.ready()
    env.desk.write(ME, did)
    await env.done(did)
    item = env.work(did).number_conflicts[0].item.split(" — ")[-1]
    said = f"{item}는 52건이다."

    def add(content):
        content["chapters"][-1]["sections"][0]["blocks"].append(
            {"kind": "paragraph", "id": "mine", "text": f"{said} 비가 왔다.", "origin": "user"}
        )

    env.edit(did, add)

    def noted():
        [p] = [p for _, p in report_layout.paragraphs(env.report(did)) if p.id == "mine"]
        return [(n.text, n.reason) for n in p.checks]

    assert noted() == []
    env.desk.choose_number(ME, did, env.number(did), base_version=env.version(did), value="56건")
    assert noted() == [(said, NUMBER_LEFT)]
    env.desk.rewrite_numbers(ME, did)
    await env.done(did)
    assert noted() == [(said, NUMBER_LEFT)]


async def test_restarting_goes_on_from_the_next_chapter(env):
    did = await env.ready()
    env.llm.delay = 0.02
    env.desk.write(ME, did)
    await env.until(did, lambda j: j is not None and len(j.done) == 2)
    # 프로세스가 죽었다 — 실행기가 끊고 새로 켠다
    env.runner.cancel(desk_module.job_key(did))
    await env.done(did)
    env.restart()
    job = env.desk.progress(ME, did)
    assert job.status == "interrupted" and job.message
    first = env.report(did).chapters[:2]
    env.llm.delay = 0
    left = env.desk.write(ME, did).chapters
    assert left == [c.id for c in env.report(did).chapters[2:]]
    assert (await env.done(did)).status == "done"
    assert env.report(did).chapters[:2] == first


async def test_a_job_whose_process_died_is_interrupted(env):
    did = await env.ready()
    env.llm.delay = 10
    job = env.desk.write(ME, did)
    await env.until(did, lambda j: j.status == "running")
    env.runner.cancel(desk_module.job_key(did))
    await env.done(did)
    env.desk.store.save_job(ME, did, job)  # 끝을 적지 못한 채 남은 기록
    assert env.desk.progress(ME, did).status == "interrupted"


async def test_stop(env):
    did = await env.ready()
    env.llm.delay = 0.05
    env.desk.write(ME, did)
    await env.until(did, lambda j: j is not None and len(j.done) == 1)
    assert env.desk.stop(ME, did).status == "stopping"
    job = await env.done(did)
    assert job.status == "stopped" and len(job.done) == 1
    assert [c.status for c in env.report(did).chapters].count("written") == 1
    assert not env.desk.writing(ME, did)


async def test_a_chapter_edited_meanwhile_is_not_overwritten(env):
    did = await env.ready()
    env.llm.delay = 0.05
    env.desk.write(ME, did)
    await env.until(did, lambda j: j is not None and j.current == "c2")

    def change(content):
        content["chapters"][1]["sections"][0]["blocks"].append(
            {"kind": "paragraph", "id": "mine", "text": "그 사이 내가 쓴 글"}
        )

    env.edit(did, change)
    job = await env.done(did)
    assert job.skipped == ["c2"] and "c2" not in job.done
    assert texts(env.report(did)).count("그 사이 내가 쓴 글") == 1


async def test_rewriting_keeps_what_was_there_when_the_ai_fails(env):
    did = await env.ready()
    env.desk.write(ME, did)
    await env.done(did)
    before = env.report(did)

    async def broken(*_a, **_k):
        return "아니요"

    env.llm.complete = broken
    env.desk.write(ME, did, ["c2"])
    job = await env.done(did)
    assert job.failed == ["c2"] and env.report(did).chapters == before.chapters


async def test_a_failed_chapter_does_not_stop_the_others(env):
    env.docs[b"c"] = doc("1. 가", f"{FAIL_MARK} 글이다.", "2. 나", "둘째 장의 글이 여기에 있다.")
    did = await env.ready(b"c")
    env.desk.write(ME, did)
    job = await env.done(did)
    states = {c.title: c.status for c in env.report(did).chapters}
    assert job.failed and states["나"] == "written" and states["가"] == "failed"
    work = open_doc(env.doc(did)).work
    assert any("AI" in m.reason for m in work.missing)


async def test_the_call_limit_stops_the_job(tmp_path):
    env = Env(tmp_path, max_calls=2, concurrency=1)
    did = await env.ready()
    env.desk.write(ME, did)
    job = await env.done(did)
    assert job.status == "stopped" and job.message and job.calls == 2


async def test_nothing_changes_the_material_while_writing(env):
    did = await env.ready()
    env.llm.delay = 0.05
    env.desk.write(ME, did)
    view = await env.desk.outline(ME, did)
    with pytest.raises(ReportBusy):
        env.desk.write(ME, did)
    with pytest.raises(ReportBusy):
        await env.desk.drop_source(ME, did, "src1")
    with pytest.raises(ReportBusy):
        await env.desk.confirm(ME, did, base_version=env.version(did), plan=view.plan)
    env.docs[b"c"] = doc("글이다.")
    with pytest.raises(ReportBusy):
        await env.desk.add_source(ME, did, "c.hwpx", b"c")
    env.desk.stop(ME, did)
    await env.done(did)


async def test_deleting_the_document_ends_the_job_and_leaves_nothing(env):
    did = await env.ready()
    env.llm.delay = 0.03
    env.desk.write(ME, did)
    await env.until(did, lambda j: j is not None and j.status == "running")
    env.projects.delete_doc(ME, did)
    while env.runner.is_running(desk_module.job_key(did)):
        await asyncio.sleep(0.002)
    assert list(env.root.rglob(f"*{did}*")) == []


async def test_uploads_at_the_same_time_get_their_own_numbers(env):
    did = env.desk.create(ME, env.pid, title="", kind="final", field="technology").id
    await asyncio.gather(
        env.desk.add_source(ME, did, "가.hwpx", b"a"), env.desk.add_source(ME, did, "나.hwpx", b"b")
    )
    work = open_doc(env.doc(did)).work
    assert sorted(s.id for s in work.sources) == ["src1", "src2"]
    assert len({s.title for s in work.sources}) == 2 and work.number_conflicts


async def test_the_rest_goes_on_after_an_unreadable_file(env):
    did = env.desk.create(ME, env.pid, title="", kind="final", field="technology").id
    with pytest.raises(ReportRejected, match="글자가 없습니다"):
        await env.desk.add_source(ME, did, "가.pdf", b"scan")
    assert open_doc(await env.desk.add_source(ME, did, "나.hwpx", b"a")).work.sources


async def test_limits_of_the_material(env):
    did = env.desk.create(ME, env.pid, title="", kind="final", field="technology").id
    env.desk.settings = env.cfg.model_copy(update={"max_sources": 1, "max_file_bytes": 2000})
    with pytest.raises(ReportRejected, match="빈 파일"):
        await env.desk.add_source(ME, did, "가.pdf", b"")
    with pytest.raises(ReportRejected, match="까지"):
        await env.desk.add_source(ME, did, "가.pdf", b"x" * 2001)
    await env.desk.add_source(ME, did, "가.hwpx", b"a")
    with pytest.raises(ReportRejected, match="1개"):
        await env.desk.add_source(ME, did, "나.hwpx", b"b")


async def test_a_source_in_use_stays_and_an_unused_one_goes(env):
    did = await env.ready()
    env.desk.write(ME, did)
    await env.done(did)
    with pytest.raises(ReportRejected, match="근거"):
        await env.desk.drop_source(ME, did, "src1")
    env.docs[b"c"] = doc("글이다.")
    await env.desk.add_source(ME, did, "c.hwpx", b"c")
    work = open_doc(await env.desk.drop_source(ME, did, "src3")).work
    assert [s.id for s in work.sources] == ["src1", "src2"] and work.next_source == 4
    with pytest.raises(DocNotFound):
        await env.desk.drop_source(ME, did, "src3")


async def test_writing_again_does_not_undo_what_the_user_wrote_around(env):
    did = await env.ready()
    env.desk.write(ME, did)
    await env.done(did)

    def change(content):
        content["summary"]["purpose"] = [
            {"kind": "paragraph", "id": "my-1", "text": "내가 쓴 연구목적"}
        ]
        content["references"][0]["text"] = "내가 고친 참고문헌"

    env.edit(did, change)
    env.desk.write(ME, did, ["c3"])
    await env.done(did)
    report = env.report(did)
    assert [p.text for p in report.summary.purpose] == ["내가 쓴 연구목적"]
    assert "내가 고친 참고문헌" in [r.text for r in report.references]
    assert report.summary.content


async def test_a_new_outline_does_not_overwrite_what_the_user_wrote(env):
    did = await env.ready()
    env.desk.write(ME, did)
    await env.done(did)

    def change(content):
        for c in content["chapters"][1:3]:
            c["sections"][0]["blocks"][0]["text"] = f"내가 고친 {c['id']}"

    env.edit(did, change)
    plan = (await env.desk.outline(ME, did)).plan.model_copy(deep=True)
    moved = plan.chapters[1].sections[0].units.pop()
    plan.chapters[2].sections[0].units.append(moved)
    await env.desk.confirm(ME, did, base_version=env.version(did), plan=plan)
    assert [c.status for c in env.report(did).chapters][1:3] == ["planned", "planned"]
    env.desk.write(ME, did)
    job = await env.done(did)
    assert job.status == "done" and job.skipped == ["c2", "c3"] and "직접" in job.message
    assert {"내가 고친 c2", "내가 고친 c3"} <= set(texts(env.report(did)))
    env.desk.write(ME, did, ["c2"])  # 고르면 다시 쓴다
    assert (await env.done(did)).done == ["c2"]
    assert "내가 고친 c2" not in texts(env.report(did))


async def test_a_paragraph_the_user_changed_is_not_rewritten_for_a_number(env):
    did = await env.ready()
    env.desk.write(ME, did)
    await env.done(did)
    env.desk.choose_number(ME, did, env.number(did), base_version=env.version(did), value="56건")

    def change(content):
        for s in content["chapters"][1]["sections"]:
            for b in s["blocks"]:
                if b["kind"] == "paragraph" and not b["text"]:
                    b["text"] = "셋째 해의 막힘 건수는 52건이다."

    env.edit(did, change)
    env.desk.rewrite_numbers(ME, did)
    job = await env.done(did)
    assert "직접" in job.message
    assert "셋째 해의 막힘 건수는 52건이다." in texts(env.report(did))


async def test_an_old_version_is_refused(env):
    did = await env.ready()
    old = env.version(did)
    content = env.doc(did).content
    env.desk.save(ME, did, base_version=old, content={**content, "field": "management"})
    with pytest.raises(DocConflict):
        env.desk.save(ME, did, base_version=old, content=content)
    with pytest.raises(DocConflict):
        env.desk.choose_number(ME, did, env.number(did), base_version=old, value="52건")


async def test_no_outline_no_writing(env):
    did = env.desk.create(ME, env.pid, title="", kind="final", field="technology").id
    with pytest.raises(ReportRejected, match="자료"):
        await env.desk.propose(ME, did)
    with pytest.raises(ReportRejected, match="목차"):
        env.desk.write(ME, did)


async def test_a_report_too_big_to_keep_says_so(env):
    did = await env.ready()
    small = env.projects.settings.model_copy(
        update={"max_doc_bytes_by_kind": {"final_report": env.projects.settings.max_doc_bytes}}
    )
    size = len(json.dumps(env.doc(did).content, ensure_ascii=False).encode())
    env.projects.settings = small.model_copy(
        update={"max_doc_bytes_by_kind": {"final_report": size + 200}}
    )
    env.desk.write(ME, did)
    job = await env.done(did)
    assert job.status == "failed" and "너무" in job.message
    assert env.report(did).chapters  # 있던 것은 그대로


async def test_two_reports_at_most(tmp_path):
    env = Env(tmp_path, max_jobs=1)
    one, two = await env.ready(), await env.ready()
    env.llm.delay = 0.02
    env.desk.write(ME, one)
    env.desk.write(ME, two)
    await env.until(one, lambda j: j.status == "running")
    assert env.desk.progress(ME, two).status == "queued"
    env.desk.stop(ME, two)
    assert (await env.done(two)).status == "stopped"
    assert (await env.done(one)).status == "done"


async def test_logs_have_no_text(env, caplog):
    caplog.set_level("INFO")
    did = await env.ready()
    env.desk.write(ME, did)
    await env.done(did)
    assert "final_report.end" in caplog.text
    assert not any(t in caplog.text for t in ("막힘", "첫째 자료", "자료0"))


async def test_file_names_never_go_to_the_ai(env):
    env.docs[b"c"] = doc("1. 배수로", "막힘은 비 온 뒤에 늘었다.")  # 제목을 모르는 자료
    seen: list[str] = []
    asked = env.llm.complete

    async def listen(prompt, **kw):
        seen.append(prompt)
        return await asked(prompt, **kw)

    env.llm.complete = listen
    did = await env.ready(b"c", b"a")
    env.desk.write(ME, did)
    await env.done(did)
    assert len(seen) > 3 and any("첫째 자료" in p for p in seen)
    assert not any("자료0" in p or "자료1" in p or ".hwpx" in p for p in seen)


def _thick(seed: int) -> SourceDoc:
    """300쪽쯤 되는 자료 — 조각 1,400여 개, 20만 자."""
    pick = random.Random(seed)
    words = "배수로 난간 조명 막힘 점검 토사 바람 온도 신호 부식 균열 도장 통로 계단 벽면".split()
    items: list = []
    for c in range(1, 9):
        items.append(f"{c}. {words[c]} 점검")
        for s in range(1, 6):
            items.append(f"{c}.{s} {words[c + s]} 살피기")
            for p in range(7):
                items += [
                    " ".join(
                        f"{pick.choice(words)}의 {pick.choice(words)}은 {pick.choice(words)}보다 "
                        f"먼저 {pick.randint(2, 9999)}건으로 늘었다."
                        for _ in range(6)
                    )
                    for _ in range(4)
                ]
                rows = [[w, str(pick.randint(1, 999))] for w in words]
                items.append(table(f"{words[p]} {c} {s} 건수", [["곳", "건수"], *rows], f"{c}-{p}"))
    return doc(*items, title=f"두꺼운 자료 {seed}")


async def test_two_thick_books(env):
    env.docs.update({b"a": _thick(1), b"b": _thick(2)})
    began = time.perf_counter()
    did = await env.ready()
    env.desk.write(ME, did)
    job = await env.done(did)
    found = await env.desk.check(ME, did)
    took = time.perf_counter() - began
    assert job.status == "done" and not job.failed and not found.unsourced
    report = env.report(did)
    objects = [
        b for c in report.chapters for s in c.sections for b in s.blocks if b.kind == "table"
    ]
    assert len(objects) == 560  # 표는 하나도 잃지 않는다
    assert took < 60, took  # 이 맥에서 5초 안팎 — 자료가 커질 때 갑자기 느려지는 것만 막는다


# ── 사람이 쓴 글은 어떤 바꾸기에도 없어지지 않는다 ────────────────────
def paragraph(pid: str, text: str) -> dict:
    return {"kind": "paragraph", "id": pid, "text": text}


async def written(env, *data) -> str:
    did = await env.ready(*data)
    env.desk.write(ME, did)
    assert (await env.done(did)).status == "done"
    return did


async def test_a_new_outline_never_gives_an_old_number_to_a_new_place(env):
    did = await written(env)
    old = {i for c in env.report(did).chapters[1:-1] for i in (c.id, *(s.id for s in c.sections))}
    env.edit(did, lambda c: c["chapters"][1]["sections"][0]["blocks"].append(
        paragraph("mine", "배수로에 관해 내가 쓴 글")
    ))  # fmt: skip
    plan = env.work(did).outline.model_copy(deep=True)
    gone = plan.chapters.pop(1)
    plan.chapters.insert(1, gone.model_copy(deep=True, update={"id": "", "title": "새 장"}))
    plan.chapters[1].sections[0].id = ""
    await env.desk.confirm(ME, did, base_version=env.version(did), plan=plan)
    new = env.report(did).chapters[1]
    assert not {new.id, new.sections[0].id} & old
    assert "배수로에 관해 내가 쓴 글" not in texts(env.report(did))
    [lost] = env.work(did).displaced
    assert lost.text == "배수로에 관해 내가 쓴 글" and "배수로" in lost.title
    # 다시 써도 남아 있고, 사용자가 지울 때만 없어진다
    env.desk.write(ME, did)
    await env.done(did)
    assert env.work(did).displaced == [lost]
    env.desk.drop_displaced(ME, did, lost.id)
    assert env.work(did).displaced == []
    with pytest.raises(DocNotFound):
        env.desk.drop_displaced(ME, did, lost.id)


async def test_proposing_again_gives_new_numbers_except_to_the_same_places(env):
    did = await written(env)
    before = env.work(did).outline
    env.docs[b"c"] = doc("1. 지붕", "지붕의 물받이는 두 해마다 갈았다.")
    await env.desk.add_source(ME, did, "c.hwpx", b"c")
    await env.desk.propose(ME, did)
    draft = env.work(did).outline_draft
    was = {c.title: c for c in before.chapters}
    for c in draft.chapters:
        same = c.title in was
        assert (c.id == was[c.title].id) if same else c.id not in {x.id for x in before.chapters}
    assert "지붕" in [c.title for c in draft.chapters]
    await env.desk.confirm(ME, did, base_version=env.version(did), plan=draft)
    states = {c.title: c.status for c in env.report(did).chapters}
    assert states["지붕"] == "planned" and states["난간"] == "written"


async def test_a_number_the_app_never_gave_is_a_new_line(env):
    did = await env.ready()
    plan = env.work(did).outline.model_copy(deep=True)
    plan.chapters[1].id = "c900"
    await env.desk.confirm(ME, did, base_version=env.version(did), plan=plan)
    assert env.work(did).outline.chapters[1].id == "c6"


async def test_a_section_added_in_the_editor_survives_rewriting_and_a_new_outline(env):
    did = await written(env)
    env.edit(did, lambda c: c["chapters"][1]["sections"].append(
        {"id": "s90", "title": "더한 절", "level": 1, "blocks": [paragraph("mine", "더한 절의 글")]}
    ))  # fmt: skip
    env.desk.write(ME, did, ["c2"])
    await env.done(did)
    assert env.report(did).chapters[1].sections[-1].title == "더한 절"
    assert "더한 절의 글" in texts(env.report(did))
    plan = env.work(did).outline
    await env.desk.confirm(ME, did, base_version=env.version(did), plan=plan)
    assert [d.text for d in env.work(did).displaced] == ["더한 절의 글"]
    assert "더한 절" in env.work(did).displaced[0].title


async def test_choosing_a_chapter_to_rewrite_keeps_what_the_user_wrote_aside(env):
    did = await written(env)
    env.edit(did, lambda c: c["chapters"][2]["sections"][0]["blocks"][0].update(text="내 문장"))
    env.desk.write(ME, did, ["c3"])
    await env.done(did)
    assert "내 문장" not in texts(env.report(did))
    assert [d.text for d in env.work(did).displaced] == ["내 문장"]


TABLED = doc(
    "1. 배수로",
    "배수로의 건수를 해마다 세어 표로 적었다.",
    table("해마다의 건수", [["해", "건수"], ["첫해", "41"], ["둘째 해", "47"]]),
    "2. 난간",
    "난간은 바닷바람이 닿는 곳에서 먼저 상했다.",
    title="표가 든 자료",
)


def tables(report) -> list[tuple[str, object]]:
    return [
        (c.id, b) for c in report.chapters for s in c.sections for b in s.blocks
        if b.kind == "table"
    ]  # fmt: skip


async def test_a_table_the_user_moved_or_changed_stays_so(env):
    env.docs[b"t"] = TABLED
    did = await written(env, b"t")
    [(home, _)] = tables(env.report(did))
    assert home == "c2"

    def move(content):
        blocks = content["chapters"][1]["sections"][0]["blocks"]
        [found] = [b for b in blocks if b["kind"] == "table"]
        blocks.remove(found)
        found["rows"][1][1]["text"] = "42"
        content["chapters"][2]["sections"][0]["blocks"].append(found)

    env.edit(did, move)
    for cid in ("c2", "c3"):
        env.desk.write(ME, did, [cid])
        assert (await env.done(did)).status == "done"
        [(_, found)] = tables(env.report(did))
        assert found.rows[1][1].text == "42" and found.origin == "user"
    assert env.report(did).chapters[2].status == "written"


async def test_a_table_the_user_changed_in_place_is_not_put_back(env):
    env.docs[b"t"] = TABLED
    did = await written(env, b"t")

    def change(content):
        for b in content["chapters"][1]["sections"][0]["blocks"]:
            if b["kind"] == "table":
                b["rows"][1][1]["text"] = "42"

    env.edit(did, change)
    env.desk.write(ME, did, ["c2"])
    assert (await env.done(did)).done == ["c2"]
    [(home, found)] = tables(env.report(did))
    assert home == "c2" and found.rows[1][1].text == "42" and found.refs
    assert env.work(did).displaced == []


async def test_a_table_that_loses_its_place_can_be_copied_out(env):
    env.docs[b"t"] = TABLED
    did = await written(env, b"t")

    def change(content):
        for b in content["chapters"][1]["sections"][0]["blocks"]:
            if b["kind"] == "table":
                b["rows"][1][1]["text"] = "42"

    env.edit(did, change)
    plan = env.work(did).outline.model_copy(deep=True)
    plan.chapters.pop(1)
    await env.desk.confirm(ME, did, base_version=env.version(did), plan=plan)
    [lost] = env.work(did).displaced
    assert "첫해 | 42\n둘째 해 | 47" in lost.text


async def test_the_same_number_twice_is_never_saved(env, monkeypatch):
    did = await env.ready()
    before = env.version(did)
    monkeypatch.setattr(desk_module.report_edit, "fit", lambda blocks, taken: list(blocks))

    def clash(report, chapter, homes=None):
        twice = [paragraph("p1", "가"), paragraph("p1", "나")]
        data = report.model_dump(mode="json")
        data["chapters"][0]["sections"][0]["blocks"] = twice
        return type(report).model_validate(data)

    monkeypatch.setattr(desk_module.report_edit, "replace_chapter", clash)
    env.desk.write(ME, did)
    job = await env.done(did)
    assert job.status == "failed" and "두 번" in job.message
    assert texts(env.report(did)) == [] and env.version(did) >= before


# ── 빈 답 ──────────────────────────────────────────────
async def test_an_empty_answer_never_wipes_what_was_there(env):
    did = await written(env)
    before = env.report(did)

    async def nothing(*_a, **_k):
        return '{"paragraphs": []}'

    env.llm.complete = nothing
    env.desk.write(ME, did, ["c2"])
    job = await env.done(did)
    after = env.report(did)
    assert job.failed == ["c2"] and after.chapters == before.chapters
    assert (after.summary, after.practical) == (before.summary, before.practical)
    assert any(m.where == "c2" and "그대로" in m.reason for m in env.work(did).missing)


async def test_an_empty_answer_for_one_section_keeps_that_section(env):
    env.docs[b"c"] = doc(
        "1. 배수로", "1.1 가", "가 절의 배수로 글이다.", "1.2 나", "나 절의 배수로 글이다.",
        title="절이 둘인 자료",
    )  # fmt: skip
    did = await written(env, b"c")
    old = env.report(did).chapters[1]
    real = env.llm.complete

    async def half(prompt, **k):
        return '{"paragraphs": []}' if "나 절의" in prompt else await real(prompt, **k)

    env.llm.complete = half
    env.desk.write(ME, did, [old.id])
    await env.done(did)
    new = env.report(did).chapters[1]
    assert [s.blocks for s in new.sections if s.title.endswith("나")] == [
        s.blocks for s in old.sections if s.title.endswith("나")
    ]
    kept = [m for m in env.work(did).missing if "그대로" in m.reason]
    assert [m.where for m in kept] == [old.sections[-1].id]


# ── 확인할 숫자 ───────────────────────────────────────────
async def test_a_number_that_no_longer_differs_lets_its_empty_place_be_written(env):
    env.docs[b"c"] = doc("1. 지붕", "지붕의 물받이는 두 해마다 갈았다.", title="셋째 자료")
    did = await written(env, b"a", b"b")
    number = env.number(did)
    assert [n for _, _, n in report_status.number_targets(env.report(did), [])]
    await env.desk.add_source(ME, did, "c.hwpx", b"c")
    assert env.number(did) == number  # 자료를 더해도 같은 항목은 같은 번호
    # 둘째 자료를 근거로 쓰지 않게 하고 뺀다
    env.edit(did, lambda c: [
        s.update(blocks=[b for b in s["blocks"] if all(r["source"] != "src2" for r in b["refs"])])
        for x in c["chapters"] for s in x["sections"]
    ])  # fmt: skip
    env.edit(did, lambda c: c.update(practical=[], summary={}, references=[]))
    await env.desk.drop_source(ME, did, "src2")
    work = env.work(did)
    assert work.number_conflicts == []
    assert any("숫자" in m.reason for m in report_status.notices(env.report(did), work))
    env.desk.rewrite_numbers(ME, did)
    assert (await env.done(did)).status == "done"
    assert any("52건" in t for t in texts(env.report(did))) and "" not in texts(env.report(did))


# ── 올리기를 끊으면 ─────────────────────────────────────────
async def test_an_upload_cut_off_leaves_nothing_and_its_number_is_not_used_again(env):
    did = env.desk.create(ME, env.pid, title="", kind="final", field="technology").id
    real, started = env.desk._keep, threading.Event()

    def slow(*a):
        started.set()
        time.sleep(0.05)
        return real(*a)

    env.desk._keep = slow
    cut = asyncio.create_task(env.desk.add_source(ME, did, "가.hwpx", b"a"))
    while not started.is_set():
        await asyncio.sleep(0.001)
    cut.cancel()
    next_one = asyncio.create_task(env.desk.add_source(ME, did, "나.hwpx", b"b"))
    with pytest.raises(asyncio.CancelledError):
        await cut
    await next_one
    [source] = env.work(did).sources
    assert (source.id, source.name) == ("src2", "나.hwpx")
    found = env.desk.store.source(ME, did, "src2")
    assert "56건" in str(found) and "52건" not in str(found)
    assert env.desk.store.source(ME, did, "src1") is None
    assert not [p for p in env.root.rglob("*") if "making" in p.name or p.name == "src1"]


async def test_dropping_a_source_takes_its_pictures_but_not_shared_ones(env):
    def pictured(*names: str) -> SourceRead:
        blocks = list(doc("글이다.").blocks)
        for n, name in enumerate(names):
            blocks.append(SourceBlock.model_validate(
                {"id": f"b9{n:02d}", "kind": "figure", "figure": {"image": name}}
            ))  # fmt: skip
        size = {"media_type": "image/png", "width": 1, "height": 1}
        images = {n: SourceImage(data=n.encode(), **size) for n in names}
        return SourceRead(doc=doc("글이다.").model_copy(update={"blocks": blocks}), images=images)

    reads = {b"1": pictured("one", "both"), b"2": pictured("both")}

    async def read(files):
        return [SourceResult(name=f.name, read=reads[f.data]) for f in files]

    env.desk._read = read
    did = env.desk.create(ME, env.pid, title="", kind="final", field="technology").id
    for data in reads:
        await env.desk.add_source(ME, did, "가.hwpx", data)
    one, both = (hashlib.sha256(x).hexdigest() for x in (b"one", b"both"))
    assert env.desk.store.image(ME, did, one)
    await env.desk.drop_source(ME, did, "src1")
    assert env.desk.store.image(ME, did, one) is None
    assert env.desk.store.image(ME, did, both) == b"both"


# ── 말없이 빠지지 않는다 ─────────────────────────────────────
async def test_what_was_left_out_is_told(tmp_path):
    env = Env(tmp_path, max_calls_per_section=1, chunk_chars=300)
    env.docs[b"c"] = doc(
        "1. 배수로", *(f"배수로의 {n}째 글은 물길을 따라 길게 이어진다." * 6 for n in "가나다라마"),
        title="긴 자료",
    )  # fmt: skip
    did = await env.ready(b"c")
    env.desk.write(ME, did)
    await env.done(did)
    assert any("뒤쪽은 쓰지 못했습니다" in m.reason for m in env.work(did).missing)


async def test_passages_the_ai_did_not_use_are_counted(env):
    did = await env.ready()
    real = env.llm.complete

    async def lazy(prompt, **k):
        got = json.loads(await real(prompt, **k))
        if "paragraphs" in got:
            got["paragraphs"] = got["paragraphs"][:1]
        return json.dumps(got, ensure_ascii=False)

    env.llm.complete = lazy
    env.desk.write(ME, did)
    await env.done(did)
    assert any("곳을 본문에 쓰지 않았습니다" in m.reason for m in env.work(did).missing)


async def test_a_table_that_could_not_be_placed_is_told(env, monkeypatch):
    env.docs[b"t"] = TABLED
    did = await env.ready(b"t")
    lost = Missing(kind="table", reason="놓을 곳이 없습니다.", name="해마다의 건수")
    monkeypatch.setattr(desk_module.report_writing, "lost_objects", lambda *_a: [lost])
    env.desk.write(ME, did)
    await env.done(did)
    assert lost in env.work(did).missing


async def test_dropping_a_source_drops_what_was_said_about_it(env):
    did = await env.ready()
    env.docs[b"c"] = doc("글이다.")
    await env.desk.add_source(ME, did, "c.hwpx", b"c")

    def note(latest):
        lines = [Missing(kind="text", reason="빠짐", source=s) for s in ("src1", "src3")]
        return latest.report, latest.work.model_copy(update={"missing": lines})

    env.desk._apply(ME, did, note, "write")
    await env.desk.drop_source(ME, did, "src3")
    assert [m.source for m in env.work(did).missing] == ["src1"]


async def test_the_users_appendix_and_practical_plan_are_not_rewritten(env):
    env.docs[b"c"] = doc(
        "1. 배수로",
        "배수로의 물길을 따라 적은 글이다.",
        "부록 1. 세어 본 것",
        "세어 본 까닭을 적은 글이다.",
    )
    did = await written(env, b"c")
    assert env.report(did).appendices

    def change(content):
        content["appendices"][0]["blocks"][0]["text"] = "내가 고친 부록"
        content["practical"] = [paragraph("mine", "내가 쓴 추진제안")]

    env.edit(did, change)
    env.desk.write(ME, did, ["c2"])
    await env.done(did)
    report = env.report(did)
    assert report.appendices[0].blocks[0].text == "내가 고친 부록"
    assert [p.text for p in report.practical] == ["내가 쓴 추진제안"]


# ── 이전 판 ─────────────────────────────────────────────
async def test_an_earlier_version_comes_back_as_a_new_one(env):
    did = await written(env)
    env.edit(did, lambda c: c["chapters"][2]["sections"][0]["blocks"][0].update(text="내 문장"))
    mine = env.version(did)
    env.desk.write(ME, did, ["c3"])
    await env.done(did)
    assert "내 문장" not in texts(env.report(did))
    listed = {d.version: label for d, label in env.desk.versions(ME, did)}
    assert listed[mine] == "다시 쓰기 전 (직접 저장)" and next(iter(listed)) == env.version(did)
    assert listed[1] == "보고서 만들기" and "목차 확정" in " ".join(listed.values())
    last = env.version(did)
    await env.desk.restore(ME, did, base_version=last, version=mine)
    assert env.version(did) == last + 1 and "내 문장" in texts(env.report(did))
    await env.desk.restore(ME, did, base_version=last + 1, version=last)  # 되돌리기도 되돌린다
    assert "내 문장" not in texts(env.report(did))
    with pytest.raises(DocConflict):
        await env.desk.restore(ME, did, base_version=last, version=mine)
    with pytest.raises(DocNotFound):
        await env.desk.restore(ME, did, base_version=env.version(did), version=9999)
    env.llm.delay = 0.05
    env.desk.write(ME, did, ["c3"])
    with pytest.raises(ReportBusy):
        await env.desk.restore(ME, did, base_version=env.version(did), version=mine)
    env.desk.stop(ME, did)
    await env.done(did)


async def test_going_back_over_a_new_outline_brings_the_old_outline_too(env):
    did = await written(env)
    old, before = env.version(did), env.report(did)
    plan = env.work(did).outline.model_copy(deep=True)
    plan.chapters.pop(1)
    await env.desk.confirm(ME, did, base_version=old, plan=plan)
    await env.desk.restore(ME, did, base_version=env.version(did), version=old)
    assert env.report(did) == before
    assert [c.id for c in env.work(did).outline.chapters] == [c.id for c in before.chapters]
    env.desk.write(ME, did, ["c2"])
    assert (await env.done(did)).status == "done"


async def test_going_back_to_a_dropped_source_says_so(env):
    did = await written(env, b"a", b"b")
    old = env.version(did)

    def clear(content):
        for c in content["chapters"]:
            for s in c["sections"]:
                s["blocks"] = [paragraph(f"x-{s['id']}", "직접 쓴 글")]
        content.update(practical=[], summary={}, references=[])

    env.edit(did, clear)
    await env.desk.drop_source(ME, did, "src2")
    await env.desk.restore(ME, did, base_version=env.version(did), version=old)
    work, report = env.work(did), env.report(did)
    assert [s.id for s in work.sources] == ["src1"]
    assert "src2" not in work.outline.model_dump_json()
    assert any("뺀 자료" in m.reason for m in report_status.notices(report, work))
    assert any("뺀 자료" in n.message for n in (await env.desk.render(ME, did)).notices)
    env.desk.write(ME, did, ["c4"])  # 없는 자료를 찾다가 넘어지지 않는다
    assert (await env.done(did)).status == "done"


# ── AI 가 답하지 않을 때 ─────────────────────────────────────
def silence(env) -> None:
    async def none(*_a, **_k):
        env.llm.calls += 1
        return "아니요"

    env.llm.complete = none


async def test_no_answer_at_all_is_a_failure_and_goes_on_later(env):
    did = await env.ready()
    answer = env.llm.complete
    silence(env)
    env.desk.write(ME, did)
    job = await env.done(did)
    assert job.status == "failed" and "이어서" in job.message
    assert job.done == ["c1"]  # 서론은 자료가 없다
    report = env.report(did)
    assert not report.references and not any(b.text for b in report.summary.content)
    env.llm.complete = answer
    env.desk.write(ME, did)
    job = await env.done(did)
    assert job.status == "done" and {c.status for c in env.report(did).chapters} == {"written"}


async def test_silence_is_not_waited_out(env):
    """두 장이 잇달아 답이 없으면 남은 장을 부르지 않는다."""
    did = await env.ready()
    silence(env)
    env.desk.write(ME, did)
    job = await env.done(did)
    assert len(job.failed) == env.cfg.writing.stop_after_silent < len(job.chapters)


async def test_a_chapter_chosen_again_but_not_written_is_taken_up(env):
    did = await env.ready()
    env.desk.write(ME, did)
    await env.done(did)
    answer = env.llm.complete
    silence(env)
    env.desk.write(ME, did, ["c2"])
    assert (await env.done(did)).status == "failed"
    env.llm.complete = answer
    assert env.desk.write(ME, did).chapters == ["c2"]
    assert (await env.done(did)).done == ["c2"]


async def test_one_failed_chapter_ends_as_not_finished(env):
    env.docs[b"c"] = doc("1. 가", f"{FAIL_MARK} 글이다.", "2. 나", "둘째 장의 글이 여기에 있다.")
    did = await env.ready(b"c")
    env.desk.write(ME, did)
    job = await env.done(did)
    assert job.status == "failed" and "이어서" in job.message and job.done
    assert not any(
        b.text for b in env.report(did).summary.content
    )  # 덜 쓴 본문으로 요약하지 않는다


# ── 숫자를 고른 뒤 ───────────────────────────────────────────
async def picked(env) -> str:
    did = await env.ready()
    env.desk.write(ME, did)
    await env.done(did)
    env.desk.choose_number(ME, did, env.number(did), base_version=env.version(did), value="56건")
    return did


async def test_rewriting_for_a_number_sends_only_the_chosen_side(env):
    did = await picked(env)
    asked = []
    answer = env.llm.complete

    async def listen(prompt, **kw):
        asked.append(prompt)
        return await answer(prompt, **kw)

    env.llm.complete = listen
    env.desk.rewrite_numbers(ME, did)
    assert (await env.done(did)).status == "done"
    assert asked and all("56건" in p and "52건" not in p for p in asked)
    [c] = env.work(did).number_conflicts
    assert report_status.applied_numbers(env.report(did), [c]) == {c.id}


async def test_what_cannot_be_filled_is_left_to_the_user_once(env):
    did = await picked(env)

    async def other(*_a, **_k):
        return json.dumps({"paragraphs": [{"text": "점검은 987회 하였다.", "refs": ["p1"]}]})

    env.llm.complete = other
    env.desk.rewrite_numbers(ME, did)
    job = await env.done(did)
    assert job.status == "done" and "직접" in job.message
    report, conflicts = env.report(did), env.work(did).number_conflicts
    assert not report_status.number_targets(report, conflicts)
    # 채우지 못한 자리가 있으면 끝난 것으로 세지 않고, 그 자리를 알려 준다
    assert report_status.applied_numbers(report, conflicts) == set()
    [(number, places)] = report_status.left_places(report, conflicts).items()
    assert number == conflicts[0].id and places and all(p.sentence == "" for p in places)
    with pytest.raises(ReportRejected):
        env.desk.rewrite_numbers(ME, did)
    # 다른 쪽을 고르면 다시 쓸 수 있다
    env.desk.choose_number(ME, did, conflicts[0].id, base_version=env.version(did), value="52건")
    assert report_status.number_targets(env.report(did), env.work(did).number_conflicts)


async def test_no_answer_does_not_leave_a_number_to_the_user(env):
    did = await picked(env)
    before = env.report(did)
    silence(env)
    env.desk.rewrite_numbers(ME, did)
    job = await env.done(did)
    assert job.status == "failed" and env.report(did) == before
    assert report_status.number_targets(before, env.work(did).number_conflicts)


# ── 견주는 AI ──────────────────────────────────────────────
async def test_compare_marks_and_counts(tmp_path):
    env = Env(tmp_path, compare=True)
    env.docs[b"c"] = doc("1. 가", "견주기 시험 글이다. 막힘은 봄에 늘었다. 여름에 줄었다.")
    did = await env.ready(b"c")
    env.desk.write(ME, did)
    job = await env.done(did)
    assert job.status == "done" and job.calls == env.llm.calls - 1  # 하나는 목차


async def test_no_compare_answer_keeps_the_text_and_says_so(tmp_path):
    env = Env(tmp_path, compare=True)
    env.docs[b"c"] = doc("1. 가", "막힘은 봄에 크게 늘었고 여름에는 줄었다.")
    did = await env.ready(b"c")
    answer = env.llm.complete

    async def half(prompt, **kw):
        if "[견줄 문장]" in prompt:
            return "아니요"
        if "[자료 목록]" in prompt:
            return await answer(prompt, **kw)
        return json.dumps({"paragraphs": [{"text": "봄에는 막힘이 크게 늘었다.", "refs": ["p1"]}]})

    env.llm.complete = half
    env.desk.write(ME, did)
    job = await env.done(did)
    assert job.status == "done" and "봄에는 막힘이 크게 늘었다." in texts(env.report(did))
    assert any("견주기" in m.reason for m in env.work(did).missing)


async def test_going_back_shows_the_outline_of_that_version(env):
    did = await written(env)
    old = env.version(did)
    await env.desk.propose(ME, did)
    assert env.work(did).outline_draft is not None
    await env.desk.restore(ME, did, base_version=env.version(did), version=old)
    assert env.work(did).outline_draft is None
    view = await env.desk.outline(ME, did)
    assert view.plan == env.work(did).outline


# ── 사람이 고친 자리 ─────────────────────────────────────────
async def test_what_the_user_removed_does_not_come_back(env):
    env.docs[b"c"] = doc(
        "1. 배수로", "막힘은 비 온 뒤에 늘었다.", "부록", "점검표의 글이다.", title="셋째 자료"
    )
    did = await written(env, b"c")
    before = env.report(did)
    assert before.appendices and before.references

    def change(content):
        content["appendices"] = []
        content["references"] = []
        content["summary"]["content"] = []

    env.edit(did, change)
    env.desk.write(ME, did)
    job = await env.done(did)
    after = env.report(did)
    assert job.status == "done" and "직접 고친" in job.message
    assert not after.appendices and not after.references and not after.summary.content


async def test_a_changed_title_keeps_the_chapter(env):
    did = await written(env)

    def rename(content):
        content["chapters"][1]["sections"][0]["title"] = "내가 지은 제목"
        content["chapters"][1]["sections"][0]["blocks"].pop(0)

    env.edit(did, rename)
    kept = env.report(did).chapters[1]
    plan = env.work(did).outline.model_copy(deep=True)
    plan.chapters[1].sections[0].units, moved = [], plan.chapters[1].sections[0].units
    plan.chapters[2].sections[0].units += moved
    await env.desk.confirm(ME, did, base_version=env.version(did), plan=plan)
    job = env.desk.write(ME, did)
    assert kept.id in job.skipped and kept.id not in job.chapters
    await env.done(did)
    after = next(c for c in env.report(did).chapters if c.id == kept.id)
    assert after.sections[0].title == "내가 지은 제목"
    assert [b.id for b in after.sections[0].blocks if b.kind == "paragraph"] == [
        b.id for b in kept.sections[0].blocks if b.kind == "paragraph"
    ]


async def test_what_the_app_wrote_is_written_again(env):
    """고치지 않은 것은 고친 것으로 보지 않는다 — 숫자를 다시 쓴 뒤에도."""
    did = await picked(env)
    env.desk.rewrite_numbers(ME, did)
    await env.done(did)
    env.desk.write(ME, did)
    job = await env.done(did)
    assert job.status == "done" and not job.message and not job.skipped


async def test_undo_brings_the_sources_back(env):
    did = await written(env)
    full = env.doc(did).content
    env.edit(did, lambda c: c["chapters"][1]["sections"][0].update(blocks=[]))
    env.edit(did, lambda c: c.update(json.loads(json.dumps(full))))
    assert env.report(did) == open_doc(env.doc(did)).report
    back = env.report(did).chapters[1].sections[0].blocks
    assert back and all(b.refs for b in back) and all(b.origin != "user" for b in back)

    # 번호가 같아도 글이 다르면 그 출처가 아니다
    env.edit(did, lambda c: c["chapters"][1]["sections"][0].update(blocks=[]))
    pid = next(b.id for b in back if b.kind == "paragraph")
    env.edit(
        did,
        lambda c: c["chapters"][1]["sections"][0].update(blocks=[paragraph(pid, "다른 글이다.")]),
    )
    [mine] = env.report(did).chapters[1].sections[0].blocks
    assert not mine.refs and mine.origin == "user"


# ── 고르지 않음으로 ──────────────────────────────────────────
async def test_unchoosing_empties_the_text_when_asked(env):
    did = await picked(env)
    env.desk.rewrite_numbers(ME, did)
    await env.done(did)
    number = env.number(did)
    env.desk.choose_number(ME, did, number, base_version=env.version(did), value=None)
    report, work = env.report(did), env.work(did)
    assert any("56건" in t for t in texts(report))
    assert any("남아" in m.reason for m in report_status.notices(report, work))
    assert report_status.number_targets(report, work.number_conflicts)
    calls = env.llm.calls
    env.desk.rewrite_numbers(ME, did)
    assert (await env.done(did)).status == "done" and env.llm.calls == calls
    report, work = env.report(did), env.work(did)
    assert not any("56건" in t for t in texts(report))
    assert not report_status.number_targets(report, work.number_conflicts)
    env.desk.choose_number(ME, did, number, base_version=env.version(did), value="56건")
    env.desk.rewrite_numbers(ME, did)
    await env.done(did)
    assert any("56건" in t for t in texts(env.report(did)))


async def test_numbers_are_not_chosen_while_writing(env):
    did = await env.ready()
    env.llm.delay = 0.05
    env.desk.write(ME, did)
    with pytest.raises(ReportBusy):
        env.desk.choose_number(
            ME, did, env.number(did), base_version=env.version(did), value="56건"
        )
    env.desk.stop(ME, did)
    await env.done(did)


async def test_text_that_stays_behind_is_named(env):
    env.docs[b"c"] = doc(
        "가나다 보고서 표지 글",
        "요약문",
        "1. 배수로",
        "막힘은 비 온 뒤에 늘었다.",
        title="셋째 자료",
    )
    env.docs[b"c"].asides.append(Aside(kind="footnote", text="각주의 글이다.", near="b0004"))
    did = await written(env, b"c")
    said = {m.name: m.reason for m in env.work(did).missing}
    assert "표지" in said["가나다 보고서 표지 글"] and "각주" in said["각주의 글이다."]


# ── 판·자료 번호·차례 ─────────────────────────────────────────
async def test_only_the_last_version_of_a_job_is_kept(env):
    did = await env.ready()
    before = env.version(did)
    env.desk.write(ME, did)
    await env.done(did)
    kept = [d.version for d, _ in env.desk.versions(ME, did)]
    assert kept == [env.version(did), *range(before, 0, -1)] and env.version(did) > before + 2


async def test_the_version_a_person_saves_while_writing_is_kept(env):
    env.llm.delay = 0.02
    did = await env.ready()
    env.desk.write(ME, did)
    await env.until(did, lambda j: len(j.done) == 1)
    env.edit(did, lambda c: c["front"].update(title="쓰는 사이 고친 제목"))
    mine = env.version(did)
    await env.done(did)
    assert mine in [d.version for d, _ in env.desk.versions(ME, did)]
    assert env.version(did) > mine


async def test_the_same_file_takes_its_old_number_back(env):
    did = await written(env)
    old = env.version(did)
    [first, _] = env.work(did).sources

    def clear(content):
        for c in content["chapters"]:
            for s in c["sections"]:
                s["blocks"] = [paragraph(f"x-{s['id']}", "직접 쓴 글")]
        content.update(practical=[], summary={}, references=[], appendices=[])

    env.edit(did, clear)
    await env.desk.drop_source(ME, did, first.id)
    await env.desk.restore(ME, did, base_version=env.version(did), version=old)
    assert report_status.dropped_refs(env.report(did), {s.id for s in env.work(did).sources})
    env.docs[b"d"] = B
    await env.desk.add_source(ME, did, "다른 파일.hwpx", b"d")
    assert env.work(did).sources[-1].id not in (first.id, "src2")
    await env.desk.add_source(ME, did, "같은 파일.hwpx", b"a")
    work = env.work(did)
    assert work.sources[-1].id == first.id and not work.gone
    assert not report_status.dropped_refs(env.report(did), {s.id for s in work.sources})
    env.docs[b"e"] = B
    await env.desk.add_source(ME, did, "또 다른 파일.hwpx", b"e")
    assert len({s.id for s in env.work(did).sources}) == 4


async def test_pictures_an_earlier_version_uses_are_kept(env):
    image = b"\x89PNG one"
    read = doc("1. 배수로", "막힘은 늘었다.", ("figure", "막힌 곳", "k", "1"), title="그림 자료")

    async def reader(files):
        found = SourceImage(data=image, media_type="image/png", width=600, height=300)
        return [SourceResult(name=files[0].name, read=SourceRead(doc=read, images={"k": found}))]

    env.desk._read = reader
    did = await written(env, b"p")
    sha = hashlib.sha256(image).hexdigest()

    def clear(content):
        for c in content["chapters"]:
            for s in c["sections"]:
                s["blocks"] = []
        content.update(practical=[], summary={}, references=[], appendices=[])

    env.edit(did, clear)
    [source] = env.work(did).sources
    await env.desk.drop_source(ME, did, source.id)
    assert env.desk.store.image(ME, did, sha) == image  # 앞 판으로 되돌리면 다시 쓴다


async def test_a_title_the_user_changed_is_kept_aside(env):
    did = await written(env)
    env.edit(did, lambda c: c["chapters"][1]["sections"][0].update(title="내가 지은 제목"))
    plan = env.work(did).outline.model_copy(deep=True)
    plan.chapters.pop(1)
    await env.desk.confirm(ME, did, base_version=env.version(did), plan=plan)
    left = env.work(did).displaced
    assert "내가 지은 제목" in [d.text for d in left]
    made = await env.desk.render(ME, did)
    assert [n.count for n in made.notices if n.code == "displaced"] == [len(left)]


async def test_too_many_waiting_reports_are_refused(tmp_path):
    env = Env(tmp_path, max_jobs=1, max_waiting=1)
    env.llm.delay = 0.05
    ids = [await env.ready() for _ in range(3)]
    env.desk.write(ME, ids[0])
    env.desk.write(ME, ids[1])
    with pytest.raises(desk_module.TooMany):
        env.desk.write(ME, ids[2])
    for did in ids[:2]:
        await asyncio.sleep(0)
        env.desk.stop(ME, did)
        await env.done(did)
    env.desk.write(ME, ids[2])
    env.desk.stop(ME, ids[2])
    await env.done(ids[2])
