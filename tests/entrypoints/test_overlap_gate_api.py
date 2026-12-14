"""겹치는 기존 과제 확인(생성 게이트) — 가짜 모드 전체 앱.

2026-12-14 운영: ② 에서 추천 과제안을 고르면 입력이 바뀌는데 화면은 확인을 받은 적이 없어, ③ 의
[초안 생성] 이 409 "차단 유사과제 있음 — acknowledged=true 확인 뒤 생성" 으로 막혔다. 서버 게이트는
그대로 두고(확인 없이 생성되지 않는다), 화면이 [다음] 전에 같은 판정을 물을 수 있게 하고
(`POST /v1/precheck/choices`), 409 는 화면용 code 와 내부 말 없는 문구로 돌려준다.
"""

from __future__ import annotations

import httpx
import pytest

from rra.entrypoints.api.problem_text import OVERLAP_UNCONFIRMED, plain_detail
from tests.entrypoints.test_api import AUTH, SLOTS, build
from tests.entrypoints.ui.fake_app import make_assistant


def _client(*, blocking: bool):
    app, assistant = build(make_assistant(blocking=blocking))
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    )
    client.assistant = assistant  # type: ignore[attr-defined]
    return client


async def _blocking_rows(c, body) -> list[dict]:
    r = await c.post("/v1/precheck/choices", json=body, headers=AUTH)
    assert r.status_code == 200, r.text
    out = r.json()
    rows = [a for a in out["alerts"] if a["blocking"]]
    assert out["blocking"] is bool(rows)
    return rows


async def test_gate_check_and_generation_agree_and_409_is_plain_korean():
    """② [다음] 이 묻는 판정(`/v1/precheck/choices`)과 생성 요청의 판정은 같은 경로다 — 겹치는
    과제가 있으면 둘 다 막고, 409 는 화면용 code 와 내부 말 없는 문구로 온다."""
    async with _client(blocking=True) as c:
        rows = await _blocking_rows(c, SLOTS)
        assert rows and rows[0]["title"]  # 어떤 과제와 겹치는지 (제목)
        r = await c.post("/v1/runs", json=SLOTS, headers=AUTH)
        assert r.status_code == 409
        assert r.headers["content-type"].startswith("application/problem+json")
        body = r.json()
        assert body["code"] == "overlap_unconfirmed" and body["detail"] == OVERLAP_UNCONFIRMED
        assert body["title"] == "확인 필요" and body["status"] == 409
        for word in ("acknowledged", "true", "blocking", "409"):
            assert word not in body["detail"] and word not in body["title"]
        assert (await c.get("/v1/runs", headers=AUTH)).json()["runs"] == []  # 생성되지 않았다


async def test_confirmed_request_is_generated():
    async with _client(blocking=True) as c:
        r = await c.post("/v1/runs", json={**SLOTS, "acknowledged": True}, headers=AUTH)
        assert r.status_code == 202, r.text
        await c.assistant.manager.wait("local", r.json()["run_id"])


async def test_rows_marked_unrelated_need_no_confirmation():
    async with _client(blocking=True) as c:
        rows = await _blocking_rows(c, SLOTS)
        choices = [{"doc_id": a["doc_id"], "choice": "unrelated"} for a in rows]
        body = {**SLOTS, "similar_choices": choices}
        assert await _blocking_rows(c, body) == []
        r = await c.post("/v1/runs", json=body, headers=AUTH)
        assert r.status_code == 202, r.text
        await c.assistant.manager.wait("local", r.json()["run_id"])


async def test_no_overlap_needs_no_confirmation():
    """겹치는 과제가 없는 주제는 예전처럼 확인 절차 없이 생성된다."""
    async with _client(blocking=False) as c:
        assert await _blocking_rows(c, SLOTS) == []
        r = await c.post("/v1/runs", json=SLOTS, headers=AUTH)
        assert r.status_code == 202, r.text
        await c.assistant.manager.wait("local", r.json()["run_id"])


@pytest.mark.parametrize(
    ("raw", "plain"),
    [
        (
            "drafted 상태에서는 마무리할 수 없습니다 — 최종 검토 완료(또는 건너뜀) 뒤.",
            "'초안 완료' 상태에서는 마무리할 수 없습니다 — 최종 검토 완료(또는 건너뜀) 뒤.",
        ),
        (
            "editing 상태에서는 start_final_review 가 없습니다.",
            "'수정 중' 상태에서는 '최종 검토 시작' 가 없습니다.",
        ),
        (
            "만족도는 최종 마무리(finalized) 뒤에 기록합니다.",
            "만족도는 최종 마무리('마무리 완료') 뒤에 기록합니다.",
        ),
        ("그림 기능이 꺼져 있습니다 (figures.yaml enabled).", "그림 기능이 꺼져 있습니다."),
        (
            "렌더러가 설정되지 않았습니다 (uv pip install -e '.[render]').",
            "렌더러가 설정되지 않았습니다.",
        ),
        ("run_id 형식이 올바르지 않습니다.", "제안서 번호 형식이 올바르지 않습니다."),
        (
            "1차 검토는 한 번만 — 최종 검토는 final_review 로 요청.",
            "1차 검토는 한 번만 — 최종 검토는 '최종 검토' 로 요청.",
        ),
        ("그림 준비 중 — 끝나면 진행할 수 있습니다.", "그림 준비 중 — 끝나면 진행할 수 있습니다."),
        (
            "기준 버전 v2 과 현재 버전 v3 이 다릅니다 — 다시 요청.",
            "기준 버전 v2 과 현재 버전 v3 이 다릅니다 — 다시 요청.",
        ),
        ("", ""),
    ],
)
def test_plain_detail_hides_internal_words(raw, plain):
    assert plain_detail(raw) == plain
