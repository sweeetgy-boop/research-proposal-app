"""REST 확장이 받는 문맥 (ADR 0092) — `rra.entrypoints.api.ext.<기능>.register(app, ctx)`.

`create_app` 이 한 번 만들어 과제 폴더 경로(`project_routes`)와 모든 확장 모듈에 넘긴다. 기능은
`app.py` 를 고치지 않고 여기 있는 것만으로 경로를 단다:

- 누구인가: `who(request)`(Principal), `owner_key(request)`(저장소 키), `require_login`·
  `require_staff`(사번 계정·관리자)·`require_admin`(관리자 토큰) — 아니면 401/403.
- 소유 확인: `own_run`(제안서)·`own_project`(과제)·`own_doc`(작업 문서 — 소유자와 관리자만) —
  남의 것·없는 것은 404. 관리자는 소유자를 찾아 그 키로 연다(제안서와 같은 규칙).
  `read_doc` 은 공유받은 사람에게도 **지금 버전의 본문**을 연다(`DocView.shared`) — 옛 버전·버전
  목록·첨부·소유자의 과제는 `own_doc` 으로만. 판정은 `domain/rules/project_docs.access`·`allows`.
- 응답: `clean(text)`·`clean_data(value)`(제어 문자 제거 — 사용자 글·AI 글은 이것을 거친다),
  `problem(status, detail, code=None)`(problem+json).
- 서비스: `services["<기능>"]`(조립 확장 `rra.compose_ext.<기능>.build` 가 만든 것), `projects`
  (ProjectManager — 과제 폴더가 꺼져 있으면 None), `runs`(RunManager), `forms`·`form_renderer`,
  `notifier`.
- 과제 응답에 끼어들기(등록은 `register` 안에서 한 번, 이름 = 기능 이름):
  - `add_project_field(name, fn)` — 과제 응답에 `name` 칸을 더한다. `fn(project, principal) -> 값`.
  - `add_deadline_source(name, fn)` — 과제의 기한에 합친다. `fn(project, today) -> list[Deadline]`.
  - `add_doc_access(name, fn)` — 소유자가 아닌 사람이 그 문서를 읽을 수 있는가(공유).
    `fn(doc, principal) -> bool`.
  - `add_shared_content(name, kind, fn)` — 공유로 열린 그 종류의 문서에서 보일 내용만 남긴다.
  - `add_doc_guard(name, kind, fn)` — 공용 경로(`POST /v1/projects/{id}/docs`·`PUT /v1/docs/{id}`)로
    그 종류의 문서 내용을 만들거나 고칠 때 기능의 규칙을 거친다. `fn(doc|None, content, principal)
    -> 저장할 content`(만들 때 doc 은 None — 부작용 없는 동기 함수), 받지 않으면
    `domain.rules.project_docs.GuardRejected(화면 문구)` → 422. 종류마다 하나(한 기능이 여러
    종류에 걸 수 있다). 그 밖의 예외(다른 ValueError·검증 오류 포함)·dict 가 아닌 값은
    **받지 않음**(422, 일반 문구) — 검사가 깨져 검사 없이 저장되는 일도, 내부 문구가 화면에
    새는 일도 없게. 확장 모듈이 `DOC_KINDS = ("<종류>", …)` 를 적으면, 켜졌을 때는 그 종류마다
    규칙을 걸어야 앱이 뜨고 꺼졌을 때는 그 종류를 공용 경로로 만들거나 고칠 수 없다.
- 알림(ADR 0093): `await ctx.notifier.notify(Notification(…))` — 예외를 내지 않는다.
  `add_daily_job(name, fn, label="")` — 하루 한 번 할 일(`async fn(today) -> None`, **알림용** —
  자료 수집에 쓰지 않는다). API 가 떠 있는 동안 정한 시각 뒤에 그날 한 번 돈다(`DailyJobs`).
  이름이 기본 칸이나 다른 기능과 겹치면 **등록할 때** 오류다(앱이 뜨지 않는다). 요청 중에 훅이
  예외를 내면 그 훅만 건너뛰고(공유는 "열지 않음") 기능 이름을 로그에 남긴다 — 한 기능의 잘못이
  과제 목록·폴더 전체를 500 으로 만들지 않는다.
- 잠긴 문서(ADR 0108, `domain/rules/doc_lock`): 이 코드가 모르는 종류의 문서·모르는 규칙
  (`meta.needs`)이 걸린 문서는 `own_doc`·`read_doc` 이 **409 `code=doc_locked`**(`DocLockedProblem`
  — 권한을 먼저 보고, 볼 수 있는 사람에게만 409 · 그 밖은 같은 404)로 답한다. 기능 경로는
  문서를 이 둘로만 얻으므로 따로 할 일이 없다. 지우기만 `own_doc(…, allow_locked=True)` 로 겉만
  남긴 문서(내용·meta 없음)를 받는다. 아는 규칙은 기능 경로 모듈의 `CAPS = ("<기능>.<규칙>", …)`
  — `register_all` 이 켜진 기능의 것만 `learn_caps` 로 모아 `known_caps`·ProjectManager 에 알린다.
"""

from __future__ import annotations

import inspect
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from rra.application.ports import DocNotFound, DocUnreadable, ProjectNotFound, ProjectUnreadable
from rra.application.services.project_manager import DocLocked
from rra.domain.models import Principal
from rra.domain.models.project import Deadline, Project, WorkDoc, is_known_kind
from rra.domain.rules import doc_lock as lock_rules
from rra.domain.rules import project_deadlines as deadline_rules
from rra.domain.rules import project_docs as doc_rules
from rra.domain.rules.project_docs import GuardRejected
from rra.domain.rules.project_ids import is_doc_id, is_project_id

PROJECT_NOT_FOUND = "과제를 찾을 수 없습니다."
DOC_NOT_FOUND = "문서를 찾을 수 없습니다."
PROJECT_UNREADABLE = "이 과제를 읽을 수 없습니다. 관리자에게 알려 주십시오."
DOC_UNREADABLE = "이 문서를 읽을 수 없습니다. 관리자에게 알려 주십시오."
UNREADABLE_STATUS = 409
STAFF_ONLY = "사번 계정으로 로그인하면 쓸 수 있습니다."
ADMIN_ONLY = "관리자만 쓸 수 있습니다."
LOGIN_NEEDED = "로그인이 필요합니다."

logger = logging.getLogger("rra.api.projects")
_HOOK_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")

# 과제 응답에 칸 하나를 더하는 함수 — (과제, 보는 사람) → 값
ProjectField = Callable[[Project, Principal], Any]
# 과제의 기한을 더하는 함수 — (과제, 오늘) → 기한 목록
DeadlineSource = Callable[[Project, date], list[Deadline]]
# 소유자가 아닌 사람이 그 문서를 읽을 수 있는가 — (문서, 보는 사람) → bool
DocAccess = Callable[[WorkDoc, Principal], bool]
# 하루 한 번 할 일 — async (오늘) → None
DailyJob = Callable[[date], Awaitable[None]]
# 공용 경로로 문서 내용을 만들거나 고칠 때의 기능 규칙
# — (지금 문서|None, 새 내용, 사람) → 저장할 내용
DocGuard = Callable[[WorkDoc | None, dict[str, Any], Principal], dict[str, Any]]
LOCK_LOG_MAX = 5000  # 잠긴 문서 로그를 한 번만 남기려고 기억하는 (문서, 까닭) 수
# 공유로 열린 문서에서 받은 사람에게 보일 내용만 남기는 규칙 — (내용) → 내용
SharedContent = Callable[[dict[str, Any]], dict[str, Any]]
DOC_GUARD_FAILED = "이 문서는 이 경로로 저장할 수 없습니다."
_GUARD_DETAIL_MAX = 300


def _hook_failed(kind: str, feature: str, exc: BaseException) -> None:
    """훅 하나가 요청 중에 예외를 냈다 — 기능 이름과 예외 종류만 남긴다(메시지·내용 없음)."""
    logger.warning(
        "api.projects.hook_failed kind=%s feature=%s error=%s", kind, feature, type(exc).__name__
    )


class ApiProblem(Exception):
    """problem+json 으로 나갈 오류 — 갈래(code)가 있는 것. `create_app` 이 응답으로 바꾼다."""

    def __init__(self, status: int, detail: str, code: str | None = None):
        super().__init__(detail)
        self.status, self.detail, self.code = status, detail, code


class DocLockedProblem(ApiProblem):
    """잠긴 문서(ADR 0108) — 409 `code=doc_locked`. `doc` 은 겉만 남긴 문서(내용·meta 없음) —
    과제 폴더 경로가 응답에 제목·종류를 붙인다(`project_routes`). 그 문서를 볼 수 있는
    사람(주인·관리자·공유받은 사람)에게만 낸다."""

    def __init__(self, doc: WorkDoc, reason: str):
        # 문구는 까닭에 따라 둘 — 꺼진 기능이면 "기능이 꺼져 있어", 그 밖은 "더 새 버전의 문서"
        super().__init__(
            UNREADABLE_STATUS, lock_rules.lock_message(reason), code=lock_rules.LOCKED_CODE
        )
        self.doc, self.reason = doc, reason


@dataclass(frozen=True)
class DocView:
    """`read_doc` 이 돌려주는 것 — `shared` 면 공유로 열린 남의 문서(지금 버전의 본문만 쓴다)."""

    owner: str
    doc: WorkDoc
    shared: bool = False


@dataclass
class ApiContext:
    api_version: str
    who: Callable[[Request], Principal]
    owner_key: Callable[[Request], str]
    clean: Callable[[str], str]
    problem: Callable[..., JSONResponse]
    own_run: Callable[[Request, str], Awaitable[tuple[str, str]]]
    runs: Any = None  # RunManager
    projects: Any = None  # ProjectManager (과제 폴더가 꺼져 있으면 None)
    forms: dict[str, Any] = field(default_factory=dict)  # {서식 id: FormSpec}
    form_renderer: Any = None  # FormRendererPort
    notifier: Any = None
    services: dict[str, Any] = field(default_factory=dict)  # {기능 이름: 서비스}
    features: dict[str, bool] = field(default_factory=dict)  # /healthz features
    today: Callable[[], date] = date.today
    fake: bool = False
    reserved_fields: frozenset[str] = frozenset()  # 과제 응답의 기본 칸 (project_routes 가 채운다)
    project_fields: dict[str, ProjectField] = field(default_factory=dict)
    deadline_sources: dict[str, DeadlineSource] = field(default_factory=dict)
    doc_access: dict[str, DocAccess] = field(default_factory=dict)
    daily_jobs: Any = None  # DailyJobs (알림이 조립되지 않은 시험 앱에서는 None)
    daily_job_fns: dict[str, DailyJob] = field(default_factory=dict)
    doc_guards: dict[str, tuple[str, DocGuard]] = field(default_factory=dict)  # {종류: (기능, fn)}
    shared_contents: dict[str, SharedContent] = field(default_factory=dict)  # {종류: fn}
    known_caps: frozenset[str] = frozenset()  # 이 앱이 아는 규칙 이름 (ADR 0108 — `learn_caps`)
    off_caps: frozenset[str] = frozenset()  # 꺼진 기능의 규칙 이름 — 잠금은 그대로, 문구만 갈린다
    lock_logged: set[tuple[str, str]] = field(default_factory=set)  # 로그에 남긴 (문서, 까닭)

    @property
    def prefix(self) -> str:
        """경로 앞머리 — `f"{ctx.prefix}/trends"` → "/v1/trends"."""
        return f"/{self.api_version}"

    # ── 과제 응답에 끼어들기 (등록 — 겹치면 여기서 오류) ───────
    @staticmethod
    def _hook_name(name: str, table: dict[str, Any], what: str) -> str:
        if not isinstance(name, str) or not _HOOK_NAME.fullmatch(name):
            raise ValueError(f"{what} 이름은 소문자로 시작하는 소문자·숫자·밑줄입니다: {name!r}")
        if name in table:
            raise ValueError(f"{what} 이름이 겹칩니다: {name}")
        return name

    def add_project_field(self, name: str, fn: ProjectField) -> None:
        """과제 응답에 `name` 칸을 더한다 (`project[name] = fn(project, principal)`). 기본 칸·다른
        기능의 칸과 겹치면 ValueError. 요청 중에 fn 이 예외를 내면 그 칸만 빠진다."""
        self._hook_name(name, self.project_fields, "과제 응답 칸")
        if name in self.reserved_fields:
            raise ValueError(f"과제 응답에 이미 있는 칸입니다: {name}")
        self.project_fields[name] = fn

    def add_deadline_source(self, name: str, fn: DeadlineSource) -> None:
        """과제의 기한에 합칠 기한을 내는 함수. 요청 중에 fn 이 예외를 내면 그 기능의 기한만 빠지고,
        이미 있는 key 와 겹치는 기한은 버린다(둘 다 로그에 기능 이름)."""
        self.deadline_sources[self._hook_name(name, self.deadline_sources, "기한")] = fn

    def add_doc_access(self, name: str, fn: DocAccess) -> None:
        """소유자가 아닌 사람에게 문서를 여는 판정(공유). 예외를 내면 "열지 않음"으로 본다."""
        self.doc_access[self._hook_name(name, self.doc_access, "문서 읽기 판정")] = fn

    def add_shared_content(self, name: str, kind: str, fn: SharedContent) -> None:
        """공유로 열린 `kind` 문서의 내용에서 받은 사람에게 보일 것만 남기는 규칙(순수 함수).
        종류마다 하나. `read_doc` 이 적용하므로 공유로 열리는 모든 경로에 걸린다
        — 주인·관리자는 그대로다."""
        if not isinstance(name, str) or not _HOOK_NAME.fullmatch(name):
            raise ValueError(f"공유 내용 규칙 이름이 맞지 않습니다: {name!r}")
        if not is_known_kind(kind) or kind in self.shared_contents:
            raise ValueError(f"공유 내용 규칙을 걸 수 없는 문서 종류입니다: {kind!r}")
        self.shared_contents[kind] = fn

    def _shared_doc(self, doc: WorkDoc) -> WorkDoc:
        """규칙이 걸린 종류면 보일 것만 남긴 문서. 예외면 빈 내용(원문을 내지 않는다)."""
        fn = self.shared_contents.get(doc.kind)
        if fn is None:
            return doc
        try:
            content = fn(dict(doc.content or {}))
        except Exception as exc:  # noqa: BLE001 — 걸러 내지 못한 내용은 내보내지 않는다
            _hook_failed("shared_content", doc.kind, exc)
            content = {}
        return doc.model_copy(update={"content": content})

    def add_doc_guard(self, name: str, kind: str, fn: DocGuard) -> None:
        """공용 경로로 `kind` 문서의 내용을 만들거나 고칠 때 거칠 기능 규칙을 건다. 종류마다 하나 —
        같은 종류에 두 번 걸거나, 모르는 종류·제안서(`proposal`)·async 함수를 걸면 ValueError
        (앱이 뜰 때). `name` 은 기능 이름(로그용 — 한 기능이 여러 종류에 걸어도 된다)."""
        if not isinstance(name, str) or not _HOOK_NAME.fullmatch(name):
            raise ValueError(
                f"문서 저장 규칙 이름은 소문자로 시작하는 소문자·숫자·밑줄입니다: {name!r}"
            )
        if not is_known_kind(kind) or kind == "proposal":
            raise ValueError(f"저장 규칙을 걸 수 없는 문서 종류입니다: {kind!r}")
        if kind in self.doc_guards:
            raise ValueError(f"이 문서 종류에는 이미 저장 규칙이 있습니다: {kind}")
        if not callable(fn) or inspect.iscoroutinefunction(fn):
            raise ValueError(f"저장 규칙은 동기 함수여야 합니다: {name}")
        self.doc_guards[kind] = (name, fn)

    def guard_content(
        self, kind: str, doc: WorkDoc | None, content: dict[str, Any], who: Principal
    ) -> dict[str, Any]:
        """공용 경로의 문서 내용 검사 — 규칙이 없는 종류는 그대로.
        받지 않으면 HTTPException(422)."""
        found = self.doc_guards.get(kind)
        if found is None:
            return content
        name, fn = found
        try:
            out = fn(doc, content, who)
        except GuardRejected as exc:  # 규칙이 화면 문구로 준 거절 이유
            detail = self.clean(str(exc))[:_GUARD_DETAIL_MAX].strip() or DOC_GUARD_FAILED
            raise HTTPException(422, detail) from None
        except Exception as exc:  # noqa: BLE001 — 검사가 깨지면 받지 않는다(문구는 일반 문구)
            _hook_failed("doc_guard", name, exc)
            raise HTTPException(422, DOC_GUARD_FAILED) from None
        if not isinstance(out, dict):
            _hook_failed("doc_guard", name, TypeError("dict 가 아닌 값"))
            raise HTTPException(422, DOC_GUARD_FAILED)
        return out

    def learn_caps(self, feature: str, caps: Any) -> None:
        """켜진 기능이 아는 규칙 이름(`CAPS`)을 더한다 — 그 표식(`meta.needs`)이 걸린 문서를 이 앱이
        다룰 수 있다(ADR 0108). 이름은 `<기능>.<규칙>` 꼴이고 자기 기능 이름으로 시작해야 한다
        (아니면 ValueError — 앱이 뜰 때). 꺼진 기능의 것은 부르지 않는다(모르는 규칙 = 잠금)."""
        if not isinstance(feature, str) or not _HOOK_NAME.fullmatch(feature):
            raise ValueError(f"기능 이름은 소문자로 시작하는 소문자·숫자·밑줄입니다: {feature!r}")
        self.set_known_caps(self.known_caps | set(lock_rules.clean_caps(feature, caps)))

    def set_known_caps(self, caps: Any) -> None:
        """아는 규칙 목록을 통째로 정한다 — ProjectManager(잠금이 걸리는 한 곳)에도 알린다.
        되돌리기 시험이 "그 규칙을 모르는 옛 코드"를 흉내 낼 때 쓴다."""
        self.known_caps = frozenset(caps)
        if self.projects is not None:
            self.projects.know(self.known_caps, self.off_caps)

    def learn_off_caps(self, feature: str, caps: Any) -> None:
        """**꺼진** 기능이 적은 규칙 이름 — 아는 것으로 치지 않는다(그 표식의 문서는 잠긴다). 잠긴
        까닭만 "이 문서를 다루는 기능이 꺼져 있어"로 갈린다(`doc_lock.LockReason.FEATURE_OFF`)."""
        self.off_caps = self.off_caps | set(lock_rules.clean_caps(feature, caps))
        self.set_known_caps(self.known_caps)

    def add_daily_job(self, name: str, fn: DailyJob, *, label: str = "") -> None:
        """하루 한 번 할 일을 건다 — `async fn(today) -> None`. **알림용**이다(기한 알림 등, 자료
        자동 수집에 쓰지 않는다). 설정 시각(`config/notify.yaml daily.run_at`, 기본 08:00) 뒤에
        그날 한 번 돌고, 일이 예외를 내면 그 일만 실패로 기록된다. `label` 은 관리자 화면에 보일
        이름(예: "기한 알림"). 이름이 겹치면 ValueError(앱이 뜰 때)."""
        self._hook_name(name, self.daily_job_fns, "하루 한 번 할 일")
        if self.daily_jobs is not None:
            self.daily_jobs.add(name, fn, label=label)
        self.daily_job_fns[name] = fn

    # ── 훅 부르기 (요청 중 — 한 훅의 예외는 그 훅만 건너뛴다) ──
    def extra_fields(self, project: Project, who: Principal) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for name, fn in self.project_fields.items():
            try:
                out[name] = fn(project, who)
            except Exception as exc:  # noqa: BLE001 — 한 기능의 잘못이 과제 화면을 막지 않게
                _hook_failed("field", name, exc)
        return out

    def deadlines_of(self, project: Project, today: date) -> list[Deadline]:
        groups: dict[str, list[Deadline]] = {}
        for name, fn in self.deadline_sources.items():
            try:
                found = list(fn(project, today) or [])
                if not all(isinstance(item, Deadline) for item in found):
                    raise TypeError("Deadline 이 아닌 값")
                groups[name] = found
            except Exception as exc:  # noqa: BLE001
                _hook_failed("deadline", name, exc)
        own = deadline_rules.own_deadlines(project)
        merged, dropped = deadline_rules.merge_tolerant(own, groups)
        for name, keys in dropped.items():
            logger.warning("api.projects.deadline_dropped feature=%s count=%d", name, len(keys))
        return merged

    def _shared(self, doc: WorkDoc, who: Principal) -> bool:
        for name, fn in self.doc_access.items():
            try:
                if fn(doc, who):
                    return True
            except Exception as exc:  # noqa: BLE001 — 판정이 깨지면 열지 않는다
                _hook_failed("doc_access", name, exc)
        return False

    # ── 누구인가 ──────────────────────────────────────────
    def require_login(self, request: Request) -> Principal:
        """로그인한 사람(관리자·사번·공용 계정). 인증 미들웨어를 지난 요청은 늘 통과한다."""
        found = self.who(request)
        if found is None:
            raise HTTPException(401, LOGIN_NEEDED)
        return found

    def require_staff(self, request: Request) -> Principal:
        """사번 계정(과 관리자)만 — 공용 계정은 403."""
        found = self.require_login(request)
        if not (found.is_admin or found.kind == "staff"):
            raise HTTPException(403, STAFF_ONLY)
        return found

    def require_admin(self, request: Request) -> Principal:
        """관리자 토큰만 — 그 밖은 403."""
        found = self.require_login(request)
        if not found.is_admin:
            raise HTTPException(403, ADMIN_ONLY)
        return found

    # ── 소유 확인 ─────────────────────────────────────────
    def _projects(self) -> Any:
        if self.projects is None:
            raise HTTPException(404, PROJECT_NOT_FOUND)
        return self.projects

    def project_owner(self, request: Request, project_id: str) -> str:
        """그 과제의 소유자 키 — 관리자는 소유자를 찾는다. 꼴이 아닌 id·없는 과제는 404."""
        projects = self._projects()
        if not is_project_id(project_id):
            raise HTTPException(404, PROJECT_NOT_FOUND)
        if self.who(request).is_admin:
            owner = projects.find_project_owner(project_id)
            if owner is None:
                raise HTTPException(404, PROJECT_NOT_FOUND)
            return owner
        return self.owner_key(request)

    def own_project(self, request: Request, project_id: str) -> tuple[str, Project]:
        """(소유자 키, 과제) — 남의 과제·없는 과제는 같은 404. 파일이 깨져 읽을 수 없으면 안내."""
        owner = self.project_owner(request, project_id)
        try:
            project = self._projects().get_project(owner, project_id)
        except ProjectNotFound:
            raise HTTPException(404, PROJECT_NOT_FOUND) from None
        except ProjectUnreadable:
            raise self.unreadable("project", project_id) from None
        level = doc_rules.access(project.user, owner, admin=self.who(request).is_admin)
        if not doc_rules.allows(level, "project"):
            raise HTTPException(404, PROJECT_NOT_FOUND)
        return owner, project

    def unreadable(self, what: str, item_id: str) -> ApiProblem:
        """읽을 수 없는 과제·문서 — 로그에는 종류와 id 만, 응답에는 안내만(내부 파일 이름 없음)."""
        logger.warning("api.projects.unreadable kind=%s id=%s", what, item_id)
        detail = PROJECT_UNREADABLE if what == "project" else DOC_UNREADABLE
        return ApiProblem(UNREADABLE_STATUS, detail, code=f"{what}_unreadable")

    def _load_doc(
        self, owner: str, doc_id: str, version: int | None
    ) -> tuple[WorkDoc | None, DocLocked | None]:
        """(문서, 잠금) — 잠긴 문서는 겉만 남긴 문서와 잠금을 함께 돌려준다. 부른 쪽이 **권한을 먼저
        보고** 잠금을 409 로 바꾼다(`_locked`) — 볼 수 없는 사람에게는 잠긴 문서도 같은 404."""
        try:
            return self._projects().get_doc(owner, doc_id, version), None
        except DocNotFound:
            return None, None
        except DocLocked as exc:
            return exc.doc, exc
        except DocUnreadable:
            raise self.unreadable("doc", doc_id) from None

    def _locked(self, lock: DocLocked) -> DocLockedProblem:
        """잠긴 문서 — 로그에는 id 와 까닭만(문서·까닭마다 **프로세스에서 한 번** — 화면이 같은
        문서를 여러 번 물어도 경고가 쌓이지 않는다), 응답에는 안내만."""
        seen = (lock.doc.id, lock.reason.value)
        if seen not in self.lock_logged:
            if len(self.lock_logged) >= LOCK_LOG_MAX:  # 끝없이 자라지 않게 — 넘치면 비우고 다시
                self.lock_logged.clear()
            self.lock_logged.add(seen)
            logger.warning("api.projects.doc_locked id=%s reason=%s", *seen)
        return DocLockedProblem(lock.doc, lock.reason.value)

    def own_doc(
        self,
        request: Request,
        doc_id: str,
        *,
        version: int | None = None,
        allow_locked: bool = False,
    ) -> tuple[str, WorkDoc]:
        """(소유자 키, 작업 문서) — **소유자와 관리자만**. 남의 문서·없는 문서는 같은 404(공유받은
        문서도 여기서는 열리지 않는다). 고치기·지우기·옛 버전·버전 목록·첨부는 이것으로 연다.
        잠긴 문서(ADR 0108)는 409 — `allow_locked=True`(지우기)일 때만 겉만 남긴 문서를 준다."""
        projects = self._projects()
        if not is_doc_id(doc_id):
            raise HTTPException(404, DOC_NOT_FOUND)
        who = self.who(request)
        owner = projects.find_doc_owner(doc_id) if who.is_admin else self.owner_key(request)
        doc, lock = self._load_doc(owner, doc_id, version) if owner is not None else (None, None)
        if doc is None or owner is None:
            raise HTTPException(404, DOC_NOT_FOUND)
        level = doc_rules.access(doc.user, owner, admin=who.is_admin)
        if not doc_rules.allows(level, "write"):
            raise HTTPException(404, DOC_NOT_FOUND)
        if lock is not None and not allow_locked:
            raise self._locked(lock)
        return owner, doc

    def read_doc(self, request: Request, doc_id: str) -> DocView:
        """지금 버전의 문서를 읽는다 — 소유자·관리자, 그리고 `add_doc_access` 가 허락한 사람(공유).
        공유로 열렸으면 `shared=True`: 본문과 한글 파일만 쓰고, 옛 버전·버전 목록·첨부 이름·
        소유자의 과제는 주지 않는다. 그 밖은 같은 404. 잠긴 문서(ADR 0108)는 볼 수 있는 사람
        누구에게나 409."""
        projects = self._projects()
        if not is_doc_id(doc_id):
            raise HTTPException(404, DOC_NOT_FOUND)
        who = self.who(request)
        mine = projects.find_doc_owner(doc_id) if who.is_admin else self.owner_key(request)
        doc, lock = self._load_doc(mine, doc_id, None) if mine is not None else (None, None)
        if doc is not None and mine is not None:
            if lock is not None:  # 내 문서(관리자는 찾은 문서) — 볼 수 있지만 잠겼다
                raise self._locked(lock)
            return DocView(mine, doc)
        if who.is_admin or not self.doc_access:
            raise HTTPException(404, DOC_NOT_FOUND)
        other = projects.find_doc_owner(doc_id)
        doc, lock = self._load_doc(other, doc_id, None) if other is not None else (None, None)
        if doc is None or other is None:
            raise HTTPException(404, DOC_NOT_FOUND)
        level = doc_rules.access(
            doc.user, self.owner_key(request), admin=False, shared=self._shared(doc, who)
        )
        if not doc_rules.allows(level, "body"):
            raise HTTPException(404, DOC_NOT_FOUND)
        if lock is not None:  # 공유받은 사람에게도 잠긴 문서는 열리지 않는다
            raise self._locked(lock)
        shared = level == "shared"
        return DocView(other, self._shared_doc(doc) if shared else doc, shared=shared)

    # ── 응답 ──────────────────────────────────────────────
    def clean_data(self, value: Any) -> Any:
        """글자마다 `clean` — dict·list 안쪽까지. 사용자 글·AI 글을 응답·저장에 넣기 전에 거친다.
        너무 깊게 겹친 값은 422(문서 내용 규칙과 같은 상한)."""
        if doc_rules.too_deep(value):
            raise HTTPException(422, "내용의 구조가 너무 깊습니다.")
        return self._clean_data(value)

    def _clean_data(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.clean(value)
        if isinstance(value, dict):
            return {self.clean(str(k)): self._clean_data(v) for k, v in value.items()}
        if isinstance(value, list | tuple):
            return [self._clean_data(v) for v in value]
        return value
