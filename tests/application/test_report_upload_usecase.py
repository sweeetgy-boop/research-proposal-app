"""보고서 한글 파일 올리기 유스케이스 (ADR 0110) — 가짜 읽기 포트·가짜 작업 문서 저장.
자료는 지어낸 것이다."""

from __future__ import annotations

from typing import Any

import pytest

from rra.application.ports import DocFileRejected
from rra.application.ports.report_reader import READ_CODES, ReportReaderPort, ReportUnreadable
from rra.application.services.project_manager import DocConflict
from rra.application.usecases.read_report_hwpx import ReadReportHwpx
from rra.application.usecases.report_upload import NotAReport, ReportUploadDesk, doc_title
from rra.domain.models.project import WorkDoc
from rra.domain.models.report_upload import ReportRead, ReportsSettings
from rra.domain.rules import forms as form_rules
from rra.domain.rules import report_phase as phase_rules
from rra.domain.rules import report_upload as rules
from tests.fakes_reports import report_spec

NOW = "2026-12-22T09:00:00+00:00"
ZIP = b"PK\x03\x04" + b"x" * 40


@pytest.fixture(scope="module")
def spec():
    return report_spec()


def a_read(spec, **over: Any) -> ReportRead:
    values = form_rules.normalize(
        spec, {"project_title": "지어낸 과제", "goal": ["지어낸 목표."], **over.pop("values", {})}
    )
    base = {
        "values": values,
        "read": [k for k, v in values.items() if v],
        "recognized": True,
        "title": values["project_title"],
    }
    return ReportRead(**{**base, **over})


class CannedReader:
    """ReportReaderPort 대역 — 정해 둔 결과를 돌려준다."""

    def __init__(self, result: ReportRead | Exception):
        self.result, self.calls = result, 0

    async def read(self, data: bytes) -> ReportRead:
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class Saved:
    def __init__(self, doc, saved=True):
        self.doc, self.saved = doc, saved


class FakeProjects:
    def __init__(self, *, refuse_file: bool = False):
        self.docs: dict[str, WorkDoc] = {}
        self.files: dict[tuple[str, str], bytes] = {}
        self.refuse_file = refuse_file

    def create_doc(self, owner, *, kind, title, project_id, form_id, content, meta):
        doc = WorkDoc(
            id=f"d-{len(self.docs):012d}",
            user=owner,
            kind=kind,
            title=title,
            project_id=project_id,
            form_id=form_id,
            content=content,
            meta=meta,
            created_at=NOW,
            updated_at=NOW,
        )
        self.docs[doc.id] = doc
        return doc

    def save_file(self, owner, doc_id, name, data):
        if self.refuse_file:
            raise DocFileRejected("첨부 파일이 너무 큽니다.")
        self.files[(doc_id, name)] = data

    def delete_doc(self, owner, doc_id):
        del self.docs[doc_id]

    def save_doc(self, owner, doc_id, *, base_version, content, meta):
        doc = self.docs[doc_id]
        if base_version != doc.version:
            raise DocConflict("다른 창에서 먼저 저장했습니다.")
        doc = doc.model_copy(update={"content": content, "meta": meta, "version": doc.version + 1})
        self.docs[doc_id] = doc
        return Saved(doc)


def desk_of(spec, result, projects=None) -> tuple[ReportUploadDesk, FakeProjects, CannedReader]:
    projects = projects or FakeProjects()
    reader = CannedReader(result)
    desk = ReportUploadDesk(
        projects=projects,
        read_hwpx=ReadReportHwpx(reader, max_bytes=1000),
        spec=spec,
        settings=ReportsSettings(),
    )
    return desk, projects, reader


# ── 읽기 입구 ──────────────────────────────────────────────
def test_port_shape_and_codes(spec):
    assert isinstance(CannedReader(a_read(spec)), ReportReaderPort)
    assert ReportUnreadable("모르는 코드").code == "unreadable"
    assert {"wrong_form", "blank_form", "too_large"} <= set(READ_CODES)


@pytest.mark.parametrize(
    ("data", "code"),
    [(b"", "empty"), (b"PK\x03\x04" + b"x" * 2000, "too_large"), (b"hello", "not_hwpx")],
)
async def test_size_and_magic_are_checked_before_the_reader(spec, data, code):
    reader = CannedReader(a_read(spec))
    with pytest.raises(ReportUnreadable) as err:
        await ReadReportHwpx(reader, max_bytes=1000)(data)
    assert err.value.code == code and reader.calls == 0


async def test_wrong_form_and_blank_form_are_refusals(spec):
    wrong = ReadReportHwpx(CannedReader(a_read(spec, recognized=False)))
    with pytest.raises(ReportUnreadable) as err:
        await wrong(ZIP)
    assert err.value.code == "wrong_form"
    blank = ReadReportHwpx(CannedReader(a_read(spec, read=[])))
    with pytest.raises(ReportUnreadable) as err:
        await blank(ZIP)
    assert err.value.code == "blank_form"
    assert (await ReadReportHwpx(CannedReader(a_read(spec)))(ZIP)).title == "지어낸 과제"


# ── 새 보고서 ──────────────────────────────────────────────
async def test_create_makes_the_same_report_doc_as_pasting(spec):
    read = a_read(spec, not_found=["papers"], too_long=["results"], unclear={"field": "no_mark"})
    desk, projects, _ = desk_of(spec, read)
    doc, got = await desk.create("staff:a", ZIP, "p-aaaaaaaaaaaa", "interim")
    assert got is read
    assert doc.kind == "report" and doc.form_id == "bylaw_annex06"
    assert doc.project_id == "p-aaaaaaaaaaaa" and doc.title == "중간 보고서 — 지어낸 과제"
    # 내용 꼴은 붙여넣기로 만든 보고서와 같다 — 값과 중간·완료뿐
    assert set(doc.content) == {"values", "report_phase"}
    assert doc.content["report_phase"] == "interim"
    assert doc.content["values"]["goal"] == ["지어낸 목표."]
    phase_rules.report_content("report", doc.content)  # 공용 경로의 저장 규칙을 지난다
    assert projects.files == {(doc.id, "original.hwpx"): ZIP}
    found = doc.meta[rules.META_KEY]
    assert found["too_long"] == ["results"] and found["unclear"] == {"field": "no_mark"}
    assert "지어낸" not in repr(doc.meta)  # meta 에는 항목 key 만


async def test_create_needs_a_phase_and_a_readable_file(spec):
    desk, projects, reader = desk_of(spec, a_read(spec))
    with pytest.raises(phase_rules.ReportPhaseError):
        await desk.create("staff:a", ZIP, "p-aaaaaaaaaaaa", "둘 다")
    assert reader.calls == 0 and projects.docs == {}
    desk, projects, _ = desk_of(spec, ReportUnreadable("unsafe"))
    with pytest.raises(ReportUnreadable):
        await desk.create("staff:a", ZIP, "p-aaaaaaaaaaaa", "final")
    assert projects.docs == {} and projects.files == {}


async def test_create_leaves_nothing_when_the_original_cannot_be_kept(spec):
    desk, projects, _ = desk_of(spec, a_read(spec), FakeProjects(refuse_file=True))
    with pytest.raises(DocFileRejected):
        await desk.create("staff:a", ZIP, "p-aaaaaaaaaaaa", "final")
    assert projects.docs == {}


def test_doc_title_falls_back_to_the_kind_name():
    assert doc_title("final", "") == "완료 보고서"
    assert doc_title("interim", "  지어낸   과제 ") == "중간 보고서 — 지어낸 과제"
    assert len(doc_title("final", "가" * 300)) == 80


# ── 다시 올리기 ────────────────────────────────────────────
async def test_replace_swaps_values_and_keeps_the_rest(spec):
    desk, projects, _ = desk_of(spec, a_read(spec))
    doc, _ = await desk.create("staff:a", ZIP, "p-aaaaaaaaaaaa", "interim")
    kept = doc.model_copy(
        update={"content": {**doc.content, "note": "남길 칸"}, "meta": {**doc.meta, "x": 1}}
    )
    projects.docs[doc.id] = kept
    desk.read_hwpx.reader.result = a_read(spec, values={"goal": ["새 목표."], "lead": "새 이름"})
    saved, read = await desk.replace("staff:a", kept, ZIP + b"2", base_version=1)
    new = saved.doc
    assert new.version == 2 and new.content["values"]["goal"] == ["새 목표."]
    assert new.content["report_phase"] == "interim" and new.content["note"] == "남길 칸"
    assert new.meta["x"] == 1 and new.meta[rules.META_KEY]["read"] == read.read
    assert projects.files[(doc.id, "original.hwpx")] == ZIP + b"2"
    saved, _ = await desk.replace("staff:a", new, ZIP, base_version=2, phase="final")
    assert saved.doc.content["report_phase"] == "final"


async def test_replace_checks_version_kind_and_file_first(spec):
    desk, projects, reader = desk_of(spec, a_read(spec))
    doc, _ = await desk.create("staff:a", ZIP, "p-aaaaaaaaaaaa", "interim")
    with pytest.raises(DocConflict):
        await desk.replace("staff:a", doc, ZIP + b"2", base_version=7)
    assert projects.files[(doc.id, "original.hwpx")] == ZIP  # 원본도 그대로
    other = doc.model_copy(update={"kind": "research_plan", "form_id": "bylaw_annex03"})
    with pytest.raises(NotAReport):
        await desk.replace("staff:a", other, ZIP, base_version=1)
    reader.result = ReportUnreadable("wrong_form")
    with pytest.raises(ReportUnreadable):
        await desk.replace("staff:a", doc, ZIP, base_version=1)
    assert projects.docs[doc.id].version == 1
