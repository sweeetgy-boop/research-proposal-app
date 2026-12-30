"""연구보고서 화면의 타입 명세 — 서버 모델에서 그대로 뽑는다 (ADR 0140).

기능이 꺼져 있어 `docs/openapi.json` 에 없고, 켜도 응답의 칸은 명세에 나오지 않는다(응답이 dict 다).
그래서 요청 모델과 응답이 담는 도메인 모델을 바로 읽어 OpenAPI 꼴로 내보낸다.
`npm run gen:final-report` 가 부른다.
"""

from __future__ import annotations

import sys
from pathlib import Path

from rra.domain.models.final_report import FinalReport
from rra.domain.models.final_report_work import (
    FoundValue,
    Missing,
    NumberConflict,
    ReportJob,
    ReportPlan,
    SourceEntry,
    SourceUnit,
)
from rra.domain.models.source_doc import SourceBlock
from rra.entrypoints.api.ext import final_report as ext

sys.path.insert(0, str(Path(__file__).parent))
from model_spec import spec_text  # noqa: E402

SENT = (
    ext.FinalReportNewIn,
    ext.FinalReportOutlineIn,
    ext.FinalReportWriteIn,
    ext.FinalReportNumberIn,
    ext.FinalReportFoundIn,
)
SEEN = (
    FinalReport, ReportPlan, ReportJob, SourceEntry, SourceUnit, NumberConflict, Missing,
    FoundValue, SourceBlock,
)  # fmt: skip


def text() -> str:
    return spec_text("final-report", SENT, SEEN)


if __name__ == "__main__":
    sys.stdout.write(text())
