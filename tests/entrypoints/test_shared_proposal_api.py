"""제안서 공유 노출 시험 (ADR 0128) — 제안서 폴더의 모든 저장 칸에 표식을 심고, 공유받은 사번
계정으로 `/v1` 의 모든 경로를 불러 허용한 것 말고 나오는지 본다. 스위치는 시험 설정에서만 켠다.
자료는 모두 지어낸 것이다."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
import yaml

from rra.application.ports.photos import StoredPhoto
from rra.domain.models.figure_job import FigureJob
from rra.domain.models.marks import VersionMarks
from rra.domain.models.request import ProposalRequest
from rra.domain.models.review import DraftVersion, ReviewRound
from rra.domain.models.run import RunState
from rra.domain.models.selection import Confirmation
from rra.domain.rules import shared_proposal as rules
from tests.entrypoints.shared_crawl import crawl, doc_routes, probe_routes
from tests.entrypoints.test_projects_api import (
    AUTH,
    TODAY,
    client_for,
    guest,
    make_settings,
    new_run,
    staff,
)
from tests.entrypoints.test_shared_view_api import BODIES, KEYS, key_paths, saved_as
from tests.shared_proposal_samples import (
    FIXED,
    PHOTOS,
    SECRET_IDS,
    SECTION,
    jpeg,
    marked_proposal,
    photo_id,
    png,
    sha,
)
from tests.shared_proposal_samples import version as version_sample
from tests.shared_stored import STORED_PROPOSAL, gaps_in

OWNER, OTHER = "E2E-0001", "E2E-0002"
MEMO = "ZQMEMOK"
NOTE = "ZQINFILEK"  # 그림·사진 파일 안에 숨긴 글


def build(tmp_path, *, on: bool = True, shares: bool = True, template=None):
    from rra.composition import build_api

    settings = make_settings(tmp_path)
    path = settings.config_dir / "shares.yaml"
    raw = yaml.safe_load(path.read_text("utf-8"))
    raw |= {"enabled": shares, "proposals": {"enabled": on}}
    path.write_text(yaml.safe_dump(raw), "utf-8")
    form = settings.config_dir / "templates" / "proposal_korail.hwpx"
    form.unlink(missing_ok=True)
    if template is not None:
        form.write_bytes(template.read_bytes())
    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


@pytest.fixture
async def people(tmp_path):
    app = build(tmp_path)
    async with client_for(app) as a, client_for(app) as b, client_for(app) as adm:
        yield await seats(app, a, b, adm)


async def seats(app, a, b, adm):
    return SimpleNamespace(
        app=app,
        ctx=app.state.api_context,
        runs=app.state.api_context.runs,
        a=a,
        ha=await staff(a, OWNER),
        b=b,
        hb=await staff(b, OTHER),
        admin=adm,
    )


async def proposal(p):
    """진짜 흐름으로 만든 제안서의 파일을 표식 자료로 바꾼다 → (번호, 표식, 소유자 키)."""
    rid = await new_run(p.a, p.ha)
    store = p.runs.store
    owner = p.runs.find_owner(rid)
    for _ in range(1000):  # 뒤에서 그리는 그림이 끝난 뒤에 바꾼다
        job = store.load_figure_job(owner, rid)
        if job is None or job.applied or job.status == "failed":
            break
        await asyncio.sleep(0.01)
    m = marked_proposal()
    real = store.load_state(owner, rid).model_dump()
    fake = dict(m.content["state"])
    step = {k: v for k, v in fake.pop("steps")[0].items() if k != "name"}
    steps = [{**s, **step} for s in real["steps"]]
    for name in ("run_id", "user", "template"):
        fake[name] = real[name]
    store.save_state(RunState.model_validate({**fake, "steps": steps}))
    store.save_version(owner, rid, DraftVersion.model_validate(m.content["version"]))
    old = {**m.content["version"], "version": 2}
    old = json.loads(json.dumps(old).replace(sha("shown"), sha("old")))
    store.save_version(owner, rid, DraftVersion.model_validate(old))
    store.save_confirmation(owner, rid, Confirmation.model_validate(m.content["confirmation"]))
    store.save_marks(owner, rid, VersionMarks.model_validate(m.content["marks"]))
    store.save_figure_job(owner, rid, FigureJob.model_validate(m.content["job"]))
    store.save_request(owner, rid, ProposalRequest.model_validate(m.content["request"]))
    store.save_review(owner, rid, ReviewRound.model_validate(m.content["review"]))
    for name in ("working", "outline", "candidates", "recommendations", "notes"):
        getattr(store, f"save_{name}")(owner, rid, m.content[name])
    for name in ("shown", "unconfirmed", "excluded", "undecided", "job", "old"):
        store.save_figure_image(owner, rid, sha(name), png(name, NOTE), "image/png")
        store.save_figure_image(owner, rid, sha(f"{name}-base"), png("base", NOTE), "image/png")
    box = p.runs.photo_store.runs.setdefault((owner, rid), {})
    for name in PHOTOS:
        box[photo_id(name)] = (jpeg("red", note=NOTE), _stored(photo_id(name)))
    return rid, m, owner


def _stored(pid: str) -> StoredPhoto:
    known = {
        "id": pid,
        "width": 800,
        "height": 600,
        "bytes": 1,
        "format": "jpeg",
        "source_format": "jpeg",
        "uploaded_at": datetime.now(UTC),
        "sha256": "0" * 64,
    }
    return StoredPhoto(**known)


async def share(p, rid: str, level: str = "comment"):
    body = {"doc_id": rid, "staff_no": OTHER, "level": level, "memo": MEMO}
    return await p.a.post("/v1/shares", headers=p.ha, json=body)


async def shared(p, level: str = "comment"):
    """표식 제안서를 공유하고 주인 의견 하나 → (표식, 번호들, 숨길 값)."""
    rid, m, owner = await proposal(p)
    r = await share(p, rid, level)
    assert r.status_code == 201, r.text
    ids = {"doc_id": rid, "run_id": rid, "share_id": r.json()["share"]["id"]}
    say = {"item_key": SECTION, "body": "주인의 의견"}
    r = await p.a.post(f"/v1/shares/docs/{rid}/comments", headers=p.ha, json=say)
    assert r.status_code == 201, r.text
    ids["comment_id"] = r.json()["comment"]["id"]
    project = (await p.a.get(f"/v1/runs/{rid}/project")).json()["project"]["id"]
    ids["project_id"] = project
    secrets = {owner: "소유자 키", OWNER: "사번", MEMO: "메모", project: "과제 번호", **SECRET_IDS}
    return m, ids, secrets


def leaks(replies, *tables) -> list[tuple[str, str]]:
    marks = {k: v for t in tables for k, v in t.items()}
    return [(r.name, name) for r in replies for t, name in marks.items() if t in r.text]


async def view_of(client, rid, headers=None):
    return (await client.get(f"/v1/shares/docs/{rid}", headers=headers)).json()


def pictures(view) -> tuple[list[str], list[str]]:
    figures = [f["image"] for i in view["items"] for f in i.get("figures", [])]
    photos = [x["image"] for i in view["items"] for g in i.get("photos", []) for x in g["photos"]]
    return figures, photos


# ── 전수 ──────────────────────────────────────────────────
def test_every_stored_field_is_in_the_sample():
    """저장 모델에 칸을 더하면 시험 자료에도 더해야 한다 — 그래야 그 칸이 새는지 본다."""
    fixed = {f"{a}.{n} (표식 없음)" for a, names in FIXED.items() for n in names}
    assert set(gaps_in(STORED_PROPOSAL, marked_proposal().content)) == fixed, (
        "tests/shared_proposal_samples.SAMPLE 에 이 칸을 표식(S·N·F)으로 더합니다."
    )


async def test_nothing_hidden_leaves_and_the_fields_are_pinned(people):
    p = people
    m, ids, secrets = await shared(p)
    rid = ids["doc_id"]
    replies = await crawl(p.app, p.b, p.hb, ids)
    called = {(r.method, r.path) for r in replies}
    assert called >= set(doc_routes(p.app)) | {(a, b) for a, b, _ in probe_routes(p.app)}
    assert [r.name for r in replies if r.status >= 500 and "facts" not in r.path] == []
    assert leaks(replies, m.hidden, secrets) == []

    # 받은 사람에게 제안서 자체의 경로는 하나도 열리지 않는다(읽기·한글 파일·고치기·지우기)
    opened = {r.name for r in replies if "{run_id}" in r.path and r.status < 400}
    assert opened == set()
    assert p.runs.store.load_state(p.runs.find_owner(rid), rid).draft_version == 3

    mine = [r for r in replies if r.method == "GET" and r.status == 200 and "{doc_id}" in r.path]
    assert {r.path for r in mine} == {
        "/v1/shares/docs/{doc_id}",
        "/v1/shares/docs/{doc_id}/comments",
    }
    text = "\n".join(r.text for r in mine)
    assert [name for t, name in m.visible.items() if t not in text] == []
    body = next(r.json for r in mine if r.path == "/v1/shares/docs/{doc_id}")
    items = {i["key"]: i for i in body["items"]}
    assert items["task_type"]["choices"] == ["응용연구"]  # 확정한 것의 이름만
    assert items["task_type"]["sentences"] == []
    assert body["items"][-1]["key"] == "whole"
    assert body["doc"]["has_hwpx"] is False and "version" not in body["doc"]
    assert [f["caption"].split(".")[0] for f in items[SECTION]["figures"]] == ["그림 3"]

    received = next(r for r in replies if r.path == "/v1/shares/received")
    found = {r.name: sorted(key_paths(r.json)) for r in [*mine, received] if "probe" not in r.query}
    assert found == saved_as(KEYS, "proposal", found), (
        "공유 응답의 칸이 바뀌었습니다 — 보내도 되나요?"
    )
    # 웹 시험(responses.test.tsx)이 그대로 그려 보는 실제 응답 — 번호·그림 열쇠만 고정한다
    keys = iter(range(1, 99))
    plain = json.dumps(body, ensure_ascii=False).replace(rid, "d-000000000001")
    plain = re.sub(r"/images/[0-9a-f]{24}", lambda _: f"/images/{next(keys):024x}", plain)
    screens = {"/v1/shares/docs/{doc_id}": json.loads(plain)}
    assert screens == saved_as(BODIES, "proposal", screens)


async def test_an_unknown_stored_field_never_leaves(people):
    """허용 목록 밖의 칸이 문장·그림·사진에 붙어도 항목에는 정한 칸만 있다."""
    p = people
    _, ids, _ = await shared(p)
    for item in (await view_of(p.b, ids["doc_id"]))["items"][:-1]:
        assert set(item) == {"key", "title", "group", "sentences", "choices", "figures", "photos"}
        assert all(set(s) == {"text", "bold"} for s in item["sentences"])
        assert all(set(f) == {"caption", "image"} for f in item["figures"])
        assert all(set(x) == {"label", "image"} for g in item["photos"] for x in g["photos"])


@pytest.mark.parametrize("how", ["revoke", "delete"])
async def test_revoking_or_deleting_closes_everything(people, how):
    p = people
    m, ids, secrets = await shared(p)
    rid = ids["doc_id"]
    figures, photos = pictures(await view_of(p.b, rid))
    if how == "revoke":
        r = await p.a.delete(f"/v1/shares/{ids['share_id']}", headers=p.ha)
        assert r.status_code == 204
    else:
        p.runs.store.delete_run(p.runs.find_owner(rid), rid)  # `rra runs purge`
    after = await crawl(p.app, p.b, p.hb, ids, write=False)
    title = {t: n for t, n in m.visible.items() if n.startswith("version.sections[0]")}
    rest = {t: n for t, n in m.marks.items() if t not in title}
    assert leaks(after, rest, secrets) == []
    seen = {r.path for r in after for t in title if t in r.text}
    assert seen <= {"/v1/notifications"}  # 공유받았다는 알림의 제목은 남는다(열면 404)
    assert {r.status for r in after if "{doc_id}" in r.path} <= {403, 404}
    assert [(await p.b.get(u)).status_code for u in (*figures, *photos)] == [404] * 3
    store = p.ctx.services["shares"].proposals.store
    if how == "delete":
        assert store.shares() == [] and store.comment_doc_ids() == []


# ── 그림·사진 ───────────────────────────────────────────────
async def test_only_pictures_of_the_current_version_open(people):
    from PIL import Image

    p = people
    _, ids, _ = await shared(p)
    rid = ids["doc_id"]
    figures, photos = pictures(await view_of(p.b, rid))
    assert len(figures) == 1 and len(photos) == 2
    r = await p.b.get(figures[0])
    assert r.status_code == 200 and r.content == png("shown")
    assert r.headers["content-type"] == "image/png" and "no-store" in r.headers["cache-control"]
    r = await p.b.get(photos[0])
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert NOTE.encode() not in r.content
    with Image.open(io.BytesIO(r.content)) as img:
        assert abs(img.width / img.height - 4 / 3) < 0.01
    # 확인 전·뺀·고르지 않은·옛 그림, 다른 사진 — 열쇠를 셈해 넣어도, 안쪽 번호를 넣어도 없다
    base = f"/v1/shares/docs/{rid}/images/"
    for name in ("unconfirmed", "excluded", "undecided", "job", "old"):
        for key in (rules.image_key(rid, "figure", sha(name)), sha(name)[:64]):
            assert (await p.b.get(base + key)).status_code == 404, name
    for key in (photo_id("first"), photo_id("old"), f"f:{SECTION}:1"):
        assert (await p.b.get(base + key)).status_code == 404

    # 새 버전에서 그림이 바뀌면 옛 주소는 없다
    owner = p.runs.find_owner(rid)
    new = p.runs.store.load_version(owner, rid, 3).model_dump()
    new["version"] = 4
    new["figures"][3]["image_sha"] = sha("old")
    new["photos"][0]["photos"].pop(0)
    p.runs.store.save_version(owner, rid, DraftVersion.model_validate(new))
    state = p.runs.store.load_state(owner, rid)
    p.runs.store.save_state(state.model_copy(update={"draft_version": 4}))
    assert (await p.b.get(figures[0])).status_code == 404
    assert (await p.b.get(photos[0])).status_code == 404
    (now,), _ = pictures(await view_of(p.b, rid))
    assert (await p.b.get(now)).content == png("old")


async def test_the_cut_off_part_of_a_photo_is_not_sent(people):
    """사진 칸 밖으로 잘린 부분은 응답에도 없다 — 왼쪽만 보이게 자른 넓은 사진."""
    from PIL import Image

    p = people
    rid, _, owner = await proposal(p)
    wide = Image.new("RGB", (1600, 400), "blue")
    wide.paste("red", (0, 0, 800, 400))
    out = io.BytesIO()
    wide.save(out, format="JPEG", quality=95)
    pid = photo_id("first")
    p.runs.photo_store.runs[(owner, rid)][pid] = (out.getvalue(), _stored(pid))
    version = p.runs.store.load_version(owner, rid, 3)
    photo = version.photos[0].photos[0]
    photo = photo.model_copy(update={"width": 1600, "height": 400, "focus_x": 0.0})
    group = version.photos[0].model_copy(update={"kind": "side", "photos": [photo]})
    p.runs.store.save_version(owner, rid, version.model_copy(update={"photos": [group]}))
    await share(p, rid)
    _, (url,) = pictures(await view_of(p.b, rid))
    with Image.open(io.BytesIO((await p.b.get(url)).content)) as img:
        assert img.width / img.height == pytest.approx(16 / 9, abs=0.02)
        red, _, blue = img.convert("RGB").getpixel((img.width - 3, img.height // 2))
        assert red > 200 and blue < 60


async def test_pictures_follow_the_permission_of_the_body(people):
    p = people
    _, ids, _ = await shared(p)
    rid = ids["doc_id"]
    figures, _ = pictures(await view_of(p.b, rid))
    other, _, _ = await proposal(p)  # 공유하지 않은 다른 제안서
    assert (await p.b.get(figures[0].replace(rid, other))).status_code == 404
    assert (await p.b.get(f"/v1/shares/docs/{other}")).status_code == 404
    assert (await p.admin.get(figures[0], headers=AUTH)).status_code == 200
    async with client_for(p.app) as g, client_for(p.app) as nobody:
        hg = await guest(g)
        for url in (figures[0], f"/v1/shares/docs/{rid}", f"/v1/shares/docs/{rid}/comments"):
            assert (await g.get(url, headers=hg)).status_code == 403
            assert (await nobody.get(url)).status_code == 401


# ── 권한 ───────────────────────────────────────────────────
async def test_who_may_do_what(people):
    p = people
    _, ids, _ = await shared(p, level="view")
    rid = ids["doc_id"]
    url = f"/v1/shares/docs/{rid}/comments"
    say = {"item_key": "objective", "body": "받은 사람의 의견"}
    view = await view_of(p.b, rid)
    assert view["role"] == "viewer" and not any(view["can"].values())
    assert (await p.b.post(url, headers=p.hb, json=say)).status_code == 403
    share_url = f"/v1/shares/{ids['share_id']}"
    r = await p.a.patch(share_url, headers=p.ha, json={"level": "comment"})
    assert r.status_code == 200
    r = await p.b.post(url, headers=p.hb, json=say)
    assert r.status_code == 201, r.text
    mine = r.json()["comment"]
    assert mine["item_title"] == "연구목적" and mine["can_resolve"] is False

    # 받은 사람은 공유를 보거나 바꾸지 못하고 해결 표시도 못 한다
    assert (await p.b.get("/v1/shares", params={"doc_id": rid})).status_code == 404
    assert (await p.b.patch(share_url, headers=p.hb, json={"level": "view"})).status_code == 404
    assert (await p.b.delete(share_url, headers=p.hb)).status_code == 404
    assert (await p.b.post(f"{url}/{mine['id']}/resolve", headers=p.hb)).status_code == 403
    body = {"doc_id": rid, "staff_no": OWNER, "level": "view"}
    assert (await p.b.post("/v1/shares", headers=p.hb, json=body)).status_code == 404

    # 관리자는 읽기만
    assert len((await p.admin.get(url, headers=AUTH)).json()["comments"]) == 2
    assert (await p.admin.post(url, headers=AUTH, json=say)).status_code == 403
    r = await p.admin.post(f"{url}/{mine['id']}/resolve", headers=AUTH)
    assert r.status_code == 403
    r = await p.admin.post("/v1/shares", headers=AUTH, json={**body, "staff_no": OTHER})
    assert r.status_code == 403
    listed = (await p.admin.get("/v1/shares", headers=AUTH, params={"doc_id": rid})).json()
    assert [s["memo"] for s in listed["shares"]] == [""] and not listed["can_manage"]

    # 주인은 해결하고, 받은 사람에게 알린다
    assert (await p.a.post(f"{url}/{mine['id']}/resolve", headers=p.ha)).status_code == 200
    titles = [n["title"] for n in (await p.b.get("/v1/notifications")).json()["items"]]
    assert any(t.startswith("남긴 의견이 해결 표시되었습니다") for t in titles)
    assert (await view_of(p.a, rid))["can"] == {
        "comment": True,
        "resolve": True,
        "manage": True,
        "edit_body": True,
    }


async def test_wrong_staff_numbers_are_counted_together_with_documents(people):
    """작업 문서와 제안서를 번갈아 써도 사번 맞히기 횟수는 하나다."""
    p = people
    rid, _, _ = await proposal(p)
    pid = (await p.a.post("/v1/projects", headers=p.ha, json={"title": "가"})).json()["project"][
        "id"
    ]
    made = {"kind": "report", "title": "보고", "content": {}}
    r = await p.a.post(f"/v1/projects/{pid}/docs", headers=p.ha, json=made)
    codes = []
    for i in range(12):
        doc = rid if i % 2 else r.json()["doc"]["id"]
        body = {"doc_id": doc, "staff_no": f"99999{i:02d}", "level": "view"}
        codes.append((await p.a.post("/v1/shares", headers=p.ha, json=body)).status_code)
    assert codes == [422] * 10 + [429] * 2


# ── 상태 ───────────────────────────────────────────────────
def change(p, rid, **update):
    owner = p.runs.find_owner(rid)
    state = p.runs.store.load_state(owner, rid)
    p.runs.store.save_state(state.model_copy(update=update))


@pytest.mark.parametrize(
    ("update", "notice"),
    [
        ({"status": "running"}, rules.GENERATING),
        ({"status": "queued"}, rules.GENERATING),
        ({"status": "failed"}, rules.NO_DRAFT),
        ({"status": "interrupted"}, rules.NO_DRAFT),
        ({"template": "old_form"}, rules.LEGACY),
        ({"draft_version": 0}, rules.LEGACY),
    ],
)
async def test_without_a_readable_draft_only_the_notice_is_shown(people, update, notice):
    p = people
    m, ids, secrets = await shared(p)
    rid = ids["doc_id"]
    figures, photos = pictures(await view_of(p.b, rid))
    change(p, rid, **update)
    view = await view_of(p.b, rid)
    assert (view["notices"], view["items"], view["doc"]["title"]) == ([notice], [], "")
    replies = await crawl(p.app, p.b, p.hb, ids, write=False)
    title = {t for t, n in m.visible.items() if n.startswith("version.sections[0]")}
    rest = {t: n for t, n in m.marks.items() if t not in title}
    assert leaks(replies, rest, secrets, {"주인의 의견": "의견"}) == []
    assert [(await p.b.get(u)).status_code for u in (*figures, *photos)] == [404] * 3
    url = f"/v1/shares/docs/{rid}/comments"
    r = await p.b.post(url, headers=p.hb, json={"item_key": "whole", "body": "의견"})
    assert r.status_code == 422 and r.json()["detail"] == notice
    r = await share(p, rid)  # 새로 공유할 수도 없다
    assert r.status_code == 422 and r.json()["detail"] == notice
    assert (await p.a.get(url)).json()["open"] == 1  # 주인의 의견은 그대로 있다


async def test_everyone_sees_the_same_body_and_the_same_reason(people):
    """작업 문서의 공유 화면과 같은 원칙(ADR 0127) — 주인·관리자도 받은 사람이 보는
    그대로, 읽지 못하면 까닭 한 줄과 '문서 전체'(의견의 자리)만."""
    p = people
    m, ids, secrets = await shared(p)
    rid = ids["doc_id"]
    url = f"/v1/shares/docs/{rid}"

    async def views():
        seats = ((p.b, p.hb), (p.a, p.ha), (p.admin, AUTH))
        rows = [(await c.get(url, headers=h)).json() for c, h in seats]
        return [(v["notices"], v["items"]) for v in rows]

    first, *others = await views()
    assert first[0] == [] and len(first[1]) > 2 and others == [first, first]
    change(p, rid, draft_version=9)  # 저장된 지금 버전을 읽을 수 없다
    whole = {"key": "whole", "title": "문서 전체", "text": "", "group": ""}
    assert await views() == [(["본문을 읽지 못했습니다"], [whole])] * 3
    replies = await crawl(p.app, p.b, p.hb, ids, write=False)
    title = {t for t, n in m.visible.items() if n.startswith("version.sections[0]")}
    rest = {t: n for t, n in m.marks.items() if t not in title}
    assert leaks(replies, rest, secrets, {}) == []
    r = await p.b.post(f"{url}/comments", headers=p.hb, json={"item_key": "whole", "body": "의견"})
    assert r.status_code == 201, r.text
    r = await p.b.post(f"{url}/comments", headers=p.hb, json={"item_key": "title", "body": "의견"})
    assert r.status_code == 422
    assert (await share(p, rid)).status_code == 422  # 새로 공유하지는 않는다


async def test_an_unreadable_proposal_keeps_its_shares(people, monkeypatch, caplog):
    p = people
    _, ids, secrets = await shared(p)
    rid, desk = ids["doc_id"], p.ctx.services["shares"].proposals
    store = p.runs.store
    real = store.load_state

    def broken(user, run_id):
        if run_id == rid:
            raise ValueError(f"깨짐 {user}")
        return real(user, run_id)

    with caplog.at_level(logging.DEBUG, logger="rra"), monkeypatch.context() as mp:
        mp.setattr(store, "load_state", broken)
        assert desk.sweep(force=True) == 0
        assert (await view_of(p.b, rid))["notices"] == [rules.UNREADABLE]
        assert len((await p.b.get("/v1/shares/received")).json()["docs"]) == 1
    assert not [n for t, n in secrets.items() if t in caplog.text and n == "소유자 키"]
    # 소유자 폴더째 안 보일 때(디스크가 떨어졌을 때)도 지우지 않는다
    with monkeypatch.context() as mp:
        mp.setattr(store, "states", {}, raising=False)
        mp.setattr(store, "list_users", list)
        mp.setattr(store, "load_state", _missing)
        assert desk.sweep(force=True) == 0
        assert (await p.b.get(f"/v1/shares/docs/{rid}")).status_code == 404
    assert len(desk.store.shares()) == 1 and (await view_of(p.b, rid))["notices"] == []


def _missing(_user, run_id):
    from rra.application.ports import RunNotFound

    raise RunNotFound(run_id)


async def test_reading_takes_no_lock_and_writes_nothing(people, monkeypatch):
    p = people
    _, ids, _ = await shared(p)
    store, touched = p.runs.store, []

    def trap(name):
        def call(*_a, **_k):
            touched.append(name)
            raise AssertionError(name)

        return call

    for name in dir(store):
        if name.startswith(("save_", "claim", "clear_", "delete_")) or name.endswith("alive"):
            monkeypatch.setattr(store, name, trap(name))
    for name in ("status", "get_draft"):
        monkeypatch.setattr(p.runs, name, trap(name))
    view = await view_of(p.b, ids["doc_id"])
    figures, photos = pictures(view)
    assert (
        view["notices"] == []
        and [(await p.b.get(u)).status_code for u in (*figures, *photos)] == [200] * 3
    )
    assert (await p.b.get("/v1/shares/received")).status_code == 200
    assert touched == []


async def test_the_working_copy_is_not_shown_but_a_new_version_is(people):
    p = people
    _, ids, _ = await shared(p)
    rid = ids["doc_id"]
    owner = p.runs.find_owner(rid)
    r = await p.b.post(
        f"/v1/shares/docs/{rid}/comments",
        headers=p.hb,
        json={"item_key": "objective", "body": "목적을 좁혀 주십시오"},
    )
    assert r.status_code == 201
    new = version_sample(4)
    new = json.loads(json.dumps(new, default=lambda _o: "새 글"))
    for name in ("based_on_review", "reverted_from", "alerts"):
        new[name] = 1
    new |= {"annotations": [], "evidence_decisions": [], "figures": [], "photos": []}
    new["sections"] = [s for s in new["sections"] if s["key"] != SECTION]
    p.runs.store.save_version(owner, rid, DraftVersion.model_validate(new))
    assert "새 글" not in str(await view_of(p.b, rid))
    change(p, rid, draft_version=4)
    view = await view_of(p.b, rid)
    assert view["doc"]["title"] == "새 글 새 글"
    rows = (await p.b.get(f"/v1/shares/docs/{rid}/comments")).json()["comments"]
    # 의견은 항목에 남고, 없어진 항목의 의견은 문서 전체로(옛 이름을 알리지 않는다)
    assert sorted(c["item_key"] for c in rows) == ["objective", "whole"]


# ── 알림·로그·과제 폴더 ─────────────────────────────────────────
async def test_notices_and_logs_carry_no_body(people, caplog):
    p = people
    with caplog.at_level(logging.DEBUG, logger="rra"):
        m, ids, secrets = await shared(p)
        rid = ids["doc_id"]
        await p.b.post(
            f"/v1/shares/docs/{rid}/comments",
            headers=p.hb,
            json={"item_key": "whole", "body": "비밀 의견 글"},
        )
        figures, _ = pictures(await view_of(p.b, rid))
        await p.b.get(figures[0])
    logs = "\n".join(r.getMessage() for r in caplog.records if r.name == "rra.shares")
    everything = {**m.marks, **secrets, "비밀 의견 글": "의견"}
    assert [n for t, n in everything.items() if t in logs] == []
    got = (await p.b.get("/v1/notifications")).json()["items"]
    assert [n["link"] for n in got] == [f"/shares/docs/{rid}"]
    theirs = json.dumps(got, ensure_ascii=False)
    title = {t for t, n in m.visible.items() if n.startswith("version.sections[0]")}
    assert [n for t, n in everything.items() if t in theirs and t not in title] == []
    mine = json.dumps((await p.a.get("/v1/notifications")).json(), ensure_ascii=False)
    assert "공유한 문서에 새 의견이 있습니다" in mine and "비밀 의견 글" not in mine


async def test_the_project_response_counts_shares_for_the_owner(people):
    p = people
    _, ids, _ = await shared(p)
    url = f"/v1/projects/{ids['project_id']}"
    assert (await p.a.get(url)).json()["project"]["shares"] == {
        ids["doc_id"]: {"shares": 1, "open_comments": 1}
    }
    assert (await p.b.get(url)).status_code == 404


async def test_a_work_document_of_the_proposal_kind_is_still_refused(people):
    p = people
    pid = (await p.a.post("/v1/projects", headers=p.ha, json={"title": "가"})).json()["project"][
        "id"
    ]
    owner = p.ctx.projects.find_project_owner(pid)
    doc = p.ctx.projects.create_doc(owner, kind="report", title="제안", project_id=pid, content={})
    p.ctx.projects.store.save_doc(doc.model_copy(update={"kind": "proposal"}))
    r = await share(p, doc.id)
    assert r.status_code == 422 and "공유할 수 없습니다" in r.json()["detail"]


# ── 스위치 ─────────────────────────────────────────────────
async def test_while_off_a_proposal_number_is_an_unknown_document(tmp_path):
    app = build(tmp_path, on=False)
    async with client_for(app) as a, client_for(app) as b, client_for(app) as adm:
        p = await seats(app, a, b, adm)
        assert (await a.get("/healthz")).json()["features"]["share_proposals"] is False
        rid, m, _ = await proposal(p)
        assert (await share(p, rid)).status_code == 404
        ids = {"doc_id": rid, "run_id": rid, "share_id": "s-0123456789ab"}
        replies = await crawl(app, b, p.hb, ids, write=False)
        assert leaks(replies, m.marks, SECRET_IDS) == []
        for client, headers in ((a, p.ha), (adm, AUTH)):
            for url in (f"/v1/shares/docs/{rid}", f"/v1/shares?doc_id={rid}"):
                r = await client.get(url, headers=headers)
                assert r.status_code == 404 and r.json()["detail"] == "문서를 찾을 수 없습니다."
        pid = (await a.get(f"/v1/runs/{rid}/project")).json()["project"]["id"]
        assert (await a.get(f"/v1/projects/{pid}")).json()["project"]["shares"] == {}


async def test_the_switch_is_visible_and_needs_the_document_shares(tmp_path):
    for name, shares, want in (("on", True, True), ("off", False, None)):
        app = build(tmp_path / name, shares=shares)
        async with client_for(app) as c:
            assert (await c.get("/healthz")).json()["features"].get("share_proposals") is want


def test_the_repository_ships_with_the_switch_on():
    """독립 노출 시험을 통과한 뒤 켰다(ADR 0128). 끄면 받은 사람과 주인 모두에게 닫힌다."""
    from tests.entrypoints.test_projects_api import ROOT

    raw = yaml.safe_load((ROOT / "config" / "shares.yaml").read_text("utf-8"))
    assert raw["proposals"] == {"enabled": True}
