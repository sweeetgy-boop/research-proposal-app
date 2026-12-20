"""REST 요청·응답 모델 이름은 앱 전체에서 겹치지 않는다.

같은 이름의 pydantic 모델이 두 모듈에 있으면 FastAPI 가 OpenAPI 스키마 이름을
`rra__…__모듈__이름` 꼴로 바꾸고, 그 이름을 쓰는 웹 타입(`web/src/api/types.ts`)이 깨진다
(2026-12-20 B5 `FeedbackIn` 이 기존 `FeedbackIn` 과 겹친 일). 기능 모델은 기능 이름을 앞에 붙인다.
"""

from __future__ import annotations

from tests.entrypoints.test_projects_api import make_app


def test_openapi_schema_names_are_unique(tmp_path):
    app = make_app(tmp_path)  # 설정대로 — 들어 있는 기능이 모두 켜진 앱
    names = list(app.openapi()["components"]["schemas"])
    clashed = [n for n in names if "__" in n]
    assert clashed == [], f"겹친 모델 이름(기능 이름을 앞에 붙일 것): {clashed}"
