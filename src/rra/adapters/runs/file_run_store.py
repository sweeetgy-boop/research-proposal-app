"""RunStorePort 구현 — runs/<user>/<run_id>/ 디렉터리 하나가 run 하나.

    runs/.generate.lock                      (전역 슬롯, FlockSlot)
    runs/<user>/<run_id>/state.json          상태·step 기록 (원문 일부 포함: lint 메시지)
                        request.json         제안 입력 (민감)
                        context.json         검색 스냅샷 (청크 본문)
                        sections/<key>.json  근거 검증을 통과한 섹션 체크포인트
                        draft.json           완성 초안
                        confirmed.json       사용자가 확정한 선택값 (선택지 id 만)
                        versions/draft_vN.json  초안 버전 (v1=로컬 초안, 편집·되돌리기마다 +1)
                        versions/marks_vN.json  그 버전의 상태 표시(그림 확인·근거 승인 …, 버전
                        아님)
                        reviews/review_rN.json  검토 차수 결과 (의견·수정안·전송 범위)
                        manifest.json        해시·id 만 (FileRunLog)
                        .lock                run 락 (살아있는 실행 표시)
                        figures_job.json     그림 백그라운드 작업 (자리·도착한 그림, ADR 0045)
                        .figures.lock        그림 작업 락 (그리는 중 표시, run 락과 따로)
    runs/<user>/_projects/<project_id>.json  과제 (ADR 0092) — 달린 문서 목록·착수일·완료예정일
    runs/<user>/_docs/<doc_id>/doc.json      작업 문서의 지금 내용
                              versions/vN.json  저장할 때마다 한 버전 (같은 내용이면 없음)
                              files/<이름>      첨부 파일 (올린 원문 등)

`_` 로 시작하는 폴더는 run 이 아니다 — run 목록·보존 기간 삭제는 보지 않는다(run_id 꼴이 아니다).
백업 묶음(adapters/runs/archive)은 runs/ 를 통째로 담으므로 함께 들어간다.

user·run_id·section key 는 정규식으로 검증한 뒤에만 경로에 쓴다. 디렉터리 700, 파일 600.
개인정보(제안자 성명·연락처)는 저장하지 않는다 — ProposalRequest 에 그런 필드가 없다.
"""

from __future__ import annotations

import logging
import re
import secrets
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from rra.adapters.runs._fs import (
    compact,
    create_json,
    ensure_dir,
    read_json,
    write_bytes,
    write_json,
)
from rra.adapters.runs.locks import FileLockClaim, is_locked, try_lock
from rra.application.ports import (
    DocFileRejected,
    DocNotFound,
    DocUnreadable,
    ProjectNotFound,
    ProjectUnreadable,
    RunBusy,
    RunNotFound,
)
from rra.domain.models import (
    Confirmation,
    Draft,
    DraftVersion,
    FigureJob,
    ProposalRequest,
    RetrievalSnapshot,
    ReviewRound,
    RunState,
    Section,
    StepRecord,
    UsageRecord,
    VersionMarks,
)
from rra.domain.models.project import Project, WorkDoc
from rra.domain.models.run import is_valid_run_id
from rra.domain.rules.project_ids import is_doc_id, is_project_id, safe_file_name

_USER = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_SECTION = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_SHA = re.compile(r"^[0-9a-f]{16,64}$")
PROJECTS_DIR = "_projects"
DOCS_DIR = "_docs"
MAX_DOC_FILE_BYTES = 20 * 1024 * 1024
MAX_DOC_FILES = 20
logger = logging.getLogger("rra.runs.store")


class FileRunStore:
    def __init__(
        self,
        root: Path,
        *,
        max_doc_file_bytes: int = MAX_DOC_FILE_BYTES,
        max_doc_files: int = MAX_DOC_FILES,
    ):
        self.root = Path(root)
        self.max_doc_file_bytes = int(max_doc_file_bytes)
        self.max_doc_files = int(max_doc_files)

    def __repr__(self) -> str:
        return "FileRunStore()"

    # ── 경로 ─────────────────────────────────────────────
    def _user_dir(self, user: str) -> Path:
        if not _USER.match(user):
            raise ValueError("user 형식이 올바르지 않습니다.")
        return self.root / user

    def _run_dir(self, user: str, run_id: str, *, must_exist: bool = True) -> Path:
        if not is_valid_run_id(run_id):
            raise RunNotFound("run_id 형식이 올바르지 않습니다.")
        path = self._user_dir(user) / run_id
        if must_exist and not (path / "state.json").is_file():
            raise RunNotFound("run 이 없습니다.")
        return path

    def item_dir(self, user: str, ref: str) -> Path:
        """제안서 또는 작업 문서의 폴더 — 번호 꼴로 가린다. 없으면 RunNotFound·DocNotFound."""
        return self._doc_dir(user, ref) if is_doc_id(ref) else self._run_dir(user, ref)

    # ── 생성·상태 ────────────────────────────────────────
    def create(self, user: str, req: ProposalRequest, steps: list[str], now: str) -> RunState:
        ensure_dir(self.root)
        ensure_dir(self._user_dir(user))
        while True:
            stamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
            run_id = f"{stamp}-{secrets.token_hex(4)}"
            path = self._run_dir(user, run_id, must_exist=False)
            if not path.exists():
                break
        ensure_dir(path)
        ensure_dir(path / "sections")
        state = RunState(
            run_id=run_id,
            user=user,
            steps=[StepRecord(name=n) for n in steps],
            created_at=now,
            updated_at=now,
        )
        write_json(path / "request.json", req.model_dump(mode="json"))
        write_json(path / "state.json", state.model_dump(mode="json"))
        return state

    def load_state(self, user: str, run_id: str) -> RunState:
        return RunState.model_validate(read_json(self._run_dir(user, run_id) / "state.json"))

    def save_state(self, state: RunState) -> None:
        path = self._run_dir(state.user, state.run_id)
        write_json(path / "state.json", state.model_dump(mode="json"))

    def load_request(self, user: str, run_id: str) -> ProposalRequest:
        return ProposalRequest.model_validate(
            read_json(self._run_dir(user, run_id) / "request.json")
        )

    def save_request(self, user: str, run_id: str, req: ProposalRequest) -> None:
        write_json(self._run_dir(user, run_id) / "request.json", req.model_dump(mode="json"))

    # ── 체크포인트 ───────────────────────────────────────
    def save_snapshot(self, user: str, run_id: str, snapshot: RetrievalSnapshot) -> None:
        write_json(self._run_dir(user, run_id) / "context.json", snapshot.model_dump(mode="json"))

    def load_snapshot(self, user: str, run_id: str) -> RetrievalSnapshot | None:
        path = self._run_dir(user, run_id) / "context.json"
        return RetrievalSnapshot.model_validate(read_json(path)) if path.is_file() else None

    def save_section(self, user: str, run_id: str, section: Section) -> None:
        if not _SECTION.match(section.key):
            raise ValueError("section key 형식이 올바르지 않습니다.")
        path = ensure_dir(self._run_dir(user, run_id) / "sections")
        write_json(path / f"{section.key}.json", section.model_dump(mode="json"))

    def load_sections(self, user: str, run_id: str) -> dict[str, Section]:
        path = self._run_dir(user, run_id) / "sections"
        out: dict[str, Section] = {}
        if path.is_dir():
            for f in sorted(path.glob("*.json")):
                if _SECTION.match(f.stem):
                    section = Section.model_validate(read_json(f))
                    if section.key == f.stem:
                        out[section.key] = section
        return out

    def save_draft(self, user: str, run_id: str, draft: Draft) -> None:
        write_json(self._run_dir(user, run_id) / "draft.json", draft.model_dump(mode="json"))

    def save_confirmation(self, user: str, run_id: str, confirmation: Confirmation) -> None:
        for key in confirmation.choices:
            if not _SECTION.match(key):
                raise ValueError("section key 형식이 올바르지 않습니다.")
        write_json(
            self._run_dir(user, run_id) / "confirmed.json", confirmation.model_dump(mode="json")
        )

    def load_confirmation(self, user: str, run_id: str) -> Confirmation | None:
        path = self._run_dir(user, run_id) / "confirmed.json"
        return Confirmation.model_validate(read_json(path)) if path.is_file() else None

    # ── [5] 버전·검토 ────────────────────────────────────
    @staticmethod
    def _number(value: int, what: str) -> int:
        if not isinstance(value, int) or isinstance(value, bool) or value < 1 or value > 10_000:
            raise ValueError(f"{what} 번호가 올바르지 않습니다.")
        return value

    def save_version(self, user: str, run_id: str, version: DraftVersion) -> None:
        n = self._number(version.version, "버전")
        path = ensure_dir(self._run_dir(user, run_id) / "versions")
        write_json(path / f"draft_v{n}.json", version.model_dump(mode="json"))

    def load_version(self, user: str, run_id: str, version: int) -> DraftVersion | None:
        n = self._number(version, "버전")
        path = self._run_dir(user, run_id) / "versions" / f"draft_v{n}.json"
        return DraftVersion.model_validate(read_json(path)) if path.is_file() else None

    def list_versions(self, user: str, run_id: str) -> list[int]:
        return self._numbers(self._run_dir(user, run_id) / "versions", "draft_v")

    def save_marks(self, user: str, run_id: str, marks: VersionMarks) -> None:
        n = self._number(marks.version, "버전")
        path = ensure_dir(self._run_dir(user, run_id) / "versions")
        write_json(path / f"marks_v{n}.json", marks.model_dump(mode="json"))

    def load_marks(self, user: str, run_id: str, version: int) -> VersionMarks | None:
        n = self._number(version, "버전")
        path = self._run_dir(user, run_id) / "versions" / f"marks_v{n}.json"
        return VersionMarks.model_validate(read_json(path)) if path.is_file() else None

    def save_outline(self, user: str, run_id: str, data: dict[str, Any]) -> None:
        write_json(self._run_dir(user, run_id) / "outline.json", data)

    def load_outline(self, user: str, run_id: str) -> dict[str, Any] | None:
        path = self._run_dir(user, run_id) / "outline.json"
        return read_json(path) if path.is_file() else None

    # ── [G] 그림 파일 — 해시 이름 (figures/<sha>.png|jpg) ──
    def save_figure_image(self, user: str, run_id: str, sha: str, data: bytes, mime: str) -> None:
        path = ensure_dir(self._run_dir(user, run_id) / "figures") / self._figure_name(sha, mime)
        write_bytes(path, data)

    def load_figure_image(self, user: str, run_id: str, sha: str) -> tuple[bytes, str] | None:
        folder = self._run_dir(user, run_id) / "figures"
        for mime in ("image/png", "image/jpeg"):
            path = folder / self._figure_name(sha, mime)
            if path.is_file():
                return path.read_bytes(), mime
        return None

    @staticmethod
    def _figure_name(sha: str, mime: str) -> str:
        if not _SHA.match(sha):
            raise ValueError("그림 해시 형식이 올바르지 않습니다.")
        return f"{sha}.{'jpg' if mime == 'image/jpeg' else 'png'}"

    def save_candidates(self, user: str, run_id: str, data: dict[str, Any]) -> None:
        write_json(self._run_dir(user, run_id) / "candidates.json", data)

    def load_candidates(self, user: str, run_id: str) -> dict[str, Any] | None:
        path = self._run_dir(user, run_id) / "candidates.json"
        return read_json(path) if path.is_file() else None

    def save_working(self, user: str, run_id: str, data: dict[str, Any]) -> None:
        write_json(self._run_dir(user, run_id) / "draft_working.json", data)

    def load_working(self, user: str, run_id: str) -> dict[str, Any] | None:
        path = self._run_dir(user, run_id) / "draft_working.json"
        return read_json(path) if path.is_file() else None

    def clear_working(self, user: str, run_id: str) -> None:
        path = self._run_dir(user, run_id) / "draft_working.json"
        if path.is_file():
            path.unlink()

    def save_recommendations(self, user: str, run_id: str, data: dict[str, Any]) -> None:
        write_json(self._run_dir(user, run_id) / "recommendations.json", data)

    def load_recommendations(self, user: str, run_id: str) -> dict[str, Any] | None:
        path = self._run_dir(user, run_id) / "recommendations.json"
        return read_json(path) if path.is_file() else None

    def save_idea_versions(self, user: str, run_id: str, data: list[dict[str, Any]]) -> None:
        write_json(self._run_dir(user, run_id) / "idea_versions.json", {"versions": list(data)})

    def load_idea_versions(self, user: str, run_id: str) -> list[dict[str, Any]] | None:
        path = self._run_dir(user, run_id) / "idea_versions.json"
        if not path.is_file():
            return None
        data = read_json(path)
        return list(data.get("versions") or []) if isinstance(data, dict) else None

    # ── U3 다시 쓰기 후보·보완 메모 / U8 usage ─────────────────
    def _rewrite_path(self, user: str, run_id: str, key: str) -> Path:
        if not _SECTION.match(key):
            raise ValueError("section key 형식이 올바르지 않습니다.")
        return ensure_dir(self._run_dir(user, run_id) / "rewrites") / f"rewrite_{key}.json"

    def save_rewrite(self, user: str, run_id: str, key: str, data: dict[str, Any]) -> None:
        write_json(self._rewrite_path(user, run_id, key), data)

    def load_rewrite(self, user: str, run_id: str, key: str) -> dict[str, Any] | None:
        path = self._rewrite_path(user, run_id, key)
        return read_json(path) if path.is_file() else None

    def clear_rewrite(self, user: str, run_id: str, key: str) -> None:
        path = self._rewrite_path(user, run_id, key)
        if path.is_file():
            path.unlink()

    def save_notes(self, user: str, run_id: str, data: dict[str, Any]) -> None:
        write_json(self._run_dir(user, run_id) / "proposer_notes.json", data)

    def load_notes(self, user: str, run_id: str) -> dict[str, Any] | None:
        path = self._run_dir(user, run_id) / "proposer_notes.json"
        return read_json(path) if path.is_file() else None

    def save_usage(self, user: str, run_id: str, usage: UsageRecord) -> None:
        write_json(self._run_dir(user, run_id) / "usage.json", usage.model_dump(mode="json"))

    def load_usage(self, user: str, run_id: str) -> UsageRecord | None:
        path = self._run_dir(user, run_id) / "usage.json"
        return UsageRecord.model_validate(read_json(path)) if path.is_file() else None

    def save_review(self, user: str, run_id: str, review: ReviewRound) -> None:
        n = self._number(review.round, "차수")
        path = ensure_dir(self._run_dir(user, run_id) / "reviews")
        write_json(path / _review_file(n), review.model_dump(mode="json"))

    def load_review(self, user: str, run_id: str, round_no: int) -> ReviewRound | None:
        n = self._number(round_no, "차수")
        folder = self._run_dir(user, run_id) / "reviews"
        for name in (_review_file(n), f"review_r{n}.json"):  # 새 이름 → 옛 이름(review_rN)
            path = folder / name
            if path.is_file():
                data = read_json(path)
                data.setdefault("kind", "draft" if n == 1 else "final")
                return ReviewRound.model_validate(data)
        return None

    def list_reviews(self, user: str, run_id: str) -> list[int]:
        folder = self._run_dir(user, run_id) / "reviews"
        if not folder.is_dir():
            return []
        rounds: set[int] = set()
        for p in folder.glob("*.json"):
            n = _review_round(p.name)
            if n is not None:
                rounds.add(n)
        return sorted(rounds)

    @staticmethod
    def _numbers(directory: Path, prefix: str) -> list[int]:
        if not directory.is_dir():
            return []
        found = []
        for f in directory.glob(f"{prefix}*.json"):
            tail = f.stem[len(prefix) :]
            if tail.isdigit():
                found.append(int(tail))
        return sorted(found)

    def list_runs(self, user: str, limit: int = 50) -> list[RunState]:
        base = self._user_dir(user)
        if not base.is_dir():
            return []
        ids = sorted((p.name for p in base.iterdir() if is_valid_run_id(p.name)), reverse=True)
        out: list[RunState] = []
        for run_id in ids[:limit]:
            try:
                out.append(self.load_state(user, run_id))
            except (RunNotFound, ValueError):
                continue  # 만들다 만 디렉터리·깨진 상태 파일은 건너뛴다
        return out

    def list_users(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(p.name for p in self.root.iterdir() if p.is_dir() and _USER.match(p.name))

    def delete_run(self, user: str, run_id: str) -> None:
        """run 디렉터리 삭제. 경로는 검증된 user·run_id 로만 만들고 root 안인지 다시 확인한다."""
        path = self._run_dir(user, run_id)
        if path.resolve().parent.parent != self.root.resolve():
            raise RunNotFound("run 경로가 저장소 밖입니다.")
        shutil.rmtree(path)

    # ── 락 ───────────────────────────────────────────────
    def claim(self, user: str, run_id: str) -> FileLockClaim:
        fd = try_lock(self._run_dir(user, run_id) / ".lock")
        if fd is None:
            raise RunBusy("다른 실행이 이 run 을 잡고 있습니다.")
        return FileLockClaim(fd)

    def is_alive(self, user: str, run_id: str) -> bool:
        return is_locked(self._run_dir(user, run_id) / ".lock")

    # ── 그림 백그라운드 작업 (ADR 0045) ─────────────────────
    def save_figure_job(self, user: str, run_id: str, job: FigureJob) -> None:
        write_json(self._run_dir(user, run_id) / "figures_job.json", job.model_dump(mode="json"))

    def load_figure_job(self, user: str, run_id: str) -> FigureJob | None:
        path = self._run_dir(user, run_id) / "figures_job.json"
        return FigureJob.model_validate(read_json(path)) if path.is_file() else None

    def claim_figures(self, user: str, run_id: str) -> FileLockClaim:
        fd = try_lock(self._run_dir(user, run_id) / ".figures.lock")
        if fd is None:
            raise RunBusy("다른 실행이 이 run 의 그림을 그리고 있습니다.")
        return FileLockClaim(fd)

    def figures_alive(self, user: str, run_id: str) -> bool:
        return is_locked(self._run_dir(user, run_id) / ".figures.lock")

    # ── 과제 폴더 (ADR 0092) ────────────────────────────────
    def _project_path(self, user: str, project_id: str) -> Path:
        if not is_project_id(project_id):
            raise ProjectNotFound("과제 id 형식이 올바르지 않습니다.")
        return self._user_dir(user) / PROJECTS_DIR / f"{project_id}.json"

    def save_project(self, project: Project) -> None:
        path = self._project_path(project.user, project.id)
        ensure_dir(self.root)
        ensure_dir(self._user_dir(project.user))
        ensure_dir(path.parent)
        write_json(path, project.model_dump(mode="json"))

    def create_project(self, project: Project) -> bool:
        path = self._project_path(project.user, project.id)
        ensure_dir(self.root)
        ensure_dir(self._user_dir(project.user))
        ensure_dir(path.parent)
        return create_json(path, project.model_dump(mode="json"))

    def project_ids(self, user: str) -> list[str]:
        folder = self._user_dir(user) / PROJECTS_DIR
        if not folder.is_dir():
            return []
        return sorted(p.stem for p in folder.glob("p-*.json") if is_project_id(p.stem))

    def load_project(self, user: str, project_id: str) -> Project:
        path = self._project_path(user, project_id)
        if not path.is_file():
            raise ProjectNotFound("과제가 없습니다.")
        try:
            project = Project.model_validate(read_json(path))
        except (ValueError, OSError, RecursionError):  # 깨진 JSON·모르는 모양 (내용은 싣지 않는다)
            raise ProjectUnreadable("과제 파일을 읽을 수 없습니다.") from None
        if project.id != project_id or project.user != user:
            raise ProjectNotFound("과제가 없습니다.")
        return project

    def list_projects(self, user: str) -> list[Project]:
        out: list[Project] = []
        skipped = 0
        for project_id in self.project_ids(user):
            try:
                out.append(self.load_project(user, project_id))
            except ProjectUnreadable:
                skipped += 1  # 읽지 못한 파일은 건너뛰되 건드리지 않는다
            except ProjectNotFound:
                continue  # 다른 사람의 파일이 끼어 있다 — 내 과제가 아니다
        if skipped:
            logger.warning("runs.projects.unreadable count=%d", skipped)  # 건수만 (이름·내용 없음)
        return sorted(out, key=lambda p: (p.created_at, p.id))

    def delete_project(self, user: str, project_id: str) -> None:
        path = self._project_path(user, project_id)
        if not path.is_file():
            raise ProjectNotFound("과제가 없습니다.")
        path.unlink()

    # ── 작업 문서 (ADR 0092) ────────────────────────────────
    def _doc_dir(self, user: str, doc_id: str, *, must_exist: bool = True) -> Path:
        if not is_doc_id(doc_id):
            raise DocNotFound("문서 id 형식이 올바르지 않습니다.")
        path = self._user_dir(user) / DOCS_DIR / doc_id
        if must_exist and not (path / "doc.json").is_file():
            raise DocNotFound("문서가 없습니다.")
        return path

    def save_doc(self, doc: WorkDoc) -> None:
        n = self._number(doc.version, "버전")
        path = self._doc_dir(doc.user, doc.id, must_exist=False)
        ensure_dir(self.root)
        ensure_dir(self._user_dir(doc.user))
        ensure_dir(path.parent)
        ensure_dir(path)
        body = compact(doc.model_dump(mode="json"))
        write_bytes(ensure_dir(path / "versions") / f"v{n}.json", body)
        write_bytes(path / "doc.json", body)

    def _read_doc(self, path: Path) -> WorkDoc:
        try:
            return WorkDoc.model_validate(read_json(path))
        except (ValueError, OSError, RecursionError):  # 깨진 JSON·모르는 모양 (내용은 싣지 않는다)
            raise DocUnreadable("문서 파일을 읽을 수 없습니다.") from None

    def load_doc(self, user: str, doc_id: str) -> WorkDoc:
        doc = self._read_doc(self._doc_dir(user, doc_id) / "doc.json")
        if doc.id != doc_id or doc.user != user:
            raise DocNotFound("문서가 없습니다.")
        return doc

    def list_docs(self, user: str) -> list[WorkDoc]:
        folder = self._user_dir(user) / DOCS_DIR
        if not folder.is_dir():
            return []
        out: list[WorkDoc] = []
        skipped = 0
        for path in folder.iterdir():
            if not is_doc_id(path.name):
                continue
            try:
                out.append(self.load_doc(user, path.name))
            except DocUnreadable:
                skipped += 1
            except DocNotFound:
                continue  # 만들다 만 폴더·다른 사람의 문서
        if skipped:
            logger.warning("runs.docs.unreadable count=%d", skipped)  # 건수만 (이름·내용 없음)
        return sorted(out, key=lambda d: (d.created_at, d.id))

    def doc_versions(self, user: str, doc_id: str) -> list[int]:
        return self._numbers(self._doc_dir(user, doc_id) / "versions", "v")

    def load_doc_version(self, user: str, doc_id: str, version: int) -> WorkDoc | None:
        n = self._number(version, "버전")
        path = self._doc_dir(user, doc_id) / "versions" / f"v{n}.json"
        return self._read_doc(path) if path.is_file() else None

    def drop_doc_version(self, user: str, doc_id: str, version: int) -> None:
        n = self._number(version, "버전")
        path = self._doc_dir(user, doc_id)
        if self.load_doc(user, doc_id).version != n:
            (path / "versions" / f"v{n}.json").unlink(missing_ok=True)

    def delete_doc(self, user: str, doc_id: str) -> None:
        path = self._doc_dir(user, doc_id)
        if path.resolve().parent.parent.parent != self.root.resolve():
            raise DocNotFound("문서 경로가 저장소 밖입니다.")
        shutil.rmtree(path)

    def _doc_file(self, user: str, doc_id: str, name: str) -> Path:
        safe = safe_file_name(name)
        if safe is None:
            raise DocFileRejected("첨부 파일 이름을 쓸 수 없습니다.")
        folder = self._doc_dir(user, doc_id) / "files"
        path = folder / safe
        if path.parent != folder:  # 이름 규칙이 막지만 한 번 더 — 폴더 밖으로 나가지 않는다
            raise DocFileRejected("첨부 파일 이름을 쓸 수 없습니다.")
        return path

    def save_doc_file(self, user: str, doc_id: str, name: str, data: bytes) -> None:
        path = self._doc_file(user, doc_id, name)
        if len(data) > self.max_doc_file_bytes:
            raise DocFileRejected("첨부 파일이 너무 큽니다.")
        if not path.exists() and len(self.list_doc_files(user, doc_id)) >= self.max_doc_files:
            raise DocFileRejected("첨부 파일 수가 상한에 닿았습니다.")
        ensure_dir(path.parent)
        write_bytes(path, data)

    def load_doc_file(self, user: str, doc_id: str, name: str) -> bytes | None:
        path = self._doc_file(user, doc_id, name)
        if path.is_symlink() or not path.is_file():
            return None
        return path.read_bytes()

    def list_doc_files(self, user: str, doc_id: str) -> list[str]:
        folder = self._doc_dir(user, doc_id) / "files"
        if not folder.is_dir():
            return []
        return sorted(
            p.name
            for p in folder.iterdir()
            if p.is_file() and not p.is_symlink() and safe_file_name(p.name) == p.name
        )


def _review_file(round_no: int) -> str:
    """round 1 = 1차 검토(review_draft.json), round n ≥ 2 = 최종 검토(review_final_r{n-1}.json)."""
    return "review_draft.json" if round_no == 1 else f"review_final_r{round_no - 1}.json"


_LEGACY_REVIEW = re.compile(r"^review_r(\d+)\.json$")
_FINAL_REVIEW = re.compile(r"^review_final_r(\d+)\.json$")


def _review_round(name: str) -> int | None:
    if name == "review_draft.json":
        return 1
    if m := _FINAL_REVIEW.match(name):
        return int(m.group(1)) + 1
    if m := _LEGACY_REVIEW.match(name):
        return int(m.group(1))
    return None
