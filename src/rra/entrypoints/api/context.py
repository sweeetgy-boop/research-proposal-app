"""REST 확장이 받는 문맥 (ADR 0092) — `rra.entrypoints.api.ext.<기능>.register(app, ctx)`.

`create_app` 이 한 번 만들어 과제 폴더 경로(`project_routes`)와 모든 확장 모듈에 넘긴다. 기능은
`app.py` 를 고치지 않고 여기 있는 것만으로 경로를 단다:

- 누구인가: `who(request)`(Principal), `owner_key(request)`(저장소 키), `require_login`·
  `require_staff`(사번 계정·관리자)·`require_admin`(관리자 토큰) — 아니면 401/403.
- 소유 확인: `own_run`(제안서)·`own_project`(과제)·`own_doc`(작업 문서) — 남의 것·없는 것은 404.
  관리자는 소유자를 찾아 그 키로 연다(제안서와 같은 규칙).
- 응답: `clean(text)`·`clean_data(value)`(제어 문자 제거 — 사용자 글·AI 글은 이것을 거친다),
  `problem(status, detail, code=None)`(problem+json).
- 서비스: `services["<기능>"]`(조립 확장 `rra.compose_ext.<기능>.build` 가 만든 것), `projects`
  (ProjectManager), `runs`(RunManager), `forms`·`form_renderer`, `notifier`.
- 과제 응답에 끼어들기: `deadline_sources`(과제의 기한을 더한다), `project_enrichers`(과제 응답에
  칸을 더한다), `doc_access`(소유자가 아니어도 읽을 수 있는 문서인가 — 공유).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from rra.application.ports import DocNotFound, ProjectNotFound
from rra.domain.models import Principal
from rra.domain.models.project import Deadline, Project, WorkDoc
from rra.domain.rules.project_ids import is_doc_id, is_project_id

PROJECT_NOT_FOUND = "과제를 찾을 수 없습니다."
DOC_NOT_FOUND = "문서를 찾을 수 없습니다."
STAFF_ONLY = "사번 계정으로 로그인하면 쓸 수 있습니다."
ADMIN_ONLY = "관리자만 쓸 수 있습니다."
LOGIN_NEEDED = "로그인이 필요합니다."

# 과제의 기한을 더하는 함수 — (과제, 오늘) → 기한 목록. key 가 다른 기한과 겹치면 오류다
DeadlineSource = Callable[[Project, date], list[Deadline]]
# 과제 응답에 칸을 더하는 함수 — (과제, 보는 사람) → {칸: 값}. 이미 있는 칸과 겹치면 오류다
ProjectEnricher = Callable[[Project, Principal], dict[str, Any]]
# 소유자가 아닌 사람이 그 문서를 읽을 수 있는가 — (문서, 보는 사람) → bool
DocAccess = Callable[[WorkDoc, Principal], bool]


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
    deadline_sources: list[DeadlineSource] = field(default_factory=list)
    project_enrichers: list[ProjectEnricher] = field(default_factory=list)
    doc_access: list[DocAccess] = field(default_factory=list)

    @property
    def prefix(self) -> str:
        """경로 앞머리 — `f"{ctx.prefix}/trends"` → "/v1/trends"."""
        return f"/{self.api_version}"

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
        """(소유자 키, 과제) — 남의 과제·없는 과제는 같은 404."""
        owner = self.project_owner(request, project_id)
        try:
            return owner, self._projects().get_project(owner, project_id)
        except ProjectNotFound:
            raise HTTPException(404, PROJECT_NOT_FOUND) from None

    def own_doc(
        self, request: Request, doc_id: str, *, write: bool = False, version: int | None = None
    ) -> tuple[str, WorkDoc]:
        """(소유자 키, 작업 문서) — 남의 문서·없는 문서는 같은 404. 읽기(write=False)는 `doc_access`
        가 허락한 다른 사람의 문서도 연다(공유). 고치기는 소유자(와 관리자)만."""
        projects = self._projects()
        if not is_doc_id(doc_id):
            raise HTTPException(404, DOC_NOT_FOUND)
        who = self.who(request)
        owner: str | None
        if who.is_admin:
            owner = projects.find_doc_owner(doc_id)
        else:
            owner = self.owner_key(request)
        if owner is not None:
            try:
                return owner, projects.get_doc(owner, doc_id, version)
            except DocNotFound:
                pass
        if not write and not who.is_admin and self.doc_access:
            other = projects.find_doc_owner(doc_id)
            if other is not None:
                try:
                    doc = projects.get_doc(other, doc_id)
                    if any(allow(doc, who) for allow in self.doc_access):
                        return other, projects.get_doc(other, doc_id, version)
                except DocNotFound:
                    pass
        raise HTTPException(404, DOC_NOT_FOUND)

    # ── 응답 ──────────────────────────────────────────────
    def clean_data(self, value: Any) -> Any:
        """글자마다 `clean` — dict·list 안쪽까지. 사용자 글·AI 글을 응답·저장에 넣기 전에 거친다."""
        if isinstance(value, str):
            return self.clean(value)
        if isinstance(value, dict):
            return {self.clean(str(k)): self.clean_data(v) for k, v in value.items()}
        if isinstance(value, list | tuple):
            return [self.clean_data(v) for v in value]
        return value
