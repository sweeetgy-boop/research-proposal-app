"""공유 본문과 마무리한 한글 파일의 글이 같은가 (ADR 0128) — 공유받은 사람에게 보이는 문장은
모두 마무리한 HWPX 에도 있어야 한다. 양식에 없는 글(AI 가 권한 이유 등)이 공유 화면에만
보이는 일을 막는다."""

from __future__ import annotations

import asyncio
import html
import io
import re
import zipfile

import pytest

from tests.entrypoints.test_form_fill_flow_api import FORM_LIKE
from tests.entrypoints.test_projects_api import client_for, new_run
from tests.entrypoints.test_shared_proposal_api import build, seats, share, view_of

# 한글 파일에 없어도 되는 문장 — {항목 key: 까닭}. 지금은 없다. 더하려면 까닭을 적는다.
NOT_IN_THE_FILE: dict[str, str] = {}
PROPOSER = {"name": "홍지어냄", "phone": "02-000-0000"}


def _flat(text: str) -> str:
    return "".join(text.split())


def _file_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        xml = "".join(
            z.read(n).decode("utf-8") for n in z.namelist() if n.startswith("Contents/section")
        )
    return _flat(html.unescape(re.sub(r"<[^>]+>", "", xml)))


@pytest.mark.parametrize("form", ["fill", "build"])
async def test_everything_shown_is_in_the_finished_file(tmp_path, form):
    app = build(tmp_path, template=FORM_LIKE if form == "fill" else None)
    async with client_for(app) as a, client_for(app) as b, client_for(app) as adm:
        p = await seats(app, a, b, adm)
        rid = await new_run(a, p.ha)
        for _ in range(3000):
            r = await a.post(f"/v1/runs/{rid}/final-review", json={}, headers=p.ha)
            if r.status_code != 409:
                break
            await asyncio.sleep(0.01)
        assert (await share(p, rid)).status_code == 201
        figures = (await a.get(f"/v1/runs/{rid}/figures")).json()["figures"]
        basic = next(f for f in figures if f["kind"] == "as_is_to_be")
        for _ in range(3000):
            if (await a.get(f"/v1/runs/{rid}")).json()["status"] == "final_reviewed":
                break
            await asyncio.sleep(0.01)
        url = f"/v1/runs/{rid}/figures/{basic['id']}"
        r = await a.post(url, headers=p.ha, json={"action": "confirm"})
        assert r.status_code == 200, r.text
        before = {i["key"]: i for i in (await view_of(b, rid))["items"]}
        assert before["task_type"]["sentences"] == before["task_type"]["choices"] == []

        body = {"task_type": "basic", "utilization": ["software"], "proposer": PROPOSER}
        r = await a.post(f"/v1/runs/{rid}/finalize", headers=p.ha, json=body)
        assert r.status_code == 200, r.text
        text, view = _file_text(r.content), await view_of(b, rid)
    items = [i for i in view["items"] if i["key"] != "whole"]
    missing = [
        (i["key"], s["text"][:40])
        for i in items
        for s in i["sentences"]
        if _flat(s["text"]) not in text and i["key"] not in NOT_IN_THE_FILE
    ]
    assert missing == [], "공유 화면에만 있는 글입니다 — 보내지 말거나 까닭을 적습니다."
    assert sum(len(i["sentences"]) for i in items) > 10
    names = {i["key"]: i["choices"] for i in items if i["choices"]}
    assert names["task_type"] == ["기초연구"]
    # 전략과제 이름 "방향 > 과제" 는 양식의 두 칸(전략방향·전략과제)에 나뉘어 들어간다
    parts = [part for row in names.values() for name in row for part in name.split(" > ")]
    assert [x for x in parts if _flat(x) not in text] == []
    captions = [f["caption"].split(". ", 1)[1] for i in items for f in i["figures"]]
    assert captions and [c for c in captions if _flat(c) not in text] == []
    assert PROPOSER["name"] not in str(view) and PROPOSER["phone"] not in str(view)
