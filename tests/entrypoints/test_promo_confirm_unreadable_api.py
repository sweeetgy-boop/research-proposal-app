"""공개 확인 경로(`POST /v1/promo/{id}/confirm`)에서 문서 파일이 깨졌을 때 (F1 작은 수정 가).

재현: 경로가 문서를 한 번 읽은 뒤(`ctx.own_doc`) 저장하면서 다시 읽는다(`save_doc`) — 그 사이에
파일이 깨지면(두 번째 읽기에서만 깨진 것이 드러나면) `DocUnreadable` 이 잡히지 않아 500 이 났다.
다른 경로(고친 글 저장 `PUT /v1/promo/{id}`·공용 문서 경로)와 같은 안내(409 `doc_unreadable`)여야
한다.
자료는 모두 지어낸 것이다.
"""

from __future__ import annotations

import pytest

from rra.application.ports import DocUnreadable
from tests.entrypoints.test_projects_api import TODAY, client_for, make_settings, staff
from tests.entrypoints.test_promo_stages_api import project_with_run, start_draft

UNREADABLE = "이 문서를 읽을 수 없습니다. 관리자에게 알려 주십시오."


@pytest.fixture
async def app(tmp_path):
    from rra.composition import build_api

    return build_api(make_settings(tmp_path), sse_poll_sec=0.01, today=lambda: TODAY)


def break_doc(store, did: str, *, after: int = 0):
    """그 문서의 읽기를 `after` 번 지난 뒤부터 깨진 파일처럼 만든다. 되돌리는 함수를 돌려준다."""
    real = store.load_doc
    seen = {"n": 0}

    def load(user, doc_id):
        if doc_id == did:
            seen["n"] += 1
            if seen["n"] > after:
                raise DocUnreadable("문서 파일을 읽을 수 없습니다.")
        return real(user, doc_id)

    store.load_doc = load
    return lambda: setattr(store, "load_doc", real)


@pytest.mark.parametrize("after", [0, 1])
async def test_confirm_on_a_broken_document_is_a_plain_notice_not_a_500(app, after):
    store = app.state.api_context.projects.store
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project_with_run(c, h)
        did = (await start_draft(c, h, pid, kinds=("news",)))["doc_id"]
        restore = break_doc(store, did, after=after)
        r = await c.post(f"/v1/promo/{did}/confirm", json={"ok": True}, headers=h)
        assert r.status_code == 409, r.text
        assert r.json()["code"] == "doc_unreadable" and r.json()["detail"] == UNREADABLE
        assert r.headers["content-type"].startswith("application/problem+json")
        assert ".json" not in r.text and "_docs" not in r.text
        # 고친 글 저장 경로와 같은 문구·상태
        restore()
        view = (await c.get(f"/v1/promo/{did}", headers=h)).json()["promo"]
        assert view["confirm"]["confirmed"] is False  # 확인은 남지 않았다
        restore = break_doc(store, did, after=after)
        put = await c.put(
            f"/v1/promo/{did}",
            json={"base_version": view["version"], "news": {"title": "고친 소식", "body": []}},
            headers=h,
        )
        assert (put.status_code, put.json()["code"], put.json()["detail"]) == (
            r.status_code,
            r.json()["code"],
            r.json()["detail"],
        )
        restore()
        ok = await c.post(f"/v1/promo/{did}/confirm", json={"ok": True}, headers=h)
        assert ok.status_code == 200 and ok.json()["promo"]["confirm"]["confirmed"]


async def test_redraft_on_a_document_that_breaks_midway_is_the_same_notice(app):
    """다시 만들기도 저장하면서 다시 읽는다 — 같은 안내(409)."""
    store = app.state.api_context.projects.store
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project_with_run(c, h)
        promo = await start_draft(c, h, pid, kinds=("news",))
        did = promo["doc_id"]
        restore = break_doc(store, did, after=1)
        r = await c.post(
            f"/v1/promo/{did}/ai/redraft", json={"base_version": promo["version"]}, headers=h
        )
        assert r.status_code == 409, r.text
        assert r.json()["code"] == "doc_unreadable" and r.json()["detail"] == UNREADABLE
        restore()
