"""현황 사진 배치 규칙의 공용 시험 표 (ADR 0086) — 표가 규칙의 지금 출력과 같은지 본다.

같은 표를 웹 시험(web/src/features/photos/model.test.ts)이 읽어 화면 미리보기의 격자·이름표·자르기가
HWPX 와 같은지 확인한다. 규칙을 바꾸면 `python -m tests.tools.photo_layout_cases` 로 다시 만든다.
"""

from __future__ import annotations

import json

from tests.tools.photo_layout_cases import FIXTURE, build


def test_fixture_matches_the_rules():
    stored = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert stored == json.loads(json.dumps(build(), ensure_ascii=False))


def test_fixture_covers_every_kind_and_count_and_holds_no_photo():
    stored = json.loads(FIXTURE.read_text(encoding="utf-8"))
    cases = {(g["kind"], g["count"]) for g in stored["grids"]}
    assert cases == {("side", n) for n in range(1, 5)} | {("sequence", n) for n in range(1, 7)}
    assert FIXTURE.stat().st_size < 64 * 1024  # 숫자와 이름표 글뿐 — 사진 파일이 아니다
