"""주간·월간 화면의 타입 명세 — 서버 모델에서 그대로 뽑는다 (ADR 0147).

`npm run gen:periodicals` 가 부른다. 까닭은 `final_report_schema.py` 와 같다.
"""

from __future__ import annotations

import sys
from pathlib import Path

from rra.domain.models.periodical import (
    Compared,
    Cover,
    LaneResult,
    MonthPlan,
    NewsItem,
    PeriodicalJob,
    Problem,
)
from rra.domain.models.periodical_content import MonthlyContent, WeeklyContent
from rra.domain.models.periodical_settings import Palette
from rra.entrypoints.api.ext import periodicals as ext

sys.path.insert(0, str(Path(__file__).parent))
from model_spec import spec_text  # noqa: E402

SENT = (ext.PeriodicalEntryIn, ext.PeriodicalCoverIn)
SEEN = (
    WeeklyContent, MonthlyContent, NewsItem, LaneResult, Cover, MonthPlan, PeriodicalJob,
    Problem, Palette, Compared,
)  # fmt: skip


def text() -> str:
    return spec_text("periodicals", SENT, SEEN)


if __name__ == "__main__":
    sys.stdout.write(text())
