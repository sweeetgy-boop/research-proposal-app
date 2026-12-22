"""보고서 한글 파일 올리기 (ADR 0110) — 올린 별지 제6호서식 HWPX → 보고서 문서의 칸 값.

    desk = ReportUploadDesk(projects=…, read_hwpx=ReadReportHwpx(…), spec=…, settings=…)
    doc, read = await desk.create(owner, data, project_id, phase)      # 새 보고서 문서
    saved, read = await desk.replace(owner, doc, data, base_version)   # 있는 보고서에 다시 올리기

- 문서는 과제 폴더의 보고서 그대로다: 종류 `report`, 서식 `bylaw_annex06`, 내용
  `{values, report_phase}` — 붙여넣기로 만든 보고서와 꼴이 같다(새 문서 종류·새 내용 칸 없음).
  읽은 결과(항목 key·사유 코드만, 글 없음)는 `meta.report_upload`, 올린 원본은 그 문서의
  `files/original.hwpx`(보관만 — 내려받는 경로는 없다).
- 다시 올리면 값은 **파일의 것으로 통째로 바뀐다**(화면이 먼저 확인을 받는다). `base_version` 이
  지금 버전과 다르면 `DocConflict`. 앞 버전은 문서 버전 기록에 남는다.
- 읽지 못하면 아무것도 만들거나 바꾸지 않는다(`ReportUnreadable`).
- 소유 확인은 부르는 쪽(REST `ctx.own_project`·`own_doc`) 몫이다. AI 를 부르지 않는다.
"""

from __future__ import annotations

from typing import Any

from rra.application.ports import DocFileRejected
from rra.application.usecases.read_report_hwpx import ReadReportHwpx
from rra.domain.models.form import FormSpec
from rra.domain.models.project import WorkDoc
from rra.domain.models.report_upload import ReportRead, ReportsSettings
from rra.domain.rules import report_phase as phase_rules
from rra.domain.rules import report_upload as rules

MAX_TITLE = 80
VALUES = "values"


class NotAReport(ValueError):
    """보고서(별지 제6호서식) 문서가 아니다."""


def doc_title(phase: str, project_title: str) -> str:
    """새 보고서 문서의 이름 — "중간 보고서 — <연구과제명>"(과제명을 못 읽었으면 종류 이름만)."""
    label = phase_rules.LABELS.get(phase, "보고서")
    name = " ".join((project_title or "").split())
    text = f"{label} — {name}" if name else label
    return text if len(text) <= MAX_TITLE else text[: MAX_TITLE - 1] + "…"


class ReportUploadDesk:
    def __init__(
        self,
        *,
        projects: Any,  # ProjectManager
        read_hwpx: ReadReportHwpx,
        spec: FormSpec,
        settings: ReportsSettings,
    ):
        self.projects, self.read_hwpx = projects, read_hwpx
        self.spec, self.settings = spec, settings

    def is_report(self, doc: WorkDoc) -> bool:
        return doc.kind == phase_rules.REPORT_KIND and doc.form_id in (None, self.spec.id)

    async def create(
        self, owner: str, data: bytes, project_id: str, phase: str
    ) -> tuple[WorkDoc, ReportRead]:
        phase = phase_rules.clean_phase(phase)
        read = await self.read_hwpx(data)
        doc = self.projects.create_doc(
            owner,
            kind=phase_rules.REPORT_KIND,
            title=doc_title(phase, read.title),
            project_id=project_id,
            form_id=self.spec.id,
            content={VALUES: read.values, phase_rules.PHASE_KEY: phase},
            meta={rules.META_KEY: rules.summary(read)},
        )
        try:
            self.projects.save_file(owner, doc.id, rules.ORIGINAL_FILE, data)
        except DocFileRejected:
            self.projects.delete_doc(owner, doc.id)  # 원본 없이 반쯤 만든 문서를 남기지 않는다
            raise
        return doc, read

    async def replace(
        self, owner: str, doc: WorkDoc, data: bytes, base_version: int, phase: str | None = None
    ) -> tuple[Any, ReportRead]:
        """(SavedDoc, 읽은 결과). 값은 파일의 것으로 통째로 바꾼다 — 그 밖의 내용 칸은 그대로."""
        if not self.is_report(doc):
            raise NotAReport(doc.id)
        if phase is not None:
            phase = phase_rules.clean_phase(phase)
        read = await self.read_hwpx(data)
        content = {**doc.content, VALUES: read.values}
        if phase is not None:
            content[phase_rules.PHASE_KEY] = phase
        saved = self.projects.save_doc(
            owner,
            doc.id,
            base_version=base_version,
            content=content,
            meta={**doc.meta, rules.META_KEY: rules.summary(read)},
        )
        self.projects.save_file(owner, doc.id, rules.ORIGINAL_FILE, data)
        return saved, read
