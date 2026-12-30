from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol, runtime_checkable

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
    UsageRecord,
    VersionMarks,
)
from rra.domain.models.project import Project, WorkDoc


class RunNotFound(LookupError):
    """해당 사용자에게 그런 run 이 없다 (다른 사용자의 run 도 여기에 해당)."""


class ProjectNotFound(LookupError):
    """해당 사용자에게 그런 과제가 없다 (다른 사용자의 과제도 여기에 해당)."""


class DocNotFound(LookupError):
    """해당 사용자에게 그런 작업 문서가 없다 (다른 사용자의 문서도 여기에 해당)."""


class ProjectUnreadable(ValueError):
    """과제 파일은 있는데 읽을 수 없다 (깨졌거나 이 버전이 모르는 모양). 메시지에 내용은 없다."""


class DocUnreadable(ValueError):
    """작업 문서 파일은 있는데 읽을 수 없다. 메시지에 내용을 넣지 않는다."""


class DocFileRejected(ValueError):
    """작업 문서의 첨부 파일을 받을 수 없다 — 이름이 경로 조각으로 안전하지 않거나 너무 크다."""


class RunBusy(RuntimeError):
    """다른 실행(같은 프로세스든 다른 프로세스든)이 이 run 을 잡고 있다."""


@runtime_checkable
class RunClaim(Protocol):
    def release(self) -> None: ...


@runtime_checkable
class RunStorePort(Protocol):
    """생성 실행의 상태·체크포인트 저장소. 사용자별로 격리된다."""

    def create(self, user: str, req: ProposalRequest, steps: list[str], now: str) -> RunState: ...

    def load_state(self, user: str, run_id: str) -> RunState: ...

    def save_state(self, state: RunState) -> None: ...

    def load_request(self, user: str, run_id: str) -> ProposalRequest: ...

    # 항목 17 — 초안이 있는 run 에서 ①·② 입력을 바꿔 다시 쓸 때만 덮어쓴다
    def save_request(self, user: str, run_id: str, req: ProposalRequest) -> None: ...

    def save_snapshot(self, user: str, run_id: str, snapshot: RetrievalSnapshot) -> None: ...

    def load_snapshot(self, user: str, run_id: str) -> RetrievalSnapshot | None: ...

    def save_section(self, user: str, run_id: str, section: Section) -> None: ...

    def load_sections(self, user: str, run_id: str) -> dict[str, Section]: ...

    def save_draft(self, user: str, run_id: str, draft: Draft) -> None: ...

    def save_confirmation(self, user: str, run_id: str, confirmation: Confirmation) -> None:
        """사용자가 확정한 선택값 (선택지 id 만)."""
        ...

    def load_confirmation(self, user: str, run_id: str) -> Confirmation | None: ...

    # [5] 초안 버전(draft_vN)·검토 차수(review_rN). 모두 보존, 덮어쓰지 않는다.
    def save_version(self, user: str, run_id: str, version: DraftVersion) -> None: ...

    def load_version(self, user: str, run_id: str, version: int) -> DraftVersion | None: ...

    def list_versions(self, user: str, run_id: str) -> list[int]: ...

    # 항목 21 상태 표시(확인 기록) — 버전 파일은 그대로 두고 버전마다 표시 파일(marks_vN)에 쌓는다
    def save_marks(self, user: str, run_id: str, marks: VersionMarks) -> None: ...

    def load_marks(self, user: str, run_id: str, version: int) -> VersionMarks | None: ...

    def save_outline(self, user: str, run_id: str, data: dict[str, Any]) -> None:
        """Q2 섹션 설계도(Outline.model_dump) — outline.json."""
        ...

    def load_outline(self, user: str, run_id: str) -> dict[str, Any] | None: ...

    def save_candidates(self, user: str, run_id: str, data: dict[str, Any]) -> None:
        """Q7 핵심 섹션의 고르지 않은 후보 — candidates.json (버전에 넣지 않는다)."""
        ...

    def load_candidates(self, user: str, run_id: str) -> dict[str, Any] | None: ...

    def save_working(self, user: str, run_id: str, data: dict[str, Any]) -> None:
        """④ 임시 저장(autosave) — 서버 작업 사본 draft_working.json (버전 아님)."""
        ...

    def load_working(self, user: str, run_id: str) -> dict[str, Any] | None: ...

    def clear_working(self, user: str, run_id: str) -> None: ...

    def save_recommendations(self, user: str, run_id: str, data: dict[str, Any]) -> None:
        """차별화 과제 추천 결과 전체를 run 에 복사 (recommendations.json)."""
        ...

    def load_recommendations(self, user: str, run_id: str) -> dict[str, Any] | None: ...

    def save_idea_versions(self, user: str, run_id: str, data: list[dict[str, Any]]) -> None:
        """② 과제안 버전(원래 아이디어·고른 카드·직접 고친 안)을 run 에 복사
        (idea_versions.json)."""
        ...

    def load_idea_versions(self, user: str, run_id: str) -> list[dict[str, Any]] | None: ...

    # U3 섹션 다시 쓰기 후보(rewrite_<key>.json)·제안자 보완 메모(proposer_notes.json)
    def save_rewrite(self, user: str, run_id: str, key: str, data: dict[str, Any]) -> None: ...

    def load_rewrite(self, user: str, run_id: str, key: str) -> dict[str, Any] | None: ...

    def clear_rewrite(self, user: str, run_id: str, key: str) -> None: ...

    def save_notes(self, user: str, run_id: str, data: dict[str, Any]) -> None: ...

    def load_notes(self, user: str, run_id: str) -> dict[str, Any] | None: ...

    # U8 시범운영 측정 기록 (usage.json). 개인정보·본문 없음
    def save_usage(self, user: str, run_id: str, usage: UsageRecord) -> None: ...

    def load_usage(self, user: str, run_id: str) -> UsageRecord | None: ...

    def save_figure_image(self, user: str, run_id: str, sha: str, data: bytes, mime: str) -> None:
        """[G] 그림 파일(채택 그림·밑그림)을 해시 이름으로 저장 — 어느 버전이든 해시로 참조한다."""
        ...

    def load_figure_image(self, user: str, run_id: str, sha: str) -> tuple[bytes, str] | None:
        """(바이트, mime) 또는 None."""
        ...

    # 그림 백그라운드 작업(ADR 0045) — figures_job.json 과 작업 락(.figures.lock)
    def save_figure_job(self, user: str, run_id: str, job: FigureJob) -> None: ...

    def load_figure_job(self, user: str, run_id: str) -> FigureJob | None: ...

    def claim_figures(self, user: str, run_id: str) -> RunClaim:
        """그림 작업 락 — run 락과 따로(편집은 run 락이 필요 없다). 이미 잡혀 있으면 RunBusy.
        잡은 프로세스가 죽으면 풀린다 (재시작 뒤 '그리는 중' 이 남지 않게)."""
        ...

    def figures_alive(self, user: str, run_id: str) -> bool:
        """누군가 그림 작업 락을 잡고 있으면 True."""
        ...

    def save_review(self, user: str, run_id: str, review: ReviewRound) -> None: ...

    def load_review(self, user: str, run_id: str, round_no: int) -> ReviewRound | None: ...

    def list_reviews(self, user: str, run_id: str) -> list[int]: ...

    def list_runs(self, user: str, limit: int = 50) -> list[RunState]: ...

    def claim(self, user: str, run_id: str) -> RunClaim:
        """run 전용 락. 이미 잡혀 있으면 RunBusy. 잡은 프로세스가 죽으면 풀린다."""
        ...

    def is_alive(self, user: str, run_id: str) -> bool:
        """누군가 이 run 의 락을 잡고 있으면 True (= 실행 중이거나 대기 중)."""
        ...

    def list_users(self) -> list[str]:
        """run 이 하나라도 있는 사용자 목록 (보존기간 삭제용)."""
        ...

    def delete_run(self, user: str, run_id: str) -> None:
        """run 폴더(상태·입력·초안·manifest)를 통째로 지운다. 없으면 RunNotFound."""
        ...

    # ── 과제 폴더·작업 문서 (ADR 0092) ─────────────────────
    # runs/<user>/_projects/<project_id>.json,
    # runs/<user>/_docs/<doc_id>/{doc.json, versions/vN.json, files/<이름>}.
    # `_` 로 시작하는 폴더는 run 이 아니다 — list_runs·purge 는 보지 않고, 백업 묶음에는 함께
    # 들어간다. 과제만 있는 사용자도 list_users 에 나온다.
    def save_project(self, project: Project) -> None:
        """과제를 쓴다 (있으면 덮어쓴다). id·user 는 꼴이 맞아야 한다. 읽은 과제를 고쳐 쓸 때만
        쓴다 — 새 과제는 `create_project`."""
        ...

    def create_project(self, project: Project) -> bool:
        """그 id 의 과제가 **없을 때만** 쓴다. 이미 있으면(읽을 수 있든 없든) 쓰지 않고 False —
        읽지 못하는 파일(뒤 버전이 쓴 모양·깨진 파일)을 새 과제로 덮어쓰지 않는다."""
        ...

    def project_ids(self, user: str) -> list[str]:
        """그 사용자의 과제 id 전부 — 파일이 있으면 읽을 수 없어도 들어간다 (이름순)."""
        ...

    def load_project(self, user: str, project_id: str) -> Project:
        """없거나 id 꼴이 아니면 ProjectNotFound, 있는데 읽을 수 없으면 ProjectUnreadable."""
        ...

    def list_projects(self, user: str) -> list[Project]:
        """그 사용자의 과제 가운데 읽을 수 있는 것 전부 (만든 순). 읽지 못한 파일은 건너뛴다 —
        몇 건인지는 `project_ids` 와 견주어 안다."""
        ...

    def delete_project(self, user: str, project_id: str) -> None:
        """과제 파일만 지운다 (달린 제안서·문서는 건드리지 않는다). 없으면 ProjectNotFound."""
        ...

    def save_doc(self, doc: WorkDoc) -> None:
        """작업 문서를 쓴다 — doc.json 과 그 버전 파일(versions/v<doc.version>.json)."""
        ...

    def load_doc(self, user: str, doc_id: str) -> WorkDoc:
        """없거나 id 꼴이 아니면 DocNotFound, 있는데 읽을 수 없으면 DocUnreadable."""
        ...

    def list_docs(self, user: str) -> list[WorkDoc]:
        """그 사용자의 작업 문서 전부 (만든 순). 깨진 것은 건너뛴다."""
        ...

    def doc_versions(self, user: str, doc_id: str) -> list[int]: ...

    def load_doc_version(self, user: str, doc_id: str, version: int) -> WorkDoc | None: ...

    def drop_doc_version(self, user: str, doc_id: str, version: int) -> None:
        """지난 버전 파일 하나를 지운다 — 앱이 작업 하나를 하며 거친 중간 판에만 쓴다. 지금 버전은
        지우지 않는다. 없으면 아무 일도 없다."""
        ...

    def delete_doc(self, user: str, doc_id: str) -> None:
        """작업 문서 폴더(버전·첨부 포함)를 지운다. 없으면 DocNotFound."""
        ...

    def save_doc_file(self, user: str, doc_id: str, name: str, data: bytes) -> None:
        """첨부 파일(올린 원문 등). 이름이 안전하지 않으면 DocFileRejected."""
        ...

    def load_doc_file(self, user: str, doc_id: str, name: str) -> bytes | None: ...

    def list_doc_files(self, user: str, doc_id: str) -> list[str]: ...

    # 편집 화면의 자동 저장 기록 (ADR 0132) — 기능이 제 파일 하나를 두는 자리
    def item_dir(self, user: str, ref: str) -> Path | None:
        """제안서 또는 작업 문서의 폴더(번호 꼴로 가린다). 없는 것이면 RunNotFound·DocNotFound,
        폴더가 없는 저장소(메모리)면 None."""
        ...
