"""되돌리기 안전 (ADR 0108) — 직전 버전으로 되돌려도 확인 절차·저장 규칙이 풀리지 않는다.

"옛 코드"를 흉내 내는 법: **같은 자료 폴더**(실제 파일 저장소)로 앱을 한 번 더 조립하되, 아는 규칙
목록에서 그 표식을 빼거나(`forget`) 그 기능을 끈다(`off`). 그 규칙을 모르는 코드에서는 그 표식이
걸린 문서가 잠겨야 한다 — 읽기·고치기·버전·모든 내려받기가 409 이고, 과제 폴더에는 "잠김"으로
보이고, 지울 수는 있고, 파일은 한 글자도 바뀌지 않는다.

**새 기능이 문서에 새 확인 절차·저장 규칙을 걸었으면 `CASES` 에 한 줄을 더한다**:

    Case("plans_budget", make_plan_with_budget, forget=("plans.budget_check",), feature="plans")

`make_*` 는 지금 코드로 그 문서를 만들어 `Made`(문서 id·과제 id·응답에 새면 안 되는 본문 조각·
기능 경로)를 돌려주는 함수다. 나머지(잠금·목록·지우기·파일 해시·다시 올렸을 때 그대로 열림)는
`test_marked_docs_lock_under_code_that_forgot_the_rule` 이 본다.

자료는 모두 지어낸 것이다. 실제 포트·외부 호출 없음(가짜 모드 + tmp_path 파일 저장소).
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
import yaml

from rra import composition
from rra.adapters.fake.auth import FAKE_STAFF
from rra.adapters.runs import FileRunStore
from rra.application.usecases import promo as promo_usecase
from rra.domain.rules import doc_lock
from rra.entrypoints.api.ext import promo as promo_routes
from rra.settings import Settings
from tests.entrypoints.test_projects_api import (
    AUTH,
    TODAY,
    client_for,
    guest,
    make_settings,
    new_run,
    staff,
)
from tests.fakes_promo import REPORT_VALUES

OWNER_NO, OTHER_NO = FAKE_STAFF  # 가짜 모드 고정 계정(지어낸 사번)
LOCKED = doc_lock.LOCKED_MESSAGE  # 모르는 종류·깨진 표식·모르는 규칙 — "더 새 버전에서 만든 문서"
FEATURE_OFF = doc_lock.FEATURE_OFF_MESSAGE  # 그 규칙의 기능이 꺼져 있다 — "기능이 꺼져 있어"
_SETTINGS: dict[Path, Settings] = {}


# ── 도우미: 지금 코드 · 되돌린 코드 ──────────────────────────
def _settings(tmp_path: Path) -> Settings:
    if tmp_path not in _SETTINGS:
        _SETTINGS[tmp_path] = make_settings(tmp_path, turn_on=("final_report",))
    return _SETTINGS[tmp_path]


def _build(settings: Settings, tmp_path: Path):
    """가짜 모드 앱 — 다만 저장소는 `tmp_path/runs` 의 **파일 저장소**(앱을 다시 조립해도 자료가
    남는다. 가짜 모드의 기본은 앱마다 새 메모리 저장소다)."""
    original = composition.build_fake_parts

    def parts(s: Settings) -> dict[str, Any]:
        out = original(s)
        out["store"] = FileRunStore(tmp_path / "runs")
        return out

    with mock.patch.object(composition, "build_fake_parts", parts):
        return composition.build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


def new_code(tmp_path: Path):
    """지금 코드 — 모든 기능이 켜져 있고 자기 규칙을 안다."""
    return _build(_settings(tmp_path), tmp_path)


def rollback_app(tmp_path: Path, *, forget: tuple[str, ...] = (), off: tuple[str, ...] = ()):
    """되돌린 "옛 코드" — 같은 자료 폴더, `forget` 의 규칙을 모르고 `off` 의 기능이 꺼져 있다.

    `forget` 은 지금 코드가 아는 규칙이어야 한다(오타로 아무것도 잊지 않는 시험을 막는다)."""
    settings = _settings(tmp_path)
    if off:
        config = tmp_path / ("config-off-" + "-".join(off))
        if not config.exists():
            shutil.copytree(settings.config_dir, config)
            for name in off:
                path = config / f"{name}.yaml"
                raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                raw["enabled"] = False
                path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
        settings = settings.model_copy(update={"config_dir": config})
    app = _build(settings, tmp_path)
    forget_rules(app, forget, strict=not off)
    return app


def forget_rules(app, forget: tuple[str, ...], *, strict: bool = True) -> None:
    """떠 있는 앱이 그 규칙을 잊게 한다 — 그 앱의 메모리 자료(공유 등)를 둔 채 되돌릴 때."""
    ctx = app.state.api_context
    missing = set(forget) - set(ctx.known_caps) if strict else set()
    assert not missing, f"지금 코드가 모르는 규칙입니다: {sorted(missing)}"
    ctx.set_known_caps(ctx.known_caps - set(forget))


def runs_dir(tmp_path: Path) -> Path:
    return tmp_path / "runs"


def doc_dir(tmp_path: Path, doc_id: str) -> Path:
    (found,) = runs_dir(tmp_path).glob(f"*/_docs/{doc_id}")
    return found


def tree_hash(folder: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        digest.update(str(path.relative_to(folder)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def stored(tmp_path: Path, doc_id: str) -> dict[str, Any]:
    return json.loads((doc_dir(tmp_path, doc_id) / "doc.json").read_text(encoding="utf-8"))


def rewrite(
    tmp_path: Path,
    doc_id: str,
    change: Callable[[dict[str, Any]], None],
    *,
    only: tuple[str, ...] = (),
) -> None:
    """doc.json 과 버전 파일을 "다른 버전의 코드가 쓴 것처럼" 고쳐 쓴다. only 를 주면 그 이름의
    파일만(예 `("doc.json", "v2.json")`)."""
    folder = doc_dir(tmp_path, doc_id)
    for path in [folder / "doc.json", *sorted((folder / "versions").glob("v*.json"))]:
        if only and path.name not in only:
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        change(data)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def set_needs(value: Any) -> Callable[[dict[str, Any]], None]:
    def change(data: dict[str, Any]) -> None:
        data.setdefault("meta", {})["needs"] = value

    return change


def set_kind(kind: str) -> Callable[[dict[str, Any]], None]:
    def change(data: dict[str, Any]) -> None:
        data["kind"] = kind

    return change


@dataclass
class Made:
    """지금 코드가 만든 문서 하나 — 되돌린 코드에서 잠겨야 하는 것."""

    doc_id: str
    project_id: str | None = None
    secrets: tuple[str, ...] = ()  # 본문 조각 — 잠긴 응답 어디에도 나오면 안 된다
    # 기능 경로(메서드, 주소, 본문) — 모두 409 여야 한다. 주소의 {id} 는 문서 id 로 바뀐다
    feature_calls: tuple[tuple[str, str, Any], ...] = ()
    feature_list: tuple[str, str] | None = None  # (목록 주소, 목록 칸) — 잠긴 문서는 빠진다


Maker = Callable[[Any, dict, Path], Awaitable[Made]]


@dataclass
class Case:
    name: str
    make: Maker
    forget: tuple[str, ...]
    feature: str  # 그 규칙의 기능 — 꺼도 같은 결과여야 한다
    kind_label: str = "연구과제 홍보문"
    extra: dict[str, Any] = field(default_factory=dict)


async def assert_locked(c, h, made: Made, *, label: str, message: str = LOCKED) -> list[str]:
    """잠긴 문서 — 공용·기능 경로의 읽기·고치기·버전·내려받기가 모두 409 `doc_locked`.
    응답에는 제목·종류 이름·"잠김"만 있고 본문은 한 글자도 없다. 돌려주는 값은 응답 글 전부."""
    did = made.doc_id
    calls: list[tuple[str, str, Any]] = [
        ("GET", f"/v1/docs/{did}", None),
        ("GET", f"/v1/docs/{did}?version=1", None),
        ("GET", f"/v1/docs/{did}/versions", None),
        ("GET", f"/v1/docs/{did}/hwpx", None),
        ("GET", f"/v1/docs/{did}/hwpx?version=1", None),
        ("PUT", f"/v1/docs/{did}", {"base_version": 1, "title": "되돌린 코드가 고친 제목"}),
        ("PUT", f"/v1/docs/{did}", {"base_version": 1, "content": {"x": "아무 내용"}}),
        ("PUT", f"/v1/docs/{did}", {"base_version": 1, "status": "done"}),
        *[(m, p.replace("{id}", did), b) for m, p, b in made.feature_calls],
    ]
    texts: list[str] = []
    for method, path, body in calls:
        r = await c.request(method, path, json=body, headers=h)
        assert r.status_code == 409, (method, path, r.status_code, r.text)
        problem = r.json()
        assert problem["code"] == "doc_locked" and problem["detail"] == message, (method, path)
        assert r.headers["content-type"].startswith("application/problem+json")
        doc = problem["doc"]
        assert doc["locked"] is True and doc["id"] == did and doc["kind_label"] == label
        assert doc["lock_message"] == message
        assert not {"content", "meta", "files", "version", "form_id"} & set(doc), doc
        texts.append(r.text)
    for text in texts:
        for secret in made.secrets:
            assert secret not in text
    return texts


async def folder_row(c, h, made: Made) -> dict[str, Any]:
    r = await c.get(f"/v1/projects/{made.project_id}", headers=h)
    assert r.status_code == 200, r.text
    (row,) = [d for d in r.json()["project"]["documents"] if d["doc_id"] == made.doc_id]
    return row


# ── 경우: 연구과제 홍보문 (시작·중간·과제 문서 종료) ─────────
async def _project_with_run(c, h) -> str:
    rid = await new_run(c, h)
    r = await c.get(f"/v1/runs/{rid}/project", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["project"]["id"]


def make_promo(stage: str) -> Maker:
    async def make(c, h, tmp_path: Path) -> Made:
        pid = await _project_with_run(c, h)
        if stage != "start":  # 중간·종료는 그 단계로 고른 보고서가 자료다
            r = await c.post(
                f"/v1/projects/{pid}/docs",
                headers=h,
                json={
                    "kind": "report",
                    "title": "지어낸 보고서",
                    "form_id": "bylaw_annex06",
                    "content": {"values": REPORT_VALUES, "report_phase": stage},
                },
            )
            assert r.status_code == 201, r.text
        r = await c.post(
            "/v1/promo/ai/draft",
            json={"stage": stage, "kinds": ["press", "news"], "project_id": pid},
            headers=h,
        )
        assert r.status_code == 201, r.text
        promo = r.json()["promo"]
        assert promo["stage"] == stage and promo["confirm"]["needed"] is True
        did = promo["doc_id"]
        # 표식이 달렸다 — 옛 코드가 간직하는 자리(meta)에
        assert stored(tmp_path, did)["meta"]["needs"] == [promo_usecase.CONFIRM_CAP]
        # 지금 코드에서는 규칙이 그대로다: 확인 전 409(잠금이 아니라 확인 안내), 확인 뒤 200
        r = await c.get(f"/v1/promo/{did}/hwpx", headers=h)
        assert r.status_code == 409 and r.json().get("code") != "doc_locked"
        ok = await c.post(f"/v1/promo/{did}/confirm", json={"ok": True}, headers=h)
        assert ok.status_code == 200, ok.text
        assert (await c.get(f"/v1/promo/{did}/hwpx", headers=h)).status_code == 200
        assert stored(tmp_path, did)["meta"]["needs"] == [promo_usecase.CONFIRM_CAP]  # 확인 뒤에도
        body = json.dumps(stored(tmp_path, did)["content"], ensure_ascii=False)
        secrets = tuple(
            s
            for kind in ("press", "news")
            for s in [str((promo.get(kind) or {}).get("title") or "")]
            if len(s) >= 6 and s in body
        )
        version = stored(tmp_path, did)["version"]
        return Made(
            doc_id=did,
            project_id=pid,
            secrets=secrets,
            feature_calls=(
                ("GET", "/v1/promo/{id}", None),
                ("GET", "/v1/promo/{id}/hwpx", None),  # 확인까지 한 문서도 내려받지 못한다
                ("POST", "/v1/promo/{id}/confirm", {"ok": True}),
                ("POST", "/v1/promo/{id}/confirm", {"ok": False}),
                ("POST", "/v1/promo/{id}/ai/redraft", {"base_version": version}),
                (
                    "PUT",
                    "/v1/promo/{id}",
                    {"base_version": version, "news": {"title": "고친 소식", "body": []}},
                ),
            ),
            feature_list=("/v1/promo", "promos"),
        )

    return make


# ── 경우: 예상 연구비(안) 산출내역 (ADR 0115) ────────────────
async def make_budget(c, h, tmp_path: Path) -> Made:
    """제안서의 산출내역 문서 — 저장 규칙(다시 계산·성명 비우기·설정 밖 비목 거절)을 모르는 코드가
    열면 아무 값으로나 고쳐진다. 그래서 표식 `budget.estimate` 가 달린다."""
    rid = await new_run(c, h)
    r = await c.post("/v1/budget", headers=h, json={"run_id": rid})
    assert r.status_code == 201, r.text
    did, pid = r.json()["budget"]["doc_id"], r.json()["budget"]["project_id"]
    budget = {
        "months": "12",
        "equipment": [{"item": "지어낸 진동 센서 묶음", "quantity": "3", "price": "1250"}],
        "none": ["internal", "external", "activity", "commissioned", "indirect"],
    }
    body = {"base_version": 1, "budget": budget, "body_basis": "net", "account": "지어낸 예산과목"}
    r = await c.put(f"/v1/budget/{did}", headers=h, json=body)
    assert r.status_code == 200 and r.json()["budget"]["summary"]["net"]["amount"] == 3750
    assert stored(tmp_path, did)["meta"] == {"run_id": rid, "needs": ["budget.estimate"]}
    return Made(
        doc_id=did,
        project_id=pid,
        secrets=("지어낸 진동 센서 묶음", "지어낸 예산과목"),
        feature_calls=(
            ("GET", "/v1/budget/{id}", None),
            ("PUT", "/v1/budget/{id}", {**body, "base_version": 2}),
            ("PUT", "/v1/budget/{id}/attach", {"base_version": 2, "attach": False}),
            ("POST", "/v1/budget/{id}/compute", {"budget": budget}),
            ("POST", "/v1/budget/{id}/ai/suggest", {}),
            ("POST", "/v1/budget/{id}/ai/reference", None),
        ),
    )


# ── 경우: 연구보고서 (ADR 0137) ─────────────────────────────
async def make_final_report(c, h, tmp_path: Path) -> Made:
    """문단마다 어느 자료의 어느 조각에서 왔는지가 달린다. 그 규칙을 모르는 코드가 저장하면 출처를
    지어낼 수 있고, 올린 원본·확인할 숫자를 모른 채 고친다."""
    from tests.tools.sample_reports import content, write

    pid = await _project(c, h)
    r = await c.post(
        f"/v1/final-reports?project_id={pid}", headers=h, json={"title": "지어낸 연구보고서 제목"}
    )
    assert r.status_code == 201, r.text
    did = r.json()["final_report"]["doc_id"]
    base = f"/v1/final-reports/{did}"
    data = write("hwpx", content.small())
    r = await c.post(f"{base}/files?name=지어낸원본.hwpx", headers=h, content=data)
    assert r.status_code == 201, r.text
    assert stored(tmp_path, did)["meta"]["needs"] == ["final_report.sources"]
    version = r.json()["final_report"]["version"]
    calls = [
        ("GET", "/v1/final-reports/{id}", None),
        ("PUT", "/v1/final-reports/{id}", {"base_version": version, "content": {}}),
        ("POST", "/v1/final-reports/{id}/files?name=a.hwpx", None),
        ("DELETE", "/v1/final-reports/{id}/sources/src1", None),
        ("GET", "/v1/final-reports/{id}/sources/src1/file", None),
        ("GET", "/v1/final-reports/{id}/sources/src1/blocks/b0001", None),
        ("GET", "/v1/final-reports/{id}/outline", None),
        ("PUT", "/v1/final-reports/{id}/outline", {"base_version": version, "plan": {}}),
        ("GET", "/v1/final-reports/{id}/progress", None),
        ("GET", "/v1/final-reports/{id}/hwpx", None),
        ("GET", "/v1/final-reports/{id}/hwpx/notices", None),
        ("GET", "/v1/final-reports/{id}/images/" + "0" * 64, None),
        ("PUT", "/v1/final-reports/{id}/numbers/n1", {"base_version": version, "value": None}),
        ("POST", "/v1/final-reports/{id}/found", {"base_version": version, "accept": []}),
    ]
    calls += [
        ("POST", f"/v1/final-reports/{{id}}/{name}", None)
        for name in ("ai/outline", "ai/write", "ai/numbers", "stop", "check")
    ]
    return Made(did, pid, secrets=("지어낸원본",), feature_calls=tuple(calls))


# 새 기능이 문서에 새 규칙을 걸었으면 여기에 한 줄 — Case(이름, 만드는 함수, 잊을 규칙, 기능)
CASES: list[Case] = [
    Case("promo_start", make_promo("start"), forget=("promo.confirm",), feature="promo"),
    Case("promo_interim", make_promo("interim"), forget=("promo.confirm",), feature="promo"),
    Case(
        "promo_final_from_project", make_promo("final"), forget=("promo.confirm",), feature="promo"
    ),
    Case("budget_estimate", make_budget, ("budget.estimate",), "budget", "연구개발비 산출내역(안)"),
    Case(
        "final_report",
        make_final_report,
        ("final_report.sources",),
        "final_report",
        "연구보고서(최종보고서)",
    ),
]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
async def test_marked_docs_lock_under_code_that_forgot_the_rule(tmp_path, case: Case):
    # 1) 지금 코드로 만든다
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        made = await case.make(c, h, tmp_path)
        assert set(case.forget) <= set(stored(tmp_path, made.doc_id)["meta"]["needs"])
        assert (await c.get(f"/v1/docs/{made.doc_id}", headers=h)).status_code == 200
        row = await folder_row(c, h, made)
        assert row["locked"] is False and "lock_message" not in row
    folder = doc_dir(tmp_path, made.doc_id)
    before = tree_hash(folder)

    # 2) 그 규칙을 모르는 코드 — 잠긴다
    old = rollback_app(tmp_path, forget=case.forget)
    assert not set(case.forget) & set(old.state.api_context.known_caps)
    async with client_for(old) as c:
        h = await staff(c, OWNER_NO)
        await assert_locked(c, h, made, label=case.kind_label)
        # 과제 폴더·목록에는 제목·종류 이름·"잠김"으로 보인다 (사라지지 않는다)
        row = await folder_row(c, h, made)
        assert row["locked"] is True and row["lock_message"] == LOCKED
        assert row["kind_label"] == case.kind_label and row["title"]
        listed = (await c.get("/v1/projects", headers=h)).json()
        rows = [d for p in listed["projects"] for d in p["documents"] if d["doc_id"] == made.doc_id]
        assert [d["locked"] for d in rows] == [True]
        assert listed["locked_docs"] == []  # 과제에 달린 문서는 폴더 줄로 보인다
        if made.feature_list:  # 기능의 목록에서는 빠진다(내용을 읽어야 그릴 수 있다)
            url, key = made.feature_list
            r = await c.get(url, headers=h)
            assert r.status_code == 200, r.text
            assert made.doc_id not in json.dumps(r.json()[key])
    assert tree_hash(folder) == before  # 파일은 한 글자도 바뀌지 않았다

    # 3) 그 기능을 끈 코드 — 같은 결과 (꺼진 기능의 규칙은 모르는 것)
    off = rollback_app(tmp_path, off=(case.feature,))
    assert not set(case.forget) & set(off.state.api_context.known_caps)
    async with client_for(off) as c:
        h = await staff(c, OWNER_NO)
        bare = Made(made.doc_id, made.project_id, made.secrets)
        # 잠금은 같고 문구만 다르다 — "기능이 꺼져 있어"(다시 켜면 열린다)
        await assert_locked(c, h, bare, label=case.kind_label, message=FEATURE_OFF)
        row = await folder_row(c, h, made)
        assert row["locked"] is True and row["lock_message"] == FEATURE_OFF
        assert "새 버전" not in json.dumps(row, ensure_ascii=False)
    assert tree_hash(folder) == before

    # 4) 다시 지금 코드 — 그대로 열린다 (잠금은 자료를 건드리지 않았다)
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        assert (await c.get(f"/v1/docs/{made.doc_id}", headers=h)).status_code == 200
        assert (await folder_row(c, h, made))["locked"] is False
    assert tree_hash(folder) == before

    # 5) 되돌린 코드에서도 주인은 지울 수 있다
    async with client_for(rollback_app(tmp_path, forget=case.forget)) as c:
        h = await staff(c, OWNER_NO)
        r = await c.delete(f"/v1/docs/{made.doc_id}", headers=h)
        assert r.status_code == 204, r.text
        r = await c.get(f"/v1/projects/{made.project_id}", headers=h)
        assert made.doc_id not in json.dumps(r.json())
        assert (await c.get(f"/v1/docs/{made.doc_id}", headers=h)).status_code == 404
    assert not folder.exists()


# ── 모르는 종류의 문서 ───────────────────────────────────────
async def _project(c, h, title="지어낸 과제") -> str:
    r = await c.post("/v1/projects", headers=h, json={"title": title})
    assert r.status_code == 201, r.text
    return r.json()["project"]["id"]


async def _report(c, h, pid, title="지어낸 보고서", **content) -> str:
    r = await c.post(
        f"/v1/projects/{pid}/docs",
        headers=h,
        json={
            "kind": "report",
            "title": title,
            "form_id": "bylaw_annex06",
            "content": {"values": REPORT_VALUES, **content},
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["doc"]["id"]


SECRET = REPORT_VALUES["main_content"][0]


async def test_doc_of_an_unknown_kind_is_shown_locked_and_its_neighbours_work(tmp_path):
    """더 새 버전이 더한 문서 종류 — 이 코드에는 그 종류의 저장 규칙도 내려받기 규칙도 없다."""
    app = new_code(tmp_path)
    async with client_for(app) as c:
        h = await staff(c, OWNER_NO)
        pid = await _project(c, h)
        did = await _report(c, h, pid, title="나중 버전의 문서")
        other = await _report(c, h, pid, title="이웃 문서")
        assert (await c.get(f"/v1/docs/{did}/hwpx", headers=h)).status_code == 200
        rewrite(tmp_path, did, set_kind("hologram_brief"))  # 지어낸 종류
        before = tree_hash(doc_dir(tmp_path, did))
        made = Made(did, pid, secrets=(SECRET,))
        await assert_locked(c, h, made, label="알 수 없는 문서")
        row = await folder_row(c, h, made)
        assert (row["kind_label"], row["locked"], row["title"]) == (
            "알 수 없는 문서",
            True,
            "나중 버전의 문서",
        )
        # 그 종류로 새 문서를 만들 수도 없다 (기존 규칙)
        r = await c.post(f"/v1/projects/{pid}/docs", headers=h, json={"kind": "hologram_brief"})
        assert r.status_code == 422
        # 같은 과제의 다른 문서는 그대로
        r = await c.get(f"/v1/docs/{other}", headers=h)
        assert r.status_code == 200
        assert r.json()["doc"]["content"]["values"]["main_content"] == [SECRET]
        r = await c.put(
            f"/v1/docs/{other}", headers=h, json={"base_version": 1, "title": "고친 이웃 문서"}
        )
        assert r.status_code == 200 and r.json()["saved"] is True
        assert (await c.get(f"/v1/docs/{other}/hwpx", headers=h)).status_code == 200
        assert tree_hash(doc_dir(tmp_path, did)) == before
        assert (await c.delete(f"/v1/docs/{did}", headers=h)).status_code == 204
        docs = (await c.get(f"/v1/projects/{pid}", headers=h)).json()["project"]["documents"]
        assert [d["doc_id"] for d in docs] == [other]


# ── 표식이 깨진 문서 ─────────────────────────────────────────
@pytest.mark.parametrize(
    "broken",
    [None, "promo.confirm", 7, {"promo.confirm": True}, ["promo.confirm", 3], ["Promo.Confirm"]],
    ids=["null", "string", "number", "object", "mixed", "bad_name"],
)
async def test_doc_with_a_broken_marker_is_locked(tmp_path, broken):
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        pid = await _project(c, h)
        did = await _report(c, h, pid)
        rewrite(tmp_path, did, set_needs(broken))
        before = tree_hash(doc_dir(tmp_path, did))
        made = Made(did, pid, secrets=(SECRET,))
        await assert_locked(c, h, made, label="보고서")
        assert (await folder_row(c, h, made))["locked"] is True
        assert tree_hash(doc_dir(tmp_path, did)) == before
        assert (await c.delete(f"/v1/docs/{did}", headers=h)).status_code == 204


async def test_too_many_markers_and_unknown_markers_lock(tmp_path):
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        pid = await _project(c, h)
        many, future, fine = [await _report(c, h, pid, title=t) for t in ("가", "나", "다")]
        rewrite(tmp_path, many, set_needs([f"promo.r{i}" for i in range(doc_lock.MAX_NEEDS + 1)]))
        rewrite(tmp_path, future, set_needs(["promo.confirm", "reports.future_rule"]))
        rewrite(tmp_path, fine, set_needs(["promo.confirm"]))  # 아는 규칙뿐 — 열린다
        for did in (many, future):
            await assert_locked(c, h, Made(did, pid, secrets=(SECRET,)), label="보고서")
        assert (await c.get(f"/v1/docs/{fine}", headers=h)).status_code == 200


async def test_old_version_without_the_marker_stays_closed_while_the_doc_is_locked(tmp_path):
    """지금 문서와 v2 에만 모르는 표식, v1 에는 표식이 없다 — `?version=1` 로도 열리지 않는다."""
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        pid = await _project(c, h)
        did = await _report(c, h, pid)
        r = await c.put(f"/v1/docs/{did}", headers=h, json={"base_version": 1, "title": "둘째 판"})
        assert r.status_code == 200 and r.json()["doc"]["version"] == 2
        assert (await c.get(f"/v1/docs/{did}/hwpx?version=1", headers=h)).status_code == 200
        rewrite(tmp_path, did, set_needs(["reports.future_rule"]), only=("doc.json", "v2.json"))
        v1 = json.loads((doc_dir(tmp_path, did) / "versions" / "v1.json").read_text())
        assert "needs" not in v1["meta"]
        before = tree_hash(doc_dir(tmp_path, did))
        for path in (
            f"/v1/docs/{did}?version=1",
            f"/v1/docs/{did}/hwpx?version=1",
            f"/v1/docs/{did}?version=2",
            f"/v1/docs/{did}",
            f"/v1/docs/{did}/versions",
        ):
            r = await c.get(path, headers=h)
            assert r.status_code == 409 and r.json()["code"] == "doc_locked", (path, r.text)
            assert SECRET not in r.text
        assert tree_hash(doc_dir(tmp_path, did)) == before


async def test_locked_report_refuses_reupload_and_the_upload_result(tmp_path):
    """올린 한글 파일로 만든 보고서(별지 제6호) — 모르는 규칙이 걸리면 다시 올리기·올린 결과 보기도
    409 이고(파일을 읽기 전에 막힌다), 원문 파일과 문서는 한 글자도 바뀌지 않는다."""
    from tests.entrypoints.test_reports_api import OCTET, outline_file

    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        pid = await _project(c, h)
        r = await c.post(
            "/v1/reports/files",
            params={"project_id": pid, "phase": "interim"},
            headers={**h, **OCTET},
            content=outline_file(),
        )
        assert r.status_code == 201, r.text
        did = r.json()["doc"]["id"]
        assert (await c.get(f"/v1/reports/{did}/upload", headers=h)).status_code == 200
        assert (doc_dir(tmp_path, did) / "files" / "original.hwpx").is_file()
        rewrite(tmp_path, did, set_needs(["reports.future_rule"]))
        before = tree_hash(doc_dir(tmp_path, did))
        again = outline_file({"project_title": "되돌린 코드가 다시 올린 보고서"})
        for params in ({"base_version": 1}, {"base_version": 1, "phase": "final"}, {}):
            r = await c.post(
                f"/v1/reports/{did}/files", params=params, headers={**h, **OCTET}, content=again
            )
            assert r.status_code == 409 and r.json()["code"] == "doc_locked", (params, r.text)
            assert r.json()["detail"] == LOCKED
        r = await c.get(f"/v1/reports/{did}/upload", headers=h)
        assert r.status_code == 409 and r.json()["code"] == "doc_locked"
        await assert_locked(c, h, Made(did, pid), label="보고서")
        assert tree_hash(doc_dir(tmp_path, did)) == before
        # 같은 과제에 새 보고서를 올리는 것은 된다 — 잠긴 문서가 이웃을 막지 않는다
        r = await c.post(
            "/v1/reports/files",
            params={"project_id": pid, "phase": "final"},
            headers={**h, **OCTET},
            content=outline_file(),
        )
        assert r.status_code == 201, r.text
        assert tree_hash(doc_dir(tmp_path, did)) == before


async def test_locked_doc_is_logged_once_per_doc_and_reason(tmp_path, caplog):
    """화면이 같은 잠긴 문서를 여러 번 물어도 경고는 문서·까닭마다 한 번."""
    import logging

    app = new_code(tmp_path)
    async with client_for(app) as c:
        h = await staff(c, OWNER_NO)
        pid = await _project(c, h)
        one, two = await _report(c, h, pid, title="가"), await _report(c, h, pid, title="나")
        for did in (one, two):
            rewrite(tmp_path, did, set_needs(["reports.future_rule"]))
        with caplog.at_level(logging.INFO, logger="rra.api.projects"):
            for _ in range(4):
                for path in (f"/v1/docs/{one}", f"/v1/docs/{one}/hwpx", f"/v1/docs/{two}"):
                    assert (await c.get(path, headers=h)).status_code == 409
            lines = [r.getMessage() for r in caplog.records if "doc_locked" in r.getMessage()]
            assert sorted(lines) == sorted(
                f"api.projects.doc_locked id={did} reason=unknown_need" for did in (one, two)
            )
            caplog.clear()
            rewrite(tmp_path, one, set_needs("깨진 표식"))  # 까닭이 바뀌면 한 번 더 남긴다
            for _ in range(3):
                assert (await c.get(f"/v1/docs/{one}", headers=h)).status_code == 409
            lines = [r.getMessage() for r in caplog.records if "doc_locked" in r.getMessage()]
            assert lines == [f"api.projects.doc_locked id={one} reason=bad_needs"]
    assert SECRET not in caplog.text and "가" not in " ".join(lines)  # 제목·내용은 남기지 않는다


async def test_feature_switched_off_says_so_and_reopens_when_switched_on(tmp_path):
    """기능을 끄면 그 기능의 확인 절차가 걸린 문서도 잠긴다 — 문구는 "기능이 꺼져 있어", 다시 켜면
    열린다. 그 기능의 표식이 없는 문서(공시 요약문 홍보문)는 종전대로 공용 경로로 읽힌다."""
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        made = await make_promo("start")(c, h, tmp_path)
        r = await c.post(
            "/v1/promo/ai/draft",
            json={"source_ref": {"doc_id": "alio:promo-fake-1"}, "kinds": ["news"]},
            headers=h,
        )
        plain = r.json()["promo"]["doc_id"]
    off = rollback_app(tmp_path, off=("promo",))
    ctx = off.state.api_context
    assert ctx.off_caps == {"promo.confirm"} and "promo.confirm" not in ctx.known_caps
    async with client_for(off) as c:
        h = await staff(c, OWNER_NO)
        r = await c.get(f"/v1/docs/{made.doc_id}", headers=h)
        assert r.status_code == 409 and r.json()["detail"] == FEATURE_OFF
        assert r.json()["doc"]["lock_message"] == FEATURE_OFF
        assert (await c.get(f"/v1/promo/{made.doc_id}", headers=h)).status_code == 404  # 꺼진 경로
        r = await c.get(f"/v1/docs/{plain}", headers=h)  # 표식 없는 문서는 그대로
        assert r.status_code == 200 and r.json()["doc"]["content"]
        # 그 문서에 어디에도 없는 표식까지 있으면 — 더 새 버전의 문서다
        rewrite(tmp_path, made.doc_id, set_needs(["promo.confirm", "promo.future_rule"]))
        r = await c.get(f"/v1/docs/{made.doc_id}", headers=h)
        assert r.status_code == 409 and r.json()["detail"] == LOCKED
        rewrite(tmp_path, made.doc_id, set_needs(["promo.confirm"]))
    async with client_for(new_code(tmp_path)) as c:  # 다시 켠 코드
        h = await staff(c, OWNER_NO)
        assert (await c.get(f"/v1/docs/{made.doc_id}", headers=h)).status_code == 200
        assert (await c.get(f"/v1/promo/{made.doc_id}", headers=h)).status_code == 200


# ── 표식 없는 기존 문서는 그대로 열린다 ──────────────────────
async def test_unmarked_existing_docs_open_under_rolled_back_code(tmp_path):
    """잠금이 기존 자료를 막지 않는다 — 공시 요약문 홍보문(확인 없음)·단계 칸이 없던 옛 성과
    홍보문·연구계획서·보고서는 `promo.confirm` 을 모르는 코드에서도 읽고 고치고 내려받는다."""
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        rid = await new_run(c, h)
        pid = (await c.get(f"/v1/runs/{rid}/project", headers=h)).json()["project"]["id"]
        r = await c.post(
            "/v1/promo/ai/draft",
            json={"source_ref": {"doc_id": "alio:promo-fake-1"}, "kinds": ["press", "news"]},
            headers=h,
        )
        assert r.status_code == 201, r.text
        summary_promo = r.json()["promo"]["doc_id"]
        r = await c.post(
            "/v1/promo/ai/draft",
            json={"source_ref": {"doc_id": "alio:promo-fake-1"}, "kinds": ["news"]},
            headers=h,
        )
        legacy_promo = r.json()["promo"]["doc_id"]
        r = await c.post("/v1/plans/ai/from-proposal", headers=h, json={"run_id": rid})
        assert r.status_code == 201, r.text
        plan = r.json()["doc"]["doc_id"]
        report = await _report(c, h, pid)
    for did in (summary_promo, legacy_promo, plan, report):
        assert "needs" not in stored(tmp_path, did)["meta"]  # 기존 종류에는 표식을 달지 않았다

    def legacy(data: dict[str, Any]) -> None:  # E단계 전의 꼴 — 단계 칸이 없다
        data["content"].pop("stage", None)
        data["meta"].pop("promo_stage", None)

    rewrite(tmp_path, legacy_promo, legacy)
    hashes = {
        d: tree_hash(doc_dir(tmp_path, d)) for d in (summary_promo, legacy_promo, plan, report)
    }

    async with client_for(rollback_app(tmp_path, forget=("promo.confirm",))) as c:
        h = await staff(c, OWNER_NO)
        for did in (summary_promo, legacy_promo):
            view = await c.get(f"/v1/promo/{did}", headers=h)
            assert view.status_code == 200, view.text
            assert view.json()["promo"]["stage"] == "final"
            assert view.json()["promo"]["confirm"]["needed"] is False
            assert (await c.get(f"/v1/promo/{did}/hwpx", headers=h)).status_code == 200
        for did in (plan, report):
            r = await c.get(f"/v1/docs/{did}", headers=h)
            assert r.status_code == 200 and r.json()["doc"]["content"]
            assert (await c.get(f"/v1/docs/{did}/hwpx", headers=h)).status_code == 200
        listed = (await c.get("/v1/projects", headers=h)).json()
        assert listed["locked_docs"] == []
        assert not any(d["locked"] for p in listed["projects"] for d in p["documents"])
        assert {d: tree_hash(doc_dir(tmp_path, d)) for d in hashes} == hashes  # 읽기만 했다
        # 고치기도 된다
        r = await c.put(
            f"/v1/docs/{report}", headers=h, json={"base_version": 1, "title": "고친 보고서"}
        )
        assert r.status_code == 200 and r.json()["saved"] is True
        view = (await c.get(f"/v1/promo/{legacy_promo}", headers=h)).json()["promo"]
        r = await c.put(
            f"/v1/promo/{legacy_promo}",
            json={"base_version": view["version"], "news": {"title": "고친 소식", "body": []}},
            headers=h,
        )
        assert r.status_code == 200, r.text


# ── 공유받은 사람·관리자·공용 계정 ───────────────────────────
async def test_locked_for_the_shared_reader_the_admin_and_hidden_from_strangers(tmp_path):
    old = new_code(
        tmp_path
    )  # 공유 기록은 가짜 모드에서 앱의 메모리에 있다 — 같은 앱이 규칙을 잊게 한다
    async with client_for(old) as c, client_for(old) as b:
        h = await staff(c, OWNER_NO)
        made = await make_promo("start")(c, h, tmp_path)
        r = await c.post(
            "/v1/shares",
            headers=h,
            json={"doc_id": made.doc_id, "staff_no": OTHER_NO, "level": "view"},
        )
        assert r.status_code == 201, r.text
        hb = await staff(b, OTHER_NO)  # 지금 코드에서는 공유받은 사람이 읽는다
        r = await b.get(f"/v1/docs/{made.doc_id}", headers=hb)
        assert r.status_code == 200 and r.json()["doc"]["shared"] is True
        assert made.doc_id in (await b.get("/v1/shares/received", headers=hb)).text
    before = tree_hash(doc_dir(tmp_path, made.doc_id))
    did = made.doc_id
    forget_rules(old, ("promo.confirm",))
    async with client_for(old) as b, client_for(old) as g, client_for(old) as a:
        # 공유받은 사람 — 읽을 수 있던 길이 모두 409 (본문 없음), 지우기는 주인만(404)
        hb = await staff(b, OTHER_NO)
        for path in (
            f"/v1/docs/{did}",
            f"/v1/docs/{did}/hwpx",
            f"/v1/promo/{did}",
            f"/v1/promo/{did}/hwpx",
            f"/v1/shares/docs/{did}",
            f"/v1/shares/docs/{did}/comments",
        ):
            r = await b.get(path, headers=hb)
            assert r.status_code == 409 and r.json()["code"] == "doc_locked", (path, r.text)
            for secret in made.secrets:
                assert secret not in r.text
        assert (await b.delete(f"/v1/docs/{did}", headers=hb)).status_code == 404
        assert (await b.get(f"/v1/docs/{did}/versions", headers=hb)).status_code == 404
        received = await b.get("/v1/shares/received", headers=hb)
        assert received.status_code == 200 and did not in received.text  # 받은 목록에서도 빠진다
        # 공유받지 않은 사람(공용 계정) — 잠긴 문서가 있는지도 알 수 없다(같은 404)
        hg = await guest(g)
        for path in (f"/v1/docs/{did}", f"/v1/docs/{did}/hwpx", f"/v1/promo/{did}"):
            assert (await g.get(path, headers=hg)).status_code == 404
        assert (await g.delete(f"/v1/docs/{did}", headers=hg)).status_code == 404
        # 관리자 — 읽기 409, 목록에는 잠김으로
        for path in (
            f"/v1/docs/{did}",
            f"/v1/docs/{did}/hwpx",
            f"/v1/docs/{did}/versions",
            f"/v1/promo/{did}/hwpx",
        ):
            r = await a.get(path, headers=AUTH)
            assert r.status_code == 409 and r.json()["code"] == "doc_locked", (path, r.text)
        r = await a.put(f"/v1/docs/{did}", headers=AUTH, json={"base_version": 1, "title": "x"})
        assert r.status_code == 409 and r.json()["code"] == "doc_locked"
        row = (await a.get(f"/v1/projects/{made.project_id}", headers=AUTH)).json()
        assert [d["locked"] for d in row["project"]["documents"] if d["doc_id"] == did] == [True]
    assert tree_hash(doc_dir(tmp_path, did)) == before
    # 다시 그 규칙을 아는 코드 — 잠긴 동안 공유 기록이 정리되지 않았다(공유받은 사람이 다시 읽는다)
    ctx = old.state.api_context
    ctx.set_known_caps(ctx.known_caps | {"promo.confirm"})
    async with client_for(old) as b:
        hb = await staff(b, OTHER_NO)
        r = await b.get(f"/v1/docs/{did}", headers=hb)
        assert r.status_code == 200 and r.json()["doc"]["shared"] is True
        assert did in (await b.get("/v1/shares/received", headers=hb)).text


async def test_guest_account_gets_the_same_lock_on_its_own_doc(tmp_path):
    async with client_for(new_code(tmp_path)) as g:
        hg = await guest(g)
        pid = await _project(g, hg, "공용 계정의 지어낸 과제")
        did = await _report(g, hg, pid)
        rewrite(tmp_path, did, set_needs(["reports.future_rule"]))
        await assert_locked(g, hg, Made(did, pid, secrets=(SECRET,)), label="보고서")
        assert (await folder_row(g, hg, Made(did, pid)))["locked"] is True
        assert (await g.delete(f"/v1/docs/{did}", headers=hg)).status_code == 204


# ── 과제에 달리지 않은 잠긴 문서도 사라지지 않는다 ───────────
async def test_locked_doc_without_a_project_is_listed_and_deletable(tmp_path):
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        r = await c.post(
            "/v1/promo/ai/draft",
            json={"source_ref": {"doc_id": "alio:promo-fake-1"}, "kinds": ["news"]},
            headers=h,
        )
        assert r.status_code == 201, r.text
        did = r.json()["promo"]["doc_id"]
        assert stored(tmp_path, did)["project_id"] is None
        assert (await c.get("/v1/projects", headers=h)).json()["locked_docs"] == []
        rewrite(tmp_path, did, set_needs(["promo.future_rule"]))
        (row,) = (await c.get("/v1/projects", headers=h)).json()["locked_docs"]
        assert set(row) == {
            "id",
            "doc_id",
            "kind",
            "kind_label",
            "title",
            "source",
            "updated_at",
            "locked",
            "lock_label",
            "lock_message",
        }
        assert (row["doc_id"], row["kind_label"], row["locked"]) == (did, "연구과제 홍보문", True)
        assert did not in json.dumps((await c.get("/v1/promo", headers=h)).json())
        # 관리자의 목록에도 보인다
        rows = (await c.get("/v1/projects", headers=AUTH)).json()["locked_docs"]
        assert [d["doc_id"] for d in rows] == [did]
        assert (await c.delete(f"/v1/docs/{did}", headers=h)).status_code == 204
        assert (await c.get("/v1/projects", headers=h)).json()["locked_docs"] == []
    async with client_for(new_code(tmp_path)) as g:  # 남의 잠긴 문서는 목록에 없다
        hg = await guest(g)
        assert (await g.get("/v1/projects", headers=hg)).json()["locked_docs"] == []


# ── 잠긴 문서는 다른 문서의 자료로 쓰이지 않는다 ─────────────
async def test_locked_docs_are_not_used_as_source_material(tmp_path):
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        pid = await _project_with_run(c, h)
        report = await _report(c, h, pid, title="중간으로 고른 보고서", report_phase="interim")

        async def interim_sources() -> list[str]:
            r = await c.get("/v1/promo/stages", params={"project_id": pid}, headers=h)
            assert r.status_code == 200, r.text
            rows = {row["stage"]: row for row in r.json()["stages"]}
            return [s["title"] for s in rows["interim"]["sources"]]

        assert await interim_sources() == ["중간으로 고른 보고서"]
        rewrite(tmp_path, report, set_needs(["reports.future_rule"]))
        assert await interim_sources() == []  # 잠긴 보고서는 후보에서 빠진다
        r = await c.post(
            "/v1/promo/ai/draft",
            json={"stage": "interim", "kinds": ["news"], "project_id": pid},
            headers=h,
        )
        assert r.status_code == 422, r.text  # 자료가 없다 — 잠긴 문서를 읽어 만들지 않는다
        r = await c.post(
            "/v1/promo/ai/draft",
            json={
                "stage": "interim",
                "kinds": ["news"],
                "project_id": pid,
                "source_docs": [report],
            },
            headers=h,
        )
        assert r.status_code == 422, r.text  # id 를 직접 보내도 같다
        assert SECRET not in r.text


# ── 공용 경로로 표식을 건드릴 수 없다 ────────────────────────
async def test_common_paths_do_not_take_meta(tmp_path):
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        made = await make_promo("start")(c, h, tmp_path)
        before = tree_hash(doc_dir(tmp_path, made.doc_id))
        version = stored(tmp_path, made.doc_id)["version"]
        for extra in ({"meta": {}}, {"meta": {"needs": []}}, {"needs": []}, {"kind": "report"}):
            r = await c.put(
                f"/v1/docs/{made.doc_id}",
                headers=h,
                json={"base_version": version, "title": "제목", **extra},
            )
            assert r.status_code == 422, (extra, r.text)
        for extra in ({"meta": {"needs": ["promo.confirm"]}}, {"needs": ["x.y"]}):
            r = await c.post(
                f"/v1/projects/{made.project_id}/docs",
                headers=h,
                json={"kind": "report", "title": "보고서", **extra},
            )
            assert r.status_code == 422, (extra, r.text)
        # 내용에 needs 를 넣어도 표식이 아니다(표식은 meta 에만) — 저장 규칙이 모르는 칸을 버린다
        r = await c.put(
            f"/v1/docs/{made.doc_id}",
            headers=h,
            json={"base_version": version, "content": {"needs": [], "meta": {"needs": []}}},
        )
        assert r.status_code == 422 or r.json()["saved"] is False, r.text
        assert tree_hash(doc_dir(tmp_path, made.doc_id)) == before
        assert stored(tmp_path, made.doc_id)["meta"]["needs"] == ["promo.confirm"]


async def test_feature_saves_keep_the_marker(tmp_path):
    """확인·확인 취소·사람 편집·다시 만들기·공용 저장 — 어느 길로 저장해도 표식이 남는다."""
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        made = await make_promo("start")(c, h, tmp_path)
        did = made.doc_id

        def needs() -> list[str]:
            return stored(tmp_path, did)["meta"]["needs"]

        r = await c.post(f"/v1/promo/{did}/confirm", json={"ok": False}, headers=h)
        assert r.status_code == 200 and needs() == ["promo.confirm"]
        view = (await c.get(f"/v1/promo/{did}", headers=h)).json()["promo"]
        r = await c.put(
            f"/v1/promo/{did}",
            json={"base_version": view["version"], "news": {"title": "고친 소식", "body": []}},
            headers=h,
        )
        assert r.status_code == 200 and needs() == ["promo.confirm"]
        r = await c.post(
            f"/v1/promo/{did}/ai/redraft",
            json={"base_version": r.json()["promo"]["version"]},
            headers=h,
        )
        assert r.status_code == 200, r.text
        assert needs() == ["promo.confirm"]
        r = await c.put(
            f"/v1/docs/{did}",
            headers=h,
            json={"base_version": r.json()["promo"]["version"], "title": "공용 경로로 고친 제목"},
        )
        assert r.status_code == 200 and needs() == ["promo.confirm"]
        # 버전 파일마다 표식이 있다 — 어느 버전으로 되돌아가도 잠금이 풀리지 않는다
        for path in (doc_dir(tmp_path, did) / "versions").glob("v*.json"):
            assert json.loads(path.read_text(encoding="utf-8"))["meta"]["needs"] == [
                "promo.confirm"
            ]


# ── 아는 규칙 목록 — 켜진 기능이 적은 것만 ───────────────────
def test_known_caps_come_from_enabled_route_modules(tmp_path, monkeypatch):
    app = new_code(tmp_path)
    ctx = app.state.api_context
    assert promo_routes.CAPS == (promo_usecase.CONFIRM_CAP,) == ("promo.confirm",)
    assert ctx.known_caps == ctx.projects.known_caps
    assert "promo.confirm" in ctx.known_caps
    assert all(doc_lock.is_cap(cap) for cap in ctx.known_caps)
    # 꺼진 기능의 규칙은 모른다
    off = rollback_app(tmp_path, off=("promo",))
    assert "promo.confirm" not in off.state.api_context.known_caps
    assert "promo.confirm" not in off.state.api_context.projects.known_caps
    # CAPS 를 적지 않은 코드(옛 코드)는 모른다 — 모으는 길 그대로
    monkeypatch.setattr(promo_routes, "CAPS", ())
    assert "promo.confirm" not in new_code(tmp_path).state.api_context.known_caps
    # 남의 기능 표식·꼴 밖 이름을 적으면 앱이 뜨지 않는다
    for bad in (("plans.confirm",), ("promo",), "promo.confirm", ("Promo.Confirm",)):
        monkeypatch.setattr(promo_routes, "CAPS", bad)
        with pytest.raises(ValueError):
            new_code(tmp_path)


async def test_code_without_the_caps_line_locks_the_doc(tmp_path, monkeypatch):
    """`forget` 대신 실제로 `CAPS` 줄이 없는 코드를 조립해도 같은 결과."""
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        made = await make_promo("start")(c, h, tmp_path)
    monkeypatch.setattr(promo_routes, "CAPS", ())
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        await assert_locked(c, h, made, label="연구과제 홍보문")
        # 그 코드는 표식을 단 새 문서도 만들지 못한다(자기가 모르는 표식) — 422, 저장 없음
        r = await c.post(
            "/v1/promo/ai/draft",
            json={"stage": "start", "kinds": ["news"], "project_id": made.project_id},
            headers=h,
        )
        assert r.status_code == 422, r.text
        docs = list(runs_dir(tmp_path).glob("*/_docs/*"))
        assert [p.name for p in docs] == [made.doc_id]


def test_rollback_helper_refuses_a_rule_nobody_knows(tmp_path):
    with pytest.raises(AssertionError):
        rollback_app(tmp_path, forget=("promo.confrim",))  # 오타 — 잊을 것이 없다
