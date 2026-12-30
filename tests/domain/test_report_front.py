"""앞붙이 값 찾기와 참고문헌 (ADR 0137) — 지어낸 이름뿐이다."""

from __future__ import annotations

import time

from rra.composition import load_settings
from rra.config_loader import feature_config
from rra.domain.models.final_report import Front
from rra.domain.models.final_report_settings import FinalReportSettings
from rra.domain.models.final_report_work import SourceEntry
from rra.domain.rules import report_front as rf
from tests.tools.report_docs import doc, table

CFG = feature_config(load_settings(), "final_report", FinalReportSettings)


def found(*items, **kw):
    return {(f.key, f.value): f for f in rf.find({"src1": doc(*items, **kw)}, CFG)}


def test_values_come_from_label_lines_and_tables_only():
    got = found(
        "1. 개요",
        "연구기간 : 2026. 1. ~ 2026. 12.",
        "이 글은 연구기간 동안 살핀 것이다.",
        table("개요", [["연구책임자", "홍길동"]]),
    )
    assert ("period", "2026. 1. ~ 2026. 12.") in got
    assert got[("researchers", "홍길동")].role and len(got) == 2


def test_a_line_that_is_not_a_name_names_nobody():
    assert rf.people("홍길동(가 연구실), 임꺽정") == ["홍길동(가 연구실)", "임꺽정"]
    assert rf.people("홍길동, 추후 정함 예정") == []


def test_accept_puts_only_what_the_user_chose():
    got = found("1. 개요", "연구기간 : 한 해", "연구책임자 : 홍길동(가 연구실)")
    person = got[("researchers", "홍길동(가 연구실)")]
    front, refs = rf.accept(Front(title="제목"), {}, [person, person])
    assert front.period == "" and front.title == "제목"
    [r] = front.researchers
    assert (r.name, r.affiliation, bool(r.role)) == ("홍길동", "가 연구실", True)
    assert refs["researchers"][0].block == person.ref.block


def test_references_name_used_sources_and_their_own_lists():
    docs = {
        "src1": doc("1. 가", "글이다.", "참고문헌", "[1] 지어낸 책, 첫째 권", title="첫째 자료"),
        "src2": doc("1. 나", "글이다."),
    }
    entries = [SourceEntry(id="src1", name="비밀이름.hwpx"), SourceEntry(id="src2", name="다.pdf")]
    refs = rf.references(docs, entries, ["src1"], CFG)
    assert [(r.text, r.source_id) for r in refs] == [
        ("첫째 자료.", "src1"),
        ("지어낸 책, 첫째 권", None),
    ]
    # 제목을 모르면 파일 이름을 적지 않는다 — 참고문헌은 문서 밖으로 나간다
    [r] = rf.references(docs, entries, ["src2"], CFG)
    assert "다.pdf" not in r.text and "직접" in r.text


def test_a_line_of_spaces_takes_no_time():
    lines = (" " * 200_000, "가" + " " * 200_000 + "나", "과업명 " + " " * 200_000 + ": 막힘 조사")
    started = time.perf_counter()
    got = [list(rf.pairs("src1", doc("1. 가", line))) for line in lines]
    assert time.perf_counter() - started < 2
    assert not got[0] and not got[1]
