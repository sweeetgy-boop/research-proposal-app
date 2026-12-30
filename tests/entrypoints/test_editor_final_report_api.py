"""연구보고서를 편집 화면에서 고치기 (ADR 0136·0137) — 연구보고서의 저장 규칙을 그대로 지나는가.
자료는 모두 지어낸 것이다."""

from __future__ import annotations

import copy
import html
import io
import re
import zipfile

import pytest

from rra.application.services.final_report_desk import BUSY
from rra.domain.models.final_report_work import META_KEY
from tests.domain.test_edit_report import CHECK, CONTENT, FIRST, SECOND, ref
from tests.entrypoints.editor_helpers import body, cell, opened, para, texts
from tests.entrypoints.test_editor_api import post, put
from tests.entrypoints.test_final_report_api import (
    blocks,
    finish,
    make_app,
    ready,
    same_as_the_screen,
    view,
)
from tests.entrypoints.test_projects_api import AUTH, client_for, make_settings, staff


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path)


@pytest.fixture
async def c(app):
    async with client_for(app) as made:
        yield made


def file_text(data: bytes) -> str:
    """한글 파일의 본문·표·머리말의 글 전부."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts = [z.read(n).decode("utf-8") for n in z.namelist() if "section" in n]
    return "".join(
        html.unescape(re.sub(r"<[^>]+>", " ", t))
        for part in parts
        for t in re.findall(r"<hp:t(?: [^>]*)?>(.*?)</hp:t>", part, re.S)
    )


def context(c):
    return c._transport.app.state.api_context


async def make(c, h, content=CONTENT) -> str:
    projects = context(c).projects
    r = await c.post("/v1/projects", headers=h, json={"title": "지어낸 과제"})
    pid = r.json()["project"]["id"]
    return projects.create_doc(
        projects.find_project_owner(pid),
        kind="final_report",
        title="지어낸 점검 연구",
        project_id=pid,
        content=copy.deepcopy(content),
    ).id


def stored(c, doc_id: str):
    projects = context(c).projects
    return projects.get_doc(projects.find_doc_owner(doc_id), doc_id)


def body_of(doc) -> list[dict]:
    return doc.content["chapters"][1]["sections"][0]["blocks"]


async def test_an_edit_goes_through_the_reports_own_rules(c):
    h = await staff(c)
    doc_id = await make(c, h)
    doc = await opened(c, h, doc_id)
    now = cell(doc, "s2.0")["blocks"]
    head, tail = SECOND.split(". ")
    sent = [
        para(texts(cell(doc, "s2.0"))[0].replace("세 번", "네 번"), now[0]["id"]),
        para(head + ".", now[1]["id"]),
        para(tail, "n:1", split_from=now[1]["id"]),
    ]
    r = await post(c, h, doc_id, body(doc, {"s2.0": sent, "front.title": [para("바꾼 제목")]}))
    assert r.status_code == 200, r.text
    saved = stored(c, doc_id)
    made = body_of(saved)
    assert made[0]["text"] == FIRST.replace("세 번", "네 번")
    assert [(b["origin"], b["refs"]) for b in made[:3]] == [
        ("user", [ref(1)]), ("user", [ref(2)]), ("user", [ref(2)]),
    ]  # fmt: skip
    assert made[1]["checks"] == [CHECK]
    assert saved.title == "바꾼 제목"
    assert saved.meta[META_KEY]["saved"]["by"] == "edit"
    # 이어서 고친다 — 번호가 새 버전으로 이어진다
    ids, again = r.json()["id_map"], await opened(c, h, doc_id)
    shown = cell(again, "s2.0")
    assert ids["n:1"] == shown["blocks"][2]["id"] == shown["places"]["p2-1"]
    # 자기 화면의 저장과 같은 결과다
    r = await c.put(
        f"/v1/final-reports/{doc_id}",
        json={"base_version": saved.version, "content": saved.content},
        headers=h,
    )
    assert r.status_code == 200 and stored(c, doc_id).content == saved.content


async def test_the_same_edit_on_either_screen_is_the_same_document(c):
    """확인할 숫자·판의 이름·표시까지 — 편집 화면이 따로 셈하는 것이 없다."""
    h = await staff(c)
    here, there = await ready(c, h), await ready(c, h)
    for doc_id in (here, there):
        assert (await finish(c, h, doc_id))["status"] == "done"
    doc = await opened(c, h, here)
    old = await view(c, h, there)
    target = next(
        b for b in blocks(old) if b["kind"] == "paragraph" and b["text"] and "{{" not in b["text"]
    )
    spot = next(x for x in doc["cells"] if target["id"] in x["places"])
    changed = target["text"] + " 살핀 건수는 1,234건이다."
    sent = copy.deepcopy(spot["blocks"])
    next(b for b in sent if b["id"] == spot["places"][target["id"]])["runs"] = [{"text": changed}]
    r = await post(c, h, here, body(doc, {spot["key"]: sent}))
    assert r.status_code == 200, r.text
    target["text"] = changed
    r = await c.put(
        f"/v1/final-reports/{there}",
        json={"base_version": old["version"], "content": old["report"]},
        headers=h,
    )
    assert r.status_code == 200, r.text
    a, b = await view(c, h, here), await view(c, h, there)
    for name in ("report", "number_conflicts", "notes", "numbers", "displaced"):
        assert a[name] == b[name], name
    r = await c.get(f"/v1/final-reports/{here}/hwpx", headers=h)
    assert r.status_code == 200
    await same_as_the_screen(a, r.content)


async def test_every_word_on_the_screen_is_in_the_file(c):
    h = await staff(c)
    doc_id = await ready(c, h)
    assert (await finish(c, h, doc_id))["status"] == "done"
    doc = await opened(c, h, doc_id)
    r = await c.get(f"/v1/final-reports/{doc_id}/hwpx", headers=h)
    whole = "".join(file_text(r.content).split())
    checked = 0
    for x in doc["cells"]:
        for b in x["blocks"]:
            said = ["".join(t["text"] for t in b["runs"])] if b["kind"] == "paragraph" else []
            if b["kind"] == "table":
                said = [t for row in b["rows"] for t in row["cells"].values()]
            for text in said:
                assert "{{" not in text
                assert "".join(text.split()) in whole, (x["key"], text)
                checked += 1
    assert checked > 100


async def test_a_check_that_goes_away_is_told_once_and_again_on_save(c):
    h = await staff(c)
    doc_id = await make(c, h)
    doc = await opened(c, h, doc_id)
    now = cell(doc, "s2.0")["blocks"]
    sent = {"s2.0": [now[0], para(SECOND.replace("여섯", "일곱"), now[1]["id"])]}
    first = (await put(c, h, doc_id, body(doc, sent))).json()
    assert [n["code"] for n in first["notices"]] == ["check_dropped"]
    again = (await put(c, h, doc_id, body(doc | {"rev": first["rev"]}, sent))).json()
    assert again["notices"] == []
    saved = (await post(c, h, doc_id, body(doc | {"rev": again["rev"]}, sent))).json()
    assert [n["code"] for n in saved["notices"]] == ["check_dropped"]


@pytest.mark.parametrize("how", ["whole", "sentence", "reworded", "split", "merged"])
async def test_a_number_chosen_after_the_text_was_moved_is_still_told(c, how):
    """숫자가 든 글을 편집 화면에서 옮기거나 고친 뒤 다른 숫자를 고른다 — 남은 자리를 모두 말하고,
    사람이 고친 글은 덮지 않는다."""
    h = await staff(c)
    doc_id = await ready(c, h)
    base = f"/v1/final-reports/{doc_id}"
    await finish(c, h, doc_id)
    now = await view(c, h, doc_id)
    one = next(n for n in now["number_conflicts"] if n["sure"])
    first, other = (s["value"] for s in one["sides"][:2])

    async def choose(value: str) -> dict:
        body = {"base_version": (await view(c, h, doc_id))["version"], "value": value}
        r = await c.put(f"{base}/numbers/{one['id']}", json=body, headers=h)
        assert r.status_code == 200, r.text
        await finish(c, h, doc_id, "numbers")
        return await view(c, h, doc_id)

    def with_first(v: dict) -> dict[str, str]:
        return {b["id"]: b["text"] for b in blocks(v)
                if b["kind"] == "paragraph" and first in b["text"]}  # fmt: skip

    now = await choose(first)
    old = next(iter(with_first(now)))
    doc = await opened(c, h, doc_id)
    here = next(x for x in doc["cells"] if old in x["places"])
    section = here["key"].split(".")[0]
    there = next(
        x
        for x in reversed(doc["cells"])
        if re.match(r"s\d", x["key"]) and x["places"] and x["key"].split(".")[0] != section
    )
    b = next(b for b in here["blocks"] if b["id"] == here["places"][old])
    text = "".join(r["text"] for r in b["runs"])
    head, said = text.split(". ", 1)
    rest = [x for x in here["blocks"] if x is not b]
    at = here["blocks"].index(b)
    sent = {
        "whole": {here["key"]: rest, there["key"]: [*there["blocks"], para(text, "n:1")]},
        "sentence": {
            here["key"]: [*rest[:at], para(head + ".", b["id"]), *rest[at:]],
            there["key"]: [*there["blocks"], para(said, "n:1")],
        },
        "reworded": {
            here["key"]: [*rest[:at], para(text.replace("확인한", "살핀"), b["id"]), *rest[at:]]
        },
        "split": {
            here["key"]: [
                *rest[:at], para(head + ".", b["id"]),
                para(said, "n:1", split_from=b["id"]), *rest[at:],
            ]
        },
        "merged": {
            here["key"]: rest,
            there["key"]: [
                para("".join(r["text"] for r in there["blocks"][0]["runs"]) + " " + text,
                     there["blocks"][0]["id"]),
                *there["blocks"][1:],
            ],
        },
    }[how]  # fmt: skip
    r = await post(c, h, doc_id, body(doc, sent))
    assert r.status_code == 200, r.text
    mine = {
        k: v for k, v in with_first(await view(c, h, doc_id)).items() if v != with_first(now).get(k)
    }
    assert len(mine) == 1

    now = await choose(other)
    [item] = [n for n in now["number_conflicts"] if n["id"] == one["id"]]
    left = with_first(now)
    assert mine.items() <= left.items()  # 사람이 옮기거나 고친 글은 그대로다
    assert set(left) <= {p["paragraph"] for p in item["left"]} and item["applied"] is False


@pytest.mark.parametrize("chosen_first", [True, False])
@pytest.mark.parametrize("how", ["moved", "merged", "glued", "pasted_later"])
async def test_a_short_sentence_with_a_number_is_told_wherever_it_goes(c, how, chosen_first):
    """ "모두 52건이다." — 출처도 항목의 말도 없는 문장을 옮겨도 남은 숫자를 말한다. 원래 문단까지
    고쳐도 카드·본문 표시·한글 파일 알림이 같은 것을 말하고, 확인하면 함께 사라진다."""
    h = await staff(c)
    doc_id = await ready(c, h)
    base = f"/v1/final-reports/{doc_id}"
    await finish(c, h, doc_id)
    one = next(n for n in (await view(c, h, doc_id))["number_conflicts"] if n["sure"])
    first, other = (s["value"] for s in one["sides"][:2])

    async def choose(value: str) -> dict:
        body = {"base_version": (await view(c, h, doc_id))["version"], "value": value}
        r = await c.put(f"{base}/numbers/{one['id']}", json=body, headers=h)
        assert r.status_code == 200, r.text
        await finish(c, h, doc_id, "numbers")
        return await view(c, h, doc_id)

    async def send(cells: dict) -> None:
        r = await post(c, h, doc_id, body(await opened(c, h, doc_id), cells))
        assert r.status_code == 200, r.text

    def item(v: dict) -> dict:
        return next(n for n in v["number_conflicts"] if n["id"] == one["id"])

    now = await choose(first)
    old = next(b for b in blocks(now) if b["kind"] == "paragraph" and first in b["text"])
    doc = await opened(c, h, doc_id)
    here = next(x for x in doc["cells"] if old["id"] in x["places"])
    there = next(
        x for x in reversed(doc["cells"])
        if re.match(r"s\d", x["key"]) and x["places"]
        and x["key"].split(".")[0] != here["key"].split(".")[0]
    )  # fmt: skip
    at, target = here["places"][old["id"]], there["blocks"][0]
    short = f"모두 {first}이다."

    def original(text: str) -> dict:
        return {here["key"]: [para(text, at) if b["id"] == at else b for b in here["blocks"]]}

    said = "".join(r["text"] for r in next(b for b in here["blocks"] if b["id"] == at)["runs"])
    host = "".join(r["text"] for r in target["runs"])
    await send(original(f"{said} {short}"))
    if chosen_first:
        await choose(other)
    end = {
        "moved": [*there["blocks"], para(short, "n:1")],
        "pasted_later": [*there["blocks"], para(short, "n:1")],
        "merged": [para(f"{host} {short}", target["id"]), *there["blocks"][1:]],
        "glued": [para(f"{host}{short}", target["id"]), *there["blocks"][1:]],
    }[how]
    if how == "pasted_later":
        await send(original(said))
        await send({there["key"]: end})
    else:
        await send(original(said) | {there["key"]: end})
    if not chosen_first:
        await choose(other)
    await send(original(said.replace(first, other)))  # 원래 문단까지 고친다

    now = await view(c, h, doc_id)
    marked = [
        (b["id"], n) for b in blocks(now) if b["kind"] == "paragraph" for n in b["checks"]
        if "숫자" in n["reason"] and first in n["text"]
    ]  # fmt: skip
    [(where, check)] = marked
    assert short in check["text"]
    [left] = item(now)["left"]
    assert (left["paragraph"], left["sentence"], left["value"]) == (where, check["text"], first)
    assert item(now)["applied"] is False
    assert any(
        "고르지 않은 숫자를 쓴 것으로 보이는 문장이 1곳" in m["reason"] for m in now["missing"]
    )
    assert short in next(b["text"] for b in blocks(now) if b["id"] == where)  # 글은 그대로다

    for b in blocks(now):  # [확인했습니다]
        if b["id"] == where:
            b["checks"] = [n for n in b["checks"] if n != check]
    r = await c.put(
        base, json={"base_version": now["version"], "content": now["report"]}, headers=h
    )
    assert r.status_code == 200, r.text
    now = await view(c, h, doc_id)
    assert item(now)["left"] == [] and item(now)["applied"] is True

    for b in blocks(now):  # 지운 뒤 확인하기 앞의 판으로 되돌리면 다시 말한다
        if b["id"] == where:
            b["text"] = "봄에는 나무를 심었다."
    r = await c.put(
        base, json={"base_version": now["version"], "content": now["report"]}, headers=h
    )
    assert r.status_code == 200, r.text
    r = await c.post(
        f"{base}/restore",
        json={"base_version": now["version"] + 1, "version": now["version"] - 1},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert [x["paragraph"] for x in item(await view(c, h, doc_id))["left"]] == [where]


async def test_a_deleted_paragraph_put_back_finds_its_source_or_says_so(c):
    """지운 채 저장한 뒤 다시 붙인 글 — 화면이 저장할 때와 같은 앞 판을 본다."""
    h = await staff(c)
    doc_id = await make(c, h)

    async def patch(*said: str) -> tuple[dict, dict]:
        """칸을 이 글들로 — 있는 글은 번호를 그대로, 없는 글은 새 문단으로."""
        doc = await opened(c, h, doc_id)
        have = dict(zip(texts(cell(doc, "s2.0")), cell(doc, "s2.0")["blocks"], strict=True))
        return doc, {"s2.0": [have.get(t) or para(t, f"n:{n}") for n, t in enumerate(said)]}

    async def save(*said: str) -> list[dict]:
        doc, sent = await patch(*said)
        r = await post(c, h, doc_id, body(doc, sent))
        assert r.status_code == 200, r.text
        return r.json()["notices"]

    def refs(text: str) -> list[dict]:
        return next(b["refs"] for b in body_of(stored(c, doc_id)) if b.get("text") == text)

    async def reword(old: str, new: str) -> None:
        doc = await opened(c, h, doc_id)
        now = cell(doc, "s2.0")["blocks"]
        said = texts(cell(doc, "s2.0"))
        blocks = [para(new, b["id"]) if t == old else b for t, b in zip(said, now, strict=True)]
        assert old in said
        r = await post(c, h, doc_id, body(doc, {"s2.0": blocks}))
        assert r.status_code == 200, r.text

    first = texts(cell(await opened(c, h, doc_id), "s2.0"))[0]
    await save(first)
    assert await save(first, SECOND) == []
    assert refs(SECOND) == [ref(2)]
    # 그 뒤에 고친 글도 찾는다
    later = "비가 온 뒤에 펌프 곁의 물이 빠지는 데 걸린 시간을 다시 재었다."
    await reword(SECOND, later)
    await save(first)
    await save(first, later)
    assert refs(later) == [ref(2)]
    # 짧은 글은 새로 쓴 것과 가릴 수 없다 — 저장하기 전에 말한다
    short = "비가 왔다."
    await reword(later, short)
    await save(first)
    doc, sent = await patch(first, short)
    kept = (await put(c, h, doc_id, body(doc, sent))).json()
    assert [(n["code"], n["text"]) for n in kept["notices"]] == [("evidence_dropped", short)]
    r = await post(c, h, doc_id, body(doc | {"rev": kept["rev"]}, sent))
    assert r.status_code == 200, r.text
    assert refs(short) == []


async def test_filling_the_waiting_paragraph(c):
    h = await staff(c)
    doc_id = await make(c, h)
    doc = await opened(c, h, doc_id)
    now = cell(doc, "s2.0")["blocks"]
    r = await post(c, h, doc_id, body(doc, {"s2.0": now[:1]}))  # 빈 문단은 보내지 않아도 남는다
    assert r.status_code == 200, r.text
    assert [b["id"] for b in body_of(stored(c, doc_id))[:2]] == ["p1", "p3"]
    doc = await opened(c, h, doc_id)
    found = cell(doc, "s2.0")
    sent = [found["blocks"][0], para("값은 일곱이다.", found["places"]["p3"])]
    r = await post(c, h, doc_id, body(doc, {"s2.0": sent}))
    assert r.status_code == 200, r.text
    made = body_of(stored(c, doc_id))[1]
    assert (made["id"], made["text"], made["needs"]) == ("p3", "값은 일곱이다.", [])


@pytest.mark.parametrize("key", ["c1", "f1", "c3"])
async def test_fixed_cells_are_refused(c, key):
    h = await staff(c)
    doc_id = await make(c, h)
    doc = await opened(c, h, doc_id)
    assert cell(doc, key)["reason"]
    r = await post(c, h, doc_id, body(doc, {key: [para("바꾼 글")]}))
    assert r.status_code == 422 and r.json()["code"] == "cell_not_editable"
    assert stored(c, doc_id).version == doc["version"]


async def test_nothing_is_saved_while_the_report_is_being_written(c, monkeypatch):
    h = await staff(c)
    doc_id = await make(c, h)
    doc = await opened(c, h, doc_id)
    desk = context(c).services["final_report"]
    monkeypatch.setattr(desk, "writing", lambda owner, ref: True)
    shown = await opened(c, h, doc_id)
    assert (shown["editable"], shown["reason"]) == (False, BUSY)
    data = body(doc, {"front.title": [para("바꾼 제목")]})
    for r in (await put(c, h, doc_id, data), await post(c, h, doc_id, data)):
        assert r.status_code == 409 and r.json()["code"] == "edit_locked"
        assert r.json()["detail"] == BUSY
    r = await c.post(
        f"/v1/editor/{doc_id}/restore",
        headers=h,
        json={"version": 1, "base_version": doc["version"], "base_rev": doc["rev"]},
    )
    assert r.status_code == 409
    assert stored(c, doc_id).version == doc["version"]


async def test_writing_that_starts_after_the_document_was_read_stops_the_save(c, monkeypatch):
    h = await staff(c)
    doc_id = await make(c, h)
    doc = await opened(c, h, doc_id)
    answers = iter(["", BUSY])
    desk = context(c).services["final_report"]
    monkeypatch.setattr(desk, "closed", lambda owner, ref: next(answers))
    r = await post(c, h, doc_id, body(doc, {"front.title": [para("바꾼 제목")]}))
    assert r.status_code == 409 and r.json()["code"] == "edit_locked"
    assert stored(c, doc_id).version == doc["version"]


async def test_restore_goes_the_reports_way(c):
    h = await staff(c)
    doc_id = await make(c, h)
    doc = await opened(c, h, doc_id)
    r = await post(c, h, doc_id, body(doc, {"front.title": [para("바꾼 제목")]}))
    now = r.json()
    r = await c.post(
        f"/v1/editor/{doc_id}/restore",
        headers=h,
        json={"version": doc["version"], "base_version": now["version"], "base_rev": now["rev"]},
    )
    assert r.status_code == 200, r.text
    saved = stored(c, doc_id)
    assert saved.content["front"]["title"] == saved.title == "지어낸 점검 연구"
    assert saved.meta[META_KEY]["saved"]["by"] == "restore"
    r = await c.post(
        f"/v1/editor/{doc_id}/restore",
        headers=h,
        json={"version": 99, "base_version": saved.version, "base_rev": r.json()["rev"]},
    )
    assert r.status_code == 404


async def test_a_change_made_elsewhere_is_a_conflict(c):
    h = await staff(c)
    doc_id = await make(c, h)
    doc = await opened(c, h, doc_id)
    content = copy.deepcopy(stored(c, doc_id).content)
    content["front"]["title"] = "다른 화면에서 바꾼 제목"
    r = await c.put(
        f"/v1/final-reports/{doc_id}",
        json={"base_version": doc["version"], "content": content},
        headers=h,
    )
    assert r.status_code == 200, r.text
    r = await post(c, h, doc_id, body(doc, {"front.period": [para("두 해")]}))
    assert r.status_code == 409 and r.json()["code"] == "edit_conflict"
    assert [x["key"] for x in r.json()["conflict"]["cells"]] == ["front.title"]


async def test_only_the_owner_opens_it_here(app):
    async with client_for(app) as c:
        doc_id = await make(c, await staff(c))
    async with client_for(app) as other:
        h = await staff(other, "E2E-0002")
        assert (await other.get(f"/v1/editor/{doc_id}", headers=h)).status_code == 404
    async with client_for(app) as admin:
        r = await admin.get(f"/v1/docs/{doc_id}", headers=AUTH)
        assert r.status_code == 200  # 읽기는 된다 — 편집 화면은 주인만
        for method, path, data in (
            ("GET", "", None),
            ("PUT", "/working", {"base_version": 1, "base_rev": 0}),
            ("POST", "/versions", {"base_version": 1, "base_rev": 0}),
            ("POST", "/restore", {"version": 1, "base_version": 1, "base_rev": 0}),
        ):
            r = await admin.request(method, f"/v1/editor/{doc_id}{path}", headers=AUTH, json=data)
            assert r.status_code == 404, (method, path, r.text)


async def test_switched_off_reports_do_not_open_in_the_editor(tmp_path):
    from rra.composition import build_api

    app = build_api(make_settings(tmp_path), sse_poll_sec=0.01)
    async with client_for(app) as c:
        h = await staff(c)
        r = await c.get(f"/v1/editor/{await make(c, h)}", headers=h)
        assert r.status_code == 422 and r.json()["code"] == "editor_unsupported"


async def test_long_text_and_five_thousand_letters(c):
    h = await staff(c)
    doc_id = await make(c, h)
    doc = await opened(c, h, doc_id)
    now = cell(doc, "s2.1")["blocks"]
    r = await post(c, h, doc_id, body(doc, {"s2.1": [para("가" * 5001, now[0]["id"])]}))
    assert r.status_code == 422 and r.json()["code"] == "edit_rejected"
