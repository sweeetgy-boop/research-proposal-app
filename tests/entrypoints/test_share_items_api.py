"""공유 문서 화면에 본문이 **모두** 보이는가 (ADR 0127) — 공유할 수 있는 모든 종류에서, 허용한
칸마다 넣은 표식이 화면의 항목·안내에 나오고 허용 밖의 표식은 나오지 않는다. 새 종류·새 칸은
저절로 본다."""

from __future__ import annotations

import pytest

from rra.domain.rules import promo_stages
from tests.entrypoints.test_projects_api import AUTH
from tests.entrypoints.test_shared_view_api import KINDS, app, people, share  # noqa: F401

# 허용 목록에는 있지만 이 화면에 싣지 않는 칸과 까닭 — 늘릴 때는 까닭을 적는다
PROJECT_BASIS = (
    "과제 문서로 만든 홍보문은 그 문서 제목이 근거 — 공시 요약문 근거는 아래 시험이 본다"
)
NOT_ON_SCREEN: dict[str, dict[str, str]] = {
    "promo": {f"meta.promo_source.{key}": PROJECT_BASIS for key in ("title", "year", "department")},
    "trend_report": {
        "meta.trends_catalog[1].url": "본문이 쓰지 않은 자료 — 기능 화면도 목록에는 링크가 없다",
    },
}


def words(view: dict) -> str:
    items = [f"{i['group']}\n{i['title']}\n{i['text']}" for i in view["items"]]
    return "\n".join([*view["notices"], *items])


@pytest.mark.parametrize("kind", KINDS)
async def test_everything_allowed_is_on_the_screen_and_nothing_else(people, kind):  # noqa: F811
    p = people
    m, ids, secrets = await share(p, kind)
    url = f"/v1/shares/docs/{ids['doc_id']}"
    view = (await p.b.get(url)).json()
    text = words(view)
    missing = {name for mark, name in m.visible.items() if mark not in text}
    assert missing == set(NOT_ON_SCREEN.get(kind, {})), (
        "공유 문서 화면에 보이지 않는 글이 있습니다 — domain/rules/share_items 의 읽는 규칙에 "
        "옮기거나, 까닭과 함께 NOT_ON_SCREEN 에 적습니다."
    )
    assert [n for mark, n in {**m.hidden, **secrets}.items() if mark in text] == []
    assert len(view["items"]) > 1 and view["items"][-1]["key"] == "whole"

    # 주인·관리자의 공유 화면도 받은 사람이 보는 그대로 — 다른 화면은 전과 같다(원문 그대로)
    for client, headers in ((p.a, p.ha), (p.admin, AUTH)):
        same = (await client.get(url, headers=headers)).json()
        assert (same["items"], same["notices"]) == (view["items"], view["notices"])

    # 보이는 항목마다 의견을 달 수 있다
    for item in view["items"]:
        r = await p.b.post(
            f"{url}/comments", json={"item_key": item["key"], "body": "의견"}, headers=p.hb
        )
        assert r.status_code == 201, (item["key"], r.text)


@pytest.mark.parametrize("kind", ["feasibility_review", "research_plan", "report"])
async def test_choices_are_shown_by_their_labels(people, kind):  # noqa: F811
    p = people
    _, ids, _ = await share(p, kind)
    view = (await p.b.get(f"/v1/shares/docs/{ids['doc_id']}")).json()
    doc = p.ctx.projects.get_doc(p.ctx.projects.find_doc_owner(ids["doc_id"]), ids["doc_id"])
    choices = [s for s in p.ctx.forms[doc.form_id].sections if s.kind == "choice"]
    text = {i["key"]: i["text"] for i in view["items"]}
    assert {s.key: text[s.key] for s in choices} == {s.key: s.options[0].label for s in choices}


@pytest.mark.parametrize("kind", ["prior_art", "invention_disclosure", "patent_spec"])
async def test_patent_documents_open_with_the_attorney_banner(people, kind):  # noqa: F811
    p = people
    _, ids, _ = await share(p, kind)
    view = (await p.b.get(f"/v1/shares/docs/{ids['doc_id']}")).json()
    assert view["notices"][0] == "변리사 검토용 초안 — 출원 서류로 바로 쓰지 마십시오"


async def test_the_patent_notice_of_a_promo_follows_the_project_now(people):  # noqa: F811
    """출원 전 주의·출원 완료 안내는 저장된 값이 아니라 지금 상태 — 받은 사람에게도 보인다."""
    p = people
    _, ids, _ = await share(
        p, "promo", meta={"promo_stage": {"stage": "start", "basis": "project"}}
    )
    url = f"/v1/shares/docs/{ids['doc_id']}"

    class Patents:
        state = (True, False)

        def patent_filing(self, owner, project_id):
            assert project_id == ids["project_id"]
            return self.state

    p.ctx.services["patents"] = Patents()
    p.ctx.services.pop("promo")  # 홍보문 기능이 꺼져 있어도 주의는 보인다
    notices = (await p.b.get(url)).json()["notices"]
    assert notices[0] == "홍보 단계: 시작"
    assert notices[-1] == f"{promo_stages.CAUTION_TITLE} — {promo_stages.CAUTION_TEXT}"
    Patents.state = (True, True)
    assert (await p.b.get(url)).json()["notices"][-1] == promo_stages.FILED_NOTICE
    Patents.state = (False, False)
    text = " ".join((await p.b.get(url)).json()["notices"])
    assert promo_stages.CAUTION_TITLE not in text and promo_stages.FILED_NOTICE not in text


async def test_a_final_promo_names_its_public_summary(people):  # noqa: F811
    p = people
    source = {"doc_id": "own-1", "title": "지어낸 배수 연구", "year": 2024, "department": "시험처"}
    meta = {"promo_source": source, "promo_stage": {"stage": "final"}}
    _, ids, _ = await share(p, "promo", meta=meta)
    r = await p.b.get(f"/v1/shares/docs/{ids['doc_id']}")
    assert "근거: 「지어낸 배수 연구」 공시 요약문 (2024, 시험처)" in r.json()["notices"]
    assert "own-1" not in r.text


async def test_a_broken_reader_shows_no_body(people, monkeypatch):  # noqa: F811
    from rra.domain.rules import share_items

    p = people
    m, ids, _ = await share(p, "slides")

    def broken(_doc, _forms):
        raise RuntimeError(next(iter(m.marks)))

    monkeypatch.setitem(share_items.READERS, "slides", broken)
    r = await p.b.get(f"/v1/shares/docs/{ids['doc_id']}")
    assert r.status_code == 200 and [i["key"] for i in r.json()["items"]] == ["whole"]
    assert r.json()["notices"] == [share_items.UNREADABLE] and "ZQ" not in r.text


UNREADABLE_DOCS = {
    "prior_art": {"patents": "비밀 글"},
    "patent_spec": {"claims": "비밀 글"},
    "budget_estimate": {"budget": "비밀 글"},
    "research_plan": {"values": "비밀 글"},
    "expected_outcomes": {"candidates": "비밀 글"},
}


@pytest.mark.parametrize("kind", sorted(UNREADABLE_DOCS))
async def test_an_unreadable_document_says_so_to_everyone(people, kind):  # noqa: F811
    """받은 사람의 문서는 이미 걸러져 깨진 칸이 사라져 있다 — 그래도 빈 문서로 읽지 않는다."""
    p = people
    _, ids, _ = await share(p, kind)
    owner = p.ctx.projects.find_doc_owner(ids["doc_id"])
    stored = p.ctx.projects.store.load_doc(owner, ids["doc_id"])
    p.ctx.projects.store.save_doc(stored.model_copy(update={"content": UNREADABLE_DOCS[kind]}))
    url = f"/v1/shares/docs/{ids['doc_id']}"
    for client, headers in ((p.b, p.hb), (p.a, p.ha), (p.admin, AUTH)):
        r = await client.get(url, headers=headers)
        assert r.status_code == 200 and "비밀" not in r.text
        assert r.json()["notices"] == ["본문을 읽지 못했습니다"]
        assert [i["key"] for i in r.json()["items"]] == ["whole"]


async def test_control_characters_never_reach_the_notices(people):  # noqa: F811
    p = people
    source = {"doc_id": "own-1", "title": "지어낸\x1b[31m 배수 연구", "year": 2024}
    meta = {"promo_source": source, "promo_stage": {"stage": "final"}}
    _, ids, _ = await share(p, "promo", meta=meta)
    notices = (await p.b.get(f"/v1/shares/docs/{ids['doc_id']}")).json()["notices"]
    assert any("지어낸[31m 배수 연구" in n for n in notices)
    assert "\x1b" not in "".join(notices)
