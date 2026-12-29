"""② 검색어 고치기 (ADR 0082) — 가짜 모드 전체 앱.

고친 검색어로 다시 검색하면 표시용 목록과 검색어 칩이 바뀐다. 겹치는 과제 확인(차단·생성 게이트)은
검색어와 무관하게 제안 내용으로 판정한다 — 검색어를 지워도 확인은 그대로 받아야 한다.
"""

from __future__ import annotations

import httpx
import pytest
from pydantic import SecretStr

from rra.adapters import system
from rra.settings import Settings
from tests.entrypoints.test_api import AUTH, TOKEN

IDEA = {
    "title_hint": "궤도 틀림 예측 (중복)",  # 가짜 AI가 첫 후보를 '같다' 로 본다 → 겹치는 과제
    "current_state": "궤도 틀림이 반복 발생함",
    "root_cause": "다짐 효과가 오래 가지 않음",
    "limitation": "주기적 보수로는 진행 속도를 반영하지 못함",
    "goal": "검측 이력 기반 보수 우선순위 산정",
}
PLAIN = {**IDEA, "title_hint": "궤도 틀림 예측"}
AUTO_KO = ["궤도 상태 감지", "궤도 틀림 검측", "궤도 유지보수"]  # 가짜 키워드 LLM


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


async def rule(c, body):
    r = await c.post("/v1/precheck?stage=rule", json=body, headers=AUTH)
    assert r.status_code == 200, r.text
    return r.json()


async def judged(c, body):
    await rule(c, body)
    r = await c.post("/v1/precheck/judgment", json=body, headers=AUTH)
    assert r.status_code == 200, r.text
    return r.json()


async def test_first_view_shows_the_automatic_terms_as_chips(client):
    out = await rule(client, PLAIN)
    view = out["search_terms"]
    assert view["edited"] is False and view["simple"] is False  # 모델이 만든 검색어
    assert [c["text"] for c in view["ko"]] == AUTO_KO
    assert {c["origin"] for c in view["ko"]} == {"auto"}
    assert (view["limit"], view["max_chars"]) == (5, 40)


async def test_edited_terms_change_the_chips_and_are_cleaned(client):
    await judged(client, PLAIN)
    body = {
        **PLAIN,
        "search_terms": {"ko": ["궤도 틀림 검측", '"열화" | 예측!'], "en": ["track AND decay"]},
    }
    out = await rule(client, body)
    view = out["search_terms"]
    assert view["edited"] is True
    assert view["ko"] == [
        {"text": "궤도 틀림 검측", "origin": "auto"},
        {"text": "열화 예측", "origin": "user"},  # 특수문자·연산자를 뺐다
    ]
    assert view["en"] == [{"text": "track decay", "origin": "user"}]
    assert view["auto"]["ko"] == AUTO_KO  # [처음 검색어로 되돌리기] 가 쓸 값
    assert (
        out["core_keywords"] == ["궤도 틀림 검측", "열화 예측"] and out["keyword_origin"] == "user"
    )
    assert out["judgment"]["status"] != "pending"  # AI 판정은 제안 내용의 것을 그대로 쓴다
    # 되돌리면 자동 검색어 그대로
    back = await rule(client, PLAIN)
    assert back["search_terms"]["edited"] is False
    assert [c["text"] for c in back["search_terms"]["ko"]] == AUTO_KO


async def test_removing_every_term_is_refused(client):
    for terms in ({"ko": [], "en": []}, {"ko": ["!!!"], "en": ["###"]}):
        r = await client.post(
            "/v1/precheck?stage=rule", json={**PLAIN, "search_terms": terms}, headers=AUTH
        )
        assert r.status_code == 422
        assert "검색어가 없습니다" in r.json()["detail"]


async def test_too_many_or_too_long_terms_are_refused(client):
    for terms in ({"ko": ["가"] * 6}, {"en": ["a" * 41]}):
        r = await client.post(
            "/v1/precheck?stage=rule", json={**PLAIN, "search_terms": terms}, headers=AUTH
        )
        assert r.status_code == 422


async def test_blocking_stays_whatever_the_terms_are(client):
    """겹치는 과제가 있는 주제에서 검색어를 지우거나 바꿔도 차단 확인은 그대로 받는다."""
    first = await judged(client, IDEA)
    blocking = [a for a in first["alerts"] if a["blocking"]]
    assert first["blocking"] is True and len(blocking) == 1
    target = blocking[0]["doc_id"]

    for terms in (
        {"ko": ["전혀 다른 검색어"], "en": []},
        {"ko": [], "en": ["unrelated words"]},
        {"ko": ["궤도 유지보수"], "en": []},
    ):
        body = {**IDEA, "search_terms": terms}
        out = await rule(client, body)
        rows = {a["doc_id"]: a for a in out["alerts"]}
        assert out["blocking"] is True and out["gate_reason"]
        assert rows[target]["blocking"] is True and rows[target]["judgment"] == "same"
        assert out["alerts"][0]["doc_id"] == target  # 확인이 필요한 과제가 맨 위
        # 고친 검색어로만 나온 행은 차단이 아니다
        assert [a["doc_id"] for a in out["alerts"] if a["blocking"]] == [target]
        # ② [다음] 이 묻는 판정과 생성 요청도 같다 — 확인 없이는 생성되지 않는다
        gate = await client.post("/v1/precheck/choices", json=body, headers=AUTH)
        assert [a["doc_id"] for a in gate.json()["alerts"] if a["blocking"]] == [target]
        r = await client.post("/v1/runs", json=body, headers=AUTH)
        assert r.status_code == 409 and r.json()["code"] == "overlap_unconfirmed"
    assert (await client.get("/v1/runs", headers=AUTH)).json()["runs"] == []


async def test_edited_terms_do_not_replace_the_content_judgment(client):
    """고친 검색어로 본 목록은 표시용 — 같은 내용의 판정 기록(메모)을 덮어쓰지 않는다."""
    before = await judged(client, IDEA)
    await rule(client, {**IDEA, "search_terms": {"ko": ["전혀 다른 검색어"], "en": []}})
    again = await client.post("/v1/precheck/judgment", json=IDEA, headers=AUTH)
    assert again.status_code == 200
    keep = ("doc_id", "blocking", "judgment", "keywords")
    assert [{k: a[k] for k in keep} for a in again.json()["alerts"]] == [
        {k: a[k] for k in keep} for a in before["alerts"]
    ]


async def test_confirmed_request_with_terms_is_generated_and_keeps_the_terms(client):
    await judged(client, IDEA)
    terms = {"ko": ["궤도 틀림 검측", "열화 예측"], "en": ["track decay"]}
    body = {**IDEA, "search_terms": terms, "acknowledged": True}
    r = await client.post("/v1/runs", json=body, headers=AUTH)
    assert r.status_code == 202, r.text
    rid = r.json()["run_id"]
    got = await client.get(f"/v1/runs/{rid}/request", headers=AUTH)
    assert got.status_code == 200, got.text
    assert got.json()["request"]["search_terms"] == terms  # 생성 요청에 고친 검색어가 실려 간다


async def test_original_terms_are_the_ones_the_first_view_actually_used():
    """모델이 늦어 규칙 검색어로 내려간 세션에서도 "처음 검색어" 는 화면에 보인 그 검색어다 —
    남겨 둔 자동 검색어가 '직접 추가' 로 바뀌어 보이지 않는다 (2026-12-14 격리 인스턴스 확인)."""
    from rra.adapters.runs import AsyncioTaskRunner
    from rra.adapters.security import SessionStore
    from rra.application.usecases.live_search import LiveKeywordMaker, LiveSearch
    from rra.application.usecases.precheck_overlap import PrecheckOverlap
    from rra.composition import api_middlewares
    from rra.domain.models.live_search import LiveSearchConfig, LiveSourceConfig
    from rra.domain.rules.keywords import KeywordRule
    from rra.entrypoints.api.app import SessionAuth, create_app
    from tests.entrypoints.ui.fake_app import make_assistant
    from tests.fakes import FakeLLM, InMemoryRepository

    class Empty:
        source, lang = "ntis", "ko"

        async def fetch(self, queries, limit):
            return []

    # 첫 호출은 실패(→ 규칙 검색어), 다음 호출부터는 다른 검색어를 내는 모델
    llm = FakeLLM(["not json", '{"ko": ["전혀 다른 자동 검색어"], "en": ["other"]}'])
    names = ("scienceon", "ntis", "openalex", "kipris_kr")
    live = LiveSearch(
        LiveSearchConfig(
            enabled=True,
            cache_hours=0,
            sources={n: LiveSourceConfig(enabled=n == "ntis") for n in names},
        ),
        InMemoryRepository(),
        AsyncioTaskRunner(),
        sources={"ntis": Empty()},
        keywords=LiveKeywordMaker(primary=llm),
        user_terms=True,
        wall_clock=system.unix_time,
    )
    a = make_assistant()
    sessions = SessionStore()
    app = create_app(
        manager=a.manager,
        precheck=PrecheckOverlap(a.repo, keywords=KeywordRule()),
        repo=a.repo,
        user=a.user,
        middlewares=api_middlewares(Settings(_env_file=None), TOKEN, sessions=sessions),
        query_max_chars=500,
        session_auth=SessionAuth(TOKEN, sessions),
        live_search=live,
        sse_poll_sec=0.01,
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as c:
        first = await rule(c, PLAIN)
        shown = [chip["text"] for chip in first["search_terms"]["ko"]]
        assert shown and first["search_terms"]["edited"] is False
        assert "전혀 다른 자동 검색어" not in shown  # 규칙 검색어로 내려갔다
        assert first["search_terms"]["simple"] is True  # 화면이 "단순하게 만들어졌습니다" 로 알린다
        body = {**PLAIN, "search_terms": {"ko": [*shown[:2], "직접 넣은 검색어"], "en": []}}
        again = await rule(c, body)
        view = again["search_terms"]
        assert view["auto"]["ko"] == shown  # 처음 본 검색어 그대로 (모델을 다시 부른 결과가 아니다)
        assert [chip["origin"] for chip in view["ko"]] == ["auto", "auto", "user"]
        assert view["simple"] is False  # 고친 뒤에는 알리지 않는다
