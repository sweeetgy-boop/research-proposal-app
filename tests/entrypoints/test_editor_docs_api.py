"""편집 화면이 여는 작업 문서 **전 종류** (ADR 0136) — 자료는 `editor_doc_cases.CASES`.

① 열기만 하고 저장하면 새 버전이 없고 손대지 않은 자리는 한 글자도 달라지지 않는다 ② 화면 = 저장 =
내려받은 파일 ③ 잠긴 칸 거절 ④ 저장 규칙의 거절 문구 ⑤ 충돌 ⑥ 자기 것만 ⑦ 파일로 나가는 꾸밈만.
"""

from __future__ import annotations

import copy
import io
import json

import pytest

from rra.application.ports.editable_doc import EditRefused
from rra.domain.models.edit_doc import EditorSettings, EditParagraph, EditRun
from rra.domain.models.patents import REVIEW_BANNER
from rra.domain.models.project import DocKind
from rra.domain.rules.patents import DISCLOSURE_BLANK_KEYS, DISCLOSURE_HINTS
from tests.entrypoints.editor_doc_cases import CASES, PERSONAL, REPORT_VALUES, Case
from tests.entrypoints.editor_helpers import (
    body,
    cell,
    drafted,
    editor_app,
    editor_settings,
    opened,
    para,
    texts,
)
from tests.entrypoints.test_editor_api import hwpx_lines, make_plan, post, put
from tests.entrypoints.test_projects_api import client_for, guest, staff

# 편집 화면을 열지 않는 종류와 까닭 (ADR 0136)
NOT_OPENED = {
    DocKind.BUDGET_ESTIMATE: "계산하는 문서 — 자기 편집기가 있다",
    DocKind.EXPECTED_OUTCOMES: "글이 아니라 고르는 문서",
    DocKind.SELF_CHECK: "점검 결과",
    DocKind.PLAN_SELF_EVAL: "점검 결과",
}
KINDS = sorted(CASES)


@pytest.fixture
def app(tmp_path):
    return editor_app(tmp_path)


@pytest.fixture
async def c(app):
    async with client_for(app) as made:
        yield made


async def make(c, h, kind: str, content=None) -> str:
    ctx, case = c._transport.app.state.api_context, CASES[kind]
    r = await c.post("/v1/projects", headers=h, json={"title": "지어낸 과제"})
    pid = r.json()["project"]["id"]
    return ctx.projects.create_doc(
        ctx.projects.find_project_owner(pid),
        kind=kind,
        title="지어낸 문서",
        project_id=pid,
        form_id=case.form_id,
        content=copy.deepcopy(content or case.content),
        meta=copy.deepcopy(case.meta),
    ).id


def stored(c, ref: str) -> dict:
    ctx = c._transport.app.state.api_context
    return ctx.projects.get_doc(ctx.projects.find_doc_owner(ref), ref).content


def by_state(doc: dict, *states: str) -> set[str]:
    return {x["key"] for x in doc["cells"] if x["state"] in states}


def changed(case: Case, x: dict) -> list[dict]:
    """그 칸을 고친 블록 — 있던 문단은 끝에 말을 덧붙이고, 새 문단을 둘 수 있으면 하나 더한다."""
    blocks = copy.deepcopy(x["blocks"])
    if x["shape"] == "choice":
        options = [o["key"] for o in blocks[0]["options"]]
        blocks[0]["selected"] = [k for k in options if k not in blocks[0]["selected"]][:1]
        return blocks
    if x["shape"] == "table":
        table, name = blocks[0], blocks[0]["columns"][-1]["key"]
        if not table["rows"]:
            table["rows"] = [{"cells": {}}]
        row = table["rows"][-1]["cells"]
        row[name] = f"{row.get(name, '')} 고친 말".strip()
        return blocks
    if blocks:
        blocks[0]["runs"] = [{"text": texts(x)[0] + " 고친 말이다."}]
    if x["shape"] == "line":
        return blocks or [para("새로 쓴 말")]
    if x["key"] not in case.no_new:
        blocks.append(para("새로 쓴 문단이다."))
    return blocks


def said(x: dict) -> list[str]:
    """칸이 보여 주는 글 전부 — 문단(뒤의 출처 표시까지)·표·고른 것."""
    out = []
    for b in x["blocks"]:
        if b["kind"] == "paragraph":
            out.append("".join(r["text"] for r in b["runs"]) + (f" {b['mark']}" * bool(b["mark"])))
        elif b["kind"] == "table":
            out += [v for row in b["rows"] for v in row["cells"].values() if v]
        elif b["kind"] == "choice":
            out += [o["label"] for o in b["options"] if o["key"] in b["selected"]]
    return out


async def file_lines(c, h, kind: str, ref: str) -> list[str]:
    r = await c.get(CASES[kind].path.format(id=ref), headers=h)
    assert r.status_code == 200, r.text
    if not CASES[kind].path.endswith("pptx"):
        return hwpx_lines(r.content)
    from pptx import Presentation

    lines: list[str] = []
    for slide in Presentation(io.BytesIO(r.content)).slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                lines += [p.text for p in shape.text_frame.paragraphs]
            if shape.has_table:
                lines += [x.text for row in shape.table.rows for x in row.cells]
    return [line.strip() for line in lines if line.strip()]


# ── 표 ────────────────────────────────────────────────────
def test_every_kind_is_in_the_table(tmp_path):
    from rra.config_loader import feature_config

    opened_kinds = set(
        feature_config(editor_settings(tmp_path), "editor", EditorSettings).documents
    )
    # 이 셋은 자기 시험이 있다 (test_editor_api·test_editor_final_report_api)
    assert opened_kinds - {"proposal", "research_plan", "final_report"} == set(CASES)
    assert opened_kinds | set(NOT_OPENED) == set(DocKind)
    assert not opened_kinds & set(NOT_OPENED)


@pytest.mark.parametrize("kind", sorted(NOT_OPENED))
async def test_kinds_left_out_say_so(c, kind):
    h = await staff(c)
    ctx = c._transport.app.state.api_context
    r = await c.post("/v1/projects", headers=h, json={"title": "지어낸 과제"})
    pid = r.json()["project"]["id"]
    doc = ctx.projects.create_doc(
        ctx.projects.find_project_owner(pid), kind=kind, title="x", project_id=pid, content={}
    )
    r = await c.get(f"/v1/editor/{doc.id}", headers=h)
    assert r.status_code == 422 and r.json()["code"] == "editor_unsupported"


@pytest.mark.parametrize("kind", KINDS)
async def test_which_cells_open(c, kind):
    h, case = await staff(c), CASES[kind]
    doc = await opened(c, h, await make(c, h, kind))
    assert by_state(doc, "editable") == case.editable
    assert by_state(doc, "fixed", "signature", "computed") == case.locked
    assert all(x["reason"] for x in doc["cells"] if x["state"] != "editable")
    assert [x["key"] for x in doc["cells"] if not x["title"]] == []


# ── ① 손대지 않으면 그대로 ─────────────────────────────────
@pytest.mark.parametrize("kind", KINDS)
async def test_opening_and_saving_makes_no_version(c, kind):
    h = await staff(c)
    ref = await make(c, h, kind)
    doc = await opened(c, h, ref)
    r = await post(c, h, ref, body(doc, {x["key"]: x["blocks"] for x in doc["cells"]}))
    assert r.status_code == 200, r.text
    assert r.json()["saved"] is False and r.json()["version"] == 1 and r.json()["notices"] == []
    assert stored(c, ref) == CASES[kind].content


@pytest.mark.parametrize("kind", KINDS)
async def test_only_the_edited_cell_changes(c, kind):
    """칸마다 하나씩 고쳐 저장한다 — 다른 칸의 글도, 고친 자리 밖의 저장된 값도 그대로다."""
    h, case = await staff(c), CASES[kind]
    for key in sorted(case.editable):
        ref = await make(c, h, kind)
        # 저장 규칙을 한 번 지난 내용을 바탕으로 견준다 (규칙이 빈 칸을 채워 적는다)
        doc = await opened(c, h, ref)
        first = next(k for k in sorted(case.editable) if k != key)
        r = await post(c, h, ref, body(doc, {first: changed(case, cell(doc, first))}))
        assert r.status_code == 200 and r.json()["saved"], r.text
        before, doc = stored(c, ref), await opened(c, h, ref)
        r = await post(c, h, ref, body(doc, {key: changed(case, cell(doc, key))}))
        assert r.status_code == 200 and r.json()["saved"], (key, r.text)
        after, now = stored(c, ref), await opened(c, h, ref)
        moved = {k for k in {*before, *after} if before.get(k) != after.get(k)}
        assert moved & case.top and moved <= case.top | case.touched, (key, moved)
        for x in doc["cells"]:
            if x["key"] != key and x["state"] == "editable":
                assert texts(cell(now, x["key"])) == texts(x), (key, x["key"])
        if "values" in case.top:
            assert {k for k, v in after["values"].items() if v != before["values"].get(k)} == {key}


# ── ② 화면 = 저장 = 파일 ───────────────────────────────────
@pytest.mark.parametrize("kind", KINDS)
async def test_the_file_says_what_the_editor_shows(c, kind):
    h, case = await staff(c), CASES[kind]
    ref = await make(c, h, kind)
    doc = await opened(c, h, ref)
    edits = {k: changed(case, cell(doc, k)) for k in case.editable}
    r = await post(c, h, ref, body(doc, edits))
    assert r.status_code == 200 and r.json()["saved"], r.text
    assert r.json()["notices"] == []
    now = await opened(c, h, ref)
    for key, blocks in edits.items():  # 보낸 글 = 다시 연 글
        x = cell(now, key)
        if x["shape"] in ("line", "lines"):
            assert texts(x) == ["".join(r["text"] for r in b["runs"]) for b in blocks], key
        else:
            assert said(x) == said({"blocks": blocks}), key
    lines = await file_lines(c, h, kind, ref)
    whole = "\n".join(lines)
    for x in now["cells"]:
        if x["state"] == "signature":
            assert said(x) == []
            continue
        for text in said(x):
            assert text in whole, (x["key"], text)
        if x["shape"] == "lines" and x["state"] == "editable" and "{n}" in x["bullet"]:
            for n, text in enumerate(said(x), start=1):  # 화면이 붙여 보이는 번호도 파일과 같다
                assert f"{x['bullet'].replace('{n}', str(n))} {text}" in lines


@pytest.mark.parametrize("kind", ["trend_report", "prior_art", "slides"])
async def test_an_emptied_cell_shows_what_the_file_says_instead(c, kind):
    h = await staff(c)
    ref = await make(c, h, kind)
    doc = await opened(c, h, ref)
    x = next(x for x in doc["cells"] if x["empty"])
    blocks = [{**x["blocks"][0], "rows": []}] if x["shape"] == "table" else []
    if x["shape"] == "table":
        blocks = copy.deepcopy(x["blocks"])
        for row in blocks[0]["rows"]:
            row["cells"] = {}
    r = await post(c, h, ref, body(doc, {x["key"]: blocks}))
    assert r.status_code == 200, r.text
    assert x["empty"] in "\n".join(await file_lines(c, h, kind, ref))


# ── ③ 잠긴 칸 ─────────────────────────────────────────────
@pytest.mark.parametrize("kind", KINDS)
async def test_locked_cells_are_refused_with_the_reason(c, kind):
    h = await staff(c)
    ref = await make(c, h, kind)
    doc = await opened(c, h, ref)
    for key in CASES[kind].locked:
        for send in (put, post):
            r = await send(c, h, ref, body(doc, {key: [para("몰래 적은 글")]}))
            assert r.status_code == 422 and r.json()["code"] == "cell_not_editable", (key, r.text)
            assert cell(doc, key)["reason"] in r.json()["detail"]
    assert stored(c, ref) == CASES[kind].content


async def test_locked_cells_speak_in_the_words_of_their_feature(c):
    h = await staff(c)
    for kind in ("prior_art", "invention_disclosure", "patent_spec"):
        doc = await opened(c, h, await make(c, h, kind))
        assert texts(cell(doc, "banner"))[0] == REVIEW_BANNER
    doc = await opened(c, h, await make(c, h, "invention_disclosure"))
    for key in DISCLOSURE_BLANK_KEYS:
        assert cell(doc, key)["reason"] == DISCLOSURE_HINTS[key]


async def test_restoring_brings_back_the_cells_not_what_was_chosen_outside(c):
    """되돌리기는 칸의 글만 — 그 뒤에 고른 중간·완료는 지금 것 그대로다."""
    h = await staff(c)
    ref = await make(c, h, "report")
    first = texts(cell(await opened(c, h, ref), "goal"))
    now = copy.deepcopy(CASES["report"].content) | {"report_phase": "final"}
    now["values"]["goal"] = ["나중에 바꾼 목표다."]
    r = await c.put(f"/v1/docs/{ref}", headers=h, json={"base_version": 1, "content": now})
    assert r.status_code == 200, r.text
    doc = await opened(c, h, ref)
    move = {"version": 1, "base_version": doc["version"], "base_rev": doc["rev"]}
    r = await c.post(f"/v1/editor/{ref}/restore", headers=h, json=move)
    assert r.status_code == 200, r.text
    assert texts(cell(await opened(c, h, ref), "goal")) == first
    assert stored(c, ref)["report_phase"] == "final"


# ── ④ 저장 규칙 ───────────────────────────────────────────
@pytest.mark.parametrize(
    ("kind", "refused"),
    [(k, r) for k in KINDS for r in CASES[k].refused],
    ids=lambda v: v if isinstance(v, str) else v.cell,
)
async def test_what_the_rules_refuse_is_said_in_their_words(c, kind, refused):
    h = await staff(c)
    ref = await make(c, h, kind)
    doc = await opened(c, h, ref)
    x = cell(doc, refused.cell)
    if x["shape"] == "table":
        blocks = copy.deepcopy(x["blocks"])
        row = blocks[0]["rows"][0]
        row["cells"] = {**row["cells"], blocks[0]["columns"][0]["key"]: refused.text}
    else:
        blocks = [*x["blocks"], para(refused.text)]
    r = await post(c, h, ref, body(doc, {refused.cell: blocks}))
    assert r.status_code == 422, r.text
    assert refused.says in r.json()["detail"]
    assert stored(c, ref) == CASES[kind].content
    assert (await opened(c, h, ref))["version"] == 1


# ── ④-2 눈에 잘 안 보이는 글자 ─────────────────────────────
UNSEEN = {
    "두 칸": "가  나",
    "NBSP": "가\u00a0나",
    "탭": "가\t나",
    "줄바꿈": "가\n나",
    "앞뒤": " 가 나 ",
}


async def write_in(c, h, ref, key: str, odd: str) -> None:
    """칸 하나의 있는 글 뒤에 이어 적고 자동 저장·[저장] 한다 — 거절이 없고 다시 연 글이 같다."""
    doc = await opened(c, h, ref)
    x = cell(doc, key)
    blocks = copy.deepcopy(x["blocks"])
    if x["shape"] == "table":
        if not blocks[0]["rows"]:
            blocks[0]["rows"] = [{"cells": {}}]
        row, name = blocks[0]["rows"][0]["cells"], blocks[0]["columns"][-1]["key"]
        row[name] = (row.get(name) or "말") + odd
        sent = [row[name]]
    else:
        own = [b for b in blocks if b["kind"] == "paragraph" and not b["locked"]]
        if not own:
            own = [para("말")]
            blocks = own + blocks
        first = "".join(r["text"] for r in own[0]["runs"])
        own[0]["runs"] = [{"text": first + odd}]
        sent = ["".join(r["text"] for r in b["runs"]) for b in own]
    r = await put(c, h, ref, body(doc, {key: blocks}))
    assert r.status_code == 200, (key, odd, r.text)
    doc = await opened(c, h, ref)
    r = await post(c, h, ref, body(doc))
    assert r.status_code == 200, (key, odd, r.text)
    assert r.json()["saved"], (key, odd)
    now = cell(await opened(c, h, ref), key)
    got = said(now) if now["shape"] == "table" else texts(now)
    whole = "".join("".join(got).split())
    assert "".join("".join(sent).split()) in whole, (key, odd, got)  # 빈칸 말고는 그대로


@pytest.mark.parametrize("name", UNSEEN)
@pytest.mark.parametrize("kind", KINDS)
async def test_odd_spaces_never_stop_a_save(c, kind, name):
    h = await staff(c)
    for key in sorted(CASES[kind].editable):
        ref = await make(c, h, kind)
        if cell(await opened(c, h, ref), key)["shape"] != "choice" and key != "reference_signs":
            if name == "줄바꿈" and key in CASES[kind].no_new:
                continue  # 줄바꿈은 문단 나눔 — 출처 없는 새 문장이라 규칙이 까닭을 말하며 거절한다
            await write_in(c, h, ref, key, UNSEEN[name])


async def test_the_refusal_says_which_cell_and_what_would_change(c, monkeypatch):
    """규칙이 글을 바꿔 버리면 저장하지 않는다 — 어느 칸의 무엇이 달라지는지 말한다."""
    h = await staff(c)
    ref = await make(c, h, "invention_disclosure")
    ctx = c._transport.app.state.api_context
    name, rule = ctx.doc_guards["invention_disclosure"]

    def alters(doc, content, who):
        out = copy.deepcopy(rule(doc, content, who))
        lines = out["values"]["solution"]
        out["values"]["solution"] = [t.replace("센터미터", "cm") for t in lines]
        return out

    monkeypatch.setitem(ctx.doc_guards, "invention_disclosure", (name, alters))
    doc = await opened(c, h, ref)
    text = [para("배수로의 물 높이를 오 센터미터 단위로 나누어 살핀다.")]
    r = await post(c, h, ref, body(doc, {"solution": text}))
    assert r.status_code == 422, r.text
    said_ = r.json()["detail"]
    assert cell(doc, "solution")["title"] in said_ and "센터미터" in said_ and "“" in said_
    assert "cm" in said_ and "solution" not in said_
    assert stored(c, ref) == CASES["invention_disclosure"].content
    # 되돌리기도 같다 — 규칙이 이전 버전의 글을 바꿔 버리면 되돌리지 않는다
    monkeypatch.setitem(ctx.doc_guards, "invention_disclosure", (name, rule))
    assert (await post(c, h, ref, body(doc, {"solution": text}))).json()["version"] == 2
    doc = await opened(c, h, ref)
    r = await post(c, h, ref, body(doc, {"solution": [para("수위를 잰다.")]}))
    assert r.json()["version"] == 3
    monkeypatch.setitem(ctx.doc_guards, "invention_disclosure", (name, alters))
    kept = stored(c, ref)
    now = await opened(c, h, ref)
    move = {"version": 2, "base_version": 3, "base_rev": now["rev"]}
    r = await c.post(f"/v1/editor/{ref}/restore", headers=h, json=move)
    assert r.status_code == 422 and "되돌리지 않았습니다" in r.json()["detail"], r.text
    assert cell(doc, "solution")["title"] in r.json()["detail"] and "cm" in r.json()["detail"]
    assert stored(c, ref) == kept


async def test_nothing_is_saved_without_the_rule_of_its_kind(c):
    """저장 규칙을 넘겨받지 못하면 저장도 되돌리기도 하지 않는다."""
    h = await staff(c)
    ref = await make(c, h, "slides")
    ctx = c._transport.app.state.api_context
    desk, owner = ctx.services["editor"].desk, ctx.projects.find_doc_owner(ref)
    editor = next(d for d in desk.docs if d.handles(ref))
    base = await editor.read(owner, ref)
    key = sorted(CASES["slides"].editable)[0]
    blocks = [EditParagraph(id="n:1", runs=[EditRun(text="새 글머리다.")])]
    change = editor.convert(base, {key: blocks})
    assert change.cells
    with pytest.raises(EditRefused):
        await editor.save(owner, ref, base, change)
    with pytest.raises(EditRefused):
        await editor.restore(owner, ref, base, 1)
    assert stored(c, ref) == CASES["slides"].content


@pytest.mark.parametrize("name", UNSEEN)
async def test_odd_spaces_in_the_proposal_and_the_plan(c, name):
    h = await staff(c)
    for ref in (await drafted(c, h), await make_plan(c, h)):
        for x in (await opened(c, h, ref))["cells"]:
            if x["state"] == "editable" and x["shape"] != "choice":
                await write_in(c, h, ref, x["key"], UNSEEN[name])


# ── ⑤ 충돌 ────────────────────────────────────────────────
@pytest.mark.parametrize("kind", KINDS)
async def test_a_stale_screen_is_told_not_overwritten(c, kind):
    h, case = await staff(c), CASES[kind]
    ref = await make(c, h, kind)
    old = await opened(c, h, ref)
    key = sorted(case.editable)[0]
    r = await post(c, h, ref, body(old, {key: changed(case, cell(old, key))}))
    assert r.status_code == 200, r.text
    kept = stored(c, ref)
    last = sorted(case.editable)[-1]
    r = await post(c, h, ref, body(old, {last: changed(case, cell(old, last))}))
    assert r.status_code == 409 and r.json()["code"] == "edit_conflict", r.text
    assert stored(c, ref) == kept


# ── ⑥ 자기 것만 ───────────────────────────────────────────
@pytest.mark.parametrize("kind", KINDS)
async def test_only_the_owner_opens_it_even_when_shared(c, kind):
    h = await staff(c)
    ref = await make(c, h, kind)
    doc = await opened(c, h, ref)
    app = c._transport.app
    async with client_for(app) as other, client_for(app) as public:
        who = {other: await staff(other, "E2E-0002"), public: await guest(public)}
        r = await c.post(
            "/v1/shares",
            headers=h,
            json={"doc_id": ref, "staff_no": "E2E-0002", "level": "comment"},
        )
        assert r.status_code == 201, r.text
        assert (await other.get(f"/v1/shares/docs/{ref}")).status_code == 200  # 공유 화면은 열린다
        for person, head in who.items():
            for r in (
                await person.get(f"/v1/editor/{ref}", headers=head),
                await put(person, head, ref, body(doc, {})),
                await post(person, head, ref, body(doc, {})),
            ):
                assert r.status_code == 404, r.text


# ── ⑦ 파일로 나가는 꾸밈만 ──────────────────────────────────
@pytest.mark.parametrize("kind", KINDS)
async def test_decorations_the_file_cannot_carry_are_dropped_and_told(c, kind):
    h, case = await staff(c), CASES[kind]
    ref = await make(c, h, kind)
    doc = await opened(c, h, ref)
    for x in doc["cells"]:
        want = {"table": ["table"], "choice": ["choice"]}.get(x["shape"], ["paragraph"])
        assert x["allow"]["blocks"] == want and x["allow"]["bold"] is False, x["key"]
    x = next(
        x for x in doc["cells"] if x["state"] == "editable" and x["shape"] == "lines" and texts(x)
    )
    first = x["blocks"][0]
    bold = {**first, "runs": [{"text": texts(x)[0], "bold": True}, {"text": " 덧붙인 말"}]}
    r = await post(c, h, ref, body(doc, {x["key"]: [bold, *x["blocks"][1:]]}))
    assert r.status_code == 200, r.text
    assert [n["code"] for n in r.json()["notices"]] == ["bold_not_allowed"]
    assert "**" not in json.dumps(stored(c, ref), ensure_ascii=False)
    if x["key"] in case.no_new:
        return
    doc = await opened(c, h, ref)
    heading = {"kind": "heading", "id": "n:h", "runs": [{"text": "제목이던 글"}]}
    r = await post(c, h, ref, body(doc, {x["key"]: [*cell(doc, x["key"])["blocks"], heading]}))
    assert r.status_code == 200 and [n["code"] for n in r.json()["notices"]] == ["block_changed"]
    assert texts(cell(await opened(c, h, ref), x["key"]))[-1] == "제목이던 글"


# ── 되돌리기 ──────────────────────────────────────────────
@pytest.mark.parametrize("kind", KINDS)
async def test_restoring_brings_back_the_text(c, kind):
    h, case = await staff(c), CASES[kind]
    ref = await make(c, h, kind)
    first = await opened(c, h, ref)
    edits = {k: changed(case, cell(first, k)) for k in case.editable}
    r = await post(c, h, ref, body(first, edits))
    assert r.status_code == 200, r.text
    now = await opened(c, h, ref)
    r = await c.post(
        f"/v1/editor/{ref}/restore",
        headers=h,
        json={"version": 1, "base_version": now["version"], "base_rev": now["rev"]},
    )
    assert r.status_code == 200 and r.json()["version"] == 3, r.text
    again = await opened(c, h, ref)
    for key in case.editable:
        assert said(cell(again, key)) == said(cell(first, key)), key


# ── 출처 ──────────────────────────────────────────────────
def cited(content: dict, key: str) -> list[tuple[str, list[str]]]:
    """[(문장, 출처 제목)] — 번호가 아니라 무엇을 가리키는가."""
    names = {s["n"]: s["title"][-1] for s in content["sources"]}
    part = next(s for s in content["sections"] if s["key"] == key)
    return [(s["text"], [names[n] for n in s["sources"]]) for s in part["sentences"]]


async def test_sources_follow_the_sentence_through_moves_splits_and_merges(c):
    h = await staff(c)
    ref = await make(c, h, "trend_report")
    doc = await opened(c, h, ref)
    summary = cell(doc, "summary")["blocks"]
    one, two = cell(doc, "domestic")["blocks"]
    assert [b["mark"] for b in (*summary, one, two)] == ["[1][2]", "[2]", "[3]"]
    head, tail = "수위를 재는 방법을", "다룬 연구가 있다."
    split = [
        {**one, "runs": [{"text": head}]},
        para(tail, "n:9", **{"from": one["id"]}),
    ]
    r = await post(c, h, ref, body(doc, {"summary": [], "domestic": [two, *split]}))
    assert r.status_code == 200, r.text
    # 요약을 지워 번호가 밀렸어도 가리키는 자료는 같다
    assert cited(stored(c, ref), "domestic") == [
        ("영상으로 살피는 방법을 다룬 연구도 있다.", ["다"]),
        (head, ["나"]),
        (tail, ["나"]),
    ]
    doc = await opened(c, h, ref)
    a, b, last = cell(doc, "domestic")["blocks"]
    assert [x["mark"] for x in (a, b, last)] == ["[1]", "[2]", "[2]"]
    joined = {**a, "runs": [{"text": " ".join(["".join(texts({"blocks": [a, b]})), tail])}]}
    r = await post(c, h, ref, body(doc, {"domestic": [joined]}))
    assert r.status_code == 200, r.text
    assert cited(stored(c, ref), "domestic")[0][1] == ["다", "나"]


async def test_a_source_cannot_be_made_up(c):
    h = await staff(c)
    ref = await make(c, h, "trend_report")
    doc = await opened(c, h, ref)
    blocks = cell(doc, "domestic")["blocks"]
    # 표시를 적어 보내거나, 없는 문단에서 나눴다고 해도 출처가 생기지 않는다
    for fake in (
        para("새 문장이다.", mark="[1]"),
        para("새 문장이다 [1].", "n:2"),
        para("새 문장이다.", "n:3", **{"from": blocks[0]["id"]}),
        para("새 문장이다.", "s1:domestic:7"),
        para("새 문장이다.", "s1:summary:0"),
    ):
        r = await post(c, h, ref, body(doc, {"domestic": [*blocks, fake]}))
        assert r.status_code == 422 and "출처 번호가 없는" in r.json()["detail"], r.text
    changed_mark = [{**blocks[0], "mark": "[3]"}, blocks[1]]
    r = await post(c, h, ref, body(doc, {"domestic": changed_mark}))
    assert r.status_code == 200 and r.json()["saved"] is False


async def test_restoring_an_old_version_keeps_what_each_number_meant(c):
    """지금 버전은 번호가 밀려 있다 — 옛 번호를 지금 목록으로 읽으면 다른 자료를 가리킨다."""
    h = await staff(c)
    ref = await make(c, h, "trend_report")
    before = {k: cited(stored(c, ref), k) for k in ("summary", "domestic", "implications")}
    doc = await opened(c, h, ref)
    r = await post(c, h, ref, body(doc, {"summary": [], "implications": []}))
    assert r.status_code == 200, r.text
    assert len(stored(c, ref)["sources"]) == 2
    now = await opened(c, h, ref)
    move = {"version": 1, "base_version": 2, "base_rev": now["rev"]}
    r = await c.post(f"/v1/editor/{ref}/restore", headers=h, json=move)
    assert r.status_code == 200, r.text
    assert {k: cited(stored(c, ref), k) for k in before} == before


async def test_a_version_from_before_a_remake_is_not_restored_in_part(c):
    h = await staff(c)
    ctx = c._transport.app.state.api_context
    ref = await make(c, h, "trend_report")
    owner = ctx.projects.find_doc_owner(ref)
    catalog = CASES["trend_report"].meta["trends_catalog"][:2]  # 새 검색에는 셋째 자료가 없다
    content = copy.deepcopy(CASES["trend_report"].content)
    content["sections"][1]["sentences"] = content["sections"][1]["sentences"][:1]
    ctx.projects.save_doc(
        owner, ref, base_version=1, content=content, meta={"trends_catalog": catalog}
    )
    now = await opened(c, h, ref)
    move = {"version": 1, "base_version": 2, "base_rev": now["rev"]}
    r = await c.post(f"/v1/editor/{ref}/restore", headers=h, json=move)
    assert r.status_code == 422 and "국내 연구" in r.json()["detail"], r.text
    assert stored(c, ref) == content


async def test_an_emptied_section_is_not_locked(c):
    """구획을 비워 저장해도 다시 열면 고칠 수 있는 칸이다 — 처음부터 글이 없던 구획만 잠긴다."""
    h = await staff(c)
    ref = await make(c, h, "trend_report")
    for key in ("domestic", "summary", "implications"):
        doc = await opened(c, h, ref)
        r = await post(c, h, ref, body(doc, {key: []}))
        assert r.status_code == 200 and r.json()["saved"], r.text
        now = await opened(c, h, ref)
        x = cell(now, key)
        assert x["state"] == "editable" and x["blocks"] == [] and x["empty"], key
        assert by_state(now, "fixed") == CASES["trend_report"].locked
    # 비운 채 다시 [저장]하면 바뀐 것이 없고, 출처를 모르는 글은 전과 같은 말로 거절한다
    r = await post(c, h, ref, body(now, {"domestic": []}))
    assert r.status_code == 200 and r.json()["saved"] is False
    r = await post(c, h, ref, body(now, {"domestic": [para("출처를 모르는 글이다.")]}))
    assert r.status_code == 422 and "출처 번호가 없는 문장" in r.json()["detail"]


async def test_an_emptied_section_says_where_to_fill_it_and_what_it_holds_back(c):
    """비운 구획에 쓴 글은 [저장]을 막는다 — 어느 칸 때문인지, 어디서 고치는지 말한다."""
    h = await staff(c)
    ref = await make(c, h, "trend_report")
    doc = await opened(c, h, ref)
    assert doc["notices"] == []
    assert (await post(c, h, ref, body(doc, {"domestic": []}))).status_code == 200
    doc = await opened(c, h, ref)
    title = cell(doc, "domestic")["title"]
    assert [title in n["message"] for n in doc["notices"]] == [True]
    assert "이전 버전으로 되돌리거나 연구동향보고서 화면에서" in doc["notices"][0]["message"]
    other = cell(doc, "summary")["blocks"]
    other[0]["runs"] = [{"text": "다른 칸을 고쳤다.", "bold": False}]
    both = {"domestic": [para("출처를 모르는 글이다.")], "summary": other}
    r = await c.put(f"/v1/editor/{ref}/working", json=body(doc, both), headers=h)
    assert r.status_code == 200, r.text  # 자동 저장은 두 칸 다
    now = await opened(c, h, ref)
    r = await post(c, h, ref, body(now, {}))
    assert r.status_code == 422
    said_ = r.json()["detail"]
    assert f"'{title}'" in said_ and "연구동향보고서 화면에서" in said_ and "지우면" in said_
    r = await post(c, h, ref, body(now, {"domestic": []}))  # 그 칸을 비우면 다른 칸이 저장된다
    assert r.status_code == 200 and r.json()["saved"], r.text
    assert texts(cell(await opened(c, h, ref), "summary"))[0] == "다른 칸을 고쳤다."


# ── 청구항 ────────────────────────────────────────────────
async def test_claims_keep_their_reference_and_say_when_numbers_move(c):
    h = await staff(c)
    ref = await make(c, h, "patent_spec")
    doc = await opened(c, h, ref)
    one, two, three = cell(doc, "claims")["blocks"]
    assert texts(cell(doc, "claims"))[1] == "제1항에 있어서, 기록부를 더 둔 점검 장치."
    r = await post(c, h, ref, body(doc, {"claims": [one, para("덮개를 둔 장치."), two, three]}))
    assert r.status_code == 200, r.text
    assert [n["code"] for n in r.json()["notices"]] == ["claim_shifted"]
    made = [(x["n"], x["kind"], x["refers"]) for x in stored(c, ref)["claims"]]
    assert made == [
        (1, "independent", None),
        (2, "independent", None),
        (3, "dependent", 1),
        (4, "dependent", 2),
    ]


async def test_pasted_claim_numbers_are_dropped_and_told(c):
    h = await staff(c)
    ref = await make(c, h, "patent_spec")
    doc = await opened(c, h, ref)
    pasted = para("【청구항 4】 제 1 항에 있어서 덮개를 둔 장치.")
    r = await post(c, h, ref, body(doc, {"claims": [*cell(doc, "claims")["blocks"], pasted]}))
    assert r.status_code == 200, r.text
    assert [n["message"] for n in r.json()["notices"]] == [
        "청구항 번호는 앱이 붙이므로 글 앞의 번호를 지우고 저장했습니다."
    ]
    assert stored(c, ref)["claims"][3] == {
        "n": 4,
        "kind": "dependent",
        "refers": 1,
        "text": "덮개를 둔 장치.",
    }


async def test_a_dependent_claim_without_a_reference_is_not_made_independent(c):
    """인용이 비어 있는 종속항(옛 자료) — 다른 항을 고쳐도 말없이 독립항이 되지 않는다. 저장 규칙이
    어느 항인지 말하고, 인용을 적거나 그 문단을 새로 쓰면 저장된다."""
    h = await staff(c)
    content = copy.deepcopy(CASES["patent_spec"].content)
    content["claims"][2]["refers"] = None
    ref = await make(c, h, "patent_spec", content)
    doc = await opened(c, h, ref)
    one, two, three = cell(doc, "claims")["blocks"]
    first = {**one, "runs": [{"text": "감지부와 덮개를 둔 점검 장치."}]}
    r = await post(c, h, ref, body(doc, {"claims": [first, two, three]}))
    assert r.status_code == 422 and "청구항 3번" in r.json()["detail"], r.text
    assert stored(c, ref) == content
    cited_ = {**three, "runs": [{"text": "제2항에 있어서, 값을 알리는 점검 장치."}]}
    r = await post(c, h, ref, body(doc, {"claims": [first, two, cited_]}))
    assert r.status_code == 200, r.text
    assert [(x["kind"], x["refers"]) for x in stored(c, ref)["claims"]] == [
        ("independent", None),
        ("dependent", 1),
        ("dependent", 2),
    ]
    # 인용이 있던 종속항에서 사람이 인용을 지우면 독립항이다
    doc = await opened(c, h, ref)
    one, two, three = cell(doc, "claims")["blocks"]
    free = {**three, "runs": [{"text": "값을 알리는 점검 장치."}]}
    r = await post(c, h, ref, body(doc, {"claims": [one, two, free]}))
    assert r.status_code == 200, r.text
    assert stored(c, ref)["claims"][2]["kind"] == "independent"


async def test_the_sign_check_runs_again_on_save(c):
    h = await staff(c)
    ref = await make(c, h, "patent_spec")
    doc = await opened(c, h, ref)
    text = [*cell(doc, "embodiment")["blocks"], para("덮개(30)를 둔다.")]
    r = await post(c, h, ref, body(doc, {"embodiment": text}))
    assert r.status_code == 200, r.text
    check = said(cell(await opened(c, h, ref), "check"))
    assert any("30" in line for line in check)
    whole = "\n".join(await file_lines(c, h, "patent_spec", ref))
    assert all(line in whole for line in check)


# ── 문서마다 ──────────────────────────────────────────────
async def test_promo_confirmation_stays_as_on_the_old_screen(c):
    """고쳐 저장해도 "홍보해도 되는 과제임" 확인은 기존 화면과 같게 남는다."""
    h = await staff(c)
    ref = await make(c, h, "promo")
    ctx = c._transport.app.state.api_context
    owner = ctx.projects.find_doc_owner(ref)
    meta = {**CASES["promo"].meta, "promo_confirm": "2026-12-01T00:00:00+00:00"}
    ctx.projects.save_doc(owner, ref, base_version=1, meta=meta)
    doc = await opened(c, h, ref)
    r = await post(c, h, ref, body(doc, {"news_title": [para("고친 소식 제목")]}))
    assert r.status_code == 200, r.text
    assert ctx.projects.get_doc(owner, ref).meta == meta


async def test_promo_from_another_stage_is_not_restored(c):
    h = await staff(c)
    ref = await make(c, h, "promo")
    ctx = c._transport.app.state.api_context
    content = {**copy.deepcopy(CASES["promo"].content), "kinds": ["news"], "press": None}
    ctx.projects.save_doc(ctx.projects.find_doc_owner(ref), ref, base_version=1, content=content)
    now = await opened(c, h, ref)
    assert by_state(now, "editable") == {"news_title", "news_body"}
    move = {"version": 1, "base_version": 2, "base_rev": now["rev"]}
    r = await c.post(f"/v1/editor/{ref}/restore", headers=h, json=move)
    assert r.status_code == 422 and "다시 만들어" in r.json()["detail"]
    assert stored(c, ref) == content


async def test_a_bullet_keeps_its_basis_until_its_words_change(c):
    h = await staff(c)
    ref = await make(c, h, "slides")
    doc = await opened(c, h, ref)
    one, two = cell(doc, "period_scope")["blocks"]
    edited = {**one, "runs": [{"text": "배수 상태를 자주 살핀다"}]}
    r = await post(c, h, ref, body(doc, {"period_scope": [two, edited]}))
    assert r.status_code == 200, r.text
    assert stored(c, ref)["slides"][0]["bullets"] == [
        {"text": "현장 12곳을 본다", "origin": "ai", "basis": ["s1"]},
        {"text": "배수 상태를 자주 살핀다", "origin": "user", "basis": []},
    ]


async def test_refined_text_becomes_a_decision_and_personal_cells_stay_blank(c):
    h = await staff(c)
    values = {**CASES["refined_proposal"].content["final"], "task_type": ["basic", "applied"]}
    content = {**CASES["refined_proposal"].content, "original": values, "final": values}
    ref = await make(c, h, "refined_proposal", content)
    doc = await opened(c, h, ref)
    kind = cell(doc, "task_type")["blocks"][0]
    assert kind["multiple"] and kind["selected"] == ["basic", "applied"]  # 원문의 표시 그대로
    pick = [{**kind, "selected": ["applied"]}]
    r = await post(c, h, ref, body(doc, {"task_type": pick, "objective": [para("고친 목적이다.")]}))
    assert r.status_code == 200, r.text
    saved = stored(c, ref)
    assert set(saved["decisions"]) == {"task_type", "objective"}
    assert saved["original"] == {**saved["original"], **values}
    assert not any(saved["final"].get(k) for k in PERSONAL)


@pytest.mark.parametrize("kind", ["trend_report", "patent_spec", "promo", "slides", "prior_art"])
async def test_a_broken_document_is_shown_closed_not_emptied(c, kind):
    h = await staff(c)
    broken = {**CASES[kind].content, "ai": "깨진 값"}
    ref = await make(c, h, kind, broken)
    doc = await opened(c, h, ref)
    assert doc["editable"] is False and "읽지 못해" in doc["reason"]
    r = await post(c, h, ref, body(doc, {}))
    assert r.status_code == 409 and stored(c, ref) == broken


async def test_a_report_keeps_its_phase_and_other_cells_as_they_were(c):
    h = await staff(c)
    values = {**CASES["report"].content["values"], "papers": [{"모르는 열": "값"}]}
    ref = await make(c, h, "report", {"values": values, "report_phase": "interim"})
    doc = await opened(c, h, ref)
    assert cell(doc, "papers")["state"] == "fixed"  # 서식과 맞지 않는 값은 덮어쓰지 않는다
    r = await post(c, h, ref, body(doc, {"goal": [para("고친 목표다.")]}))
    assert r.status_code == 422 and "논문 실적" in r.json()["detail"]  # 공용 저장 길과 같은 거절
    assert stored(c, ref)["values"] == values


# ── 고른 문단을 AI 로 고치기 (ADR 0134·0136) ──────────────────
class Asked:
    """AI 에게 간 글을 적어 두고 가짜 답을 그대로 돌려준다."""

    def __init__(self, ask):
        self.real, self.prompts = ask.ask, []

    async def __call__(self, prompt, **kw):
        self.prompts.append(prompt)
        return await self.real(prompt, **kw)


def watch(c, monkeypatch) -> Asked:
    ask = c._transport.app.state.api_context.services["editor"].rewriter.ask
    monkeypatch.setattr(ask, "ask", seen := Asked(ask))
    return seen


async def rewrite(c, h, ref, doc, key, **kw):
    blocks = [b for b in cell(doc, key)["blocks"] if b["kind"] == "paragraph"][:1]
    data = {"base_version": doc["version"], "base_rev": doc["rev"], "cell": key, "blocks": blocks}
    data |= {"action": "official", **kw}
    return await c.post(f"/v1/editor/{ref}/ai/rewrite", headers=h, json=data)


def askable(doc) -> str:
    """AI 로 고칠 수 있는, 글이 있는 첫 칸."""
    found = (x for x in doc["cells"] if x["shape"] == "lines" and x["blocks"])
    return next(x["key"] for x in found if x["state"] == "editable" and x["allow"]["ai"])


# 그 문단에 이어진 근거가 적혀 있는 종류 — (칸, AI 에게 함께 가는 근거의 글)
GROUNDED = {
    "trend_report": ("domestic", "지어낸 자료 나"),
    "slides": ("period_scope", "배수 상태를 12곳에서 살핀다."),
    "refined_proposal": ("objective", "점검 방법을 만든다."),
}
NO_AI = {
    "patent_spec": {"claims"},
    "report": {"lead", "members"},
    "feasibility_review": {"reviewer", "contact"},
}


@pytest.mark.parametrize("kind", KINDS)
async def test_ai_rewrites_every_text_cell_and_the_result_can_be_saved(c, kind, monkeypatch):
    """글 칸마다: 후보를 받고, 받는 동안 아무것도 바뀌지 않고, 받은 문단을 그대로 저장할 수 있다."""
    h, seen = await staff(c), watch(c, monkeypatch)
    ref = await make(c, h, kind)
    before = copy.deepcopy(stored(c, ref))
    doc = await opened(c, h, ref)
    texted = [x for x in doc["cells"] if x["shape"] in ("line", "lines") and x["blocks"]]
    can = {x["key"] for x in texted if x["state"] == "editable" and x["allow"]["ai"]}
    assert can and {x["key"] for x in doc["cells"] if not x["allow"]["ai"]} == NO_AI.get(
        kind, set()
    )
    cells = {}
    for key in sorted(can):
        r = await rewrite(c, h, ref, doc, key)
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["status"] == "ok", (key, out)
        (change,) = out["changes"]
        assert change["dropped"][0]["text"] == "점검 시간이 50% 줄어든다."  # 지어낸 문장은 버린다
        assert change["blocks"][0]["id"] == cell(doc, key)["blocks"][0]["id"]
        cells[key] = [*change["blocks"], *cell(doc, key)["blocks"][1:]]
    assert len(seen.prompts) >= len(can)
    assert stored(c, ref) == before
    r = await post(c, h, ref, body(doc, cells))
    assert r.status_code == 200, r.text
    now = await opened(c, h, ref)
    for key, blocks in cells.items():
        shown = ["".join(r["text"] for r in b["runs"]) for b in blocks]
        assert texts(cell(now, key)) == shown
        marks = [b["mark"] for b in cell(now, key)["blocks"]]
        assert marks == [b.get("mark", "") for b in cell(doc, key)["blocks"]]  # 출처를 잃지 않는다


@pytest.mark.parametrize("kind", KINDS)
async def test_ai_sees_the_grounds_of_the_paragraph(c, kind, monkeypatch):
    h, seen = await staff(c), watch(c, monkeypatch)
    content = copy.deepcopy(CASES[kind].content)
    if kind == "refined_proposal":  # 고쳐 쓴 글과 원문이 다를 때 원문이 근거다
        content["final"] = {**content["final"], "objective": ["살피는 방법을 마련한다."]}
    ref = await make(c, h, kind, content)
    doc = await opened(c, h, ref)
    key, ground = GROUNDED.get(kind, (None, ""))
    key = key or askable(doc)
    assert (await rewrite(c, h, ref, doc, key)).json()["status"] == "ok"
    assert ('<doc id="g' in seen.prompts[0]) is (kind in GROUNDED)
    assert ground in seen.prompts[0]


async def test_names_and_claims_never_reach_the_ai(c, monkeypatch):
    """이름·연락처 칸과 청구항은 고쳐 달라고 할 수 없고, 참고 글로도 가지 않는다."""
    h, seen = await staff(c), watch(c, monkeypatch)
    report = {"values": {**REPORT_VALUES, "lead": "지어낸 이름", "members": "지어낸 이름들"}}
    review = copy.deepcopy(CASES["feasibility_review"].content)
    review["values"] |= {"reviewer": "지어낸 이름", "contact": "지어낸 이름의 자리"}
    for kind, content, key, asked in (
        ("report", report, "lead", "goal"),
        ("feasibility_review", review, "reviewer", "necessity"),
        ("patent_spec", CASES["patent_spec"].content, "claims", "embodiment"),
    ):
        ref = await make(c, h, kind, content)
        doc = await opened(c, h, ref)
        r = await rewrite(c, h, ref, doc, key)
        assert (r.status_code, r.json()["code"]) == (422, "edit_rejected")
        assert "직접 고쳐 주십시오" in r.json()["detail"] and not seen.prompts
        assert (await rewrite(c, h, ref, doc, asked)).status_code == 200
        assert "지어낸 이름" not in seen.prompts[0] and "점검 장치." not in seen.prompts[0]
        seen.prompts.clear()


async def test_without_leave_to_send_internal_text(c, monkeypatch):
    """사내 자료를 보내지 않는 설정 — 출처가 공개 자료라고 적힌 문장만 보낸다."""
    h, seen = await staff(c), watch(c, monkeypatch)
    rewriter = c._transport.app.state.api_context.services["editor"].rewriter
    monkeypatch.setattr(rewriter, "send_internal", False)
    for kind in KINDS:
        ref = await make(c, h, kind)
        doc = await opened(c, h, ref)
        out = (await rewrite(c, h, ref, doc, askable(doc))).json()
        sent = kind == "trend_report"
        assert (out["status"], bool(seen.prompts)) == ("ok" if sent else "none", sent), kind
        seen.prompts.clear()


def test_a_source_from_our_own_projects_is_internal():
    from rra.domain.models.edit_doc import EditAllow
    from rra.domain.models.project import WorkDoc
    from rra.domain.rules import edit_grounds, edit_slots, edit_tables
    from rra.domain.rules import trend_report as trend

    case = CASES["trend_report"]
    entries = copy.deepcopy(case.meta[trend.META_KEY])
    entries[1] |= {"category": "own", "by": "지어낸 기관", "year": 2024}
    doc = WorkDoc(
        id="d-aaaaaaaaaaaa",
        user="staff:aaaaaaaaaaaa",
        kind="trend_report",
        title="지어낸 문서",
        version=2,
        content=case.content,
        meta={trend.META_KEY: entries},
    )
    cells = edit_slots.cells(edit_tables.trend_layout(doc), 2, lambda _: EditAllow())
    found = edit_grounds.grounds_of(doc, cells)
    own = ("지어낸 자료 나\n지어낸 기관\n2024", True)
    assert found["s2:domestic:0"] == [own]
    assert found["s2:domestic:1"] == [("지어낸 자료 다", False)]
    assert found["s2:summary:0"] == [("지어낸 자료 가", False), own]
