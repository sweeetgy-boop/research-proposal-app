"""과제 폴더·작업 문서의 단일 입구 (ADR 0092) — RunManager 와 따로 둔다.

과제(Project)는 제안서(run)와 작업 문서(WorkDoc)를 묶는다. 저장은 RunStorePort(넓힌 메서드)만 쓰고,
제안서의 제목·상태는 `runs`(RunManager — `list_runs`·`run_title`)에서 읽는다. 규칙(문서 연결·버전·
권한·되돌리기 기준)은 `domain/rules/project_docs` 에 있다.

- 소유자 격리: 모든 메서드는 `user`(저장소 키 = `auth_policy.run_user`) 안에서만 찾는다 — 남의 과제·
  문서는 `ProjectNotFound`·`DocNotFound`(REST 는 같은 404). 관리자는 진입점이 `find_*_owner` 로
  소유자를 찾은 뒤 그 소유자 키로 부른다(제안서와 같은 방식).
- 기존 제안서: 과제에 달리지 않은 제안서는 목록을 볼 때(`list_projects`) 과제 하나씩에 들어간다
  (`adopt_orphan_runs` — 멱등, 과제 id 는 제안서 번호에서 정해진다). 제안서 파일은 읽기만 한다.
  그 id 의 과제 파일이 이미 있으면(읽을 수 없어도) 쓰지 않는다 — 뒤 버전이 쓴 파일·깨진 파일을
  새 과제로 덮어쓰지 않는다(`store.create_project`). 읽지 못한 파일은 건수만 로그·보고에 남긴다.
- 메서드는 모두 동기 함수다 — 한 요청 안에서 읽고 쓰는 사이에 다른 요청이 끼어들지 않는다
  (이벤트 루프에서 기다리는 지점이 없다).
- **잠긴 문서**(ADR 0108, `domain/rules/doc_lock`): 이 코드가 모르는 종류의 문서·모르는 규칙
  (`meta.needs`)이 걸린 문서는 여기 한 곳에서 막는다 — `get_doc` 은 `DocLocked` 를 내고(내용을
  돌려주는 길이 없다), `list_docs` 는 건너뛴다(다른 문서의 자료로 쓰이지 않는다). 그래서 저장·
  버전·첨부도 모두 막히고, 되는 것은 과제 폴더의 줄(`_resolve` — `DocLink.locked`)·
  `locked_docs`(겉만)·`delete_doc` 뿐이다. 아는 규칙은 `know(caps)` 로 받는다 — 받기 전에는 아무
  규칙도 모른다(표식이 있는 문서는 모두 잠긴다). 만들기·저장은 표식이 줄거나 모르는 표식이
  붙으면 거절한다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

from rra.application.ports import (
    DocNotFound,
    DocUnreadable,
    ProjectNotFound,
    ProjectUnreadable,
    RunStorePort,
)
from rra.application.ports.clock import NewToken, Stamp, Today
from rra.domain.models.project import Project, ProjectSettings, WorkDoc
from rra.domain.rules import doc_lock as lock_rules
from rra.domain.rules import project_docs as rules
from rra.domain.rules.doc_lock import LockReason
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
    "DocLocked",
    "DocNotFound",
    "DocRejected",
    "DocUnreadable",
    "LockedDoc",
    "MigrationReport",
    "ProjectManager",
    "ProjectNotFound",
    "ProjectRejected",
    "ProjectUnreadable",
    "RevertReport",
    "SavedDoc",
]

RUN_SCAN_LIMIT = 10_000  # 한 사람의 제안서를 전부 본다 (보존 기간 안의 것)


class DocConflict(ValueError):
    """다른 창에서 먼저 저장했다 — 화면이 본 버전(base_version)과 지금 버전이 다르다."""


class DocLocked(DocUnreadable):
    """이 코드가 다루면 안 되는 문서(ADR 0108) — 모르는 종류·모르는 규칙이 걸린 문서.

    `DocUnreadable` 의 한 갈래다 — 읽지 못하는 문서를 건너뛰거나 "있는 것"으로 보는 기존 자리는
    잠긴 문서도 그렇게 다룬다. `doc` 은 겉만 남긴 문서(`doc_lock.stub` — 내용·meta 없음)."""

    def __init__(self, doc: WorkDoc, reason: LockReason):
        super().__init__("잠긴 문서입니다.")
        self.doc, self.reason = doc, reason


class RunCatalog(Protocol):
    """제안서의 지금 모습을 읽는 쪽 (RunManager 가 만족한다)."""

    def list_runs(self, user: str, limit: int = 50) -> list[Any]: ...

    def run_title(self, state: Any) -> str: ...


@dataclass(frozen=True)
class LockedDoc:
    """잠긴 문서의 겉(내용·meta 없음)과 잠긴 까닭."""

    doc: WorkDoc
    reason: LockReason


@dataclass(frozen=True)
class SavedDoc:
    doc: WorkDoc
    saved: bool  # False 면 같은 내용이라 새 버전을 만들지 않았다


@dataclass(frozen=True)
class MigrationReport:
    """기존 제안서 → 과제 (건수만 — 사용자·제목은 담지 않는다)."""

    users: int = 0
    proposals: int = 0  # 본 제안서 수
    already: int = 0  # 이미 과제에 달려 있던 제안서 (읽지 못한 과제 파일의 제안서 포함)
    created: int = 0  # 새로 만든(만들) 과제
    dry_run: bool = False
    unreadable: int = 0  # 읽지 못해 건드리지 않은 과제 파일


@dataclass(frozen=True)
class RevertReport:
    users: int = 0
    removed: int = 0  # 지운(지울) 과제 — 앱이 만들었고 손대지 않은 것
    kept_touched: int = 0  # 앱이 만들었지만 제목·날짜를 고쳤거나 문서를 더한 과제
    kept_user: int = 0  # 사용자가 직접 만든 과제
    dry_run: bool = False
    unreadable: int = 0  # 읽지 못해 건드리지 않은 과제 파일


ID_BYTES = 6  # 과제·문서 번호의 임의 글자 — 16진수 12자


class ProjectManager:
    def __init__(
        self,
        store: RunStorePort,
        runs: RunCatalog | None = None,
        *,
        clock: Stamp,
        today: Today,
        new_token: NewToken,  # 과제·문서 번호
        settings: ProjectSettings | None = None,
        known_caps: Iterable[str] = (),
    ):
        self.store = store
        self.runs = runs
        self.settings = settings or ProjectSettings()
        self._clock = clock
        self._today = today
        self._new_token = new_token
        self._known: frozenset[str] = frozenset(known_caps)
        self._off: frozenset[str] = frozenset()

    # ── 잠긴 문서 (ADR 0108) ────────────────────────────────
    def know(self, caps: Iterable[str], off: Iterable[str] = ()) -> None:
        """이 앱이 아는 규칙 이름을 정한다(켜진 기능이 적은 `CAPS` — `ApiContext.learn_caps`).
        부르기 전에는 아무 규칙도 모른다. off 는 **꺼진** 기능이 적은 `CAPS` — 잠금은 그대로이고
        잠긴 까닭(화면 문구)만 "기능이 꺼져 있어"로 갈린다."""
        self._known = frozenset(caps)
        self._off = frozenset(off) - self._known

    @property
    def known_caps(self) -> frozenset[str]:
        return self._known

    def lock_of(self, doc: WorkDoc) -> LockReason | None:
        """그 문서가 잠겼는가 — 까닭 또는 None."""
        return lock_rules.doc_lock(doc, self._known, self._off)

    def _open(self, doc: WorkDoc) -> WorkDoc:
        """잠기지 않은 문서만 지나간다 — 잠겼으면 DocLocked(겉만 싣는다)."""
        reason = self.lock_of(doc)
        if reason is not None:
            raise DocLocked(lock_rules.stub(doc), reason)
        return doc

    def locked_docs(self, user: str) -> list[LockedDoc]:
        """그 사용자의 잠긴 문서 — 겉만(제목·종류·시각, 내용 없음)과 잠긴 까닭. 최근 것부터."""
        found = [
            LockedDoc(lock_rules.stub(d), reason)
            for d in self.store.list_docs(user)
            if (reason := self.lock_of(d)) is not None
        ]
        return sorted(
            found, key=lambda x: (x.doc.updated_at or x.doc.created_at, x.doc.id), reverse=True
        )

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
        멱등 — 다시 불러도 0건. 제안서 파일은 읽기만 한다. 그 제안서의 과제 id 로 된 파일이 이미
        있으면(읽을 수 없어도) 만들지 않는다."""
        states = self._states(user)
        if not states:
            return 0
        projects = self.store.list_projects(user)
        linked = {d.doc_id for p in projects for d in p.documents if d.source == "run"}
        taken = set(self.store.project_ids(user))  # 읽지 못한 파일의 id 도 든다
        made = 0
        for state in sorted(states, key=lambda s: s.run_id):
            if state.run_id in linked or project_id_for_run(state.run_id) in taken:
                continue
            if dry_run:
                made += 1
                continue
            project = rules.auto_project(user, state.run_id, self._brief(state), self._clock())
            if self.store.create_project(project):  # 그 사이 다른 쪽이 만들었으면 쓰지 않는다
                made += 1
        return made

    def unreadable_projects(self, user: str) -> int:
        """파일은 있는데 읽지 못하는 과제 수 (건수만)."""
        return max(0, len(self.store.project_ids(user)) - len(self.store.list_projects(user)))

    def ensure_project_for_run(self, user: str, run_id: str) -> Project:
        """그 제안서가 든 과제 — 없으면 과제 하나를 만든다. 그런 제안서가 없으면 ProjectNotFound,
        그 제안서의 과제 파일이 있는데 읽을 수 없으면 ProjectUnreadable(덮어쓰지 않는다)."""
        found = self.project_of_run(user, run_id)
        if found is not None:
            return found
        state = next((s for s in self._states(user) if s.run_id == run_id), None)
        if state is None:
            raise ProjectNotFound(run_id)
        project = rules.auto_project(user, run_id, self._brief(state), self._clock())
        if not self.store.create_project(project):
            # 이미 있는 파일 — 읽히면 그 과제(연결이 빠진 경우), 안 읽히면 ProjectUnreadable
            project = self.store.load_project(user, project.id)
        return self._resolve(user, project)

    def project_of_run(self, user: str, run_id: str) -> Project | None:
        for project in self.store.list_projects(user):
            if any(d.source == "run" and d.doc_id == run_id for d in project.documents):
                return self._resolve(user, project)
        return None

    def migrate(self, *, dry_run: bool = False) -> MigrationReport:
        """모든 사용자의 기존 제안서를 과제로 (`rra projects migrate`). 읽지 못하는 과제 파일은
        건드리지 않고 건수만 알린다."""
        users = proposals = already = created = unreadable = 0
        for user in self.store.list_users():
            unreadable += self.unreadable_projects(user)
            states = self._states(user)
            if not states:
                continue
            users += 1
            proposals += len(states)
            made = self.adopt_orphan_runs(user, dry_run=dry_run)
            created += made
            already += len(states) - made
        return MigrationReport(users, proposals, already, created, dry_run, unreadable)

    def revert(self, *, dry_run: bool = False) -> RevertReport:
        """앱이 만들었고 손대지 않은 과제 파일만 지운다 (`rra projects migrate --revert`).
        제안서·작업 문서는 건드리지 않는다. 읽지 못하는 과제 파일도 건드리지 않는다(건수만)."""
        users = removed = touched = by_user = unreadable = 0
        for user in self.store.list_users():
            unreadable += self.unreadable_projects(user)
            projects = self.store.list_projects(user)
            if not projects:
                continue
            users += 1
            # 연결(DocLink)이 빠졌어도 그 과제를 가리키는 작업 문서가 있으면 손댄 과제다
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
        return RevertReport(users, removed, touched, by_user, dry_run, unreadable)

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
        # 잠긴 문서도 줄은 보인다(제목·종류·"잠김") — 사라지지 않게
        locked = {d.id: r.value for d in docs.values() if (r := self.lock_of(d)) is not None}
        return rules.resolve_links(project, briefs, docs, locked)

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
        # 상한은 직접 만든 과제만 센다 — 기존 제안서를 옮기며 앱이 만든 과제(auto)는 세지 않는다
        mine = sum(1 for p in self.store.list_projects(user) if p.origin == "user")
        if mine >= self.settings.max_projects:
            raise ProjectRejected(f"과제는 {self.settings.max_projects}건까지 만들 수 있습니다.")
        while True:
            project = rules.new_project(
                project_id(self._new_token(ID_BYTES)),
                user,
                title,
                self._clock(),
                started_on=started_on,
                due_on=due_on,
            )
            if self.store.create_project(project):  # 같은 id 가 이미 있으면 다른 id 로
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
        """관리자용 — 그 과제의 소유자 키. 없으면 None. 파일이 있으면 읽을 수 없어도 찾는다."""
        if not is_project_id(project_id):
            return None
        for owner in self.store.list_users():
            if project_id in self.store.project_ids(owner):
                return owner
        return None

    def owners(self) -> list[str]:
        """관리자용 — 과제·제안서가 있는 소유자 키 전부."""
        return list(self.store.list_users())

    def project_brief(self, user: str, project_id: str) -> Project | None:
        """문서 응답에 붙일 과제의 id·제목만 — 달린 문서는 읽지 않는다(`documents` 는 믿지 말 것).
        없거나 읽을 수 없으면 None."""
        try:
            project = self._load_project(user, project_id)
        except (ProjectNotFound, ProjectUnreadable):
            return None
        return self._resolve(user, project, docs={})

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
            did = doc_id(self._new_token(ID_BYTES))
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
            max_bytes=self.settings.doc_bytes(kind),
        )
        if self.lock_of(doc) is not None:
            # 만들자마자 잠길 문서는 만들지 않는다 — 표식 꼴이 틀렸거나, 기능이 자기 `CAPS` 에
            # 적지 않은(또는 꺼진 기능의) 표식을 달았다
            raise DocRejected(lock_rules.NEEDS_DROPPED)
        if project is not None:
            project = rules.attach(
                project, rules.doc_link(doc), now, max_docs=self.settings.max_docs_per_project
            )
        self.store.save_doc(doc)
        if project is not None:
            self.store.save_project(project)
        return doc

    def get_doc(self, user: str, doc_id: str, version: int | None = None) -> WorkDoc:
        """작업 문서(또는 그 옛 버전). 잠긴 문서는 DocLocked — 지금 문서가 잠겼으면 옛 버전도
        열리지 않고, 옛 버전만 잠긴 경우에도 그 버전은 열리지 않는다."""
        if not is_doc_id(doc_id):
            raise DocNotFound(doc_id)
        current = self._open(self.store.load_doc(user, doc_id))
        if version is None:
            return current
        try:
            found = self.store.load_doc_version(user, doc_id, version)
        except ValueError:
            found = None
        if found is None:
            raise DocNotFound(doc_id)
        return self._open(found)

    def save_doc(
        self,
        user: str,
        doc_id: str,
        *,
        title: Any = UNSET,
        status: Any = UNSET,
        base_version: int,
        content: Any = UNSET,
        meta: Any = UNSET,
        fold: bool = False,
    ) -> SavedDoc:
        """fold: 바로 앞 판을 남기지 않는다 — 앱이 한 작업에서 이어 저장한 중간 판일 때만 준다.
        저장 — 바뀐 것이 있을 때만 버전이 하나 오른다. base_version(읽었을 때의 버전)은 꼭 준다 —
        지금 버전과 다르면 DocConflict (충돌 검사 없이 덮어쓰는 길은 없다)."""
        doc = self.get_doc(user, doc_id)
        if base_version != doc.version:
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
            max_bytes=self.settings.doc_bytes(doc.kind),
        )
        if revised is None:
            return SavedDoc(doc, False)
        if not lock_rules.needs_kept(doc.meta, revised.meta) or self.lock_of(revised) is not None:
            # 표식은 줄지 않는다(저장 규칙·다시 만들기가 잠금을 풀지 못한다) — 모르는 표식을
            # 새로 붙여 스스로 잠그는 저장도 받지 않는다
            raise DocRejected(lock_rules.NEEDS_DROPPED)
        self.store.save_doc(revised)
        if fold:
            self.store.drop_doc_version(user, doc.id, doc.version)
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
        """지운다 — 잠긴 문서도 주인은 지울 수 있다(내용은 읽지 않는다)."""
        if not is_doc_id(doc_id):
            raise DocNotFound(doc_id)
        doc = self.store.load_doc(user, doc_id)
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
        """그 사용자의 작업 문서 — **잠긴 문서는 뺀다**(기능의 목록·다른 문서의 자료가 이
        목록에서 나온다). 잠긴 문서는 `locked_docs`(겉만)와 과제 폴더의 줄로만 보인다."""
        docs = [d for d in self.store.list_docs(user) if self.lock_of(d) is None]
        if project_id is not None:
            docs = [d for d in docs if d.project_id == project_id]
        if kind is not None:
            docs = [d for d in docs if d.kind == kind]
        return docs

    def find_doc_owner(self, doc_id: str) -> str | None:
        """관리자·공유 확인용 — 그 문서의 소유자 키. 없으면 None. 읽을 수 없어도 찾는다."""
        if not is_doc_id(doc_id):
            return None
        for owner in self.store.list_users():
            try:
                self.store.load_doc(owner, doc_id)
            except DocUnreadable:
                return owner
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
