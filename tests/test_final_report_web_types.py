"""연구보고서 화면의 타입이 지금 서버 모델로 만든 것인가 (ADR 0140)."""

import hashlib
import re
import runpy
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1] / "web"


def test_generated_types_match_the_server_models():
    pytest.importorskip("fastapi")
    made = runpy.run_path(str(WEB / "scripts/final_report_schema.py"))["text"]()
    head = (WEB / "src/features/finalReport/schema.d.ts").read_text("utf-8").split("\n", 1)[0]
    mark = re.search(r"명세 ([0-9a-f]{16})", head)
    assert mark and mark[1] == hashlib.sha256(made.encode()).hexdigest()[:16], (
        "서버 모델이 바뀌었습니다. web 폴더에서 `npm run gen:final-report` 로 타입을 다시 만드십시오."
    )
