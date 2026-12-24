"""별첨 틀의 전체 흐름 (ADR 0116) — 가짜 모드, 시험 안의 가짜 원천으로 끝까지.

제안서 만들기 → 최종 검토 → 최종 마무리 → 내려받은 HWPX 를 다시 열어 별첨 표를 확인한다. 생성
모드와 양식 채움 모드(시험용 양식), 그림·사진이 함께 있는 제안서. 원천은 조립 확장이 거는 길 그대로
(`parts.runs.add_appendix_source`) — 이 시험이 임시 폴더에 만든 패키지다(저장소에 가짜 기능을 남기지
않는다). 별첨 내용은 지어낸 것이고, 이 틀은 별첨이 무엇에 관한 표인지 모른다.
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import shutil
import sys
import textwrap
import zipfile
from pathlib import Path

import httpx
import pytest
from defusedxml import ElementTree as ET
from pydantic import SecretStr

from rra.adapters.rendering.hwpx import verify_hwpx
from rra.adapters.rendering.hwpx_appendix import is_appendix_table_id
from rra.adapters.sources.alio.extract.hwpx import section_lines
from rra.settings import Settings
from tests.entrypoints.test_api import AUTH, TOKEN
from tests.entrypoints.test_photos_api import UPLOAD, stripes
from tests.entrypoints.test_projects_api import staff

ROOT = Path(__file__).parents[2]
FORM_LIKE = ROOT / "tests" / "fixtures" / "hwpx" / "proposal_form_like.hwpx"
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
NS = {"hp": HP}
IDEA = {
    "current_state": "궤도 틀림이 반복 발생함",
    "root_cause": "다짐 효과가 오래 가지 않음",
    "limitation": "주기적 보수로는 진행 속도를 반영하지 못함",
    "goal": "검측 이력 기반 보수 우선순위 산정",
    "acknowledged": True,
}
FINALIZE = {"task_type": "applied", "utilization": ["software"]}

# 조립 확장 — 기능이 하는 것과 같은 길로 원천을 건다. 원천의 동작은 설정 폴더의 파일로 바꾼다
COMPOSE = """
from rra.domain.models.appendix import Appendix, Column, Heading, Note, Table

NEEDS_PROJECTS = False


class FakeSource:
    def __init__(self, parts):
        self.flag = parts.settings.config_dir / "fake_appendix_mode.txt"

    async def appendices(self, user, run_id):
        mode = self.flag.read_text(encoding="utf-8").strip() if self.flag.exists() else "ok"
        if mode == "none":
            return []
        if mode == "boom":
            raise RuntimeError("원천이 깨졌다")
        table = Table(
            caption="(단위 : 천원)",
            columns=[
                Column(title="구분", width_mm=30),
                Column(title="금액", align="right"),
                Column(title="비고"),
            ],
            rows=[["묶음 가", "1,200", "지어낸 값"], ["묶음 나", "300", ""], ["합계", "1,500", ""]],
        )
        blocks = [Heading(text="가. 총괄표"), table, Note(text="※ 시험용으로 지어낸 표입니다.")]
        return [Appendix(title="가짜 산출내역(안)", blocks=blocks)]


def build(parts):
    source = FakeSource(parts)
    parts.runs.add_appendix_source("fakeappendix", source, label="가짜 산출내역(안)")
    return source
"""


@pytest.fixture
def packages(tmp_path, monkeypatch):
    base = tmp_path / "ext_src"
    names = {"compose": "rra_test_appendix_compose", "routes": "rra_test_appendix_routes"}
    for kind, package in names.items():
        folder = base / package
        folder.mkdir(parents=True)
        (folder / "__init__.py").write_text("", encoding="utf-8")
        if kind == "compose":
            (folder / "fakeappendix.py").write_text(textwrap.dedent(COMPOSE), encoding="utf-8")
    monkeypatch.syspath_prepend(str(base))
    yield names
    for name in [m for m in sys.modules if m.split(".")[0] in names.values()]:
        del sys.modules[name]


def build(tmp_path, *, template: bool, packages: dict[str, str] | None):
    from rra.composition import build_api

    config = tmp_path / "config"
    shutil.copytree(ROOT / "config", config, ignore=shutil.ignore_patterns("proposal_korail.hwpx"))
    if template:  # 양식 채움 모드 — 시험용 양식
        shutil.copyfile(FORM_LIKE, config / "templates" / "proposal_korail.hwpx")
    pipeline = config / "pipeline.yaml"  # 재순위 모델 폴더가 있는 기계에서도 모델 없이 돈다
    pipeline.write_text(pipeline.read_text().replace("reranker: true", "reranker: false"))
    settings = Settings(
        _env_file=None,
        fake_llm=True,
        api_token=SecretStr(TOKEN),
        config_dir=config,
        runs_dir=tmp_path / "runs",
        db_path=tmp_path / "never.sqlite",
        data_dir=tmp_path / "data",
        static_dir=tmp_path / "no-dist",
    )
    ext = (
        {"compose_ext_package": packages["compose"], "route_ext_package": packages["routes"]}
        if packages
        else {}
    )
    return build_api(settings, sse_poll_sec=0.01, **ext), config


def client_of(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def _wait(c, rid, want, headers=AUTH):
    status = None
    for _ in range(3000):
        status = (await c.get(f"/v1/runs/{rid}", headers=headers)).json()["status"]
        if status in want:
            return status
        await asyncio.sleep(0.01)
    return status


async def to_final_reviewed(c, *, photos: bool = False, headers=AUTH) -> str:
    body = dict(IDEA)
    if photos:
        ids = []
        for _ in range(2):
            r = await c.post("/v1/photos", content=stripes(), headers=UPLOAD)
            assert r.status_code == 201, r.text
            ids.append(r.json()["photo"]["id"])
        body["photos"] = [
            {"id": "pgside01", "caption": "지어낸 현황", "photos": [{"id": i} for i in ids]}
        ]
    r = await c.post("/v1/runs", json=body, headers=headers)
    assert r.status_code == 202, r.text
    rid = r.json()["run_id"]
    assert await _wait(c, rid, ("drafted",), headers) == "drafted"
    for _ in range(3000):  # 그림 준비가 끝나야 최종 검토로 넘어간다
        r = await c.post(f"/v1/runs/{rid}/final-review", json={}, headers=headers)
        if r.status_code != 409:
            break
        await asyncio.sleep(0.01)
    assert r.status_code == 202, r.text
    assert await _wait(c, rid, ("final_reviewed",), headers) == "final_reviewed"
    return rid


def section(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return zf.read("Contents/section0.xml").decode("utf-8")


def appendix_tables(xml: str):
    root = ET.fromstring(xml)
    return [t for t in root.iter(f"{{{HP}}}tbl") if is_appendix_table_id(t.get("id"))]


def cell_texts(tbl) -> list[list[str]]:
    return [
        ["".join(tc.itertext()) for tc in tr.findall("hp:tc", NS)]
        for tr in tbl.findall("hp:tr", NS)
    ]


# ── 가짜 원천으로 끝까지 ───────────────────────────────────
@pytest.mark.parametrize("template", [False, True], ids=["generate", "template"])
async def test_fake_source_appendix_ends_up_in_the_downloaded_hwpx(tmp_path, packages, template):
    app, _config = build(tmp_path, template=template, packages=packages)
    assert app.state.api_context.features.get("fakeappendix") is True
    async with client_of(app) as c:
        rid = await to_final_reviewed(c, photos=True)
        # 제출 전 점검 — 붙을 별첨의 제목
        pre = (await c.get(f"/v1/runs/{rid}/render-check", headers=AUTH)).json()
        assert pre["appendices"] == ["가짜 산출내역(안)"] and pre["appendix_failed"] == []
        r = await c.post(f"/v1/runs/{rid}/finalize", json=FINALIZE, headers=AUTH)
        assert r.status_code == 200, r.text
        assert (await c.get(f"/v1/runs/{rid}", headers=AUTH)).json()["status"] == "finalized"
        check = json.loads(r.headers["x-rra-check"])
        assert check["appendices"] == ["가짜 산출내역(안)"] and check["appendix_failed"] == []
        assert not any("별첨" in n for n in check["notes"])
        r.headers["x-rra-check"].encode("ascii")  # 응답 머리는 ASCII 로만

        data = r.content
        verify_hwpx(data)
        xml = section(data)
        (tbl,) = appendix_tables(xml)
        assert cell_texts(tbl) == [
            ["구분", "금액", "비고"],
            ["묶음 가", "1,200", "지어낸 값"],
            ["묶음 나", "300", ""],
            ["합계", "1,500", ""],
        ]
        assert (tbl.get("repeatHeader"), tbl.get("pageBreak")) == ("1", "CELL")
        title = re.search(r'<hp:p [^>]*pageBreak="1"[^>]*>.*?</hp:p>', xml, re.S).group(0)
        assert "별첨  가짜 산출내역(안)" in title
        # 본문·그림·사진 뒤에 온다. 그림·사진은 그대로 들어 있다
        at = xml.index("별첨  가짜 산출내역(안)")
        assert xml.rindex("<hp:pic") < at and "<hp:pic" not in xml[at:]
        assert xml.index("사진 1. 지어낸 현황") < at
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            assert len([n for n in zf.namelist() if n.startswith("BinData/")]) >= 3
        lines = section_lines(xml.encode("utf-8"))
        assert lines.index("별첨  가짜 산출내역(안)") > lines.index(
            next(ln for ln in lines if ln.startswith("사진 1."))
        )
        tail = lines[lines.index("별첨  가짜 산출내역(안)") :]
        assert tail[:3] == ["별첨  가짜 산출내역(안)", "가. 총괄표", "(단위 : 천원)"]
        assert tail[-1] == "※ 시험용으로 지어낸 표입니다."  # 별첨 뒤에는 아무것도 없다

        # 다시 내려받기(마무리된 것을 다시 마무리)도 같은 별첨
        again = await c.post(f"/v1/runs/{rid}/finalize", json=FINALIZE, headers=AUTH)
        assert again.status_code == 200
        assert cell_texts(appendix_tables(section(again.content))[0]) == cell_texts(tbl)


async def test_without_a_source_the_download_is_the_same_as_before(tmp_path, packages):
    """원천이 빈 목록을 내면 별첨이 없는 조립(원천 자체가 없음)과 같은 파일이 나간다."""
    app, config = build(tmp_path / "with", template=True, packages=packages)
    (config / "fake_appendix_mode.txt").write_text("none", encoding="utf-8")
    plain_app, _ = build(tmp_path / "plain", template=True, packages=None)
    outs = []
    for one in (app, plain_app):
        async with client_of(one) as c:
            rid = await to_final_reviewed(c)
            r = await c.post(
                f"/v1/runs/{rid}/finalize",
                json={**FINALIZE, "proposed_on": "2026-12-24"},
                headers=AUTH,
            )
            assert r.status_code == 200, r.text
            check = json.loads(r.headers["x-rra-check"])
            assert "appendices" not in check and "appendix_failed" not in check
            pre = (await c.get(f"/v1/runs/{rid}/render-check", headers=AUTH)).json()
            assert "appendices" not in pre
            outs.append(r.content)
    with_source, plain = (section(x) for x in outs)
    assert "별첨  " not in with_source and not appendix_tables(with_source)
    # 그림 파일 이름·단락 id 는 실행마다 다르다 — 그것만 가리고 견준다
    norm = lambda s: re.sub(r'(?:id|binaryItemIDRef|instid)="[^"]*"', "", s)  # noqa: E731
    assert norm(with_source) == norm(plain)


async def test_broken_source_still_finalizes_and_says_so(tmp_path, packages):
    app, config = build(tmp_path, template=False, packages=packages)
    (config / "fake_appendix_mode.txt").write_text("boom", encoding="utf-8")
    async with client_of(app) as c:
        rid = await to_final_reviewed(c)
        pre = (await c.get(f"/v1/runs/{rid}/render-check", headers=AUTH)).json()
        assert pre["appendix_failed"] == ["가짜 산출내역(안)"]
        r = await c.post(f"/v1/runs/{rid}/finalize", json=FINALIZE, headers=AUTH)
        assert r.status_code == 200, r.text  # 마무리는 된다
        assert r.headers["x-rra-status"] == "finalized"
        check = json.loads(r.headers["x-rra-check"])
        assert check["appendices"] == [] and check["appendix_failed"] == ["가짜 산출내역(안)"]
        assert check["notes"][0].startswith("별첨 '가짜 산출내역(안)'을(를) 붙이지 못했습니다")
        assert "원천이 깨졌다" not in r.headers["x-rra-check"]
        assert "RuntimeError" not in r.headers["x-rra-check"]
        verify_hwpx(r.content)
        assert not appendix_tables(section(r.content)) and "별첨  " not in section(r.content)


async def test_attach_failure_still_finalizes_and_says_so(tmp_path, packages, monkeypatch):
    from rra.adapters.rendering import hwpx_appendix
    from rra.application.ports.renderer import RenderRejected

    def refuse(self, data, appendices):
        raise RenderRejected("붙일 수 없음")

    app, _config = build(tmp_path, template=True, packages=packages)
    monkeypatch.setattr(hwpx_appendix.HwpxAppendix, "attach", refuse)
    async with client_of(app) as c:
        rid = await to_final_reviewed(c)
        r = await c.post(f"/v1/runs/{rid}/finalize", json=FINALIZE, headers=AUTH)
        assert r.status_code == 200, r.text
        check = json.loads(r.headers["x-rra-check"])
        assert check["appendix_failed"] == ["가짜 산출내역(안)"] and check["appendices"] == []
        assert not appendix_tables(section(r.content))


async def test_other_users_cannot_reach_the_appendix_through_finalize(tmp_path, packages):
    app, _config = build(tmp_path, template=False, packages=packages)
    source = app.state.api_context.services["fakeappendix"]
    asked: list[tuple[str, str]] = []
    original = source.appendices

    async def spy(user, run_id):
        asked.append((user, run_id))
        return await original(user, run_id)

    source.appendices = spy
    async with client_of(app) as mine, client_of(app) as theirs:
        me = await staff(mine, "E2E-0001")
        rid = await to_final_reviewed(mine, headers=me)
        other = await staff(theirs, "E2E-0002")
        got = await theirs.post(f"/v1/runs/{rid}/finalize", json=FINALIZE, headers=other)
        assert got.status_code == 404
        assert (await theirs.get(f"/v1/runs/{rid}/render-check")).status_code == 404
        assert asked == []  # 남의 제안서로는 원천을 묻지도 않는다
        ok = await mine.post(f"/v1/runs/{rid}/finalize", json=FINALIZE, headers=me)
        assert ok.status_code == 200 and len(asked) == 1 and asked[0][1] == rid
        assert json.loads(ok.headers["x-rra-check"])["appendices"] == ["가짜 산출내역(안)"]
