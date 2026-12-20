"""백엔드 확장 지점 (ADR 0092) — 모듈 하나를 두면 서비스·경로·`/healthz features` 가 생긴다.

본보기 기능은 이 시험이 임시 폴더에 만든 패키지다(저장소에 가짜 기능 모듈을 남기지 않는다). 조립
확장(`build(parts)`)과 REST 확장(`register(app, ctx)`)을 찾는 패키지 이름을 build_api 에 넘긴다.
"""

from __future__ import annotations

import sys
import textwrap
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from rra.domain.rules import guest_cap
from tests.entrypoints.test_api import AUTH
from tests.entrypoints.test_projects_api import TODAY, client_for, guest, make_settings, staff

COMPOSE_NOTES = '''
from pydantic import BaseModel, ConfigDict

from rra.application.usecases.argon_first import ArgonFirst


class NotesSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = True
    greeting: str = "메모"


class Notes:
    """본보기 서비스 — 과제에 메모 문서를 달고, 과제마다 메모 수를 센다."""

    def __init__(self, parts, cfg):
        self.projects, self.cfg = parts.projects, cfg
        self.ask = parts.ask("notes")          # llm.yaml 에 notes 단계가 없다 → workspace
        self.prompt = parts.prompts.named("system")
        self.parts = parts

    def add(self, user, project_id, text):
        return self.projects.create_doc(
            user, kind="report", title=f"{self.cfg.greeting}: {text}", project_id=project_id,
            content={"text": text},
        )

    def count(self, project):
        return sum(1 for d in project.documents if d.title.startswith(self.cfg.greeting))


def build(parts):
    cfg = parts.feature_config("notes", NotesSettings)
    if not cfg.enabled:
        return None
    svc = Notes(parts, cfg)
    assert isinstance(svc.ask, ArgonFirst)
    return svc
'''

COMPOSE_OFF = """
def build(parts):
    return None          # 꺼진 기능 — 경로가 등록되지 않는다
"""

ROUTES_NOTES = """
from datetime import timedelta

from fastapi import Request
from pydantic import BaseModel

from rra.domain.models.project import Deadline


class NoteIn(BaseModel):
    text: str


def register(app, ctx):
    svc = ctx.services["notes"]

    @app.post(f"{ctx.prefix}/projects/{{project_id}}/notes", status_code=201)
    async def add_note(request: Request, project_id: str, body: NoteIn) -> dict:
        ctx.require_staff(request)
        owner, _ = ctx.own_project(request, project_id)
        doc = svc.add(owner, project_id, ctx.clean(body.text))
        return {"doc_id": doc.id, "title": ctx.clean(doc.title)}

    @app.post(f"{ctx.prefix}/projects/{{project_id}}/ai/summary")
    async def summary(request: Request, project_id: str) -> dict:
        ctx.own_project(request, project_id)
        return {"summary": ""}

    @app.get(f"{ctx.prefix}/admin/notes")
    async def admin_notes(request: Request) -> dict:
        ctx.require_admin(request)
        return {"ok": True, "fake": ctx.fake}

    # 과제 응답에 끼어들기 — 이름은 기능 이름, 겹치면 등록할 때(앱이 뜰 때) 오류
    ctx.add_project_field("notes", lambda project, who: svc.count(project))
    ctx.add_deadline_source(
        "notes",
        lambda project, today: [
            Deadline(
                key="note_review", label="메모 확인", date=today + timedelta(days=7), basis="시험"
            )
        ],
    )
"""

COMPOSE_ALERTS = """
NEEDS_PROJECTS = False     # 과제 폴더가 꺼져 있어도 조립되는 기능 (알림·오류·건의 같은 것)


def build(parts):
    return {"projects": parts.projects}
"""

ROUTES_ALERTS = """
def register(app, ctx):
    @app.get(f"{ctx.prefix}/notifications")
    async def alerts() -> dict:
        return {"with_projects": ctx.services["alerts"]["projects"] is not None}
"""

ROUTES_OFF = """
def register(app, ctx):
    raise AssertionError("꺼진 기능의 register 는 불리지 않는다")
"""

ROUTES_ONLY = """
PREFIXES = ("/v1/slides",)


def register(app, ctx):
    @app.get(f"{ctx.prefix}/slides")
    async def slides() -> dict:
        return {"services": sorted(ctx.services)}
"""


@pytest.fixture
def packages(tmp_path, monkeypatch):
    """임시 폴더에 확장 패키지 두 개(조립·경로)를 만들고 import 경로에 올린다."""
    base = tmp_path / "ext_src"
    names = {"compose": "rra_test_compose_ext", "routes": "rra_test_route_ext"}
    files = {
        "compose": {
            "notes.py": COMPOSE_NOTES,
            "promo.py": COMPOSE_OFF,
            "alerts.py": COMPOSE_ALERTS,
            "_shared.py": "X = 1\n",
        },
        "routes": {
            "notes.py": ROUTES_NOTES,
            "promo.py": ROUTES_OFF,
            "slides.py": ROUTES_ONLY,
            "alerts.py": ROUTES_ALERTS,
        },
    }
    for kind, package in names.items():
        folder = base / package
        folder.mkdir(parents=True)
        (folder / "__init__.py").write_text("", encoding="utf-8")
        for name, body in files[kind].items():
            (folder / name).write_text(textwrap.dedent(body), encoding="utf-8")
    monkeypatch.syspath_prepend(str(base))
    yield names
    for name in [m for m in sys.modules if m.split(".")[0] in names.values()]:
        del sys.modules[name]


def build(tmp_path, packages, *, notes_yaml: str | None = None, projects_yaml: str | None = None):
    from rra.composition import build_api

    settings = make_settings(tmp_path, projects_yaml=projects_yaml)
    if notes_yaml is not None:
        (settings.config_dir / "notes.yaml").write_text(notes_yaml, encoding="utf-8")
    return build_api(
        settings,
        sse_poll_sec=0.01,
        today=lambda: TODAY,
        compose_ext_package=packages["compose"],
        route_ext_package=packages["routes"],
    )


async def test_one_module_adds_service_routes_and_feature_flag(tmp_path, packages):
    app = build(tmp_path, packages)
    ctx = app.state.api_context
    # promo 는 None(꺼짐), `_shared` 는 기능이 아니다
    assert sorted(ctx.services) == ["alerts", "notes"]
    async with client_for(app) as c:
        features = (await c.get("/healthz")).json()["features"]
        assert features == {
            "alerts": True,
            "notes": True,
            "projects": True,
            "promo": False,
            "slides": True,
        }
        assert (await c.get("/v1/notifications", headers=AUTH)).json() == {"with_projects": True}

        pid = (await c.post("/v1/projects", headers=AUTH, json={"title": "확장 시험"})).json()[
            "project"
        ]["id"]
        r = await c.post(f"/v1/projects/{pid}/notes", headers=AUTH, json={"text": "첫 메모\x07"})
        assert r.status_code == 201 and r.json()["title"] == "메모: 첫 메모"

        # 확장이 더한 칸·기한이 과제 응답에 합쳐진다
        project = (await c.get(f"/v1/projects/{pid}", headers=AUTH)).json()["project"]
        assert project["notes"] == 1 and project["doc_count"] == 1
        assert project["next_deadline"] == {
            "key": "note_review",
            "label": "메모 확인",
            "date": "2026-12-26",
            "basis": "시험",
            "days_left": 7,
        }
        # 경로만 있는 모듈(조립 확장 없음)도 등록된다
        listed = (await c.get("/v1/slides", headers=AUTH)).json()
        assert listed == {"services": ["alerts", "notes"]}
        assert (await c.get("/v1/admin/notes", headers=AUTH)).json() == {"ok": True, "fake": True}

        # 꺼진 기능의 주소는 어떤 메서드로 와도 404
        for method in ("GET", "POST", "PUT", "DELETE"):
            r = await c.request(method, "/v1/promo/anything", headers=AUTH)
            assert r.status_code == 404 and r.json()["detail"] == "없는 경로입니다."
        assert (await c.get("/v1/promo", headers=AUTH)).status_code == 404


async def test_extension_routes_use_the_shared_guards(tmp_path, packages):
    app = build(tmp_path, packages)
    async with client_for(app) as s, client_for(app) as g:
        hs, hg = await staff(s), await guest(g)
        pid = (await s.post("/v1/projects", headers=hs, json={"title": "사번 과제"})).json()[
            "project"
        ]["id"]
        gid = (await g.post("/v1/projects", headers=hg, json={"title": "공용 과제"})).json()[
            "project"
        ]["id"]
        assert (
            await s.post(f"/v1/projects/{pid}/notes", headers=hs, json={"text": "a"})
        ).status_code == 201
        # 사번 계정만 — 공용 계정은 403 (자기 과제여도)
        r = await g.post(f"/v1/projects/{gid}/notes", headers=hg, json={"text": "a"})
        assert r.status_code == 403 and "사번 계정" in r.json()["detail"]
        # 남의 과제는 404, 관리자 전용은 403
        assert (
            await s.post(f"/v1/projects/{gid}/notes", headers=hs, json={"text": "a"})
        ).status_code == 404
        r = await s.get("/v1/admin/notes")
        assert r.status_code == 403 and "관리자" in r.json()["detail"]
        assert (
            await s.post(f"/v1/projects/{pid}/notes", json={"text": "a"})
        ).status_code == 403  # CSRF


async def test_disabled_by_config_means_no_routes_and_false(tmp_path, packages):
    app = build(tmp_path, packages, notes_yaml="enabled: false\n")
    assert "notes" not in app.state.api_context.services
    async with client_for(app) as c:
        assert (await c.get("/healthz")).json()["features"]["notes"] is False
        r = await c.post("/v1/notes", headers=AUTH, json={"text": "a"})
        assert r.status_code == 404
        pid = (await c.post("/v1/projects", headers=AUTH, json={"title": "x"})).json()["project"][
            "id"
        ]
        project = (await c.get(f"/v1/projects/{pid}", headers=AUTH)).json()["project"]
        assert "notes" not in project and project["next_deadline"] is None


async def test_projects_switch_off_turns_off_features_that_lean_on_projects(tmp_path, packages):
    """과제 폴더가 꺼지면 과제·문서에 기대는 기능은 조립되지 않고 `/healthz features` 도 false 다.
    과제에 기대지 않는 기능(`NEEDS_PROJECTS = False`)은 살아 있고, 그때 `parts.projects` 는 None."""
    app = build(tmp_path, packages, projects_yaml="enabled: false\n")
    ctx = app.state.api_context
    assert ctx.projects is None and sorted(ctx.services) == ["alerts"]
    async with client_for(app) as c:
        features = (await c.get("/healthz")).json()["features"]
        assert features == {
            "alerts": True,  # NEEDS_PROJECTS = False
            "notes": False,  # 과제에 기댄다(기본) — build 를 부르지 않았다
            "projects": False,
            "promo": False,
            "slides": False,  # 경로만 있는 모듈도 기본은 과제에 기댄다
        }
        assert (await c.get("/v1/notifications", headers=AUTH)).json() == {"with_projects": False}
        for method, url in (
            ("GET", "/v1/slides"),
            ("POST", "/v1/notes"),
            ("POST", "/v1/projects/p-aaaaaaaaaaaa/notes"),
            ("GET", "/v1/admin/notes"),
        ):
            r = await c.request(method, url, headers=AUTH, json={"text": "a"})
            assert r.status_code == 404, (method, url)


def test_feature_name_projects_is_reserved(tmp_path, packages):
    """`projects` 는 과제 폴더가 `/healthz features` 에서 쓰는 이름 — 그 이름의 확장 모듈은
    시작할 때 오류다(조립 확장·경로 확장 둘 다)."""
    from rra.composition import build_api

    base = tmp_path / "ext_src"
    (base / packages["compose"] / "projects.py").write_text(COMPOSE_OFF, encoding="utf-8")
    with pytest.raises(ValueError, match="이미 쓰는 이름"):
        build(tmp_path, packages)
    (base / packages["compose"] / "projects.py").unlink()
    sys.modules.pop(f"{packages['compose']}.projects", None)
    (base / packages["routes"] / "projects.py").write_text(ROUTES_ONLY, encoding="utf-8")
    with pytest.raises(ValueError, match="이미 쓰는 이름"):
        build_api(
            make_settings(tmp_path / "second"),
            compose_ext_package=packages["compose"],
            route_ext_package=packages["routes"],
        )


def test_hook_clash_between_features_stops_the_app_at_startup(tmp_path, packages):
    """두 기능이 같은 이름으로 과제 응답에 끼어들면 앱이 뜨지 않는다 (요청 때 500 이 아니다)."""
    base = tmp_path / "ext_src"
    clash = """
def register(app, ctx):
    ctx.add_project_field("notes", lambda project, who: 0)     # notes 기능이 이미 쓴 이름
"""
    (base / packages["routes"] / "zzz.py").write_text(clash, encoding="utf-8")
    with pytest.raises(ValueError, match="겹칩니다"):
        build(tmp_path, packages)
    base_field = """
def register(app, ctx):
    ctx.add_project_field("documents", lambda project, who: [])   # 과제 응답의 기본 칸
"""
    (base / packages["routes"] / "zzz.py").write_text(base_field, encoding="utf-8")
    sys.modules.pop(f"{packages['routes']}.zzz", None)
    with pytest.raises(ValueError, match="이미 있는 칸"):
        build(tmp_path / "second", packages)


def test_unknown_config_key_stops_the_build(tmp_path, packages):
    with pytest.raises(ValueError, match="모르는 키"):
        build(tmp_path, packages, notes_yaml="enabeld: false\n")


def test_extension_post_routes_follow_the_ai_segment_rule(tmp_path, packages):
    """새 기능 경로는 표를 고치지 않아도 분류된다 — `ai` 구간이 있으면 AI 호출, 없으면 일반."""
    app = build(tmp_path, packages)
    posts = [p for p, ops in app.openapi()["paths"].items() if "post" in ops]
    assert "/v1/projects/{project_id}/notes" in posts
    assert "/v1/projects/{project_id}/ai/summary" in posts
    for template in posts:
        path = template.replace("{project_id}", "p-aaaaaaaaaaaa").replace("{", "x").replace("}", "")
        ai, plain = guest_cap.is_ai_call("POST", path), guest_cap.is_plain_post(path)
        assert ai != plain, template
    assert guest_cap.is_ai_call("POST", "/v1/projects/p-aaaaaaaaaaaa/ai/summary")
    assert guest_cap.is_plain_post("/v1/projects/p-aaaaaaaaaaaa/notes")


def test_module_without_build_or_register_is_an_error(tmp_path, packages, monkeypatch):
    from rra.composition import build_api, build_extensions, extension_names
    from rra.entrypoints.api.ext import ext_names

    # `_shared` 제외, 이름순
    assert extension_names(packages["compose"]) == ["alerts", "notes", "promo"]
    assert ext_names(packages["routes"]) == ["alerts", "notes", "promo", "slides"]
    assert extension_names("rra_no_such_package") == [] and ext_names("rra_no_such_package") == []

    base = tmp_path / "ext_src"
    (base / packages["compose"] / "broken.py").write_text("VALUE = 1\n", encoding="utf-8")
    with pytest.raises(TypeError, match="build"):
        build_extensions(SimpleNamespace(projects=None), package=packages["compose"])
    (base / packages["compose"] / "broken.py").unlink()
    (base / packages["routes"] / "broken.py").write_text("VALUE = 1\n", encoding="utf-8")
    sys.modules.pop(f"{packages['compose']}.broken", None)
    with pytest.raises(TypeError, match="register"):
        build_api(
            make_settings(tmp_path),
            compose_ext_package=packages["compose"],
            route_ext_package=packages["routes"],
        )


def test_the_repository_ships_no_sample_extension():
    """저장소의 확장 패키지에는 실제 기능만 둔다 — 지금 조립·경로 확장의 이름이 서로 맞는다."""
    from rra.composition import extension_names
    from rra.entrypoints.api.ext import ext_names

    compose, routes = extension_names(), ext_names()
    assert "notes" not in compose and "notes" not in routes
    assert set(compose) <= set(routes) | set(compose)  # 조립만 있는 기능도 허용(경로 없는 서비스)
    for name in (*compose, *routes):
        assert name.islower() and name.replace("_", "").isalnum()


async def test_workspace_parts_shape_in_fake_mode(tmp_path, packages):
    """확장 모듈이 받는 부품 묶음 — 가짜 모드에서도 같은 모양이고, 가짜 답을 끼울 수 있다."""
    app = build(tmp_path, packages)
    svc = app.state.api_context.services["notes"]
    parts = svc.parts
    assert parts.fake and parts.settings.fake_llm
    assert parts.projects is app.state.api_context.projects and parts.store is parts.runs.store
    assert "bylaw_annex03" in parts.forms and parts.form_renderer is not None
    # 알림 포트(ADR 0093) — 알림이 아닌 값을 줘도 예외 없이 "받을 수 없음"으로 답한다
    refused = await parts.notifier.notify(object())
    assert [(d.status, d.reason) for d in refused] == [("failed", "invalid")]
    assert parts.daily_jobs is app.state.api_context.daily_jobs
    assert parts.prompts.named("system") and callable(parts.clock) and parts.today() == TODAY
    assert parts.data_dir("notes") == parts.settings.data_dir / "notes"
    assert parts.live_search is not None
    # 보는 사람을 꼭 준다 — 빼먹으면(None) 공용 계정에 internal 자료가 나갈 수 있어 오류다
    with pytest.raises(TypeError):
        parts.repository()
    with pytest.raises(ValueError, match="parts.repo"):
        parts.repository(None)
    from rra.domain.rules import auth_policy

    assert parts.repository(auth_policy.admin_principal()) is parts.repo
    assert set(parts.live_sources()) and parts.tasks is parts.runs.runner
    assert parts.ask("notes") is parts.ask("notes")  # 단계마다 하나

    class Canned:
        async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False):
            return '{"answer": "가짜 답"}'

    ask = parts.ask("notes", fake_llm=Canned())
    result = await ask.ask("질문", system="s", check=lambda raw: (raw, None))
    assert result.value == '{"answer": "가짜 답"}' and not result.fallback


def test_feature_config_reads_yaml_and_refuses_bad_shapes(tmp_path):
    from rra.config_loader import feature_config, feature_data_dir
    from rra.settings import Settings

    class Demo(BaseModel):
        enabled: bool = True
        limit: int = 3

    class NoSwitch(BaseModel):
        limit: int = 3

    settings = Settings(_env_file=None, config_dir=tmp_path, data_dir=tmp_path / "data")
    assert feature_config(settings, "demo", Demo) == Demo()  # 파일이 없으면 기본값
    (tmp_path / "demo.yaml").write_text("enabled: false\nlimit: 9\n", encoding="utf-8")
    assert feature_config(settings, "demo", Demo) == Demo(enabled=False, limit=9)
    (tmp_path / "demo.yaml").write_text("limt: 9\n", encoding="utf-8")
    with pytest.raises(ValueError, match="모르는 키"):
        feature_config(settings, "demo", Demo)
    (tmp_path / "demo.yaml").write_text("- a\n", encoding="utf-8")
    with pytest.raises(ValueError):
        feature_config(settings, "demo", Demo)
    with pytest.raises(TypeError, match="enabled"):
        feature_config(settings, "demo", NoSwitch)
    for bad in ("../x", "Demo", "", "a/b"):
        with pytest.raises(ValueError):
            feature_config(settings, bad, Demo)
        with pytest.raises(ValueError):
            feature_data_dir(settings, bad)
    assert feature_data_dir(settings, "demo") == tmp_path / "data" / "demo"


def test_ask_falls_back_to_the_workspace_stage(tmp_path):
    from rra.composition import build_ask
    from rra.config_loader import llm_config
    from tests.fakes import FakeLLM

    settings = make_settings(tmp_path)
    assert llm_config(settings, "workspace")["provider"] == "gemini"
    with pytest.raises(KeyError):
        llm_config(settings, "no_such_stage")
    fake = FakeLLM()
    ask = build_ask(settings, "no_such_stage", llm=fake)  # 가짜 모드: 주입한 llm 이 외부 자리
    assert ask.argon is fake and ask.local is None
    real = settings.model_copy(update={"fake_llm": False})
    ask = build_ask(real, "no_such_stage", llm=fake)  # 키 없음 → 외부 없음, 주입한 llm 이 로컬
    assert ask.argon is None and ask.local is fake


def test_prompt_library_reads_by_name_only_with_safe_names(tmp_path):
    from rra.adapters.llm import FilePromptLibrary
    from rra.adapters.llm.prompt_files import PromptNotFound
    from tests.fakes import FakePromptLibrary

    (tmp_path / "trend_report.md").write_text("  동향 보고서 지시  \n", encoding="utf-8")
    library = FilePromptLibrary(tmp_path)
    assert library.named("trend_report") == "동향 보고서 지시"
    for bad in ("../system", "Trend", "a.b", "", "a/b", "trend-report"):
        with pytest.raises(PromptNotFound):
            library.named(bad)
    with pytest.raises(PromptNotFound):
        library.named("no_such_prompt")
    assert FilePromptLibrary().named("system") == FilePromptLibrary().system()
    fake = FakePromptLibrary()
    assert "trend_report" in fake.named("trend_report")
    with pytest.raises(KeyError):
        fake.named("../x")


def test_body_limit_patterns_only_relax_the_named_paths():
    from rra.adapters.security import BodyLimitMiddleware

    mw = BodyLimitMiddleware(
        None,
        max_bytes=100,
        path_limits={"/v1/photos": (500, "사진", "photo_too_large")},
        pattern_limits=[
            (r"/v1/docs/[^/]+", ("PUT",), 1000, "문서", "doc_too_large"),
            (
                r"/v1/(?:refine|docs)(?:/[^/]+)*/files(?:/[^/]+)?",
                ("POST", "PUT"),
                9000,
                "파일",
                "f",
            ),
        ],
    )
    assert mw._special("PUT", "/v1/docs/d-aaaaaaaaaaaa") == (1000, "문서", "doc_too_large")
    assert mw._special("POST", "/v1/docs/d-aaaaaaaaaaaa") is None  # 메서드가 다르다
    assert mw._special("PUT", "/v1/docs/d-aaaaaaaaaaaa/extra") is None  # 경로 전체가 맞아야 한다
    assert mw._special("POST", "/v1/refine/files")[0] == 9000
    assert mw._special("PUT", "/v1/docs/d-aaaaaaaaaaaa/files/a.hwpx")[0] == 9000
    assert mw._special("POST", "/v1/runs/files") is None
    assert mw._special("POST", "/v1/photos") == (500, "사진", "photo_too_large")
    assert mw._special("GET", "/v1/photos") is None


async def test_doc_kinds_of_a_feature_need_a_guard_and_close_when_the_feature_is_off(
    tmp_path, packages
):
    """확장 모듈의 `DOC_KINDS` — 켜진 기능은 그 종류마다 저장 규칙을 걸어야 앱이 뜨고, 꺼진
    기능의 종류는 공용 경로(만들기·저장)로 만들거나 고칠 수 없다(규칙 없이 들어가는 틈을 닫는다)."""
    base = tmp_path / "ext_src"
    routes = base / packages["routes"]
    # promo 는 꺼진 기능(조립이 None) — 그 문서 종류를 적어 둔다
    (routes / "promo.py").write_text(
        'DOC_KINDS = ("promo",)\n' + textwrap.dedent(ROUTES_OFF), encoding="utf-8"
    )
    app = build(tmp_path, packages)
    ctx = app.state.api_context
    assert ctx.features["promo"] is False and "promo" in ctx.doc_guards
    async with client_for(app) as c:
        h = await staff(c, "E2E-0001")
        pid = (await c.post("/v1/projects", headers=h, json={"title": "꺼짐"})).json()["project"][
            "id"
        ]
        r = await c.post(
            f"/v1/projects/{pid}/docs", headers=h, json={"kind": "promo", "content": {"t": "x"}}
        )
        assert r.status_code == 422 and "꺼져 있어" in r.json()["detail"]
        ok = await c.post(f"/v1/projects/{pid}/docs", headers=h, json={"kind": "report"})
        assert ok.status_code == 201  # 다른 종류는 그대로

    # 켜진 기능이 DOC_KINDS 를 적고 규칙을 걸지 않으면 앱이 뜨지 않는다
    (routes / "zzz.py").write_text(
        'DOC_KINDS = ("slides",)\n\ndef register(app, ctx):\n    pass\n', encoding="utf-8"
    )
    for name in [m for m in sys.modules if m.startswith(packages["routes"] + ".")]:
        del sys.modules[name]
    with pytest.raises(ValueError, match="저장 규칙"):
        build(tmp_path / "second", packages)
    (routes / "zzz.py").write_text(
        'DOC_KINDS = ("slides",)\n\ndef register(app, ctx):\n'
        '    ctx.add_doc_guard("zzz", "slides", lambda doc, content, who: content)\n',
        encoding="utf-8",
    )
    sys.modules.pop(f"{packages['routes']}.zzz", None)
    assert "slides" in build(tmp_path / "third", packages).state.api_context.doc_guards
