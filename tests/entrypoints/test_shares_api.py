"""공유와 의견 REST (ADR 0103) — 가짜 모드 앱(build_api). 실제 포트는 열지 않는다.

사번 둘(가짜 모드 고정 계정 E2E-0001·E2E-0002): 공유 → 받은 사람의 알림·받은 목록·읽기 →
권한(보기만은 의견 403, 본문 PUT·DELETE·버전 목록 404) → 의견 → 해결 → 거두기. 공용 계정·관리자,
사번 원문이 응답· 저장·로그에 없음, 스위치 off. 자료는 모두 지어낸 것이다.
"""

from __future__ import annotations

import logging

import pytest

from rra.adapters.fake.auth import FAKE_STAFF
from rra.domain.rules import guest_cap
from tests.entrypoints.test_projects_api import AUTH, client_for, guest, make_app, staff

OWNER_NO, OTHER_NO = FAKE_STAFF  # 가짜 모드 고정 계정(시험용 지어낸 사번)
VALUES = {
    "project_title": "지어낸 배수 개선 연구",
    "period": "2027.01 ~ 2027.12",
}
CONTRACT = {
    ("POST", "/v1/shares"),
    ("GET", "/v1/shares"),
    ("PATCH", "/v1/shares/{share_id}"),
    ("DELETE", "/v1/shares/{share_id}"),
    ("GET", "/v1/shares/received"),
    ("GET", "/v1/shares/docs/{doc_id}"),
    ("GET", "/v1/shares/docs/{doc_id}/images/{key}"),
    ("GET", "/v1/shares/docs/{doc_id}/comments"),
    ("POST", "/v1/shares/docs/{doc_id}/comments"),
    ("PATCH", "/v1/shares/docs/{doc_id}/comments/{comment_id}"),
    ("DELETE", "/v1/shares/docs/{doc_id}/comments/{comment_id}"),
    ("POST", "/v1/shares/docs/{doc_id}/comments/{comment_id}/resolve"),
    ("POST", "/v1/shares/docs/{doc_id}/comments/{comment_id}/reopen"),
}


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path)


async def _doc(c, headers, title="지어낸 보고서") -> tuple[str, str]:
    """과제 하나와 서식 문서(별지 제6호 — 공용 경로로 만들 수 있는 종류) 하나
    → (과제 id, 문서 id)."""
    r = await c.post("/v1/projects", headers=headers, json={"title": "공유 시험 과제"})
    pid = r.json()["project"]["id"]
    r = await c.post(
        f"/v1/projects/{pid}/docs",
        headers=headers,
        json={
            "kind": "report",
            "title": title,
            "form_id": "bylaw_annex06",
            "content": {"values": VALUES},
        },
    )
    assert r.status_code == 201, r.text
    return pid, r.json()["doc"]["id"]


async def _share(c, headers, did, number=OTHER_NO, level="view", **kw):
    return await c.post(
        "/v1/shares",
        headers=headers,
        json={"doc_id": did, "staff_no": number, "level": level, **kw},
    )


def test_paths_match_the_contract_and_posts_are_plain(app):
    found = {
        (m, route.path)
        for route in app.routes
        for m in (getattr(route, "methods", None) or set())
        if getattr(route, "include_in_schema", False) and route.path.startswith("/v1/shares")
    }
    assert found == CONTRACT
    for method, path in CONTRACT:
        if method == "POST":
            real = path.replace("{doc_id}", "d-aaaaaaaaaaaa").replace("{comment_id}", "c-1")
            assert guest_cap.is_plain_post(real) and not guest_cap.is_ai_call("POST", real)


async def test_share_read_comment_resolve_and_revoke(app, caplog):
    """사번 둘 — 공유 → 알림·받은 목록 → 보기만(의견 403·본문 고치기 404) → 의견 쓰기로 바꿈
    → 의견 → 주인이 해결 → 거두기. 사번 원문은 응답·로그 어디에도 없다."""
    ctx = app.state.api_context
    texts: list[str] = []
    async with client_for(app) as a, client_for(app) as b:
        ha, hb = await staff(a, OWNER_NO), await staff(b, OTHER_NO)
        pid, did = await _doc(a, ha)
        with caplog.at_level(logging.DEBUG):
            r = await _share(a, ha, did, memo=" 검토 담당\x07 ")
            assert r.status_code == 201, r.text
            texts.append(r.text)
            share = r.json()["share"]
            assert share["label"] == "직원 1" and share["memo"] == "검토 담당"
            assert share["level"] == "view" and share["level_label"] == "보기만"
            assert set(share) == {
                "id",
                "label",
                "memo",
                "level",
                "level_label",
                "created_at",
                "updated_at",
            }

            # 받은 사람: 알림 → 받은 목록 → 공유 보기
            inbox = (await b.get("/v1/notifications")).json()["items"]
            assert [(i["kind"], i["link"]) for i in inbox] == [("share", f"/shares/docs/{did}")]
            assert inbox[0]["title"] == "문서를 공유받았습니다 — 지어낸 보고서"
            got = (await b.get("/v1/shares/received")).json()["docs"]
            texts.append(str(got))
            assert [(d["doc_id"], d["level"], d["shared_by"]) for d in got] == [
                (did, "view", "직원")
            ]
            assert got[0]["title"] == "지어낸 보고서" and got[0]["kind_label"] == "보고서"
            view = (await b.get(f"/v1/shares/docs/{did}")).json()
            texts.append(str(view))
            assert view["role"] == "viewer" and view["level_label"] == "보기만"
            assert view["can"] == {
                "comment": False,
                "resolve": False,
                "manage": False,
                "edit_body": False,
            }
            items = {i["key"]: i for i in view["items"]}
            assert items["project_title"]["text"] == "지어낸 배수 개선 연구"
            assert view["items"][-1]["key"] == "whole" and view["doc"]["has_hwpx"] is True
            assert "검토 담당" not in str(view)  # 메모 이름은 주인에게만

            # 틀이 지키는 것 — 지금 버전 본문·한글 파일만, 고치기·지우기·버전 목록은 404
            assert (await b.get(f"/v1/docs/{did}")).json()["doc"]["shared"] is True
            assert (await b.get(f"/v1/docs/{did}/hwpx")).status_code == 200
            put = await b.put(
                f"/v1/docs/{did}", headers=hb, json={"title": "받은 사람이 고침", "base_version": 1}
            )
            assert put.status_code == 404
            assert (await b.delete(f"/v1/docs/{did}", headers=hb)).status_code == 404
            assert (await b.get(f"/v1/docs/{did}/versions")).status_code == 404
            assert (await b.get(f"/v1/projects/{pid}")).status_code == 404
            assert (
                await b.get(f"/v1/shares?doc_id={did}")
            ).status_code == 404  # 공유 관리는 주인만
            assert (await _share(b, hb, did, number=OWNER_NO)).status_code == 404

            # 보기만 — 의견 403
            add = {"item_key": "period", "body": "기간이 짧아 보입니다."}
            r = await b.post(f"/v1/shares/docs/{did}/comments", headers=hb, json=add)
            assert r.status_code == 403

            # 의견 쓰기로 바꾼다 (주인)
            r = await a.patch(f"/v1/shares/{share['id']}", headers=ha, json={"level": "comment"})
            assert r.status_code == 200 and r.json()["share"]["level"] == "comment"
            r = await b.post(f"/v1/shares/docs/{did}/comments", headers=hb, json=add)
            assert r.status_code == 201, r.text
            comment = r.json()["comment"]
            assert comment["author_label"] == "나" and comment["mine"] is True
            assert comment["item_title"] == "연구기간" and comment["can_edit"] is True
            assert comment["can_resolve"] is False

            # 주인의 알림·과제 응답의 건수
            owner_inbox = (await a.get("/v1/notifications")).json()["items"]
            assert owner_inbox[0]["title"] == "공유한 문서에 새 의견이 있습니다 — 지어낸 보고서"
            assert owner_inbox[0]["link"] == f"/shares/docs/{did}"
            project = (await a.get(f"/v1/projects/{pid}")).json()["project"]
            assert project["shares"] == {did: {"shares": 1, "open_comments": 1}}

            # 주인이 보는 의견 — "직원 1 (메모)", 남의 의견은 못 고치고 해결만
            seen = (await a.get(f"/v1/shares/docs/{did}/comments")).json()
            assert seen["open"] == 1
            row = seen["comments"][0]
            assert row["author_label"] == "직원 1 (검토 담당)"
            assert row["can_edit"] is False and row["can_resolve"] is True
            cid = row["id"]
            url = f"/v1/shares/docs/{did}/comments/{cid}"
            assert (await a.patch(url, headers=ha, json={"body": "주인이 고침"})).status_code == 403
            assert row["can_delete"] is True  # 지우기는 된다(아래 별도 시험)

            # 받은 사람은 자기 의견을 고친다 / 해결 표시는 못 한다
            r = await b.patch(url, headers=hb, json={"body": "기간이 짧아 보입니다(수정)."})
            assert r.status_code == 200 and r.json()["comment"]["body"].endswith("(수정).")
            assert (await b.post(f"{url}/resolve", headers=hb)).status_code == 403

            # 주인이 해결 → 의견 쓴 사람에게 알림, 해결된 의견은 고칠 수 없다
            r = await a.post(f"{url}/resolve", headers=ha)
            assert r.status_code == 200 and r.json()["comment"]["resolved"] is True
            titles = [i["title"] for i in (await b.get("/v1/notifications")).json()["items"]]
            assert titles[0] == "남긴 의견이 해결 표시되었습니다 — 지어낸 보고서"
            assert (await b.patch(url, headers=hb, json={"body": "다시"})).status_code == 403
            r = await a.post(f"{url}/reopen", headers=ha)
            assert r.json()["comment"]["resolved"] is False
            assert (await b.delete(url, headers=hb)).status_code == 204

            # 주인도 자기 의견을 남긴다(받은 사람에게는 "문서 작성자")
            r = await a.post(
                f"/v1/shares/docs/{did}/comments",
                headers=ha,
                json={"item_key": "whole", "body": "전체적으로 봐 주십시오."},
            )
            assert r.status_code == 201
            labels = [
                c["author_label"]
                for c in (await b.get(f"/v1/shares/docs/{did}/comments")).json()["comments"]
            ]
            assert labels == ["문서 작성자"]

            # 거두기 → 받은 사람은 더 열 수 없다
            assert (await a.delete(f"/v1/shares/{share['id']}", headers=ha)).status_code == 204
            assert (await b.get(f"/v1/docs/{did}")).status_code == 404
            assert (await b.get(f"/v1/shares/docs/{did}")).status_code == 404
            assert (await b.get(f"/v1/shares/docs/{did}/comments")).status_code == 404
            assert (await b.get("/v1/shares/received")).json()["docs"] == []
            assert (await a.delete(f"/v1/shares/{share['id']}", headers=ha)).status_code == 404
    # 사번 원문은 응답·저장·로그 어디에도 없다
    svc = ctx.services["shares"]
    stored = str([s.model_dump() for s in svc.store.shares()])
    stored += str([c.model_dump() for c in svc.store.comments(did)])
    logs = " ".join(r.getMessage() for r in caplog.records)
    for number in (OWNER_NO, OTHER_NO, OTHER_NO.replace("-", "")):
        for where, text in (("응답", " ".join(texts)), ("저장", stored), ("로그", logs)):
            assert number not in text, (where, number)


async def test_who_can_share_and_with_whom(app):
    async with client_for(app) as a, client_for(app) as g, client_for(app) as adm:
        ha = await staff(a, OWNER_NO)
        _, did = await _doc(a, ha)
        # 등록되지 않은 사번·자기 자신·꼴이 아닌 값 → 422 (문구에 사번을 되돌려 쓰지 않는다)
        for number, phrase in (
            ("E2E-9999", "등록된 사번 계정을 찾지 못했습니다"),
            ("bad no!", "등록된 사번 계정을 찾지 못했습니다"),
            (OWNER_NO, "자기 자신"),
            (f" {OWNER_NO.replace('-', ' ')} ", "자기 자신"),  # 로그인과 같은 정규화(공백·하이픈)
        ):
            r = await _share(a, ha, did, number=number)
            assert r.status_code == 422 and phrase in r.json()["detail"], (number, r.text)
            assert number not in r.text
        assert (await _share(a, ha, did, level="edit")).status_code == 422
        long_memo = await _share(a, ha, did, memo="가" * 21)
        assert long_memo.status_code == 422 and "20자 이하" in long_memo.json()["detail"]

        # 같은 사람에게 두 번 — 새 공유가 아니라 권한·메모만 바뀐다(200)
        assert (await _share(a, ha, did)).status_code == 201
        again = await _share(a, ha, did, level="comment", memo="기획")
        assert again.status_code == 200 and again.json()["created"] is False
        listed = (await a.get(f"/v1/shares?doc_id={did}")).json()
        assert [(s["label"], s["level"], s["memo"]) for s in listed["shares"]] == [
            ("직원 1", "comment", "기획")
        ]
        assert listed["can_manage"] is True

        # 공용 계정 — 공유 경로 전체 403, 공유받을 수도 없다
        hg = await guest(g)
        assert (await g.get("/v1/shares/received")).status_code == 403
        assert (await _share(g, hg, did)).status_code == 403
        assert (await g.get(f"/v1/shares/docs/{did}")).status_code == 403
        assert (await g.get(f"/v1/docs/{did}")).status_code == 404
        _, gdoc = await _doc(g, hg, "공용 계정의 문서")
        assert (await _share(g, hg, gdoc)).status_code == 403  # 공용 계정은 공유하지 못한다

        # 관리자 — 읽기만 (공유 목록·공유 보기·의견 읽기 ○, 공유 만들기·의견 쓰기 ×)
        assert (await adm.get(f"/v1/shares?doc_id={did}", headers=AUTH)).status_code == 200
        view = (await adm.get(f"/v1/shares/docs/{did}", headers=AUTH)).json()
        assert view["role"] == "admin" and view["can"]["comment"] is False
        assert view["can"]["edit_body"] is False  # 공유 화면에는 본문 고치기 단추가 없다
        assert (await adm.get(f"/v1/shares/docs/{did}/comments", headers=AUTH)).status_code == 200
        r = await _share(adm, AUTH, did, number=OTHER_NO)
        assert r.status_code == 403
        r = await adm.post(
            f"/v1/shares/docs/{did}/comments",
            headers=AUTH,
            json={"item_key": "whole", "body": "관리자 의견"},
        )
        assert r.status_code == 403
        assert (await adm.get("/v1/shares/received", headers=AUTH)).json() == {"docs": []}


async def test_comment_input_is_checked(app):
    async with client_for(app) as a, client_for(app) as b:
        ha, hb = await staff(a, OWNER_NO), await staff(b, OTHER_NO)
        _, did = await _doc(a, ha)
        await _share(a, ha, did, level="comment")
        url = f"/v1/shares/docs/{did}/comments"
        for body, phrase in (
            ({"item_key": "nope", "body": "x"}, "없는 항목"),
            ({"item_key": "whole", "body": " \n "}, "적어 주십시오"),
            ({"item_key": "whole", "body": "가" * 2001}, "2000자 이하"),
        ):
            r = await b.post(url, headers=hb, json=body)
            assert r.status_code == 422 and phrase in r.json()["detail"], r.text
        r = await b.post(url, headers=hb, json={"item_key": "whole", "body": "<b>굵게</b>\x07"})
        assert r.json()["comment"]["body"] == "<b>굵게</b>"  # 글자로만 둔다(화면은 글자로 그린다)
        assert (await b.post(url, json={"item_key": "whole", "body": "x"})).status_code == 403
        assert (
            await b.patch(f"{url}/c-000000000000", headers=hb, json={"body": "x"})
        ).status_code == 404
        assert (await b.patch(f"{url}/../x", headers=hb, json={"body": "x"})).status_code == 404


async def test_unknown_staff_numbers_are_throttled(app):
    ctx = app.state.api_context
    ctx.services["shares"].settings = ctx.services["shares"].settings.model_copy(
        update={"lookup_failures_per_hour": 3}
    )
    async with client_for(app) as a:
        ha = await staff(a, OWNER_NO)
        _, did = await _doc(a, ha)
        for i in range(3):
            assert (await _share(a, ha, did, number=f"E2E-900{i}")).status_code == 422
        r = await _share(a, ha, did, number=OTHER_NO)  # 맞는 사번도 잠시 막는다
        assert r.status_code == 429 and "잠시 뒤" in r.json()["detail"]


async def test_deleted_doc_drops_its_shares_and_comments(app):
    ctx = app.state.api_context
    async with client_for(app) as a, client_for(app) as b:
        ha, hb = await staff(a, OWNER_NO), await staff(b, OTHER_NO)
        _, did = await _doc(a, ha)
        await _share(a, ha, did, level="comment")
        await b.post(
            f"/v1/shares/docs/{did}/comments",
            headers=hb,
            json={"item_key": "whole", "body": "의견"},
        )
        assert (await a.delete(f"/v1/docs/{did}", headers=ha)).status_code == 204
        assert (await b.get("/v1/shares/received")).json()["docs"] == []
        svc = ctx.services["shares"]
        assert svc.store.shares() == [] and svc.store.comments(did) == []


async def test_project_field_is_only_for_the_owner(app):
    async with client_for(app) as a, client_for(app) as g:
        ha = await staff(a, OWNER_NO)
        pid, did = await _doc(a, ha)
        assert (await a.get(f"/v1/projects/{pid}")).json()["project"]["shares"] == {}
        await _share(a, ha, did)
        assert (await a.get(f"/v1/projects/{pid}")).json()["project"]["shares"] == {
            did: {"shares": 1, "open_comments": 0}
        }
        hg = await guest(g)
        gp, _ = await _doc(g, hg)
        assert (await g.get(f"/v1/projects/{gp}")).json()["project"]["shares"] is None


async def test_switch_off_hides_the_paths_and_closes_shared_reading(tmp_path):
    from tests.entrypoints.test_projects_api import make_settings

    settings = make_settings(tmp_path)
    (settings.config_dir / "shares.yaml").write_text("enabled: false\n", encoding="utf-8")
    from rra.composition import build_api

    app = build_api(settings, sse_poll_sec=0.01)
    async with client_for(app) as a, client_for(app) as b:
        assert (await a.get("/healthz")).json()["features"]["shares"] is False
        ha = await staff(a, OWNER_NO)
        await staff(b, OTHER_NO)
        _, did = await _doc(a, ha)
        assert (await _share(a, ha, did)).status_code == 404
        assert (await a.get("/v1/shares/received")).status_code == 404
        assert (await a.get(f"/v1/shares/docs/{did}")).status_code == 404
        assert (await b.get(f"/v1/docs/{did}")).status_code == 404
        assert "shares" not in (await a.get("/v1/projects")).json()["projects"][0]


@pytest.fixture
def three(monkeypatch, tmp_path):
    """받는 사람 둘 — 가짜 모드 고정 계정에 셋째 사번(지어낸 것)을 더한다(로그인·공유 둘 다)."""
    import rra.adapters.fake.auth as fake_auth

    monkeypatch.setattr(fake_auth, "FAKE_STAFF", (*FAKE_STAFF, THIRD_NO))
    return make_app(tmp_path)


THIRD_NO = "E2E-0003"


async def test_revoke_then_delete_leaves_no_comments_behind(app):
    """검토 재현: A→B 의견 쓰기 공유 → B 의견 → A 거둠 → A 문서 지움 → 양쪽 받은 목록 → 의견이 남지
    않는다. 공유한 적 없는 문서에 주인이 남긴 의견도 같다."""
    svc = app.state.api_context.services["shares"]
    async with client_for(app) as a, client_for(app) as b:
        ha, hb = await staff(a, OWNER_NO), await staff(b, OTHER_NO)
        _, did = await _doc(a, ha)
        sid = (await _share(a, ha, did, level="comment")).json()["share"]["id"]
        r = await b.post(
            f"/v1/shares/docs/{did}/comments",
            headers=hb,
            json={"item_key": "whole", "body": "의견"},
        )
        assert r.status_code == 201
        assert (await a.delete(f"/v1/shares/{sid}", headers=ha)).status_code == 204
        assert len(svc.store.comments(did)) == 1  # 문서가 있는 동안은 남는다
        assert (await a.delete(f"/v1/docs/{did}", headers=ha)).status_code == 204
        assert (await a.get("/v1/shares/received")).json()["docs"] == []
        assert (await b.get("/v1/shares/received")).json()["docs"] == []
        assert svc.store.comments(did) == [] and did not in svc.store.comment_doc_ids()

        # 공유한 적 없는 문서에 주인만 의견을 남기고 지운 경우 — 주인의 공유 목록을 열 때 정리
        _, lone = await _doc(a, ha, "공유하지 않은 문서")
        _, kept = await _doc(a, ha, "남는 문서")
        for d in (lone, kept):
            r = await a.post(
                f"/v1/shares/docs/{d}/comments",
                headers=ha,
                json={"item_key": "whole", "body": "메모"},
            )
            assert r.status_code == 201
        assert (await a.delete(f"/v1/docs/{lone}", headers=ha)).status_code == 204
        assert (await a.get(f"/v1/shares?doc_id={kept}")).status_code == 200
        assert svc.store.comment_doc_ids() == [kept]


async def test_owner_deletes_others_comments_but_never_edits_them(app):
    async with client_for(app) as a, client_for(app) as b:
        ha, hb = await staff(a, OWNER_NO), await staff(b, OTHER_NO)
        _, did = await _doc(a, ha)
        await _share(a, ha, did, level="comment")
        url = f"/v1/shares/docs/{did}/comments"
        theirs = (
            await b.post(url, headers=hb, json={"item_key": "whole", "body": "받은 사람 의견"})
        ).json()["comment"]["id"]
        mine = (
            await a.post(url, headers=ha, json={"item_key": "whole", "body": "주인 의견"})
        ).json()["comment"]["id"]
        seen = {c["id"]: c for c in (await b.get(url)).json()["comments"]}
        assert seen[mine]["can_delete"] is False and seen[theirs]["can_delete"] is True
        assert (await b.delete(f"{url}/{mine}", headers=hb)).status_code == 403
        await a.post(f"{url}/{theirs}/resolve", headers=ha)
        assert (await a.patch(f"{url}/{theirs}", headers=ha, json={"body": "x"})).status_code == 403
        assert (await a.delete(f"{url}/{theirs}", headers=ha)).status_code == 204  # 해결돼 있어도
        assert [c["id"] for c in (await a.get(url)).json()["comments"]] == [mine]


async def test_memo_names_reach_only_the_owner(three):
    """받은 사람 둘이 각자 의견을 쓴다 — 둘째는 첫째를 메모 없이 "직원 1"로 본다. 관리자 목록에도
    메모가 없다."""
    async with (
        client_for(three) as a,
        client_for(three) as b,
        client_for(three) as c,
        client_for(three) as adm,
    ):
        ha, hb, hc = (
            await staff(a, OWNER_NO),
            await staff(b, OTHER_NO),
            await staff(c, THIRD_NO),
        )
        _, did = await _doc(a, ha)
        await _share(a, ha, did, level="comment", memo="첫째 메모")
        await _share(a, ha, did, number=THIRD_NO, level="comment", memo="둘째 메모")
        url = f"/v1/shares/docs/{did}/comments"
        await b.post(url, headers=hb, json={"item_key": "whole", "body": "첫째 의견"})
        await c.post(url, headers=hc, json={"item_key": "whole", "body": "둘째 의견"})
        as_c = [x["author_label"] for x in (await c.get(url)).json()["comments"]]
        assert as_c == ["직원 1", "나"]
        as_b = [x["author_label"] for x in (await b.get(url)).json()["comments"]]
        assert as_b == ["나", "직원 2"]
        as_owner = [x["author_label"] for x in (await a.get(url)).json()["comments"]]
        assert as_owner == ["직원 1 (첫째 메모)", "직원 2 (둘째 메모)"]
        for viewer in (b, c):
            assert "메모" not in (await viewer.get(url)).text
            assert "메모" not in (await viewer.get(f"/v1/shares/docs/{did}")).text
        listed = (await adm.get(f"/v1/shares?doc_id={did}", headers=AUTH)).json()["shares"]
        assert [(s["label"], s["memo"]) for s in listed] == [("직원 1", ""), ("직원 2", "")]
        admin_view = (await adm.get(url, headers=AUTH)).json()["comments"]
        assert [x["author_label"] for x in admin_view] == ["직원 1", "직원 2"]
        mine = (await a.get(f"/v1/shares?doc_id={did}")).json()["shares"]
        assert [s["memo"] for s in mine] == ["첫째 메모", "둘째 메모"]


async def test_a_broken_shares_file_closes_sharing_instead_of_overwriting(app, tmp_path, caplog):
    """운영 저장소(파일)가 깨지면 공유 경로는 409 안내, 공유받은 사람의 읽기는 닫히고, 기존 파일은
    옆에 남는다(새로 덮어쓰지 않는다)."""
    from rra.adapters.shares import FileShareStore

    svc = app.state.api_context.services["shares"]
    root = tmp_path / "share-files"
    svc.store = FileShareStore(root)
    async with client_for(app) as a, client_for(app) as b:
        ha = await staff(a, OWNER_NO)
        await staff(b, OTHER_NO)
        _, did = await _doc(a, ha)
        assert (await _share(a, ha, did)).status_code == 201
        assert (await b.get(f"/v1/docs/{did}")).status_code == 200
        (root / "shares.json").write_text('{"shares": 깨짐', encoding="utf-8")
        with caplog.at_level(logging.WARNING):
            r = await b.get("/v1/shares/received")
        assert r.status_code == 409
        assert r.json()["detail"] == "공유 정보를 읽지 못했습니다 — 관리자에게 알려 주십시오."
        assert (await b.get(f"/v1/docs/{did}")).status_code == 404  # 접근은 닫힌다
        assert (await _share(a, ha, did)).status_code == 409  # 쓰기 거절
        assert (await a.get(f"/v1/shares?doc_id={did}")).status_code == 409
        assert not (root / "shares.json").exists()
        assert len(list(root.glob("shares.json.corrupt-*"))) == 1
        project = (await a.get("/v1/projects")).json()["projects"][0]
        assert "shares" not in project  # 과제 화면은 그 칸만 빠진다(500 아님)
    assert "shares.store_corrupt kind=shares" in [r.getMessage() for r in caplog.records]
