"""겹치는 기존 과제 확인(생성 게이트) — 가짜 모드 전체 앱.

2026-12-14 운영: ② 에서 추천 과제안을 고르면 입력이 바뀌는데 화면은 확인을 받은 적이 없어, ③ 의
[초안 생성] 이 409 "차단 유사과제 있음 — acknowledged=true 확인 뒤 생성" 으로 막혔다. 서버 게이트는
그대로 두고(확인 없이 생성되지 않는다), 화면이 [다음] 전에 같은 판정을 물을 수 있게 하고
(`POST /v1/precheck/choices`), 409 는 화면용 code 와 내부 말 없는 문구로 돌려준다.
"""

from __future__ import annotations

import asyncio

import httpx
import pytest
from pydantic import SecretStr

from rra.entrypoints.api.problem_text import OVERLAP_UNCONFIRMED, plain_detail
from rra.settings import Settings
from tests.entrypoints.test_api import AUTH, TOKEN

IDEA = {
    "current_state": "궤도 틀림이 반복 발생함",
    "root_cause": "다짐 효과가 오래 가지 않음",
    "limitation": "주기적 보수로는 진행 속도를 반영하지 못함",
    "goal": "검측 이력 기반 보수 우선순위 산정",
}


@pytest.fixture
async def client(tmp_path):
    from rra.composition import build_api

    settings = Settings(
        _env_file=None,
        fake_llm=True,
        api_token=SecretStr(TOKEN),
        runs_dir=tmp_path / "runs",
        db_path=tmp_path / "never.sqlite",
        static_dir=tmp_path / "no-dist",
    )
    app = build_api(settings, sse_poll_sec=0.01)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c


async def _blocking_rows(c, body) -> list[dict]:
    r = await c.post("/v1/precheck/choices", json=body, headers=AUTH)
    assert r.status_code == 200, r.text
    out = r.json()
    rows = [a for a in out["alerts"] if a["blocking"]]
    assert out["blocking"] is bool(rows)
    return rows


async def test_gate_check_and_generation_agree_and_409_is_plain_korean(client):
    # 판정 기록이 없는 입력(과제안을 골라 입력이 바뀐 경우와 같다) — 규칙 판정으로 막힌다
    rows = await _blocking_rows(client, IDEA)
    assert rows, "가짜 자료에는 규칙 기준으로 겹치는 과제가 있다"
    r = await client.post("/v1/runs", json=IDEA, headers=AUTH)
    assert r.status_code == 409
    body = r.json()
    assert body["code"] == "overlap_unconfirmed" and body["detail"] == OVERLAP_UNCONFIRMED
    assert body["title"] == "확인 필요" and body["status"] == 409
    for word in ("acknowledged", "true", "blocking", "409"):
        assert word not in body["detail"] and word not in body["title"]
    assert (await client.get("/v1/runs", headers=AUTH)).json()["runs"] == []  # 생성되지 않았다


async def test_confirmed_request_is_generated(client):
    r = await client.post("/v1/runs", json={**IDEA, "acknowledged": True}, headers=AUTH)
    assert r.status_code == 202, r.text


async def test_rows_marked_unrelated_need_no_confirmation(client):
    rows = await _blocking_rows(client, IDEA)
    choices = [{"doc_id": a["doc_id"], "choice": "unrelated"} for a in rows]
    body = {**IDEA, "similar_choices": choices}
    assert await _blocking_rows(client, body) == []
    r = await client.post("/v1/runs", json=body, headers=AUTH)
    assert r.status_code == 202, r.text


async def test_judged_input_follows_the_judgment_shown_on_the_precheck_screen(client):
    """② 에서 AI 판정을 받은 같은 입력은 그 판정을 따른다(가짜 판정: 첫 후보 '일부 겹침' → 차단
    아님) — 확인 절차 없이 생성된다. 입력이 바뀌면 다시 규칙 판정이라 확인이 필요하다."""
    r = await client.post("/v1/precheck", json=IDEA, headers=AUTH)
    assert r.status_code == 200 and r.json()["blocking"] is False
    assert await _blocking_rows(client, IDEA) == []
    changed = {**IDEA, "goal": IDEA["goal"] + " 방법 개발"}
    assert await _blocking_rows(client, changed)  # 고른 과제안으로 바뀐 입력 — 확인 필요
    r = await client.post("/v1/runs", json=changed, headers=AUTH)
    assert r.status_code == 409 and r.json()["code"] == "overlap_unconfirmed"
    r = await client.post("/v1/runs", json=IDEA, headers=AUTH)
    assert r.status_code == 202, r.text
    for _ in range(3000):  # 뒤에서 도는 생성이 끝나길 기다린다 (시험 정리)
        st = (await client.get(f"/v1/runs/{r.json()['run_id']}", headers=AUTH)).json()["status"]
        if st in ("drafted", "failed", "invalid"):
            break
        await asyncio.sleep(0.01)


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
