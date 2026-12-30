"""진행·남은 일·이전 판 이름을 세는 규칙 (ADR 0137)."""

from __future__ import annotations

import pytest

from rra.domain.models.final_report import FinalReport
from rra.domain.models.final_report_work import (
    Displaced,
    NumberConflict,
    ReportJob,
    ReportWork,
    Saved,
)
from rra.domain.rules import report_status as rs


@pytest.mark.parametrize(
    ("job", "want"),
    [
        (dict(chapters=["c1", "c2", "c3", "c4"]), (0, 4, 0)),
        (dict(chapters=["c1", "c2"], current="c1", step=1, steps=2), (0, 2, 25)),
        (dict(chapters=["c1", "c2"], done=["c1"], current="c1", step=2, steps=2), (1, 2, 50)),
        (dict(chapters=["c1", "c2"], done=["c1"], skipped=["c2"]), (2, 2, 99)),
        (dict(chapters=["c1", "c2"], skipped=["c9"], failed=["c1"]), (1, 2, 50)),
        (dict(chapters=["c1"], done=["c1"], status="done"), (1, 1, 100)),
        (dict(chapters=[]), (0, 0, 0)),
        (dict(kind="numbers", step=1, steps=4), (1, 4, 25)),
        (dict(kind="numbers", step=4, steps=4), (4, 4, 99)),
    ],
)
def test_progress(job, want):
    got = rs.job_progress(ReportJob(id="j", **job))
    assert (got["done"], got["total"], got["percent"]) == want


def report(*paragraphs: dict) -> FinalReport:
    blocks = [{"kind": "paragraph", "id": f"p{n}", **p} for n, p in enumerate(paragraphs)]
    sections = [{"id": "s1", "title": "가", "blocks": blocks}]
    return FinalReport.model_validate(
        {"chapters": [{"id": "c1", "title": "장", "sections": sections}]}
    )


def conflict(cid: str, chosen: str | None = None) -> NumberConflict:
    return NumberConflict(id=cid, item="막힘 건수", chosen=chosen)


def test_a_chosen_number_is_applied_only_when_nothing_waits_for_it():
    waiting = report({"needs": ["number:n1", "number:n2"]})
    both = ReportWork(number_conflicts=[conflict("n1", "52건"), conflict("n2")])
    assert rs.number_targets(waiting, both) == [] and rs.applied_numbers(waiting, both) == set()
    ready = ReportWork(number_conflicts=[conflict("n1", "52건"), conflict("n2", "3건")])
    assert [i for _, _, i in rs.number_targets(waiting, ready)] == [["n1", "n2"]]
    assert rs.applied_numbers(waiting, ready) == set()
    assert rs.applied_numbers(report({"text": "글"}), ready) == {"n1", "n2"}


def test_what_is_told_from_the_state():
    now = report(
        {"needs": ["number:n9"]},
        {"text": "글", "refs": [{"source": "src9", "block": "b1"}]},
        {"text": "글", "checks": [{"text": "글", "reason": "견주어 보십시오"}]},
    )
    work = ReportWork(displaced=[Displaced(id="d1", title="배수로", text="내 글")])
    told = [m.reason for m in rs.notices(now, work)]
    assert [any(w in r for r in told) for w in ("다르지 않습니다", "뺀 자료", "빠졌습니다")] == [
        True
    ] * 3
    assert rs.checks_pending(now) == 1
    assert rs.notices(report({"text": "글"}), ReportWork()) == []


def test_version_names():
    def saved(n, by, job=""):
        return n, Saved(version=n, by=by, job=job)

    got = rs.version_labels(
        [
            (1, None), saved(2, "outline"), saved(3, "write", "j1"), saved(4, "write", "j1"),
            saved(5, "write", "j2"), (6, Saved(version=5, by="write", job="j2")),
            saved(7, "numbers", "j3"),
        ]
    )  # fmt: skip
    assert got == [
        "보고서 만들기", "쓰기 전 (목차 확정)", "글 쓰기", "다시 쓰기 전 (글 쓰기)",
        "글 쓰기", "고른 숫자로 다시 쓰기 전 (직접 저장)", "고른 숫자로 다시 쓰기",
    ]  # fmt: skip


def test_what_rests_on_each_source_is_counted_once_per_block():
    def ref(source, block):
        return {"source": source, "block": block}

    both = [ref("src1", "b0001"), ref("src1", "b0002"), ref("src2", "b0001")]
    blocks = [
        {"kind": "paragraph", "id": "p1", "text": "글", "refs": both},
        {"kind": "table", "id": "t1", "rows": [[{"text": "칸"}]], "refs": [ref("src2", "b0003")]},
    ]
    section = {"id": "s1", "title": "절", "blocks": blocks}
    made = FinalReport.model_validate({"chapters": [{"id": "c1", "sections": [section]}]})
    assert rs.used_counts(made) == {
        "src1": {"paragraphs": 1, "objects": 0},
        "src2": {"paragraphs": 1, "objects": 1},
    }
