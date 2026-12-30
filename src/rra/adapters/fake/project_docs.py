"""과제 폴더·작업 문서의 메모리 저장 (ADR 0092) — 가짜 모드 저장소와 시험 대역이 함께 쓰는 mixin.

RunStorePort 의 과제·문서 메서드를 딕셔너리로 구현한다. 규칙(id 꼴·첨부 파일 이름·크기 상한)은
파일 저장소(FileRunStore)와 같다 — 가짜 모드에서 통과한 것이 운영에서 거절되지 않게.
"""

from __future__ import annotations

from rra.application.ports import DocFileRejected, DocNotFound, ProjectNotFound
from rra.domain.models.project import Project, WorkDoc
from rra.domain.rules.project_ids import is_doc_id, is_project_id, safe_file_name

MAX_DOC_FILE_BYTES = 20 * 1024 * 1024
MAX_DOC_FILES = 20


class InMemoryProjectDocs:
    """표는 처음 쓸 때 만든다 (상속하는 쪽 __init__ 을 건드리지 않는다)."""

    max_doc_file_bytes = MAX_DOC_FILE_BYTES
    max_doc_files = MAX_DOC_FILES

    def _pd(self) -> dict:
        table = self.__dict__.get("_project_docs")
        if table is None:
            table = {"projects": {}, "docs": {}, "versions": {}, "files": {}}
            self.__dict__["_project_docs"] = table
        return table

    def project_doc_users(self) -> set[str]:
        """과제나 작업 문서가 있는 사용자 (list_users 가 합친다)."""
        table = self._pd()
        return {u for (u, _) in table["projects"]} | {u for (u, _) in table["docs"]}

    # ── 과제 ──
    def save_project(self, project: Project) -> None:
        if not is_project_id(project.id):
            raise ProjectNotFound(project.id)
        self._pd()["projects"][(project.user, project.id)] = project.model_copy(deep=True)

    def create_project(self, project: Project) -> bool:
        if not is_project_id(project.id):
            raise ProjectNotFound(project.id)
        table = self._pd()["projects"]
        if (project.user, project.id) in table:
            return False
        table[(project.user, project.id)] = project.model_copy(deep=True)
        return True

    def project_ids(self, user: str) -> list[str]:
        return sorted(pid for (u, pid) in self._pd()["projects"] if u == user)

    def load_project(self, user: str, project_id: str) -> Project:
        table = self._pd()["projects"]
        found = table.get((user, project_id)) if is_project_id(project_id) else None
        if found is None:
            raise ProjectNotFound(project_id)
        return found.model_copy(deep=True)

    def list_projects(self, user: str) -> list[Project]:
        mine = [p for (u, _), p in self._pd()["projects"].items() if u == user]
        return [p.model_copy(deep=True) for p in sorted(mine, key=lambda p: (p.created_at, p.id))]

    def delete_project(self, user: str, project_id: str) -> None:
        if self._pd()["projects"].pop((user, project_id), None) is None:
            raise ProjectNotFound(project_id)

    # ── 작업 문서 ──
    def _doc_key(self, user: str, doc_id: str) -> tuple[str, str]:
        if not is_doc_id(doc_id) or (user, doc_id) not in self._pd()["docs"]:
            raise DocNotFound(doc_id)
        return (user, doc_id)

    def save_doc(self, doc: WorkDoc) -> None:
        if not is_doc_id(doc.id):
            raise DocNotFound(doc.id)
        table = self._pd()
        key = (doc.user, doc.id)
        table["docs"][key] = doc.model_copy(deep=True)
        table["versions"].setdefault(key, {})[doc.version] = doc.model_copy(deep=True)

    def load_doc(self, user: str, doc_id: str) -> WorkDoc:
        return self._pd()["docs"][self._doc_key(user, doc_id)].model_copy(deep=True)

    def list_docs(self, user: str) -> list[WorkDoc]:
        mine = [d for (u, _), d in self._pd()["docs"].items() if u == user]
        return [d.model_copy(deep=True) for d in sorted(mine, key=lambda d: (d.created_at, d.id))]

    def doc_versions(self, user: str, doc_id: str) -> list[int]:
        return sorted(self._pd()["versions"].get(self._doc_key(user, doc_id), {}))

    def load_doc_version(self, user: str, doc_id: str, version: int) -> WorkDoc | None:
        if not isinstance(version, int) or isinstance(version, bool) or not 1 <= version <= 10_000:
            raise ValueError("버전 번호가 올바르지 않습니다.")
        found = self._pd()["versions"].get(self._doc_key(user, doc_id), {}).get(version)
        return found.model_copy(deep=True) if found is not None else None

    def drop_doc_version(self, user: str, doc_id: str, version: int) -> None:
        key = self._doc_key(user, doc_id)
        if self._pd()["docs"][key].version != version:
            self._pd()["versions"].get(key, {}).pop(version, None)

    def delete_doc(self, user: str, doc_id: str) -> None:
        key = self._doc_key(user, doc_id)
        table = self._pd()
        for name in ("docs", "versions", "files"):
            table[name].pop(key, None)

    def _file_name(self, name: str) -> str:
        safe = safe_file_name(name)
        if safe is None:
            raise DocFileRejected("첨부 파일 이름을 쓸 수 없습니다.")
        return safe

    def save_doc_file(self, user: str, doc_id: str, name: str, data: bytes) -> None:
        key, safe = self._doc_key(user, doc_id), self._file_name(name)
        if len(data) > self.max_doc_file_bytes:
            raise DocFileRejected("첨부 파일이 너무 큽니다.")
        files = self._pd()["files"].setdefault(key, {})
        if safe not in files and len(files) >= self.max_doc_files:
            raise DocFileRejected("첨부 파일 수가 상한에 닿았습니다.")
        files[safe] = bytes(data)

    def load_doc_file(self, user: str, doc_id: str, name: str) -> bytes | None:
        key, safe = self._doc_key(user, doc_id), self._file_name(name)
        return self._pd()["files"].get(key, {}).get(safe)

    def list_doc_files(self, user: str, doc_id: str) -> list[str]:
        return sorted(self._pd()["files"].get(self._doc_key(user, doc_id), {}))
