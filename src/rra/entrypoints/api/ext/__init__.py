"""REST 확장 (ADR 0092) — 기능 하나 = 이 패키지의 모듈 하나.

    # src/rra/entrypoints/api/ext/<기능>.py
    def register(app: FastAPI, ctx: ApiContext) -> None:
        svc = ctx.services["<기능>"]                      # rra.compose_ext.<기능>.build 가 만든 것

        @app.post(f"{ctx.prefix}/<기능>/ai/draft")        # AI 를 부르는 POST 는 경로에 /ai/ 구간
        async def draft(request: Request, body: DraftIn) -> dict:
            who = ctx.require_staff(request)
            ...

`app.py` 는 `register_all(app, ctx)` 한 줄만 부른다. 모듈 이름 = 기능 이름(조립 확장 모듈·`/healthz
features`·웹 `FeatureManifest.id` 와 같다). 조립 확장이 None 을 돌려준 기능(꺼짐)은 `register` 를
부르지 않고, 그 기능의 주소(`PREFIXES`, 기본 `/v1/<모듈 이름>`)는 어떤 메서드로 와도 404 로 답한다.

과제 응답에 끼어드는 훅은 `register` 안에서 한 번 등록한다(이름 = 기능 이름, 겹치면 시작할 때 오류):
`ctx.add_project_field("<기능>", fn)`·`ctx.add_deadline_source("<기능>", fn)`·
`ctx.add_doc_access("<기능>", fn)`.

과제 폴더가 꺼져 있으면(`ctx.projects is None`) 과제에 기대는 기능은 등록되지 않는다 — 조립 확장이
있는 기능은 조립 쪽 판정(`NEEDS_PROJECTS`)을 따르고, 경로만 있는 모듈은 이 모듈의
`NEEDS_PROJECTS = False` 가 없으면 꺼진다. `projects` 는 예약된 이름이다.

되돌리기 안전(ADR 0108): 기능이 문서에 **새 확인 절차·저장 규칙**을 걸면 그 문서를 만들 때 표식을
달고(`meta = doc_lock.with_needs(meta, "<기능>.<규칙>")`) 경로 모듈에 `CAPS = ("<기능>.<규칙>", …)`
를 적는다. 틀은 켜진 기능의 `CAPS` 만 모은다(`ctx.learn_caps`) — 그 규칙을 모르는 코드(되돌린 옛
코드·꺼진 기능)에서는 그 문서가 잠긴다(읽기·고치기·내려받기 409, 지우기만 됨).

로직은 여기 두지 않는다 — 서비스 호출과 응답 모양 변환만(다른 경로 모듈과 같다). 어댑터를 직접
import 하지 않는다(계약 "api reaches adapters only through composition…").
"""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Iterable

from fastapi import FastAPI

from rra.domain.rules.project_docs import GuardRejected
from rra.entrypoints.api.context import ApiContext

__all__ = ["ApiContext", "block_prefixes", "ext_names", "register_all"]

EXT_PACKAGE = "rra.entrypoints.api.ext"
NOT_FOUND = "없는 경로입니다."
RESERVED_NAMES = frozenset({"projects"})  # 과제 폴더가 쓰는 이름 — 확장 모듈 이름으로 쓸 수 없다
_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]


def ext_names(package: str = EXT_PACKAGE) -> list[str]:
    """확장 패키지 안의 모듈 이름 (이름순, `_` 로 시작하는 것 제외). 패키지가 없으면 빈 목록."""
    try:
        pkg = importlib.import_module(package)
    except ModuleNotFoundError:
        return []
    paths = getattr(pkg, "__path__", None)
    if paths is None:
        return []
    return sorted(m.name for m in pkgutil.iter_modules(paths) if not m.name.startswith("_"))


def block_prefixes(app: FastAPI, ctx: ApiContext, prefixes: Iterable[str]) -> None:
    """꺼진 기능의 주소 — 그 앞머리 아래는 어떤 메서드로 와도 404 (정적 화면으로 안 넘어간다)."""

    async def gone() -> object:
        return ctx.problem(404, NOT_FOUND)

    for prefix in prefixes:
        base = "/" + prefix.strip("/")
        app.add_api_route(base, gone, methods=_METHODS, include_in_schema=False)
        app.add_api_route(base + "/{rest:path}", gone, methods=_METHODS, include_in_schema=False)


FEATURE_OFF = "이 기능이 꺼져 있어 이 문서를 만들거나 고칠 수 없습니다."


def _closed_guard(doc, content, who):  # noqa: ARG001 — 꺼진 기능의 문서 종류
    raise GuardRejected(FEATURE_OFF)


def register_all(app: FastAPI, ctx: ApiContext, *, package: str = EXT_PACKAGE) -> dict[str, bool]:
    """확장 모듈을 이름순으로 등록한다. 돌려주는 값은 {기능 이름: 켜짐}(`ctx.features` 에도 합친다).

    - `ctx.features[name]` 이 False(조립 확장이 None 을 돌려줌)면 등록하지 않고 주소를 404 로.
    - 조립 확장 없이 경로만 있는 모듈은 켜진 것으로 본다 — 다만 과제 폴더가 꺼져 있으면
      `NEEDS_PROJECTS = False` 를 적은 모듈만 켠다.
    - `register` 가 없는 모듈·예약된 이름(`projects`)의 모듈은 조립 오류다.
    - 모듈의 `DOC_KINDS`(그 기능이 가진 문서 종류): 켜졌으면 종류마다 `ctx.add_doc_guard` 가 있어야
      하고(없으면 조립 오류), 꺼졌으면 그 종류는 공용 경로로 만들거나 고칠 수 없다(422).
    - 모듈의 `CAPS`(그 기능이 아는 규칙 이름, ADR 0108): 켜진 기능의 것만 `ctx.learn_caps` 로
      모은다. 이름이 `<기능>.<규칙>` 꼴이 아니면 조립 오류. 꺼진 기능의 규칙은 모르는 것이다 —
      그 표식이 걸린 문서는 잠긴다(`ctx.learn_off_caps` 로 따로 적어 두어 화면 문구만 "이 문서를
      다루는 기능이 꺼져 있어"로 갈린다)."""
    out: dict[str, bool] = {}
    for name in ext_names(package):
        if name in RESERVED_NAMES:
            raise ValueError(f"{package}.{name}: 기능 이름 {name!r} 은 이미 쓰는 이름입니다.")
        module = importlib.import_module(f"{package}.{name}")
        register = getattr(module, "register", None)
        if not callable(register):
            raise TypeError(f"{package}.{name} 에 register(app, ctx) 가 없습니다.")
        if name in ctx.features:  # 조립 확장이 있는 기능 — 그쪽 판정을 따른다
            on = ctx.features[name]
        else:  # 경로만 있는 모듈
            on = ctx.projects is not None or not getattr(module, "NEEDS_PROJECTS", True)
        out[name] = on
        kinds = tuple(getattr(module, "DOC_KINDS", ()) or ())
        if on:
            register(app, ctx)
            ctx.learn_caps(name, getattr(module, "CAPS", ()))
            missing = [k for k in kinds if k not in ctx.doc_guards]
            if missing:  # 기능이 가진 문서 종류는 공용 경로로 규칙 없이 고칠 수 없게
                raise ValueError(
                    f"{package}.{name}: DOC_KINDS {missing} 에 저장 규칙(add_doc_guard)이 없습니다."
                )
        else:
            prefixes = getattr(module, "PREFIXES", None) or (f"{ctx.prefix}/{name}",)
            block_prefixes(app, ctx, prefixes)
            # 꺼진 기능의 규칙 — 모르는 것으로 두되(문서는 잠긴다) 잠긴 까닭을 "기능이 꺼져 있어"로
            ctx.learn_off_caps(name, getattr(module, "CAPS", ()))
            for kind in kinds:  # 꺼진 기능의 문서는 공용 경로로 만들거나 고치지 못한다
                ctx.add_doc_guard(name, kind, _closed_guard)
    ctx.features.update(out)
    return out
