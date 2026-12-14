"""고친 검색어로만 나온 행을 [유사함] 으로 고르면 비교표·과제안·활용 제안의 근거에 든다 (ADR 0083).

차단으로는 치지 않는다 — 차단·생성 게이트는 제안 내용만으로 본 판정 그대로다."""

from __future__ import annotations

import httpx

from rra.adapters.security import SessionStore
from rra.application.usecases.compare_projects import CompareProjects
from rra.application.usecases.precheck_overlap import PrecheckOverlap
from rra.composition import api_middlewares
from rra.domain.models import Document
from rra.domain.rules.keywords import KeywordRule
from rra.entrypoints.api.app import SessionAuth, create_app
from rra.settings import Settings
from tests.entrypoints.test_api import AUTH, TOKEN
from tests.entrypoints.test_recommend_api import FakeRecommend
from tests.entrypoints.ui.fake_app import make_assistant

IDEA = {
    "title_hint": "궤도 틀림 예측",
    "current_state": "궤도 틀림이 반복 발생함",
    "root_cause": "다짐 효과가 오래 가지 않음",
    "limitation": "주기적 보수로는 진행 속도를 반영하지 못함",
    "goal": "검측 이력 기반 궤도 틀림 보수 우선순위 산정",
}
TERMS = {"ko": ["침목 균열"], "en": []}
BASE, EXTRA = "ntis:base", "ntis:extra"


def doc(doc_id: str, title: str, abstract: str) -> Document:
    return Document(
        doc_id=doc_id,
        source="ntis",
        doc_type="rnd_project",
        title=title,
        abstract=abstract,
        text_basis="abstract",
    )


DOCS = {
    BASE: doc(BASE, "궤도 틀림 검측 이력 분석", "궤도 틀림 검측 이력으로 보수 우선순위를 정한다."),
    # 제안 글로는 나오지 않고 "침목 균열" 을 검색어에 넣어야 나오는 과제
    EXTRA: doc(EXTRA, "침목 균열 진단 기술", "침목 균열을 진단하고 궤도 틀림 보수에 반영한다."),
}


class FakeDifferentiate:
    def __init__(self):
        self.calls = []

    async def __call__(self, req, alerts, **kw):
        from rra.domain.models.gap import DifferentiationProposal

        self.calls.append((req, alerts))
        return DifferentiationProposal()


def build():
    a = make_assistant()
    repo = a.repo
    repo.seed(list(DOCS.values()), [])

    async def find_similar(text, *, k=10, sources=None):
        hits = [(DOCS[BASE], 0.99)]
        if "침목 균열" in text:
            hits.append((DOCS[EXTRA], 0.995))
        return hits[:k]

    repo.find_similar = find_similar
    rec, diff = FakeRecommend(), FakeDifferentiate()
    sessions = SessionStore()
    app = create_app(
        manager=a.manager,
        precheck=PrecheckOverlap(repo, keywords=KeywordRule()),
        recommend=rec,
        recommend_auto=False,
        differentiate=diff,
        compare=CompareProjects(repo),
        repo=repo,
        user=a.user,
        middlewares=api_middlewares(Settings(_env_file=None), TOKEN, sessions=sessions),
        query_max_chars=500,
        session_auth=SessionAuth(TOKEN, sessions),
        sse_poll_sec=0.01,
    )
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    )
    return client, rec, diff


async def post(c, path, body, status=200):
    r = await c.post(path, json=body, headers=AUTH)
    assert r.status_code == status, r.text
    return r.json()


def choices(**picked):
    return [{"doc_id": d, "choice": c} for d, c in picked.items()]


async def test_the_row_only_appears_with_the_added_term_and_is_never_blocking():
    c, _, _ = build()
    async with c:
        first = await post(c, "/v1/precheck?stage=rule", IDEA)
        assert [(a["doc_id"], a["blocking"]) for a in first["alerts"]] == [(BASE, True)]
        again = await post(c, "/v1/precheck?stage=rule", {**IDEA, "search_terms": TERMS})
        assert [(a["doc_id"], a["blocking"]) for a in again["alerts"]] == [
            (BASE, True),
            (EXTRA, False),  # 고친 검색어로만 나온 행 — 규칙으로는 걸려도 차단이 아니다
        ]


async def test_a_chosen_row_from_added_terms_feeds_comparison_recommendation_and_differentiation():
    c, rec, diff = build()
    body = {
        **IDEA,
        "search_terms": TERMS,
        "similar_choices": choices(**{EXTRA: "similar"}),
    }
    async with c:
        await post(c, "/v1/precheck?stage=rule", IDEA)
        await post(c, "/v1/precheck?stage=rule", {**IDEA, "search_terms": TERMS})

        table = await post(c, "/v1/precheck/comparison", body)
        (col,) = [p for p in table["comparison"]["projects"] if p["doc_id"] == EXTRA]
        assert col["similarity"] == 0.995 and col["blocking"] is False  # 표시용 목록의 그 행이다

        out = await post(c, "/v1/precheck/recommendations", body)
        _, basis = rec.calls[-1]
        extra = {a.doc_id: a for a in basis}[EXTRA]
        assert (extra.blocking, extra.rule_blocking, extra.choice) == (False, False, "similar")
        assert extra.keywords  # 겹친 핵심어가 근거로 함께 간다
        assert [a["doc_id"] for a in out["alerts"]] == [BASE, EXTRA]

        await post(c, "/v1/precheck/differentiate", body)
        assert EXTRA in [a.doc_id for a in diff.calls[-1][1]]


async def test_the_chosen_row_never_blocks_and_the_content_gate_is_unchanged():
    c, _, _ = build()
    picked = {**IDEA, "search_terms": TERMS, "similar_choices": choices(**{EXTRA: "similar"})}
    async with c:
        await post(c, "/v1/precheck?stage=rule", {**IDEA, "search_terms": TERMS})
        gate = await post(c, "/v1/precheck/choices", picked)
        assert gate["blocking"] is True  # 제안 내용으로 걸린 과제는 그대로 확인이 필요하다
        assert [a["doc_id"] for a in gate["alerts"] if a["blocking"]] == [BASE]
        r = await c.post("/v1/runs", json=picked, headers=AUTH)
        assert r.status_code == 409 and r.json()["code"] == "overlap_unconfirmed"
        # 내용으로 걸린 과제를 [관련 없음] 으로 풀면, [유사함] 으로 고른 검색어 행은 막지 않는다
        both = {**picked, "similar_choices": choices(**{BASE: "unrelated", EXTRA: "similar"})}
        free = await post(c, "/v1/precheck/choices", both)
        assert free["blocking"] is False and free["similar_count"] == 1
        r = await c.post("/v1/runs", json=both, headers=AUTH)
        assert r.status_code == 202, r.text


async def test_rows_are_found_again_when_the_display_memo_is_gone():
    """프로세스가 다시 시작됐거나 메모가 밀려났을 때 — 같은 검색어로 표시용 목록을 다시 만든다."""
    c, rec, _ = build()
    body = {**IDEA, "search_terms": TERMS, "similar_choices": choices(**{EXTRA: "similar"})}
    async with c:  # ② 를 다시 열지 않고 곧바로 과제안을 요청한다
        await post(c, "/v1/precheck/recommendations", body)
        assert EXTRA in [a.doc_id for a in rec.calls[-1][1]]


async def test_a_stale_choice_for_a_row_that_is_no_longer_listed_is_ignored():
    c, rec, _ = build()
    stale = {
        **IDEA,
        "search_terms": {"ko": ["전혀 다른 검색어"], "en": []},
        "similar_choices": choices(**{EXTRA: "similar"}),
    }
    plain = {**IDEA, "similar_choices": choices(**{EXTRA: "similar"})}
    async with c:
        await post(c, "/v1/precheck/recommendations", stale)
        assert [a.doc_id for a in rec.calls[-1][1]] == [BASE]
        await post(c, "/v1/precheck/recommendations", plain)  # 고친 검색어가 없으면 더하지 않는다
        assert [a.doc_id for a in rec.calls[-1][1]] == [BASE]
