"""과제 폴더·작업 문서의 단일 입구 (ADR 0092) — RunManager 와 따로 둔다.

과제(Project)는 제안서(run)와 작업 문서(WorkDoc)를 묶는다. 저장은 RunStorePort(넓힌 메서드)만 쓰고,
제안서의 제목·상태는 `runs`(RunManager — `list_runs`·`run_title`)에서 읽는다. 규칙(문서 연결·버전·
권한·되돌리기 기준)은 `domain/rules/project_docs` 에 있다.

- 소유자 격리: 모든 메서드는 `user`(저장소 키 = `auth_policy.run_user`) 안에서만 찾는다 — 남의 과제·
  문서는 `ProjectNotFound`·`DocNotFound`(REST 는 같은 404). 관리자는 진입점이 `find_*_owner` 로
  소유자를 찾은 뒤 그 소유자 키로 부른다(제안서와 같은 방식).
- 기존 제안서: 과제에 달리지 않은 제안서는 목록을 볼 때(`list_projects`) 과제 하나씩에 들어간다
  (`adopt_orphan_runs` — 멱등, 과제 id 는 제안서 번호에서 정해진다). 제안서 파일은 읽기만 한다.
- 메서드는 모두 동기 함수다 — 한 요청 안에서 읽고 쓰는 사이에 다른 요청이 끼어들지 않는다
  (이벤트 루프에서 기다리는 지점이 없다).
"""

from __future__ import annotations

import secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Protocol

from rra.application.ports import DocNotFound, ProjectNotFound, RunStorePort
from rra.domain.models.project import Project, ProjectSettings, WorkDoc
from rra.domain.rules import project_docs as rules
from rra.domain.rules.project_docs import UNSET, DocRejected, ProjectRejected, RunBrief
from rra.domain.rules.project_ids import (
    doc_id,
    is_doc_id,
    is_project_id,
    project_id,
    project_id_for_run,
)

__all__ = [
    "UNSET",
    "DocConflict",
    "DocNotFound",
    "DocRejected",
    "MigrationReport",
    "ProjectManager",
    "ProjectNotFound",
    "ProjectRejected",
    "RevertReport",
    "SavedDoc",
]

RUN_SCAN_LIMIT = 10_000  # 한 사람의 제안서를 전부 본다 (보존 기간 안의 것)


class DocConflict(ValueError):
    """다른 창에서 먼저 저장했다 — 화면이 본 버전(base_version)과 지금 버전이 다르다."""


class RunCatalog(Protocol):
    """제안서의 지금 모습을 읽는 쪽 (RunManager 가 만족한다)."""

    def list_runs(self, user: str, limit: int = 50) -> list[Any]: ...

    def run_title(self, state: Any) -> str: ...


@dataclass(frozen=True)
class SavedDoc:
    doc: WorkDoc
    saved: bool  # False 면 같은 내용이라 새 버전을 만들지 않았다


@dataclass(frozen=True)
class MigrationReport:
    """기존 제안서 → 과제 (건수만 — 사용자·제목은 담지 않는다)."""

    users: int = 0
    proposals: int = 0  # 본 제안서 수
    already: int = 0  # 이미 과제에 달려 있던 제안서
    created: int = 0  # 새로 만든(만들) 과제
    dry_run: bool = False


@dataclass(frozen=True)
class RevertReport:
    users: int = 0
    removed: int = 0  # 지운(지울) 과제 — 앱이 만들었고 손대지 않은 것
    kept_touched: int = 0  # 앱이 만들었지만 제목·날짜를 고쳤거나 문서를 더한 과제
    kept_user: int = 0  # 사용자가 직접 만든 과제
    dry_run: bool = False


def _utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _today() -> date:
    return datetime.now().date()


def _token() -> str:
    return secrets.token_hex(6)


class ProjectManager:
    def __init__(
        self,
        store: RunStorePort,
        runs: RunCatalog | None = None,
        *,
        settings: ProjectSettings | None = None,
        clock: Callable[[], str] = _utcnow,
        today: Callable[[], date] = _today,
        token: Callable[[], str] = _token,
    ):
        self.store = store
        self.runs = runs
        self.settings = settings or ProjectSettings()
        self._clock = clock
        self._today = today
        self._token = token

    @property
    def enabled(self) -> bool:
        return self.settings.enabled

    def today(self) -> date:
        return self._today()

    # ── 제안서(run) 읽기 ───────────────────────────────────
    def _states(self, user: str) -> list[Any]:
        if self.runs is None:
            return []
        return list(self.runs.list_runs(user, RUN_SCAN_LIMIT))

    def _brief(self, state: Any) -> RunBrief:
        title = self.runs.run_title(state) if self.runs is not None else ""
        return RunBrief(
            title=title or "",
            status=str(getattr(state, "status", "") or ""),
            updated_at=str(getattr(state, "updated_at", "") or ""),
            created_at=str(getattr(state, "created_at", "") or ""),
        )

    def _briefs(self, user: str, only: set[str] | None = None) -> dict[str, RunBrief]:
        """{run_id: RunBrief}. only 를 주면 그 제안서만 제목까지 읽는다(나머지는 건너뛴다)."""
        out: dict[str, RunBrief] = {}
        for state in self._states(user):
            if only is None or state.run_id in only:
                out[state.run_id] = self._brief(state)
        return out

    # ── 기존 제안서 → 과제 ──────────────────────────────────
    def adopt_orphan_runs(self, user: str, *, dry_run: bool = False) -> int:
        """과제에 달리지 않은 제안서마다 과제 하나를 만든다. 돌려주는 값은 만든(만들) 건수.
        멱등 — 다시 불러도 0건. 제안서 파일은 읽기만 한다."""
        states = self._states(user)
        if not states:
            return 0
        projects = self.store.list_projects(user)
        linked = {d.doc_id for p in projects for d in p.documents if d.source == "run"}
        taken = {p.id for p in projects}
        made = 0
        for state in sorted(states, key=lambda s: s.run_id):
            if state.run_id in linked or project_id_for_run(state.run_id) in taken:
                continue
            made += 1
            if not dry_run:
                self.store.save_project(
                    rules.auto_project(user, state.run_id, self._brief(state), self._clock())
                )
        return made

    def ensure_project_for_run(self, user: str, run_id: str) -> Project:
        """그 제안서가 든 과제 — 없으면 과제 하나를 만든다. 그런 제안서가 없으면 ProjectNotFound."""
        found = self.project_of_run(user, run_id)
        if found is not None:
            return found
        state = next((s for s in self._states(user) if s.run_id == run_id), None)
        if state is None:
            raise ProjectNotFound(run_id)
        project = rules.auto_project(user, run_id, self._brief(state), self._clock())
        self.store.save_project(project)
        return self._resolve(user, project)

    def project_of_run(self, user: str, run_id: str) -> Project | None:
        for project in self.store.list_projects(user):
            if any(d.source == "run" and d.doc_id == run_id for d in project.documents):
                return self._resolve(user, project)
        return None

    def migrate(self, *, dry_run: bool = False) -> MigrationReport:
        """모든 사용자의 기존 제안서를 과제로 (`rra projects migrate`)."""
        users = proposals = already = created = 0
        for user in self.store.list_users():
            states = self._states(user)
            if not states:
                continue
            users += 1
            proposals += len(states)
            made = self.adopt_orphan_runs(user, dry_run=dry_run)
            created += made
            already += len(states) - made
        return MigrationReport(users, proposals, already, created, dry_run)

    def revert(self, *, dry_run: bool = False) -> RevertReport:
        """앱이 만들었고 손대지 않은 과제 파일만 지운다 (`rra projects migrate --revert`).
        제안서·작업 문서는 건드리지 않는다."""
        users = removed = touched = by_user = 0
        for user in self.store.list_users():
            projects = self.store.list_projects(user)
            if not projects:
                continue
            users += 1
            pointed = {d.project_id for d in self.store.list_docs(user) if d.project_id}
            for project in projects:
                if project.origin != "auto":
                    by_user += 1
                elif rules.is_untouched_auto(project) and project.id not in pointed:
                    removed += 1
                    if not dry_run:
                        self.store.delete_project(user, project.id)
                else:
                    touched += 1
        return RevertReport(users, removed, touched, by_user, dry_run)

    # ── 과제 ────────────────────────────────────────────────
    def _resolve(
        self,
        user: str,
        project: Project,
        *,
        briefs: Mapping[str, RunBrief] | None = None,
        docs: Mapping[str, WorkDoc] | None = None,
    ) -> Project:
        if briefs is None:
            wanted = {d.doc_id for d in project.documents if d.source == "run"}
            briefs = self._briefs(user, wanted) if wanted else {}
        if docs is None:
            docs = {d.id: d for d in self.store.list_docs(user)}
        return rules.resolve_links(project, briefs, docs)

    def list_projects(self, user: str, *, adopt: bool = True) -> list[Project]:
        """내 과제 — 최근에 고친 것부터. 과제에 달리지 않은 제안서는 먼저 과제로 들어간다."""
        if adopt:
            self.adopt_orphan_runs(user)
        projects = self.store.list_projects(user)
        if not projects:
            return []
        briefs = self._briefs(user)
        docs = {d.id: d for d in self.store.list_docs(user)}
        resolved = [self._resolve(user, p, briefs=briefs, docs=docs) for p in projects]
        return sorted(resolved, key=lambda p: (rules.last_updated(p), p.id), reverse=True)

    def get_project(self, user: str, project_id: str) -> Project:
        return self._resolve(user, self._load_project(user, project_id))

    def _load_project(self, user: str, project_id: str) -> Project:
        if not is_project_id(project_id):
            raise ProjectNotFound(project_id)
        return self.store.load_project(user, project_id)

    def create_project(
        self,
        user: str,
        title: str,
        *,
        started_on: date | None = None,
        due_on: date | None = None,
    ) -> Project:
        existing = self.store.list_projects(user)
        if len(existing) >= self.settings.max_projects:
            raise ProjectRejected(f"과제는 {self.settings.max_projects}건까지 만들 수 있습니다.")
        taken = {p.id for p in existing}
        while True:
            pid = project_id(self._token())
            if pid not in taken:
                break
        project = rules.new_project(
            pid, user, title, self._clock(), started_on=started_on, due_on=due_on
        )
        self.store.save_project(project)
        return project

    def update_project(
        self,
        user: str,
        project_id: str,
        *,
        title: Any = UNSET,
        started_on: Any = UNSET,
        due_on: Any = UNSET,
    ) -> Project:
        """제목·착수일·완료예정일 고치기 (날짜에 None 을 주면 지운다)."""
        project = self._load_project(user, project_id)
        changed = rules.edit_project(
            project, self._clock(), title=title, started_on=started_on, due_on=due_on
        )
        if changed is not project:
            self.store.save_project(changed)
        return self._resolve(user, changed)

    def delete_project(self, user: str, project_id: str) -> None:
        """빈 과제만 지운다 — 문서가 남아 있으면 ProjectRejected (제안서는 지우지 않는다)."""
        rules.may_delete(self.get_project(user, project_id))
        self.store.delete_project(user, project_id)

    def find_project_owner(self, project_id: str) -> str | None:
        """관리자용 — 그 과제의 소유자 키. 없으면 None."""
        if not is_project_id(project_id):
            return None
        for owner in self.store.list_users():
            try:
                self.store.load_project(owner, project_id)
            except (ProjectNotFound, ValueError):
                continue
            return owner
        return None

    # ── 작업 문서 ───────────────────────────────────────────
    def create_doc(
        self,
        user: str,
        *,
        kind: str,
        title: str = "",
        project_id: str | None = None,
        form_id: str | None = None,
        content: Mapping[str, Any] | None = None,
        status: str = "draft",
        meta: Mapping[str, Any] | None = None,
    ) -> WorkDoc:
        """새 작업 문서. project_id 를 주면 그 과제에 단다(없는 과제면 ProjectNotFound)."""
        project = self._load_project(user, project_id) if project_id else None
        while True:
            did = doc_id(self._token())
            try:
                self.store.load_doc(user, did)
            except DocNotFound:
                break
        now = self._clock()
        doc = rules.new_doc(
            did,
            user,
            now,
            kind=kind,
            title=title,
            project_id=project.id if project else None,
            form_id=form_id,
            content=content,
            status=status,
            meta=meta,
            max_bytes=self.settings.max_doc_bytes,
        )
        if project is not None:
            project = rules.attach(
                project, rules.doc_link(doc), now, max_docs=self.settings.max_docs_per_project
            )
        self.store.save_doc(doc)
        if project is not None:
            self.store.save_project(project)
        return doc

    def get_doc(self, user: str, doc_id: str, version: int | None = None) -> WorkDoc:
        if not is_doc_id(doc_id):
            raise DocNotFound(doc_id)
        if version is None:
            return self.store.load_doc(user, doc_id)
        try:
            found = self.store.load_doc_version(user, doc_id, version)
        except ValueError:
            found = None
        if found is None:
            raise DocNotFound(doc_id)
        return found

    def save_doc(
        self,
        user: str,
        doc_id: str,
        *,
        title: Any = UNSET,
        status: Any = UNSET,
        content: Any = UNSET,
        meta: Any = UNSET,
        base_version: int | None = None,
    ) -> SavedDoc:
        """저장 — 바뀐 것이 있을 때만 버전이 하나 오른다. base_version 이 지금 버전과 다르면
        DocConflict."""
        doc = self.get_doc(user, doc_id)
        if base_version is not None and base_version != doc.version:
            raise DocConflict("다른 창에서 먼저 저장했습니다. 새로 불러온 뒤 다시 저장해 주십시오.")
        if status is not UNSET and status not in ("draft", "done"):
            raise DocRejected("문서 상태가 올바르지 않습니다.")
        now = self._clock()
        revised = rules.revise(
            doc,
            now,
            title=title,
            status=status,
            content=content,
            meta=meta,
            max_bytes=self.settings.max_doc_bytes,
        )
        if revised is None:
            return SavedDoc(doc, False)
        self.store.save_doc(revised)
        self._touch_link(user, revised, now)
        return SavedDoc(revised, True)

    def _touch_link(self, user: str, doc: WorkDoc, now: str) -> None:
        if not doc.project_id:
            return
        try:
            project = self.store.load_project(user, doc.project_id)
        except (ProjectNotFound, ValueError):
            return
        self.store.save_project(
            rules.attach(
                project, rules.doc_link(doc), now, max_docs=self.settings.max_docs_per_project + 1
            )
        )

    def doc_versions(self, user: str, doc_id: str) -> list[WorkDoc]:
        """그 문서의 버전 전부 (오래된 것부터)."""
        self.get_doc(user, doc_id)
        out: list[WorkDoc] = []
        for n in self.store.doc_versions(user, doc_id):
            found = self.store.load_doc_version(user, doc_id, n)
            if found is not None:
                out.append(found)
        return out

    def delete_doc(self, user: str, doc_id: str) -> None:
        doc = self.get_doc(user, doc_id)
        if doc.project_id:
            try:
                project = self.store.load_project(user, doc.project_id)
            except (ProjectNotFound, ValueError):
                project = None
            if project is not None:
                changed = rules.detach(project, doc.id, self._clock())
                if changed is not project:
                    self.store.save_project(changed)
        self.store.delete_doc(user, doc.id)

    def list_docs(
        self, user: str, *, project_id: str | None = None, kind: str | None = None
    ) -> list[WorkDoc]:
        docs = self.store.list_docs(user)
        if project_id is not None:
            docs = [d for d in docs if d.project_id == project_id]
        if kind is not None:
            docs = [d for d in docs if d.kind == kind]
        return docs

    def find_doc_owner(self, doc_id: str) -> str | None:
        """관리자·공유 확인용 — 그 문서의 소유자 키. 없으면 None."""
        if not is_doc_id(doc_id):
            return None
        for owner in self.store.list_users():
            try:
                self.store.load_doc(owner, doc_id)
            except (DocNotFound, ValueError):
                continue
            return owner
        return None

    # ── 첨부 파일 (올린 원문 등) ─────────────────────────────
    def save_file(self, user: str, doc_id: str, name: str, data: bytes) -> None:
        """이름이 안전하지 않거나 너무 크면 DocFileRejected (application.ports)."""
        self.get_doc(user, doc_id)
        self.store.save_doc_file(user, doc_id, name, data)

    def load_file(self, user: str, doc_id: str, name: str) -> bytes | None:
        self.get_doc(user, doc_id)
        return self.store.load_doc_file(user, doc_id, name)

    def list_files(self, user: str, doc_id: str) -> list[str]:
        self.get_doc(user, doc_id)
        return self.store.list_doc_files(user, doc_id)
