"""연구보고서 만들기 — 처음부터 끝까지 (ADR 0137). 가짜 AI·가짜 한글 파일, 지어낸 자료."""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import replace
from types import SimpleNamespace

import pytest

from rra.adapters.final_report.source_store import InMemorySourceStore
from rra.adapters.parsing.source_reader import SandboxSourceReader
from rra.application.usecases.read_sources import ReadSources
from rra.composition import build_api, load_settings
from rra.config_loader import feature_config
from rra.domain.models.final_report import FinalReport
from rra.domain.models.source_doc import SourceFile
from rra.domain.models.source_settings import SourceReaderSettings
from rra.domain.rules import report_layout
from tests.entrypoints.test_projects_api import (
    AUTH,
    TODAY,
    client_for,
    guest,
    make_settings,
    staff,
)
from tests.tools.sample_reports import content, write

OTHER = "E2E-0002"


def make_app(tmp_path, change: dict[str, str] | None = None):
    settings = make_settings(tmp_path, turn_on=("final_report",))
    path = tmp_path / "config" / "final_report.yaml"
    text = path.read_text(encoding="utf-8")
    for old, new in (change or {}).items():
        assert old in text
        text = text.replace(old, new, 1)
    path.write_text(text, encoding="utf-8")
    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path)


async def new_report(c, h, **body) -> tuple[str, dict]:
    r = await c.post("/v1/projects", json={"title": "지어낸 점검 연구"}, headers=h)
    assert r.status_code == 201, r.text
    pid = r.json()["project"]["id"]
    r = await c.post(f"/v1/final-reports?project_id={pid}", json=body, headers=h)
    assert r.status_code == 201, r.text
    return pid, r.json()["final_report"]


async def upload(c, h, doc_id: str, name: str, data: bytes):
    return await c.post(
        f"/v1/final-reports/{doc_id}/files", params={"name": name}, content=data, headers=h
    )


async def ready(c, h) -> str:
    """자료 둘을 올리고 목차를 확정한 보고서."""
    _, doc = await new_report(c, h)
    for name, fmt, which in (("가.hwpx", "hwpx", "a"), ("나.docx", "docx", "b")):
        r = await upload(c, h, doc["doc_id"], name, write(fmt, content.long(which)))
        assert r.status_code == 201, r.text
    base = f"/v1/final-reports/{doc['doc_id']}"
    r = await c.post(f"{base}/ai/outline", headers=h)
    assert r.status_code == 200, r.text
    out = r.json()["outline"]
    assert out["plan"]["by"] == "ai", out["plan"]["note"]
    r = await c.put(
        f"{base}/outline", json={"base_version": out["version"], "plan": out["plan"]}, headers=h
    )
    assert r.status_code == 200, r.text
    return doc["doc_id"]


async def finish(c, h, doc_id: str, path: str = "write") -> dict:
    base = f"/v1/final-reports/{doc_id}"
    r = await c.post(f"{base}/ai/{path}", headers=h)
    assert r.status_code == 202, r.text
    return await wait(c, h, doc_id)


async def wait(c, h, doc_id: str) -> dict:
    for _ in range(3000):
        job = (await c.get(f"/v1/final-reports/{doc_id}/progress", headers=h)).json()["job"]
        if job["status"] not in ("queued", "running", "stopping"):
            return job
        await asyncio.sleep(0.01)
    raise AssertionError("끝나지 않습니다")


async def view(c, h, doc_id: str) -> dict:
    r = await c.get(f"/v1/final-reports/{doc_id}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["final_report"]


def blocks(doc: dict) -> list[dict]:
    return [b for c in doc["report"]["chapters"] for s in c["sections"] for b in s["blocks"]]


async def same_as_the_screen(doc: dict, data: bytes) -> None:
    """내려받은 한글 파일을 보고서 읽기(ADR 0135)로 다시 읽어 화면의 글·표·그림·출처와 견준다."""
    cfg = feature_config(load_settings(), "source_reader", SourceReaderSettings)
    [found] = await ReadSources(SandboxSourceReader(cfg))([SourceFile(name="가.hwpx", data=data)])
    assert found.read is not None, found.message
    read = found.read.doc
    numbers = {n["id"]: n for n in doc["numbers"]}
    notes = {n["id"]: n["text"] for n in doc["notes"]}

    def flat(text: str) -> str:
        shown = re.sub(r"\{\{(?:표|그림):([^}]+)\}\}", lambda m: numbers[m[1]]["inline"], text)
        return "".join(shown.split())

    texts = [flat(b.marker + b.text) for b in read.blocks if b.text]
    whole = "\n".join(texts)
    assert "{{" not in whole and "src1" not in whole
    report = doc["report"]
    at = 0
    for block in blocks(doc):
        if block["kind"] == "paragraph" and block["text"]:
            want = flat(block["text"])
            if block["quote"]:
                want += flat(notes[block["id"]])  # 옮긴 글에는 화면과 같은 출처가 붙는다
            at = whole.index(want, at) + 1  # 차례도 같다
    for part in report["summary"].values():
        assert all(flat(p["text"]) in whole for p in part)
    for r in report["references"]:
        assert flat(f"{numbers[r['id']]['number']} {numbers[r['id']]['text']}") in whole
    for chapter in report["chapters"]:
        assert flat(numbers[chapter["id"]]["heading"]) in texts

    objects = [b for b in blocks(doc) if b["kind"] != "paragraph"]
    objects += [b for a in report["appendices"] for b in a["blocks"] if b["kind"] != "paragraph"]
    grids = [[flat(c.text) for c in b.table.cells] for b in read.blocks if b.kind == "table"]
    for b in objects:
        assert flat(numbers[b["id"]]["caption"]) in whole
        if b["kind"] == "table":
            assert [flat(c["text"]) for row in b["rows"] for c in row] in grids, b["title"]
    pictures = {b["image"] for b in objects if b["kind"] == "figure"}
    assert pictures and len(found.read.images) == len(pictures)


async def test_from_files_to_hwpx(app):
    async with client_for(app) as c:
        h = await staff(c)
        doc_id = await ready(c, h)
        base = f"/v1/final-reports/{doc_id}"
        job = await finish(c, h, doc_id)
        assert job["status"] == "done", job
        doc = await view(c, h, doc_id)
        chapters = doc["report"]["chapters"]
        assert job["done"] == [x["id"] for x in chapters]
        assert (chapters[0]["title"], chapters[-1]["title"]) == ("서론", "결론")
        assert {x["status"] for x in chapters} == {"written"}

        made = blocks(doc)
        texts = [b for b in made if b["kind"] == "paragraph"]
        assert len(texts) > 50 and all(b["refs"] for b in texts)
        assert "987" not in json.dumps(made, ensure_ascii=False)  # 지어낸 수는 들어가지 않는다
        assert any(m["kind"] == "sentence" and "987" in m["name"] for m in doc["missing"])
        # 표·그림은 원본 그대로, 한 번씩, 번호는 새로
        captions = {n["id"]: n["caption"] for n in doc["numbers"] if n.get("caption")}
        objects = [b["id"] for b in made if b["kind"] != "paragraph"]
        assert len(objects) == len(set(objects)) and set(objects) <= set(captions)
        assert not doc["broken"]
        assert doc["report"]["references"] and doc["notes"]
        for key in ("purpose", "content", "result"):
            assert doc["report"]["summary"][key], key

        # 자료마다 다른 숫자는 쓰지 않고 자리를 비운다
        waiting = [b for b in texts if b["needs"]]
        assert waiting and all(not b["text"] for b in waiting)
        sure = [n for n in doc["number_conflicts"] if n["sure"]]
        assert len(sure) == 2 and all(len(n["sides"]) == 2 for n in sure)
        version = doc["version"]
        r = await c.put(
            f"{base}/numbers/{sure[0]['id']}",
            json={"base_version": version, "value": "999건"},
            headers=h,
        )
        assert r.status_code == 422
        for n in sure:
            r = await c.put(
                f"{base}/numbers/{n['id']}",
                json={"base_version": version, "value": n["sides"][0]["value"]},
                headers=h,
            )
            version = r.json()["final_report"]["version"]
        job = await finish(c, h, doc_id, "numbers")
        assert job["status"] == "done"
        after = await view(c, h, doc_id)
        now = {b["id"]: b for b in blocks(after)}
        assert any(now[b["id"]]["text"] for b in waiting)
        untouched = [b for b in texts if not b["needs"]]
        assert all(now[b["id"]] == b for b in untouched)
        other = sure[0]["sides"][1]["value"]
        filled = [now[b["id"]]["text"] for b in waiting]
        assert not any(other in t for t in filled)

        assert not report_layout.duplicate_ids(FinalReport.model_validate(after["report"]))

        # 점검 — 그대로 옮긴 구절이 따옴표 밖에 없다
        found = (await c.post(f"{base}/check", headers=h)).json()
        assert found["paragraphs"] > 50 and not found["unsourced"]
        assert not found["copied"], found["copied"][:3]

        r = await c.get(f"{base}/hwpx", headers=h)
        assert r.status_code == 200
        await same_as_the_screen(await view(c, h, doc_id), r.content)
        told = (await c.get(f"{base}/hwpx/notices", headers=h)).json()["notices"]
        assert int(r.headers["x-rra-notices"]) == len(told) > 0


async def test_unreadable_file_is_refused_with_a_reason_and_the_rest_goes_on(app):
    async with client_for(app) as c:
        h = await staff(c)
        _, doc = await new_report(c, h)
        r = await upload(c, h, doc["doc_id"], "가.pdf", b"not a pdf")
        assert r.status_code == 422 and r.json()["detail"]
        good = write("hwpx", content.small())
        r = await upload(c, h, doc["doc_id"], "C:\\폴더\\나.hwpx", good)
        assert r.status_code == 201
        [source] = r.json()["final_report"]["sources"]
        assert source["name"] == "나.hwpx" and source["blocks"] and "sha" not in source
        r = await upload(c, h, doc["doc_id"], "다.hwpx", good)
        assert r.status_code == 422 and "이미" in r.json()["detail"]
        # 근거로 쓰지 않은 자료는 뺄 수 있다
        r = await c.delete(f"/v1/final-reports/{doc['doc_id']}/sources/{source['id']}", headers=h)
        assert r.status_code == 200 and r.json()["final_report"]["sources"] == []


async def test_originals_are_for_the_owner_only(app):
    async with client_for(app) as a, client_for(app) as b, client_for(app) as g:
        h = await staff(a)
        hb = await staff(b, OTHER)
        hg = await guest(g)
        doc_id = await ready(a, h)
        base = f"/v1/final-reports/{doc_id}"
        r = await a.get(f"{base}/sources/src1/blocks/b0003", headers=h)
        assert r.status_code == 200 and r.json()["block"]["text"]
        assert (await a.get(f"{base}/sources/src1/file", headers=h)).content[:2] == b"PK"
        for client, headers in ((b, hb), (a, AUTH), (g, hg)):
            client.cookies.clear() if headers is AUTH else None
            for path in ("sources/src1/blocks/b0003", "sources/src1/file"):
                r = await client.get(f"{base}/{path}", headers=headers)
                assert r.status_code in (403, 404), (path, r.status_code)
        r = await g.post("/v1/final-reports?project_id=p-000000000000", json={}, headers=hg)
        assert r.status_code == 403


async def test_shared_people_see_the_text_but_not_the_sources(app):
    async with client_for(app) as a, client_for(app) as b:
        h, hb = await staff(a), await staff(b, OTHER)
        doc_id = await ready(a, h)
        assert (await finish(a, h, doc_id))["status"] == "done"
        r = await a.post(
            "/v1/shares",
            json={"doc_id": doc_id, "staff_no": OTHER, "level": "view"},
            headers=h,
        )
        assert r.status_code in (200, 201), r.text
        r = await b.get(f"/v1/final-reports/{doc_id}", headers=hb)
        assert r.status_code == 200, r.text
        seen = r.json()["final_report"]
        assert seen["shared"] and not {"sources", "missing", "found", "number_conflicts"} & set(
            seen
        )
        assert "가.hwpx" not in r.text and "src1" not in r.text
        ids = [n["id"] for n in seen["numbers"]]
        assert {"table-1", "figure-1", "r1"} <= set(ids)
        assert all(ref["source"] == "" for x in blocks(seen) for ref in x["refs"])
        assert seen["notes"]
        base = f"/v1/final-reports/{doc_id}"
        for path in ("outline", "progress", "sources/src1/file", "sources/src1/blocks/b0003",
                     "hwpx/notices"):  # fmt: skip
            assert (await b.get(f"{base}/{path}", headers=hb)).status_code == 404, path
        assert (await b.get(f"{base}/hwpx", headers=hb)).status_code == 200
        r = await b.post(f"{base}/ai/write", headers=hb)
        assert r.status_code == 404
        r = await b.get(f"/v1/shares/docs/{doc_id}", headers=hb)
        items = r.json()["items"]
        assert any("제 2 장" in i["group"] for i in items), items[:4]
        assert "{{" not in r.text


async def test_common_document_route_keeps_the_rules(app):
    async with client_for(app) as c:
        h = await staff(c)
        pid, _ = await new_report(c, h)
        r = await c.post(
            f"/v1/projects/{pid}/docs", json={"kind": "final_report", "content": {}}, headers=h
        )
        assert r.status_code == 422
        doc_id = await ready(c, h)
        await finish(c, h, doc_id)
        doc = await view(c, h, doc_id)
        report = doc["report"]
        first = blocks(doc)[0]
        forged = {"source": "src1", "block": "b0001"}
        section = report["chapters"][0]["sections"][0]
        section["blocks"].append({"kind": "paragraph", "id": "mine-1", "text": "내가 쓴 글",
                                  "refs": [forged], "origin": "ai"})  # fmt: skip
        section["blocks"][0] = {**first, "text": "고친 글", "refs": [forged]}
        r = await c.put(
            f"/v1/docs/{doc_id}",
            json={"base_version": doc["version"], "content": report},
            headers=h,
        )
        assert r.status_code == 200, r.text
        now = {b["id"]: b for b in blocks(await view(c, h, doc_id))}
        assert now["mine-1"]["refs"] == [] and now["mine-1"]["origin"] == "user"
        assert now[first["id"]]["refs"] == first["refs"] and now[first["id"]]["origin"] == "user"
        r = await c.put(
            f"/v1/final-reports/{doc_id}",
            json={"base_version": doc["version"], "content": report},
            headers=h,
        )
        assert r.status_code == 409


async def test_switched_off_means_not_found(tmp_path):
    app = build_api(make_settings(tmp_path), sse_poll_sec=0.01, today=lambda: TODAY)
    async with client_for(app) as c:
        h = await staff(c)
        assert (await c.get("/healthz")).json()["features"]["final_report"] is False
        r = await c.post("/v1/final-reports?project_id=p-000000000000", json={}, headers=h)
        assert r.status_code == 404


async def test_values_found_in_the_files_go_in_only_when_chosen(app):
    report = replace(
        content.small(),
        items=(
            content.P("연구기간 : 지어낸 한 해"),
            content.P("연구책임자 : 홍길동"),
            *content.small().items,
        ),
    )
    async with client_for(app) as c:
        h = await staff(c)
        _, doc = await new_report(c, h)
        r = await upload(c, h, doc["doc_id"], "가.hwpx", write("hwpx", report))
        doc = r.json()["final_report"]
        found = {f["key"]: f for f in doc["found"]}
        assert found["period"]["value"] == "지어낸 한 해" and "홍길동" in str(found)
        assert doc["report"]["front"]["period"] == "" and not doc["report"]["front"]["researchers"]
        body = {"base_version": doc["version"], "accept": [found["period"]["id"]]}
        r = await c.post(f"/v1/final-reports/{doc['doc_id']}/found", json=body, headers=h)
        front = r.json()["final_report"]["report"]["front"]
        assert front["period"] == "지어낸 한 해" and not front["researchers"]


async def test_a_file_over_the_limit_is_refused_before_it_is_read(tmp_path):
    app = make_app(tmp_path, {"max_file_bytes: 62914560": "max_file_bytes: 2097152"})
    async with client_for(app) as c:
        h = await staff(c)
        _, doc = await new_report(c, h)
        # 다른 경로의 상한(64 KB)보다 크고 이 경로의 상한보다 작은 파일은 들어온다
        r = await upload(c, h, doc["doc_id"], "가.pdf", b"x" * 1_500_000)
        assert r.status_code == 422
        r = await upload(c, h, doc["doc_id"], "가.pdf", b"x" * 2_300_000)
        assert r.status_code == 413 and "2 MB" in r.json()["detail"]


def test_reports_being_written_are_counted_before_a_restart(tmp_path, monkeypatch, capsys):
    """배포 전 확인(`rra runs active`)이 뒤에서 쓰는 연구보고서도 센다."""
    from rra.adapters.final_report.source_store import FileSourceStore
    from rra.entrypoints import cli
    from rra.settings import Settings

    settings = Settings(
        _env_file=None, runs_dir=tmp_path / "runs", db_path=tmp_path / "x.sqlite", fake_llm=True
    )

    def folder(user, doc_id):
        path = settings.runs_dir / user / "_docs" / doc_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def count() -> tuple[int, int]:
        assert cli.main(["runs", "active", "--json"]) == cli.EXIT_OK
        out = json.loads(capsys.readouterr().out)
        return out["count"], out["final_reports"]

    monkeypatch.setattr("rra.composition.load_settings", lambda: settings)
    # 제안서 쪽은 test_cli.py 가 본다 — 진짜로 조립하면 임베딩 패키지가 있어야 한다(CI 에는 없다)
    runs = SimpleNamespace(list_all_runs=lambda limit=50: [])
    monkeypatch.setattr("rra.composition.build_run_manager", lambda *a, **k: runs)
    claim = FileSourceStore(folder).claim("staff-1", "d-000000000001")
    assert count() == (1, 1)
    claim.release()
    assert count() == (0, 0)


def test_a_runs_folder_inside_the_data_folder_is_found(tmp_path):
    """`runs_dir` 가 data/ 아래면 제안서와 같이 데이터 폴더로 옮겨 찾는다."""
    from rra.adapters.final_report.source_store import FileSourceStore
    from rra.composition import active_report_jobs
    from rra.settings import Settings

    settings = Settings(_env_file=None, data_dir=tmp_path / "store", runs_dir="data/runs")
    root = tmp_path / "store" / "runs" / "staff-1" / "_docs" / "d-000000000001"
    root.mkdir(parents=True)
    claim = FileSourceStore(lambda user, doc_id: root).claim("staff-1", "d-000000000001")
    assert active_report_jobs(settings) == 1
    claim.release()


async def test_about_is_for_everyone_who_logged_in(app):
    async with client_for(app) as a, client_for(app) as g:
        url = "/v1/final-reports/about"
        assert (await a.get(url)).status_code == 401
        for client, headers in ((a, await staff(a)), (g, await guest(g))):
            r = await client.get(url, headers=headers)
            assert r.status_code == 200, r.text
            assert set(r.json()) == {"about", "formats", "limits"}
            assert "별지 제6호" in r.json()["about"]
            assert r.json()["formats"] == ["hwpx", "hwp", "pdf", "docx"]
            assert set(r.json()["limits"]) == {"max_sources", "max_file_bytes", "max_total_bytes"}


async def test_the_counts_come_from_the_server(app):
    async with client_for(app) as c:
        h = await staff(c)
        doc_id = await ready(c, h)
        base = f"/v1/final-reports/{doc_id}"
        units = (await c.get(f"{base}/outline", headers=h)).json()["outline"]["units"]
        carried = [o for u in units for o in u["objects"]]
        assert carried and len(carried) == len(set(carried))
        started = (await c.post(f"{base}/ai/write", headers=h)).json()["job"]
        assert started["progress"]["total"] == len(started["chapters"])
        seen, job = [], started
        while job["status"] in ("queued", "running"):
            seen.append(job["progress"]["percent"])
            await asyncio.sleep(0.005)
            job = (await c.get(f"{base}/progress", headers=h)).json()["job"]
        assert seen == sorted(seen) and max(seen) < 100 and job["progress"]["percent"] == 100

        doc = await view(c, h, doc_id)
        assert set(doc["labels"]) == {"front", "summary", "bibliographic"}
        assert {"researchers", "advisors", "participation"} <= set(doc["labels"]["front"])
        numbers = {n["id"]: n for n in doc["numbers"]}
        lines = [numbers[r["id"]] for r in doc["report"]["references"]]
        assert lines and all(n["number"] and n["text"] for n in lines)
        assert doc["checks_pending"] == 0 and doc["displaced"] == []

        # 고른 숫자는 다시 쓴 뒤에 들어간 것으로 센다
        assert doc["numbers_pending"] == 0
        assert not any(n["applied"] for n in doc["number_conflicts"])
        for n in [n for n in doc["number_conflicts"] if n["sure"]]:
            body = {"base_version": doc["version"], "value": n["sides"][0]["value"]}
            r = await c.put(f"{base}/numbers/{n['id']}", json=body, headers=h)
            doc = r.json()["final_report"]
        assert doc["numbers_pending"] > 0
        await finish(c, h, doc_id, "numbers")
        doc = await view(c, h, doc_id)
        found = (await c.post(f"{base}/check", headers=h)).json()
        assert found["unsourced_count"] == len(found["unsourced"])
        assert found["copied_count"] == len(found["copied"])


async def test_the_next_job_is_taken_as_soon_as_done_is_seen(app, monkeypatch):
    """`done` 이 적힌 바로 그 차례에 다음 작업을 넣어도 "쓰고 있습니다"가 아니다."""
    told, save = asyncio.Event(), InMemorySourceStore.save_job

    def telling(self, user, doc_id, job):
        save(self, user, doc_id, job)
        if job.status == "done":
            told.set()

    monkeypatch.setattr(InMemorySourceStore, "save_job", telling)
    async with client_for(app) as c:
        h = await staff(c)
        doc_id = await ready(c, h)
        base = f"/v1/final-reports/{doc_id}"
        assert (await c.post(f"{base}/ai/write", headers=h)).status_code == 202
        await told.wait()
        assert (await c.get(f"{base}/progress", headers=h)).json()["job"]["status"] == "done"
        doc = await view(c, h, doc_id)
        one = next(n for n in doc["number_conflicts"] if n["sure"])
        body = {"base_version": doc["version"], "value": one["sides"][0]["value"]}
        r = await c.put(f"{base}/numbers/{one['id']}", json=body, headers=h)
        assert r.json()["final_report"]["numbers_pending"] > 0
        assert (await finish(c, h, doc_id, "numbers"))["status"] == "done"


async def test_places_the_chosen_number_did_not_reach_are_listed(app):
    """고른 숫자로 바뀌지 않은 문장은 그 숫자의 항목에 자리로 남는다 — 요약문도. 확인하면 빠진다."""
    async with client_for(app) as c:
        h = await staff(c)
        doc_id = await ready(c, h)
        base = f"/v1/final-reports/{doc_id}"
        await finish(c, h, doc_id)
        doc = await view(c, h, doc_id)
        assert all(n["left"] == [] for n in doc["number_conflicts"])
        one = next(n for n in doc["number_conflicts"] if n["sure"])
        lost, won = (s["value"] for s in one["sides"][:2])
        said = f"{one['item'].split(' — ')[-1]}는 {lost}이다."
        report = doc["report"]
        chapter = report["chapters"][1]
        section = chapter["sections"][0]

        def mine(name: str) -> dict:
            text = f"{said} 비가 왔다."
            return {"kind": "paragraph", "id": name, "text": text, "origin": "user"}

        section["blocks"].append(mine("mine1"))
        report["summary"]["result"].append(mine("mine2"))

        async def put(path: str, **body) -> dict:
            body["base_version"] = doc["version"]
            r = await c.put(f"{base}{path}", json=body, headers=h)
            assert r.status_code == 200, r.text
            return r.json()["final_report"]

        def item() -> dict:
            return next(n for n in doc["number_conflicts"] if n["id"] == one["id"])

        doc = await put("", content=report)
        doc = await put(f"/numbers/{one['id']}", value=won)
        await finish(c, h, doc_id, "numbers")
        doc = await view(c, h, doc_id)
        heads = {n["id"]: n["heading"] for n in doc["numbers"] if n.get("heading")}
        places = {p["paragraph"]: p for p in item()["left"]}
        same = {"sentence": said, "chosen": won, "value": lost}
        assert places["mine1"] == {
            "chapter": heads[chapter["id"]], "section": heads[section["id"]],
            "paragraph": "mine1", **same,
        }  # fmt: skip
        assert places["mine2"] == {
            "chapter": "요약문", "section": doc["labels"]["summary"]["result"],
            "paragraph": "mine2", **same,
        }  # fmt: skip
        assert item()["applied"] is False

        # 확인하고 표시를 지운 문장은 빠지고, 다른 저장에도 되살아나지 않는다
        for _ in range(2):
            report = doc["report"]
            for p in [*blocks(doc), *report["summary"]["result"]]:
                if p["id"] in ("mine1", "mine2"):
                    p["checks"] = []
            report["front"]["title"] += "."
            doc = await put("", content=report)
            assert not {"mine1", "mine2"} & {p["paragraph"] for p in item()["left"]}
        assert item()["applied"] is (item()["left"] == [] and doc["numbers_pending"] == 0)


async def test_a_table_and_a_title_with_the_other_number_are_told(app):
    """표는 고치지 않는다. 그 아래의 안내는 저장하지 않지만 한글 파일에는 나간다."""
    async with client_for(app) as c, client_for(app) as b:
        h, hb = await staff(c), await staff(b, OTHER)
        doc_id = await ready(c, h)
        base = f"/v1/final-reports/{doc_id}"
        await finish(c, h, doc_id)
        doc = await view(c, h, doc_id)
        one = next(n for n in doc["number_conflicts"] if n["sure"])
        lost, won = (s["value"] for s in one["sides"][:2])
        item = one["item"].split(" — ")[-1]

        async def choose(value: str | None) -> dict:
            body = {"base_version": doc["version"], "value": value}
            r = await c.put(f"{base}/numbers/{one['id']}", json=body, headers=h)
            assert r.status_code == 200, r.text
            return r.json()["final_report"]

        report = doc["report"]
        section = report["chapters"][1]["sections"][0]
        section["title"] = f"{item} {lost}"
        rows = [[{"text": "구분"}, {"text": "값"}], [{"text": item}, {"text": lost}]]
        section["blocks"].append({"kind": "table", "id": "mine-t", "title": "모음", "rows": rows})
        body = {"base_version": doc["version"], "content": report}
        r = await c.put(base, json=body, headers=h)
        doc = r.json()["final_report"]
        assert doc["object_notices"] == [] and doc["title_notices"] == []

        doc = await choose(won)
        [line] = [n["text"] for n in doc["object_notices"] if n["id"] == "mine-t"]
        assert lost in line and won in line and "고른 숫자와 다릅니다" in line
        assert {"id": section["id"], "value": lost, "chosen": won} in doc["title_notices"]
        assert "고른 숫자와 다릅니다" not in json.dumps(doc["report"], ensure_ascii=False)

        async def in_file() -> bool:
            cfg = feature_config(load_settings(), "source_reader", SourceReaderSettings)
            data = (await c.get(f"{base}/hwpx", headers=h)).content
            read = ReadSources(SandboxSourceReader(cfg))
            [found] = await read([SourceFile(name="가.hwpx", data=data)])
            text = " ".join(b.text for b in found.read.doc.blocks)
            text += " ".join(a.text for a in found.read.doc.asides)
            return "".join(line.split()) in "".join(text.split())

        assert await in_file()
        told = (await c.get(f"{base}/hwpx/notices", headers=h)).json()["notices"]
        said = " ".join(n["message"] for n in told)
        assert "숫자가 든 표·그림이" in said and "숫자가 든 제목이" in said

        # 공유받은 사람에게는 이 칸도, 사람이 지운 표시의 기록도 나가지 않는다
        body = {"doc_id": doc_id, "staff_no": OTHER, "level": "view"}
        assert (await c.post("/v1/shares", json=body, headers=h)).status_code in (200, 201)
        seen = (await b.get(base, headers=hb)).json()["final_report"]
        assert not {"object_notices", "title_notices", "dismissed", "others"} & set(seen)

        doc = await choose(lost)
        assert not [n for n in doc["object_notices"] if n["id"] == "mine-t"]
        assert not await in_file()


async def test_earlier_versions_over_http(app):
    async with client_for(app) as a, client_for(app) as b:
        h, hb = await staff(a), await staff(b, OTHER)
        doc_id = await ready(a, h)
        base = f"/v1/final-reports/{doc_id}"
        before = await view(a, h, doc_id)
        await finish(a, h, doc_id)
        found = (await a.get(f"{base}/versions", headers=h)).json()["versions"]
        now = await view(a, h, doc_id)
        listed = [v["version"] for v in found]  # 쓰는 동안의 중간 판은 남기지 않는다
        assert listed == [now["version"], *range(before["version"], 0, -1)]
        assert all(v["saved_at"] and v["label"] for v in found)
        body = {"base_version": now["version"], "version": before["version"]}
        r = await a.post(f"{base}/restore", json=body, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["final_report"]["report"] == before["report"]
        assert (await a.post(f"{base}/restore", json=body, headers=h)).status_code == 409
        assert (await b.get(f"{base}/versions", headers=hb)).status_code == 404
        assert (await b.post(f"{base}/restore", json=body, headers=hb)).status_code == 404


async def test_the_admin_sees_what_a_receiver_sees_and_changes_nothing(app):
    async with client_for(app) as a, client_for(app) as adm:
        h = await staff(a)
        doc_id = await ready(a, h)
        await finish(a, h, doc_id)
        base = f"/v1/final-reports/{doc_id}"
        mine = await view(a, h, doc_id)
        r = await adm.get(base, headers=AUTH)
        seen = r.json()["final_report"]
        assert (seen["shared"], seen["editable"]) == (False, False)
        assert not {"sources", "missing", "found", "number_conflicts", "displaced"} & set(seen)
        old = await adm.get(f"/v1/docs/{doc_id}", params={"version": 1}, headers=AUTH)
        common = await adm.get(f"/v1/docs/{doc_id}", headers=AUTH)
        for text in (r.text, old.text, common.text):
            assert "가.hwpx" not in text and "src1" not in text
        body = {"base_version": mine["version"], "content": mine["report"]}
        for method, path, data in (
            ("PUT", base, body),
            ("PUT", f"/v1/docs/{doc_id}", body),
            ("GET", f"{base}/outline", None),
            ("GET", f"{base}/progress", None),
            ("GET", f"{base}/versions", None),
            ("GET", f"{base}/hwpx/notices", None),
            ("POST", f"{base}/check", None),
            ("POST", f"{base}/ai/write", {}),
            ("POST", f"{base}/restore", {"base_version": 1, "version": 1}),
            ("DELETE", f"{base}/displaced/d1", None),
        ):
            r = await adm.request(method, path, json=data, headers=AUTH)
            assert r.status_code == 404, (method, path, r.status_code)
        assert (await view(a, h, doc_id))["version"] == mine["version"]


async def test_a_picture_opens_only_while_it_is_in_the_report(app):
    async with client_for(app) as c:
        h = await staff(c)
        doc_id = await ready(c, h)
        await finish(c, h, doc_id)
        doc = await view(c, h, doc_id)
        [sha, *_] = [b["image"] for b in blocks(doc) if b["kind"] == "figure"]
        url = f"/v1/final-reports/{doc_id}/images/{sha}"
        assert (await c.get(url, headers=h)).status_code == 200
        for chapter in doc["report"]["chapters"]:
            for s in chapter["sections"]:
                s["blocks"] = [b for b in s["blocks"] if b.get("image") != sha]
        body = {"base_version": doc["version"], "content": doc["report"]}
        r = await c.put(f"/v1/final-reports/{doc_id}", json=body, headers=h)
        assert r.status_code == 200, r.text
        assert (await c.get(url, headers=h)).status_code == 404
