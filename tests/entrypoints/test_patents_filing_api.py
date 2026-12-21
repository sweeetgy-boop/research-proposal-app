"""[특허 출원 완료] 표시 REST (E1, ADR 0104 덧붙임) — 가짜 모드 앱(build_api). 외부 호출 없음.

주인 200·남의 것 404·공용 계정 자기 것·관리자, 켜기·끄기·다시 켜기, 다른 값은 받지 않음, 과제
응답 칸 `patents = {filed, filed_on}`, 서비스 함수 `ctx.services["patents"].patent_filing` 와
`ctx.services["outcomes"].chose_patent` (홍보문이 읽는 꼴), 과제 폴더가 꺼지면 404. 자료는 지어낸
것.
"""

from __future__ import annotations

import inspect

import pytest

from rra.domain.models.patent_filing import FILING_UNREADABLE
from tests.entrypoints.test_api import AUTH
from tests.entrypoints.test_patents_api import build
from tests.entrypoints.test_projects_api import TODAY, client_for, guest, staff


@pytest.fixture
async def app(tmp_path):
    return build(tmp_path)


async def new_project(c, h, title: str = "지어낸 궤도 과제") -> str:
    r = await c.post("/v1/projects", headers=h, json={"title": title})
    assert r.status_code == 201, r.text
    return r.json()["project"]["id"]


def url(pid: str) -> str:
    return f"/v1/patents/projects/{pid}/filing"


async def test_owner_turns_the_mark_on_and_off(app):
    async with client_for(app) as c:
        h = await staff(c)
        pid = await new_project(c, h)
        r = await c.get(url(pid))
        assert r.status_code == 200
        assert r.json() == {"has_patent_docs": False, "filed": False, "filed_on": None}

        r = await c.put(url(pid), headers=h, json={"filed": True})
        assert r.status_code == 200, r.text
        assert r.json() == {
            "has_patent_docs": False,
            "filed": True,
            "filed_on": TODAY.isoformat(),
        }
        assert (await c.get(url(pid))).json()["filed"] is True
        project = (await c.get(f"/v1/projects/{pid}")).json()["project"]
        assert project["patents"] == {"filed": True, "filed_on": TODAY.isoformat()}
        listed = (await c.get("/v1/projects")).json()["projects"]
        assert [p["patents"] for p in listed if p["id"] == pid] == [project["patents"]]

        r = await c.put(url(pid), headers=h, json={"filed": False})
        assert r.json() == {"has_patent_docs": False, "filed": False, "filed_on": None}
        project = (await c.get(f"/v1/projects/{pid}")).json()["project"]
        assert project["patents"] == {"filed": False, "filed_on": None}


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"filed": "true"},
        {"filed": 1},
        {"filed": True, "filed_on": "2026-01-01"},  # 날짜는 서버가 정한다
        {"filed": True, "application_no": "10-2026-0000000"},  # 출원번호는 받지 않는다
    ],
)
async def test_only_a_boolean_is_accepted(app, body):
    async with client_for(app) as c:
        h = await staff(c)
        pid = await new_project(c, h)
        assert (await c.put(url(pid), headers=h, json=body)).status_code == 422
        assert (await c.get(url(pid))).json()["filed"] is False


async def test_needs_login_and_csrf(app):
    async with client_for(app) as c:
        h = await staff(c)
        pid = await new_project(c, h)
        assert (await c.put(url(pid), json={"filed": True})).status_code == 403  # CSRF 없음
    async with client_for(app) as anon:
        assert (await anon.get(url(pid))).status_code == 401
        assert (await anon.put(url(pid), json={"filed": True})).status_code in (401, 403)


async def test_other_people_get_404_guest_owns_theirs_admin_sees_all(app):
    async with client_for(app) as a, client_for(app) as b, client_for(app) as g:
        async with client_for(app) as adm:
            ha, hb, hg = await staff(a, "E2E-0001"), await staff(b, "E2E-0002"), await guest(g)
            pid = await new_project(a, ha)
            for other, h in ((b, hb), (g, hg)):
                assert (await other.get(url(pid))).status_code == 404
                r = await other.put(url(pid), headers=h, json={"filed": True})
                assert r.status_code == 404
            assert (await a.get(url(pid))).json()["filed"] is False  # 남이 켜지 못했다

            # 공용 계정도 자기 과제에는 켠다
            gp = await new_project(g, hg, "공용 계정의 지어낸 과제")
            assert (await g.put(url(gp), headers=hg, json={"filed": True})).json()["filed"]
            assert (await a.get(url(gp))).status_code == 404

            # 관리자는 주인을 찾아 연다
            r = await adm.put(url(pid), headers=AUTH, json={"filed": True})
            assert r.status_code == 200 and r.json()["filed"] is True
            assert (await a.get(url(pid))).json()["filed"] is True
            assert (await adm.get(url(gp), headers=AUTH)).json()["filed"] is True

            for bad in ("p-zzzzzzzzzzzz", "d-aaaaaaaaaaaa", "nope"):
                assert (await a.get(url(bad))).status_code == 404


async def test_patent_docs_count_and_the_service_function_matches_the_interface(app):
    ctx = app.state.api_context
    patents, outcomes = ctx.services["patents"], ctx.services["outcomes"]
    # 메인 고정 인터페이스: 동기 함수 (owner, project_id)
    for fn in (patents.patent_filing, outcomes.chose_patent):
        assert not inspect.iscoroutinefunction(fn)
        assert list(inspect.signature(fn).parameters) == ["owner", "project_id"]

    async with client_for(app) as c:
        h = await staff(c)
        pid = await new_project(c, h)
        owner = ctx.projects.find_project_owner(pid)
        assert patents.patent_filing(owner, pid) == (False, False)
        assert outcomes.chose_patent(owner, pid) is False

        ctx.projects.create_doc(owner, kind="prior_art", title="조사서", project_id=pid)
        assert (await c.get(url(pid))).json()["has_patent_docs"] is True
        assert patents.patent_filing(owner, pid) == (True, False)
        await c.put(url(pid), headers=h, json={"filed": True})
        assert patents.patent_filing(owner, pid) == (True, True)

        # 예상 성과(안) — 고른 후보에 특허가 있을 때만
        cands = [
            {"id": "patent-1", "branch": "patent", "title": "지어낸 특허 후보"},
            {"id": "paper-1", "branch": "paper", "title": "지어낸 논문 후보"},
        ]
        doc = ctx.projects.create_doc(
            owner,
            kind="expected_outcomes",
            project_id=pid,
            content={"candidates": cands, "chosen": ["paper-1"]},
        )
        assert outcomes.chose_patent(owner, pid) is False
        ctx.projects.save_doc(
            owner,
            doc.id,
            base_version=doc.version,
            content={"candidates": cands, "chosen": ["patent-1"]},
        )
        assert outcomes.chose_patent(owner, pid) is True
        # 다른 과제·남의 키·이상한 값은 예외 없이 거짓
        assert outcomes.chose_patent(owner, "p-zzzzzzzzzzzz") is False
        assert outcomes.chose_patent("staff-zzzzzzzzzzzz", pid) is False
        assert outcomes.chose_patent("../x", "x") is False
        assert patents.patent_filing("../x", "x") == (False, False)


async def test_deleted_project_leaves_no_mark_on_a_new_one(app):
    async with client_for(app) as c:
        h = await staff(c)
        pid = await new_project(c, h)
        await c.put(url(pid), headers=h, json={"filed": True})
        assert (await c.delete(f"/v1/projects/{pid}", headers=h)).status_code in (200, 204)
        assert (await c.get(url(pid))).status_code == 404
        other = await new_project(c, h, "다른 지어낸 과제")
        assert (await c.get(url(other))).json()["filed"] is False


async def test_unreadable_mark_is_409_and_the_project_field_is_left_out(tmp_path):
    from rra.adapters.patents import FilePatentFilingStore

    app = build(tmp_path)
    desk = app.state.api_context.services["patents"]
    root = tmp_path / "filing"
    desk.filing.store = FilePatentFilingStore(root)  # 가짜 모드의 메모리 대신 파일 저장소
    async with client_for(app) as c:
        h = await staff(c)
        pid = await new_project(c, h)
        owner = app.state.api_context.projects.find_project_owner(pid)
        (root / owner).mkdir(parents=True)
        (root / owner / f"{pid}.json").write_text("{깨짐", encoding="utf-8")
        r = await c.get(url(pid))
        assert r.status_code == 409 and r.json()["detail"] == FILING_UNREADABLE
        r = await c.put(url(pid), headers=h, json={"filed": True})
        assert r.status_code == 409
        project = (await c.get(f"/v1/projects/{pid}")).json()["project"]
        assert "patents" not in project  # 그 칸만 빠지고 과제 화면은 열린다
        # 특허 문서가 없는 과제라도 표시를 읽지 못하면 출원 전으로 보고 주의 쪽으로
        assert desk.patent_filing(owner, pid) == (True, False)


async def test_projects_switch_off_turns_the_feature_off(tmp_path):
    from rra.composition import build_api
    from tests.entrypoints.test_projects_api import make_settings

    settings = make_settings(tmp_path, projects_yaml="enabled: false\n")
    app = build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)
    async with client_for(app) as c:
        h = await staff(c)
        assert (await c.get(url("p-aaaaaaaaaaaa"))).status_code == 404
        r = await c.put(url("p-aaaaaaaaaaaa"), headers=h, json={"filed": True})
        assert r.status_code == 404


async def test_both_services_read_the_stored_project_links(app):
    """조립: 두 서비스가 과제 폴더와 같은 저장소의 정리 전 과제 연결을 본다(읽지 못한 문서 → 주의)."""
    ctx = app.state.api_context
    assert ctx.services["patents"].filing.project_store is ctx.projects.store
    assert ctx.services["outcomes"].project_store is ctx.projects.store
