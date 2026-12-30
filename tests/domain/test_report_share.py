"""연구보고서를 공유받은 사람에게 나가는 글 (ADR 0125·0137)."""

from __future__ import annotations

import json

from rra.composition import load_settings
from rra.config_loader import feature_config
from rra.domain.models.final_report import FinalReport
from rra.domain.models.final_report_settings import FinalReportSettings
from rra.domain.rules import report_layout, report_share

LAYOUT = feature_config(load_settings(), "final_report", FinalReportSettings).layout
REFS = [
    {"source": "src2", "block": "b0014", "page": 14},
    {"source": "src1", "block": "b0002", "page": None, "heading": "분석 방법"},
]
CONTENT = {
    "chapters": [{"id": "c1", "title": "서론", "status": "written", "sections": [
        {"id": "s1", "title": "가", "blocks": [
            {"kind": "paragraph", "id": "p1", "refs": REFS, "quote": True, "bold": ["글"],
             "text": "“옮긴 글”은 {{표:o-src2-b0014}}과 같고 {{그림:o-src9-b0001}}은 없다."},
            {"kind": "paragraph", "id": "p2", "text": "자료만 있는 글", "refs": [
                {"source": "src3", "block": "b0001", "page": 3}]},
            {"kind": "table", "id": "o-src2-b0014", "title": "건수", "rows": [[{"text": "7"}]],
             "refs": REFS[:1]},
        ]},
    ]}],
    "references": [
        {"id": "r7", "text": "나 자료", "source_id": "src2"},
        {"id": "r9", "text": "가 자료", "source_id": "src1"},
    ],
}  # fmt: skip
META = {"final_report": {"sources": [
    {"id": s, "name": f"{s}.hwpx", "title": t, "format": "hwpx", "sha": "a" * 64, "size": 1}
    for s, t in (("src1", "가 자료"), ("src2", "나 자료"))
]}}  # fmt: skip


def test_where_it_came_from_is_told_in_words():
    out = report_share.shared(CONTENT, META)
    [p, other, table] = out["chapters"][0]["sections"][0]["blocks"]
    assert [b["refs"][0]["heading"] for b in (p, other, table)] == [
        "[2, 14쪽; 1, 분석 방법]", "뺀 자료 3쪽", "[2, 14쪽]",
    ]  # fmt: skip
    assert "src" not in json.dumps(out)


def test_places_are_renamed_everywhere_and_once():
    out = report_share.shared(CONTENT, META)
    [p, _, table] = out["chapters"][0]["sections"][0]["blocks"]
    assert table["id"] == "table-1" and "{{표:table-1}}" in p["text"]
    assert [(r["id"], r["text"]) for r in out["references"]] == [
        ("r1", "가 자료"), ("r2", "나 자료"),
    ]  # fmt: skip
    assert report_share.shared(out, {}) == out
    shown = report_layout.number(FinalReport.model_validate(out), LAYOUT)
    assert "표 1.1" in shown.text(p["text"]) and "(없어진 그림)" in shown.text(p["text"])


def test_the_shared_body_reads_like_the_file():
    items = report_share.share_items(report_share.shared(CONTENT, META), LAYOUT)
    body = next(i.text for i in items if i.key.startswith("sec"))
    assert "[2, 14쪽; 1, 분석 방법]" in body and "{{" not in body


def test_names_are_those_of_the_file():
    names = report_share.labels(LAYOUT)
    lines = report_layout.bibliographic(FinalReport(), LAYOUT)
    assert list(names["bibliographic"].items()) == [(k, label) for k, label, _ in lines]
