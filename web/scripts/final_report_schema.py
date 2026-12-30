"""연구보고서 화면의 타입 명세 — 서버 모델에서 그대로 뽑는다 (ADR 0140).

기능이 꺼져 있어 `docs/openapi.json` 에 없고, 켜도 응답의 칸은 명세에 나오지 않는다(응답이 dict 다). 그래서
요청 모델과 응답이 담는 도메인 모델을 바로 읽어 OpenAPI 꼴로 내보낸다. `npm run gen:final-report` 가 부른다.
"""

from __future__ import annotations

import json
import sys

from pydantic.json_schema import models_json_schema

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


def _bare(value):
    """설명·제목 없이 모양만 — 설명 글을 고쳤다고 타입이 바뀌지 않게."""
    if isinstance(value, dict):
        # "title"·"description" 이라는 이름의 칸(값이 dict)은 남긴다
        return {
            k: _bare(v)
            for k, v in value.items()
            if not (k in ("title", "description") and isinstance(v, str))
        }
    return [_bare(v) for v in value] if isinstance(value, list) else value


def spec() -> dict:
    pairs = [(m, "validation") for m in SENT] + [(m, "serialization") for m in SEEN]
    _, schema = models_json_schema(pairs, ref_template="#/components/schemas/{model}")
    return {
        "openapi": "3.1.0",
        "info": {"title": "final-report", "version": "1"},
        "paths": {},
        "components": {"schemas": _bare(schema["$defs"])},
    }


def text() -> str:
    return json.dumps(spec(), ensure_ascii=False, indent=1, sort_keys=True)


if __name__ == "__main__":
    sys.stdout.write(text())
