"""보고서의 선택 칸·표를 화면에서 고친다 (ADR 0114) — 공용 문서 경로(`PUT /v1/docs/{id}`·
`POST /v1/projects/{id}/docs`)가 그 값을 서식 규칙으로 보는지. 가짜 모드 앱(실제 포트 없음).

- 서식이 붙은 보고서(앱이 만드는 모든 보고서): 모르는 선택지·하나만 고르는 칸에 둘·행 수 초과·모르는
  열·서식에 없는 항목은 422(문구에 항목 key 없음), 아무것도 저장되지 않는다.
- 손대지 않은 왕복: 읽어 들인 값을 그대로 보내면 새 버전이 생기지 않는다.
- 고친 선택·표 값은 한글 파일(항목 정리본·양식 채움)에 들어간다 — 내려받은 파일을 다시 읽어 확인.
- 서식 없이 붙인 보고서도 값의 모양은 보고서 서식(별지 제6호)을 따른다. 이미 저장된 값은 둔다.
- 표 칸 하나 5,000자. 남의 문서 404, 잠긴 문서 409 는 그대로.

자료는 모두 지어낸 것이다."""

from __future__ import annotations

import pytest

from rra.domain.rules import forms as form_rules
from rra.domain.rules import report_phase as phase_rules
from tests.entrypoints.test_projects_api import client_for, staff
from tests.entrypoints.test_reports_api import (
    OCTET,
    SPEC,
    WANT,
    app_with,
    outline_file,
    project,
    upload,
)
from tests.entrypoints.test_rollback_safety import (
    LOCKED,
    OTHER_NO,
    OWNER_NO,
    new_code,
    rewrite,
    set_needs,
    stored,
)
from tests.fakes_reports import REPORT_VALUES

FORM = "연구완료 (중간) 보고서"
EDITED = {
    "field": ["management"],  # 하나 고르기 — 바꿈
    "category": [],  # 고르지 않음으로 되돌림
    "conduct_method": ["self", "outsourcing"],  # 여럿 — 하나 끄고 하나 켬
    "utilization_methods": ["strategy_plan", "manual", "commercialization"],
    "intellectual_property": [
        {"kind": "등록", "type": "특허", "title": "지어낸 고친 장치", "number": "지어낸 번호 12"},
    ],  # 한 칸 고치고 한 줄 지움
    "papers": [
        {"kind": "국내", "title": "지어낸 논문", "journal": "지어낸 학술지"},
        {"kind": "국외", "title": "지어낸 둘째 논문", "author": "지어낸 저자"},
    ],  # 한 줄 더함
    "promotion": [{"kind": "사내", "media": "지어낸 소식지", "content": "지어낸 홍보 글\n둘째 줄"}],
}


def bad(title: str) -> str:
    return f"{FORM} — '{title}' 항목의 값을 확인해 주십시오."


async def put(c, h, doc, values, **extra):
    return await c.put(
        f"/v1/docs/{doc['id']}",
        json={"base_version": doc["version"], "content": {**doc["content"], "values": values}},
        headers=h,
        **extra,
    )


@pytest.fixture
async def client(tmp_path):
    async with client_for(app_with(tmp_path)) as c:
        yield c


# ── 서식이 붙은 보고서 — 공용 경로가 서식 규칙으로 본다 ──────────
async def test_public_put_refuses_choice_and_table_values_the_form_does_not_allow(client):
    h = await staff(client)
    pid = await project(client, h)
    doc = (await upload(client, h, pid)).json()["doc"]
    v = doc["content"]["values"]
    assert v == WANT and doc["form_id"] == phase_rules.REPORT_FORM
    too_many = [{"title": f"지어낸 논문 {n}"} for n in range(form_rules.MAX_TABLE_ROWS + 1)]
    cases = [
        ({**v, "field": ["nope"]}, bad("분야")),  # 모르는 선택지
        ({**v, "field": ["management", "technology"]}, bad("분야")),  # 하나만 고르는 칸에 둘
        ({**v, "task_type": {"basic": True}}, bad("과제유형")),  # 모양이 다른 값
        ({**v, "conduct_method": ["self", 3]}, bad("연구수행방법")),
        ({**v, "papers": too_many}, bad("3. 참여연구원 연구논문 실적")),  # 행 수 초과
        ({**v, "papers": [{"nope": "지어낸 글"}]}, bad("3. 참여연구원 연구논문 실적")),  # 모르는 열
        ({**v, "papers": "지어낸 글"}, bad("3. 참여연구원 연구논문 실적")),
        ({**v, "prototype": ["지어낸 글"]}, bad("5. 시제품 발생여부")),
        ({**v, "licenses": [{"contract": ["지어낸 글"]}]}, bad("2. 기술실시계약")),
        ({**v, "signature": "지어낸 서명"}, f"{FORM} — 서식에 없는 항목이 들어 있습니다."),
        (["지어낸 글"], f"{FORM} — 항목 값의 모양이 올바르지 않습니다."),
    ]
    for values, detail in cases:
        r = await put(client, h, doc, values)
        assert r.status_code == 422, (detail, r.text)
        assert r.json()["detail"] == detail
        # 문구에 내부 이름(서식 id·항목 key)이 없다
        for inner in ("bylaw_annex06", "field", "papers", "task_type", "prototype", "licenses"):
            assert inner not in r.json()["detail"]
    now = (await client.get(f"/v1/docs/{doc['id']}", headers=h)).json()["doc"]
    assert now["version"] == 1 and now["content"]["values"] == WANT  # 아무것도 저장되지 않았다
    # 이 서식에는 늘 비워 두는 칸(서명·확정)이 없다 — 있다면 어떤 값이 와도 빈칸이 된다(서식 규칙)
    assert form_rules.blank_keys(SPEC) == []
    # 끝의 한도까지는 받는다
    full = too_many[:-1]
    r = await put(client, h, doc, {**v, "papers": full})
    assert r.status_code == 200 and r.json()["doc"]["content"]["values"]["papers"] == full


async def test_untouched_round_trip_changes_nothing(client):
    """읽어 들인 값을 그대로 보내면(화면에서 손대지 않고 [저장]) 값도 버전도 그대로다."""
    h = await staff(client)
    pid = await project(client, h)
    doc = (await upload(client, h, pid)).json()["doc"]
    r = await put(client, h, doc, doc["content"]["values"])
    assert r.status_code == 200, r.text
    assert r.json()["saved"] is False and r.json()["doc"]["version"] == 1
    assert r.json()["doc"]["content"] == doc["content"]


@pytest.mark.parametrize("original", [False, True], ids=["outline", "form_fill"])
async def test_edited_choices_and_tables_are_saved_and_reach_the_hwpx_file(tmp_path, original):
    """선택 칸·표를 고쳐 저장 → 그대로 남고, 내려받은 한글 파일(항목 정리본·양식 채움)을 다시 읽으면
    고친 값이 나온다. 글 칸은 바뀌지 않는다."""
    async with client_for(app_with(tmp_path, original=original)) as c:
        h = await staff(c)
        pid = await project(c, h)
        made = await c.post(
            f"/v1/projects/{pid}/docs",
            json={
                "kind": "report",
                "form_id": "bylaw_annex06",
                "title": "완료 보고서",
                "content": {"values": REPORT_VALUES, "report_phase": "final"},
            },
            headers=h,
        )
        doc = made.json()["doc"]
        r = await put(c, h, doc, {**doc["content"]["values"], **EDITED})
        assert r.status_code == 200, r.text
        want = form_rules.normalize(SPEC, {**REPORT_VALUES, **EDITED})
        saved = r.json()["doc"]
        assert r.json()["saved"] is True and saved["version"] == 2
        assert saved["content"] == {"values": want, "report_phase": "final"}
        assert {k: want[k] for k in EDITED} == EDITED  # 화면이 보낸 꼴이 저장된 꼴이다
        again = (await c.get(f"/v1/docs/{doc['id']}", headers=h)).json()["doc"]
        assert again["content"]["values"] == want  # 다시 열어도 그대로
        down = await c.get(f"/v1/docs/{doc['id']}/hwpx", headers=h)
        assert down.status_code == 200, down.text
        read = await upload(c, h, pid, down.content, phase="final")
        assert read.status_code == 201, read.text
        got = read.json()["doc"]["content"]["values"]
        assert {k: got[k] for k in EDITED} == EDITED
        assert got == want


async def test_a_table_cell_is_capped_and_the_refusal_names_the_table_and_row(client):
    h = await staff(client)
    pid = await project(client, h)
    doc = (await upload(client, h, pid)).json()["doc"]
    v = doc["content"]["values"]
    long = "가" * (phase_rules.MAX_FIELD_CHARS + 1)
    over = [{"kind": "사내"}, {"content": long}]
    r = await put(client, h, doc, {**v, "promotion": over})
    assert r.status_code == 422
    # 어느 표의 몇 번째 줄인지 — 표 이름은 서식의 항목 제목(내부 이름 없음)
    assert r.json()["detail"] == (
        "'4. 연구성과 홍보 실적' 표 2번째 줄의 칸 하나가 5,000자를 넘습니다. 줄여 주십시오."
    )
    assert "promotion" not in r.json()["detail"] and "content" not in r.json()["detail"]
    at = [{"content": "가" * phase_rules.MAX_FIELD_CHARS}]
    r = await put(client, h, doc, {**v, "promotion": at})
    assert r.status_code == 200 and r.json()["doc"]["content"]["values"]["promotion"] == at
    # 새 보고서를 만들 때도 같다
    made = await client.post(
        f"/v1/projects/{pid}/docs",
        json={
            "kind": "report",
            "form_id": "bylaw_annex06",
            "content": {"values": {"papers": [{"title": long}]}},
        },
        headers=h,
    )
    assert made.status_code == 422
    assert made.json()["detail"].startswith("'3. 참여연구원 연구논문 실적' 표 1번째 줄의 칸 하나가")


async def long_cell_report(c, h, pid, **content) -> dict:
    """한글 파일 올리기로 5,000자 넘는 표 칸이 들어온 보고서(올리기는 표 칸 길이를 보지 않는다)."""
    made = await c.post(
        f"/v1/projects/{pid}/docs",
        json={
            "kind": "report",
            "form_id": "bylaw_annex06",
            "title": "연구완료 (중간) 보고서",
            "content": {"values": REPORT_VALUES, **content},
        },
        headers=h,
    )
    assert made.status_code == 201, made.text
    long = "가" * (phase_rules.MAX_FIELD_CHARS + 1000)
    data = outline_file({**REPORT_VALUES, "promotion": [{"kind": "사내", "content": long}]})
    r = await c.post(
        f"/v1/reports/{made.json()['doc']['id']}/files",
        params={"base_version": 1},
        headers={**h, **OCTET},
        content=data,
    )
    assert r.status_code == 200, r.text
    doc = r.json()["doc"]
    assert doc["content"]["values"]["promotion"] == [{"kind": "사내", "content": long}]
    return doc


async def test_a_long_cell_from_an_uploaded_file_does_not_block_other_saves(client):
    """올린 파일의 긴 표 칸은 그대로 두고 다른 칸·중간/완료를 저장할 수 있다 — 그 표를 고칠 때만
    줄여야 한다."""
    h = await staff(client)
    pid = await project(client, h)
    doc = await long_cell_report(client, h, pid, report_phase="interim")
    v = doc["content"]["values"]
    r = await put(client, h, doc, {**v, "goal": ["다른 칸만 고쳤다."], "field": ["management"]})
    assert r.status_code == 200, r.text
    doc = r.json()["doc"]
    r = await client.put(
        f"/v1/docs/{doc['id']}",
        json={
            "base_version": doc["version"],
            "content": {**doc["content"], "report_phase": "final"},
        },
        headers=h,
    )
    assert r.status_code == 200 and r.json()["doc"]["content"]["report_phase"] == "final"
    doc = r.json()["doc"]
    more = [*doc["content"]["values"]["promotion"], {"kind": "사외"}]
    r = await put(client, h, doc, {**doc["content"]["values"], "promotion": more})
    assert r.status_code == 422 and "'4. 연구성과 홍보 실적' 표 1번째 줄" in r.json()["detail"]
    r = await put(client, h, doc, {**doc["content"]["values"], "promotion": [{"kind": "사외"}]})
    assert r.status_code == 200, r.text  # 줄이면 저장된다


async def test_promo_phase_pick_works_on_a_report_with_a_long_uploaded_cell(client):
    """홍보문 화면의 '중간·완료 고르기'(`save_report_phases`)가 긴 표 칸이 든 보고서에서도 된다 —
    이미 저장된 값은 다시 검사하지 않는다(문서의 지금 내용을 함께 넘긴다)."""
    h = await staff(client)
    pid = await project(client, h)
    doc = await long_cell_report(client, h, pid)  # 중간·완료를 고르지 않은 보고서
    assert "report_phase" not in doc["content"]
    rows = (await client.get("/v1/promo/stages", params={"project_id": pid}, headers=h)).json()
    interim = next(s for s in rows["stages"] if s["stage"] == "interim")
    assert [s["ref"]["doc_id"] for s in interim["ask"]] == [doc["id"]]
    r = await client.post(
        "/v1/promo/ai/draft",
        json={
            "stage": "interim",
            "kinds": ["news"],
            "project_id": pid,
            "source_docs": [doc["id"]],
            "report_phases": {doc["id"]: "interim"},
        },
        headers=h,
    )
    assert r.status_code == 201, r.text
    saved = (await client.get(f"/v1/docs/{doc['id']}", headers=h)).json()["doc"]
    assert saved["content"]["report_phase"] == "interim"
    assert saved["content"]["values"] == doc["content"]["values"]  # 값은 그대로


async def test_choice_and_table_edits_do_not_make_a_report_promo_content(client):
    """홍보문이 자료로 쓰는 것은 글 칸뿐 — 선택 칸·표만 채운 보고서는 '내용 없음' 그대로.
    (발표자료는 다르다 — 아래 `test_slides_read_edited_choices_and_tables_like_uploaded_ones`.)"""
    h = await staff(client)
    pid = await project(client, h)
    made = await client.post(
        f"/v1/projects/{pid}/docs",
        json={
            "kind": "report",
            "form_id": "bylaw_annex06",
            "title": "선택과 표만 채운 보고서",
            "content": {"report_phase": "interim"},
        },
        headers=h,
    )
    doc = made.json()["doc"]
    assert "values" not in doc["content"]  # 붙이기만 한 보고서
    r = await put(client, h, doc, EDITED)
    assert r.status_code == 200, r.text
    rows = (await client.get("/v1/promo/stages", params={"project_id": pid}, headers=h)).json()
    interim = next(s for s in rows["stages"] if s["stage"] == "interim")
    assert interim["sources"] == []
    assert [s["ref"]["doc_id"] for s in interim["empty"]] == [doc["id"]]


async def test_slides_read_edited_choices_and_tables_like_uploaded_ones(client):
    """발표자료는 보고서의 표도 근거로 쓴다(글 칸만이 아니다 — 이 PR 전부터 그렇다). 화면에서 고친
    값과 한글 파일 올리기로 들어온 값은 같은 꼴이라 같은 발표자료가 나온다 — 그 동작을 고정."""
    h = await staff(client)
    only = {k: v for k, v in EDITED.items() if v}  # 선택 칸·표만 채운 보고서

    async def slides(pid: str) -> dict:
        r = await client.post(
            "/v1/slides/ai/draft", json={"project_id": pid, "kind": "final"}, headers=h
        )
        assert r.status_code == 201, r.text
        return r.json()["slides"]

    # ① 붙인 뒤 화면에서(공용 PUT) 선택 칸·표만 채운 보고서
    edited_pid = await project(client, h, "지어낸 발표자료 과제")
    made = await client.post(
        f"/v1/projects/{edited_pid}/docs",
        json={
            "kind": "report",
            "form_id": "bylaw_annex06",
            "title": "완료 보고서",
            "content": {"report_phase": "final"},
        },
        headers=h,
    )
    r = await put(client, h, made.json()["doc"], only)
    assert r.status_code == 200, r.text
    # ② 같은 값이 한글 파일 올리기로 들어온 보고서
    uploaded_pid = await project(client, h, "지어낸 발표자료 과제")
    up = await upload(client, h, uploaded_pid, outline_file(only), phase="final")
    assert up.status_code == 201, up.text
    assert up.json()["doc"]["content"]["values"] == r.json()["doc"]["content"]["values"]

    first, second = await slides(edited_pid), await slides(uploaded_pid)
    results = next(x for x in first["slides"] if x["key"] == "results")
    assert results["table"]["rows"] == [["등록", "특허", "지어낸 고친 장치", "지어낸 번호 12"]]
    assert results["bullets"] == []  # 글 칸은 비어 있다 — 표만 실린다
    assert first["sources"] == [{"label": "연구완료(중간) 보고서", "title": "완료 보고서"}]
    assert first["slides"] == second["slides"]  # 화면에서 고친 값과 올린 값이 같은 발표자료를 낸다


# ── 서식 없이 붙인 보고서 ───────────────────────────────────
async def test_a_report_without_a_form_still_follows_the_report_form_shapes(tmp_path):
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        pid = await project(c, h)

        async def create(values):
            return await c.post(
                f"/v1/projects/{pid}/docs",
                json={
                    "kind": "report",
                    "title": "서식 없이 붙인 보고서",
                    "content": {"values": values},
                },
                headers=h,
            )

        r = await create({"field": ["nope"]})
        assert r.status_code == 422 and r.json()["detail"] == bad("분야")
        r = await create({"papers": "지어낸 글"})
        assert r.status_code == 422 and r.json()["detail"] == bad("3. 참여연구원 연구논문 실적")
        r = await create(["지어낸 글"])
        assert r.status_code == 422 and r.json()["detail"] == phase_rules.BAD_VALUES
        good = {
            "field": ["technology"],
            "papers": [{"title": "지어낸 논문"}],
            "elsewhere": "자유 칸",
        }
        r = await create(good)
        assert r.status_code == 201, r.text
        doc = r.json()["doc"]
        assert doc["form_id"] is None and doc["content"] == {"values": good}  # 고쳐 쓰지 않는다
        r = await put(c, h, doc, {**good, "field": ["management", "technology"]})
        assert r.status_code == 422 and r.json()["detail"] == bad("분야")
        r = await put(c, h, doc, {**good, "papers": [{"nope": "지어낸 글"}]})
        assert r.status_code == 422 and r.json()["detail"] == bad("3. 참여연구원 연구논문 실적")
        r = await put(c, h, doc, {**good, "field": ["management"], "papers": []})
        assert r.status_code == 200 and r.json()["doc"]["version"] == 2
        # 숫자로 저장된 글 칸을 참·거짓으로 바꾸면 '바뀐 값'이다(파이썬의 1 == True 에 속지 않는다)
        doc = r.json()["doc"]
        numbered = {**doc["content"]["values"], "project_title": 1}
        r = await put(c, h, doc, numbered)
        assert r.status_code == 200, r.text
        doc = r.json()["doc"]
        r = await put(c, h, doc, {**numbered, "project_title": True})
        assert r.status_code == 422 and r.json()["detail"] == bad("연구과제명")
        good = doc["content"]["values"]

        # 이 규칙이 생기기 전에 저장된 맞지 않는 값 — 그대로 보내는 저장은 막지 않는다
        old = {"field": ["nope"], "papers": "지어낸 옛 글", "goal": ["지어낸 목표"]}

        def old_values(data):
            data["content"] = {"values": dict(old)}

        rewrite(tmp_path, doc["id"], old_values)
        now = (await c.get(f"/v1/docs/{doc['id']}", headers=h)).json()["doc"]
        assert now["content"]["values"] == old
        r = await c.put(
            f"/v1/docs/{doc['id']}",
            json={
                "base_version": now["version"],
                "content": {**now["content"], "report_phase": "final"},
            },
            headers=h,
        )
        assert r.status_code == 200, r.text  # 중간·완료만 바꾸기
        now = r.json()["doc"]
        assert now["content"] == {"values": old, "report_phase": "final"}
        r = await put(c, h, now, {**old, "papers": "다른 맞지 않는 글"})
        assert r.status_code == 422  # 바꾸려면 맞는 값으로
        r = await put(c, h, now, {**old, "field": [], "papers": []})  # 화면이 빈칸으로 고쳐 보낸다
        assert r.status_code == 200, r.text
        assert r.json()["doc"]["content"]["values"] == {**old, "field": [], "papers": []}


# ── 권한·잠금은 그대로 ─────────────────────────────────────
async def test_others_get_404_and_a_locked_report_stays_locked(tmp_path):
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        pid = await project(c, h)
        doc = (await upload(c, h, pid)).json()["doc"]
        other = await staff(c, OTHER_NO)
        r = await put(c, other, doc, {**doc["content"]["values"], **EDITED})
        assert r.status_code == 404
        h = await staff(c, OWNER_NO)  # 다시 주인으로
        rewrite(tmp_path, doc["id"], set_needs(["reports.future_rule"]))
        before = stored(tmp_path, doc["id"])
        r = await put(c, h, doc, {**doc["content"]["values"], **EDITED})
        assert r.status_code == 409 and r.json()["code"] == "doc_locked"
        assert r.json()["detail"] == LOCKED
        assert stored(tmp_path, doc["id"]) == before
