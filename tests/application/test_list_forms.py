"""서식 목록 유스케이스 (ADR 0090) — 등록 정보와 렌더 포트만 본다 (가짜 렌더러)."""

from __future__ import annotations

from rra.application.ports.renderer import RenderRejected
from rra.application.usecases.list_forms import ORIGINAL_NEEDED, ListForms
from tests.fakes import FakeFormRenderer
from tests.form_helpers import spec_of


def test_listing_summarises_each_form():
    spec = spec_of()
    rows = ListForms({spec.id: spec}, FakeFormRenderer())()
    assert len(rows) == 1
    row = rows[0]
    assert (row.id, row.number, row.name) == ("test_form", "시험 별지 제99호서식", "시험 검토서")
    assert (row.basis, row.revised) == ("제1조", "2026.01.01.")
    assert (row.sections, row.required) == (10, 2)
    assert row.inherits == ["proposal"] and row.doc_kind == "feasibility_review"
    assert not row.has_original and row.original_status == ORIGINAL_NEEDED


def test_listing_reports_cells_the_registry_cannot_find():
    spec = spec_of()
    renderer = FakeFormRenderer(originals=["test_form"], unfilled={"test_form": ["project"]})
    row = ListForms({spec.id: spec}, renderer)()[0]
    assert row.has_original and row.unfilled == ["project"]
    assert row.original_status == "원본 있음 — 칸 확인 필요 1건"
    ok = ListForms({spec.id: spec}, FakeFormRenderer(originals=["test_form"]))()[0]
    assert ok.original_status == "원본 있음"


def test_unreadable_original_does_not_break_the_listing():
    class Broken(FakeFormRenderer):
        def unfilled(self, spec):
            raise RenderRejected("읽을 수 없음")

    spec = spec_of()
    row = ListForms({spec.id: spec}, Broken(originals=["test_form"]))()[0]
    assert row.original_error == "RenderRejected"
    assert row.original_status == "원본 있음 — 읽지 못함"
