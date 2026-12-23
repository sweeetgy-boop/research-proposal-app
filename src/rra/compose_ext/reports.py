"""보고서 한글 파일 올리기 (ADR 0110) — 조립.

스위치 `config/reports.yaml enabled`. 만드는 것:
- 올린 HWPX 읽기 — `ReadReportHwpx(SandboxReportReader(spec, default_limits(n), baseline=원본))`.
  별지 제2호 읽기와 같은 격리 자식 길(`adapters/sources/_sandbox`), 파서만 다르다(`report_hwpx`).
  동시 실행 상한(`max_parallel`·`queue_wait_sec`)도 같은 도우미(`adapters/parsing/_gate.ParseGate`,
  ADR 0113)다 — 읽기 객체는 이 기능에 하나, 상한은 타당성 검토서·문서 다듬기의 것과 따로다.
- `baseline` = 서식 렌더러가 쓰는 양식 원본(`data/templates/<original>`)이 있을 때 그 파일 — 인쇄된
  안내 글을 값에서 거르는 바탕이 된다. 없으면 거르지 않는다(그때 앱이 내려 주는 파일은 정리본이라
  안내 글이 없다).
AI·검색을 쓰지 않는다. 문서 종류·저장 규칙은 과제 폴더의 보고서 그대로다(새 종류 없음).
"""

from __future__ import annotations

import logging

from rra.domain.models.report_upload import ReportsSettings
from rra.domain.rules.report_upload import REPORT_FORM

logger = logging.getLogger("rra.reports")


def build(parts):
    cfg = parts.feature_config("reports", ReportsSettings)
    if not cfg.enabled:
        return None
    from rra.adapters.parsing.report_hwpx import SandboxReportReader, default_limits
    from rra.application.usecases.read_report_hwpx import ReadReportHwpx
    from rra.application.usecases.report_upload import ReportUploadDesk

    spec = parts.forms[REPORT_FORM]
    baseline = None
    if spec.original and parts.form_renderer is not None and parts.form_renderer.has_original(spec):
        baseline = parts.data_dir("form_originals") / spec.original
    else:  # 인쇄된 안내 글을 거르지 못한다 — 결과에 한 줄로 알린다(ADR 0110)
        logger.info("reports.no_original form=%s — 양식 안내 글을 거르지 않는다", spec.id)
    limits = default_limits(cfg.max_upload_bytes, cfg.parse_timeout_sec)
    return ReportUploadDesk(
        projects=parts.projects,
        read_hwpx=ReadReportHwpx(
            SandboxReportReader(
                spec,
                limits,
                baseline=baseline,
                max_parallel=cfg.max_parallel,
                queue_wait_sec=cfg.queue_wait_sec,
            ),
            max_bytes=cfg.max_upload_bytes,
        ),
        spec=spec,
        settings=cfg,
    )
