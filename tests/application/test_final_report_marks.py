"""고른 숫자의 표시와 사람이 고친 글 — 쓰기·되돌리기·목차를 섞어도 (ADR 0137)."""

from __future__ import annotations

import asyncio
import json
import random
import re

import pytest

from rra.application.services import final_report_desk as desk_module
from rra.application.services.final_report_desk import ReportRejected
from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.compare_report import PARTLY, STOPPED, CompareReport
from rra.application.usecases.report_calls import Budget
from rra.application.usecases.sort_numbers import SortNumbers
from rra.domain.models.final_report_settings import WritingSettings
from rra.domain.rules import number_marks, report_layout, report_status
from rra.domain.rules import report_writing as rw
from rra.domain.rules.report_notices import NUMBER_LEFT, NUMBER_OPEN
from tests.application.test_final_report_desk import (
    CFG,
    ME,
    B,
    Env,
    env,  # noqa: F401
    paragraph,
    picked,
    texts,
    written,
)
from tests.fakes_final_report import FakeFinalReportRenderer
from tests.tools.report_docs import doc, table

SAID = "셋째 해의 막힘 건수는 52건이다."


def notes(env, pid: str) -> list[tuple[str, str]]:  # noqa: F811
    [p] = [p for _, p in report_layout.paragraphs(env.report(did_of(env))) if p.id == pid]
    return [(n.text, n.reason) for n in p.checks]


def did_of(env) -> str:  # noqa: F811
    return env.did


async def with_mine(env, text: str = SAID) -> str:  # noqa: F811
    """고르지 않은 값을 쓴 내 문단이 있고 56건을 골랐다."""
    env.did = did = await written(env)
    env.edit(did, lambda c: c["chapters"][-1]["sections"][0]["blocks"].append(
        paragraph("mine", text)))  # fmt: skip
    env.desk.choose_number(ME, did, env.number(did), base_version=env.version(did), value="56건")
    return did


def erase(content) -> None:
    for c in content["chapters"]:
        for s in c["sections"]:
            for b in s["blocks"]:
                if b["kind"] == "paragraph":
                    b["checks"] = []


async def test_a_mark_comes_back_when_an_older_version_does(env):  # noqa: F811
    did = await with_mine(env)
    marked = env.version(did)
    env.edit(did, erase)
    looked = env.version(did)
    assert notes(env, "mine") == [] and env.work(did).dismissed.keys() == {"mine"}
    env.edit(did, lambda c: c["front"].update(title="다른 제목"))
    assert notes(env, "mine") == []  # 다른 것을 고쳐 저장해도 되살아나지 않는다
    for version in (looked, marked):  # 되돌린 글은 다시 본다
        await env.desk.restore(ME, did, base_version=env.version(did), version=version)
        assert notes(env, "mine") == [(SAID, NUMBER_LEFT)]
        assert not env.work(did).dismissed


async def test_a_version_from_before_the_choice_is_marked_too(env):  # noqa: F811
    env.did = did = await written(env)
    env.edit(did, lambda c: c["chapters"][-1]["sections"][0]["blocks"].append(
        paragraph("mine", SAID)))  # fmt: skip
    old = env.version(did)
    env.desk.choose_number(ME, did, env.number(did), base_version=old, value="56건")
    await env.desk.restore(ME, did, base_version=env.version(did), version=old)
    assert notes(env, "mine") == [(SAID, NUMBER_LEFT)]


async def test_a_source_added_later_that_disagrees_marks_what_was_written(env):  # noqa: F811
    env.did = did = await written(env, b"a")
    assert any("52건" in t for t in texts(env.report(did)))
    await env.desk.add_source(ME, did, "나중.hwpx", b"b")
    [(text, reason)] = [
        (n.text, n.reason) for _, p in report_layout.paragraphs(env.report(did)) for n in p.checks
        if "52건" in n.text and not _.startswith("summary")
    ]  # fmt: skip
    assert reason == NUMBER_OPEN and "52건" in text
    made = await env.desk.render(ME, did)
    assert "number_open" in [n.code for n in made.notices]


async def test_what_only_a_person_can_fix_is_said_so(env):  # noqa: F811
    did = await with_mine(env)
    env.desk.rewrite_numbers(ME, did)
    await env.done(did)
    with pytest.raises(ReportRejected, match="직접"):
        env.desk.rewrite_numbers(ME, did)
    env.edit(did, lambda c: c["chapters"][-1]["sections"][0]["blocks"].pop())
    with pytest.raises(ReportRejected, match="없습니다"):
        env.desk.rewrite_numbers(ME, did)


def table_notes(report) -> list[str]:
    return [n for b in report_layout.reading_blocks(report) if b.kind == "table" for n in b.notes]


async def test_a_table_line_reaches_the_file_but_is_not_kept(env):  # noqa: F811
    env.docs[b"a"] = doc(
        "1. 배수로", "1.1 해마다의 건수", SAID,
        table("해마다의 막힘 건수", [["해", "막힘 건수"], ["셋째 해", "52건"]]),
        title="첫째 자료",
    )  # fmt: skip
    did = await written(env, b"a", b"b")
    number = env.work(did).number_conflicts[0].id
    env.desk.choose_number(ME, did, number, base_version=env.version(did), value="56건")
    seen = []

    class Renderer(FakeFinalReportRenderer):
        def render(self, report, *rest):
            seen.append(report)
            return super().render(report, *rest)

    env.desk._renderer = Renderer()
    made = await env.desk.render(ME, did)
    [note] = table_notes(seen[0])
    assert "첫째 자료" in note and "52건" in note and "56건" in note
    assert "number_objects" in [n.code for n in made.notices]
    assert "고른 숫자와 다릅니다" not in json.dumps(env.doc(did).content, ensure_ascii=False)
    env.desk.choose_number(ME, did, number, base_version=env.version(did), value="52건")
    await env.desk.render(ME, did)
    assert not table_notes(seen[1])


# ── 쓰는 사이 ─────────────────────────────────────────────
async def test_a_paragraph_changed_while_numbers_are_rewritten_is_kept(env):  # noqa: F811
    did = await picked(env)
    answer, changed = env.llm.complete, []

    async def meanwhile(prompt, **kw):
        if not changed:
            [target, *_] = report_status.number_targets(env.report(did), env.work(did))
            changed.append(target[1].id)

            def mine(content):
                for c in content["chapters"]:
                    for s in c["sections"]:
                        for b in s["blocks"]:
                            if b["id"] == changed[0]:
                                b["text"] = "그 사이 내가 채운 글이다."

            env.edit(did, mine)
        return await answer(prompt, **kw)

    env.llm.complete = meanwhile
    env.desk.rewrite_numbers(ME, did)
    await env.done(did)
    assert changed
    [p] = [p for _, p in report_layout.paragraphs(env.report(did)) if p.id == changed[0]]
    assert p.text == "그 사이 내가 채운 글이다." and p.origin == "user"


async def test_after_going_back_the_apps_own_text_is_not_taken_for_the_users(env):  # noqa: F811
    did = await written(env)
    env.edit(did, lambda c: c["front"].update(title="내가 고친 제목"))  # 지워지지 않는 판
    old, before = env.version(did), env.report(did)
    answer = env.llm.complete

    async def shorter(prompt, **kw):
        raw = await answer(prompt, **kw)
        return re.sub(r"막힘은 비 온 뒤에 늘었다\.", "비 온 뒤에 막힘이 늘었다.", raw)

    env.llm.complete = shorter
    env.desk.write(ME, did, [c.id for c in before.chapters])
    await env.done(did)
    assert env.report(did).chapters != before.chapters
    await env.desk.restore(ME, did, base_version=env.version(did), version=old)
    assert env.report(did).chapters == before.chapters
    env.desk.write(ME, did, [c.id for c in before.chapters])
    job = await env.done(did)
    assert job.status == "done" and not job.skipped and "직접 고친" not in job.message
    assert env.report(did).chapters != before.chapters


# ── 값만 같은 수를 AI 에 묻기 ───────────────────────────────
class Teller:
    def __init__(self, same: str):
        self.same, self.prompts = same, []

    async def complete(self, prompt, **_kw) -> str:
        self.prompts.append(prompt)
        ids = re.findall(r'<s id="(s\d+)"', prompt)
        if not self.same:
            return "모르겠습니다"
        return json.dumps({"answers": [{"s": i, "same": self.same} for i in ids]})


@pytest.mark.parametrize(("same", "marks"), [("no", 0), ("yes", 1), ("unsure", 1), ("", 1)])
async def test_only_a_clear_no_takes_the_mark_off(env, same, marks):  # noqa: F811
    text = "막힘 신고 52건을 살폈다."
    did = await with_mine(env, text)
    # 사람이 쓴 문단은 근거가 없다 — 그 자료를 근거로 삼은 문단처럼 만든다
    assert notes(env, "mine")
    env.desk._sorter = SortNumbers(ArgonFirst(None, Teller(same)), "", env.cfg.numbers)
    env.desk.rewrite_numbers(ME, did)
    job = await env.done(did)
    assert len(notes(env, "mine")) == marks, job
    [mine] = [p for _, p in report_layout.paragraphs(env.report(did)) if p.id == "mine"]
    assert mine.text == text


async def test_no_answer_about_the_number_can_be_asked_again(env, monkeypatch):  # noqa: F811
    """어느 항목의 수인지 묻지 못했으면 직접 고칠 자리로 굳히지 않는다."""
    env.docs[b"a"] = doc("1. 점검", "교량 받침의 진동 기준은 4.5mm/s이다.", title="첫째 자료")
    env.docs[b"b"] = doc("1. 점검", "진동 관리 기준은 5.0mm/s로 정하였다.", title="둘째 자료")
    env.did = did = await written(env)
    [c] = env.work(did).number_conflicts
    assert not c.sure
    monkeypatch.setattr(number_marks.number_conflicts, "concerns", lambda *_a: None)  # 모르겠다
    env.desk.choose_number(ME, did, c.id, base_version=env.version(did), value="5.0mm/s")
    waiting = number_marks.unclear(env.report(did), env.work(did), chosen_only=True)
    assert waiting
    env.desk._sorter = SortNumbers(ArgonFirst(None, Teller("")), "", env.cfg.numbers)
    before, asked = env.report(did), []

    async def counted(*args, **_kw):
        asked.append(args)

    monkeypatch.setattr(env.desk._compose, "again", counted)
    env.desk.rewrite_numbers(ME, did)
    job = await env.done(did)
    # 묻지 못한 문단은 다시 쓰지 않고, 글도 그대로 둔다
    assert not asked and env.report(did).chapters == before.chapters
    held = {p.id for _, p in report_layout.paragraphs(env.report(did)) if "hand" in p.needs}
    assert job.status == "failed" and not held & {u.paragraph for u in waiting}


async def test_silence_is_counted_and_the_rest_is_not_asked():
    llm = Teller("")
    cfg = CFG.numbers
    sorter = SortNumbers(ArgonFirst(None, llm), "", cfg.model_copy(update={"target_batch": 1}), 2)
    c = number_marks.NumberConflict(id="n1", item="건수")
    items = [number_marks.Unclear("p1", "", f"{n}건이다.", c) for n in range(5)]
    budget = Budget(100)
    got = await sorter(items, {}, budget)
    assert got.silent and not got.same and not got.other and budget.silent == 1


# ── 견주는 AI 가 멈출 때 ─────────────────────────────────────
def doubted() -> list[rw.Checked]:
    cfg = WritingSettings()
    out = []
    for n in range(4):
        ref = rw.Ref(source="src1", block=f"b{n}")
        source = f"{n + 2}번 창구의 불편은 봄에 늘었다."
        bundle = rw.Bundle((rw.Passage("p1", "src1", f"b{n}", source, (source,), ref),))
        text = f"{n + 2}번 창구의 불편은 모두 봄에 늘었다."
        out.append(rw.check(rw.Answer(text, ("p1",)), bundle, (), cfg))
    assert all(c.checks and not c.checks[0][1][0].sure for c in out)
    return out


class Judge:
    def __init__(self, silent: bool = False):
        self.silent, self.calls = silent, 0

    async def complete(self, prompt, **_kw) -> str:
        self.calls += 1
        if self.silent:
            return "아니요"
        ids = re.findall(r'<s id="(s\d+)"', prompt)
        return json.dumps({"answers": [{"s": i, "found": []} for i in ids]})


def comparer(llm, **more) -> CompareReport:
    cfg = CFG.compare
    return CompareReport(ArgonFirst(None, llm), "", cfg.model_copy(update=more))


async def test_sentences_over_the_limit_keep_their_doubts_and_are_told():
    judge = comparer(Judge(), batch_sentences=1, max_calls_per_chapter=2)
    got, [told] = await judge(doubted(), "c1", "장", Budget(100), asyncio.Semaphore(1), False)
    assert [bool(c.checks) for c in got] == [False, False, True, True] and told.reason == PARTLY
    # 작업 전체의 호출 상한에 닿아도 같다
    judge = comparer(Judge(), batch_sentences=1)
    got, [told] = await judge(doubted(), "c1", "장", Budget(1), asyncio.Semaphore(1), False)
    assert [bool(c.checks) for c in got] == [False, True, True, True] and told.reason


async def test_after_silence_the_rest_of_the_job_is_not_compared():
    llm, budget = Judge(silent=True), Budget(100)
    judge = comparer(llm, batch_sentences=1, stop_after_silent=2)
    got, [told] = await judge(doubted(), "c1", "장", budget, asyncio.Semaphore(1), False)
    asked = llm.calls
    assert all(c.checks for c in got) and told.reason == STOPPED
    got, [told] = await judge(doubted(), "c2", "다음 장", budget, asyncio.Semaphore(1), False)
    assert llm.calls == asked and all(c.checks for c in got) and told.reason == STOPPED


def reasons(c: rw.Checked) -> str:
    return " ".join(rw.report_checks.reason(d) for _, d in c.checks)


def plain_ones(count: int = 2) -> rw.Checked:
    """규칙이 아무것도 찾지 못한 문장으로만 된 문단."""
    said = ["창구의 불편은 봄에 많이 늘었다.", "표지의 글씨는 흐려서 읽기 어렵다."][:count]
    source = "봄에는 창구의 불편이 많이 늘었다. 글씨가 흐려서 표지를 읽기 어렵다."
    ref = rw.Ref(source="src1", block="b1")
    bundle = rw.Bundle((rw.Passage("p1", "src1", "b1", source, (source,), ref),))
    made = rw.check(rw.Answer(" ".join(said), ("p1",)), bundle, (), WritingSettings())
    assert made.kept == tuple(said) and not made.checks
    return made


@pytest.mark.parametrize("how", ["silent", "over", "partly"])
async def test_what_was_not_compared_says_so_once_a_paragraph(how):
    """규칙이 찾은 것이 없어도, 아무도 견주지 않은 문단이 알림 없이 남지 않는다."""

    class Half(Judge):
        async def complete(self, prompt, **_kw) -> str:
            return json.dumps({"answers": [{"s": "s1", "found": []}]})

    llm = {"silent": Judge(silent=True), "over": Judge(), "partly": Half()}[how]
    judge = comparer(llm, **({"max_calls_per_chapter": 0} if how == "over" else {}))
    [got], _ = await judge([plain_ones()], "c1", "장", Budget(100), asyncio.Semaphore(1), False)
    assert reasons(got).count(rw.report_checks.UNCOMPARED) == 1
    assert got.checks[0][0] == got.kept[1 if how == "partly" else 0]
    # 견준 문단에는 없다
    judge = comparer(Judge())
    [got], _ = await judge([plain_ones()], "c1", "장", Budget(100), asyncio.Semaphore(1), False)
    assert not got.checks


async def test_a_summary_paragraph_says_it_once_too():
    judge = comparer(Judge(silent=True))
    every = [plain_ones(1), plain_ones(1)]
    got, _ = await judge(every, "summary.result", "요약문", Budget(9), asyncio.Semaphore(1), True)
    assert all(rw.report_checks.UNCOMPARED in reasons(c) for c in got)
    [one] = rw.joined(got, 1000)
    assert reasons(one).count(rw.report_checks.UNCOMPARED) == 1


# ── 무작위 ───────────────────────────────────────────────
@pytest.mark.parametrize("seed", range(40))
async def test_nothing_the_user_wrote_is_lost_and_no_number_is_silent(tmp_path, seed):
    """고치기·지우기·쓰기·이어서 쓰기·숫자 고르기·다시 쓰기·목차 재확정·되돌리기를 섞는다."""
    pick = random.Random(seed)
    env = Env(tmp_path)  # noqa: F811
    env.docs[b"b"] = B
    did = await written(env)
    mine: set[str] = set()
    kept: dict[int, set[str]] = {}
    count = 0

    def spots(content) -> list[list[dict]]:
        return [s["blocks"] for c in content["chapters"] for s in c["sections"]]

    def add(content):
        text = f"내가 쓴 {count}번째 글이다."
        if pick.random() < 0.4:
            text = f"{text} {SAID}"
        pick.choice(spots(content)).append(paragraph(f"mine-{count}", text))
        mine.add(text.split(" 셋째")[0])

    def delete(content):
        rows = pick.choice([r for r in spots(content) if r] or [[]])
        if rows:
            gone = rows.pop(pick.randrange(len(rows)))
            mine.difference_update([t for t in mine if t in gone.get("text", "")])

    async def rewrite():
        try:
            env.desk.rewrite_numbers(ME, did)
        except ReportRejected:
            return
        await env.done(did)

    async def cut_and_go_on():
        env.desk.write(ME, did, [c.id for c in env.report(did).chapters])
        env.llm.delay = 0.002
        await env.until(did, lambda j: len(j.done) + len(j.skipped) >= 1 or j.status == "done")
        env.runner.cancel(desk_module.job_key(did))
        await env.done(did)
        env.llm.delay = 0
        env.desk.write(ME, did)
        await env.done(did)

    async def outline():
        if pick.random() < 0.5:
            await env.desk.propose(ME, did)
        view = await env.desk.outline(ME, did)
        plan = view.plan.model_copy(deep=True)
        pick.shuffle(plan.chapters[1:-1])
        if len(plan.chapters) > 3 and pick.random() < 0.5:
            plan.chapters.pop(pick.randrange(1, len(plan.chapters) - 1))
        await env.desk.confirm(ME, did, base_version=env.version(did), plan=plan)

    for _ in range(9):
        count += 1
        step = pick.choice("add add delete write goon choose rewrite outline restore".split())
        if step == "add":
            env.edit(did, add)
        elif step == "delete":
            env.edit(did, delete)
        elif step == "write":
            try:
                env.desk.write(ME, did, [c.id for c in env.report(did).chapters])
            except ReportRejected:
                continue
            await env.done(did)
        elif step == "goon":
            try:
                await cut_and_go_on()
            except ReportRejected:
                env.llm.delay = 0
        elif step == "choose" and env.work(did).number_conflicts:
            value = pick.choice(["52건", "56건", None])
            env.desk.choose_number(
                ME, did, env.number(did), base_version=env.version(did), value=value
            )
        elif step == "rewrite":
            await rewrite()
        elif step == "outline":
            await outline()
        elif step == "restore" and kept:
            version = pick.choice(sorted(kept))
            if any(d.version == version for d, _ in env.desk.versions(ME, did)):
                await env.desk.restore(ME, did, base_version=env.version(did), version=version)
                mine = set(kept[version])
        kept[env.version(did)] = set(mine)
        report, work = env.report(did), env.work(did)
        here = " ".join(
            [p.text for _, p in report_layout.paragraphs(report)] + [d.text for d in work.displaced]
        )
        assert all(t in here for t in mine), (seed, step)
        for c in work.number_conflicts:
            lost = {"52건": "56건", "56건": "52건"}.get(c.chosen or "")
            for _, p in report_layout.paragraphs(report) if lost else ():
                noted = {n.text for n in p.checks}
                for s in p.text.split(". "):
                    if lost in s and "막힘 건수" in s:
                        assert any(s.rstrip(".") in n for n in noted), (seed, step, s)
