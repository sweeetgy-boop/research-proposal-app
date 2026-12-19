"""과제 폴더의 문서 연결·작업 문서 버전·권한 규칙 (ADR 0092) — 순수 함수.

- 연결: 과제에 문서를 달고(`attach`) 뗀다(`detach`). 읽을 때는 `resolve_links` 가 제안서(run)의
  지금 제목·상태·수정 시각을 채우고, 없어진 제안서·문서의 연결은 빼고, 과제를 가리키는데 연결이
  빠진 작업 문서는 뒤에 붙인다(문서가 있으면 폴더에 보인다).
- 버전: `revise` 는 바뀐 것이 있을 때만 버전을 하나 올린 문서를 돌려준다. 같은 내용이면 None —
  저장소는 새 버전 파일을 만들지 않는다.
- 권한: 과제·문서는 소유자만 읽고 고친다(`can_read`·`can_write`). 관리자(토큰)는 제안서와 같은
  규칙 — 전부 볼 수 있다.
- 자동으로 만든 과제: `auto_project` 가 제안서 하나를 담은 과제를 만든다(제목 = 제안서 제목).
  사용자가 제목·날짜를 고치기 전에는 제목이 제안서 제목을 따라간다. 되돌리기는 손대지 않은
  것(`is_untouched_auto`)만 지운다.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from rra.domain.models.project import (
    DocKind,
    DocLink,
    Project,
    WorkDoc,
    is_known_kind,
)
from rra.domain.rules.project_ids import project_id_for_run

UNTITLED_PROJECT = "제목 미정"


class _Unset:
    """ "그대로 둔다" 표시 — None(지우기)과 구분한다."""

    def __repr__(self) -> str:
        return "UNSET"


UNSET: Any = _Unset()


class ProjectRejected(ValueError):
    """과제를 그렇게 바꿀 수 없다 (메시지는 화면에 그대로 보인다)."""


class DocRejected(ValueError):
    """문서를 그렇게 만들거나 저장할 수 없다 (메시지는 화면에 그대로 보인다)."""


@dataclass(frozen=True)
class RunBrief:
    """제안서(run)의 지금 모습 — 과제 폴더가 문서 줄에 채우는 값."""

    title: str = ""
    status: str = ""
    updated_at: str = ""
    created_at: str = ""


# ── 권한 ────────────────────────────────────────────────────
def can_read(owner: str, user: str, *, admin: bool = False) -> bool:
    """소유자 본인 또는 관리자."""
    return admin or (bool(owner) and owner == user)


def can_write(owner: str, user: str, *, admin: bool = False) -> bool:
    """소유자 본인 또는 관리자 — 다른 사람은 고칠 수 없다."""
    return admin or (bool(owner) and owner == user)


# ── 문서 연결 ───────────────────────────────────────────────
def run_link(run_id: str, brief: RunBrief | None = None) -> DocLink:
    brief = brief or RunBrief()
    return DocLink(
        doc_id=run_id,
        kind=DocKind.PROPOSAL,
        title=brief.title,
        status=brief.status,
        source="run",
        updated_at=brief.updated_at,
    )


def doc_link(doc: WorkDoc) -> DocLink:
    return DocLink(
        doc_id=doc.id,
        kind=doc.kind,
        title=doc.title,
        status=doc.status,
        source="doc",
        updated_at=doc.updated_at,
    )


def attach(project: Project, link: DocLink, now: str, *, max_docs: int = 200) -> Project:
    """문서를 단다 — 이미 달린 문서면 그 줄을 바꾼다(순서 유지)."""
    documents = list(project.documents)
    for i, existing in enumerate(documents):
        if existing.doc_id == link.doc_id:
            documents[i] = link
            break
    else:
        if len(documents) >= max_docs:
            raise ProjectRejected(f"한 과제에는 문서를 {max_docs}건까지 둘 수 있습니다.")
        documents.append(link)
    return project.model_copy(update={"documents": documents, "updated_at": now})


def detach(project: Project, doc_id: str, now: str) -> Project:
    documents = [d for d in project.documents if d.doc_id != doc_id]
    if len(documents) == len(project.documents):
        return project
    return project.model_copy(update={"documents": documents, "updated_at": now})


def resolve_links(
    project: Project,
    runs: Mapping[str, RunBrief],
    docs: Mapping[str, WorkDoc],
) -> Project:
    """읽을 때의 과제 — 문서 줄을 지금 값으로 채운다 (저장하지 않는다).

    runs: 이 사용자의 제안서 {run_id: RunBrief}, docs: 이 사용자의 작업 문서 {doc_id: WorkDoc}.
    """
    documents: list[DocLink] = []
    seen: set[str] = set()
    for link in project.documents:
        if link.doc_id in seen:
            continue
        if link.source == "run":
            brief = runs.get(link.doc_id)
            if brief is None:
                continue  # 보존 기간이 지나 지워진 제안서
            documents.append(run_link(link.doc_id, brief))
        else:
            doc = docs.get(link.doc_id)
            if doc is None:
                continue
            documents.append(doc_link(doc))
        seen.add(link.doc_id)
    for doc in sorted(docs.values(), key=lambda d: (d.created_at, d.id)):
        if doc.project_id == project.id and doc.id not in seen:
            documents.append(doc_link(doc))
            seen.add(doc.id)
    update: dict[str, Any] = {"documents": documents}
    if follows_proposal_title(project):
        first = next((d for d in documents if d.source == "run"), None)
        if first is not None and first.title:
            update["title"] = first.title
    return project.model_copy(update=update)


def last_updated(project: Project) -> str:
    """과제의 최근 수정 시각 — 과제 자체와 달린 문서 가운데 가장 늦은 것."""
    stamps = [project.updated_at, *(d.updated_at for d in project.documents)]
    return max((s for s in stamps if s), default="")


# ── 과제 만들기·고치기 ──────────────────────────────────────
def clean_title(title: object) -> str:
    return Project(id="p-000000000000", user="x", title=str(title or "")).title


def new_project(
    project_id: str,
    user: str,
    title: object,
    now: str,
    *,
    started_on: date | None = None,
    due_on: date | None = None,
) -> Project:
    text = clean_title(title)
    if not text:
        raise ProjectRejected("과제 제목을 적어 주십시오.")
    return _validated(
        id=project_id,
        user=user,
        title=text,
        started_on=started_on,
        due_on=due_on,
        created_at=now,
        updated_at=now,
        origin="user",
        title_edited=True,
    )


def auto_project(user: str, run_id: str, brief: RunBrief, now: str) -> Project:
    """기존 제안서 하나를 담는 과제 — id 는 제안서 번호에서 정해진다(두 번 만들어도 같다)."""
    return Project(
        id=project_id_for_run(run_id),
        user=user,
        title=brief.title or UNTITLED_PROJECT,
        created_at=brief.created_at or now,
        updated_at=brief.updated_at or now,
        documents=[run_link(run_id, brief)],
        origin="auto",
    )


def edit_project(
    project: Project,
    now: str,
    *,
    title: Any = UNSET,
    started_on: Any = UNSET,
    due_on: Any = UNSET,
) -> Project:
    """제목·착수일·완료예정일 고치기. 바뀐 것이 없으면 그대로 돌려준다."""
    update: dict[str, Any] = {}
    if title is not UNSET:
        text = clean_title(title)
        if not text:
            raise ProjectRejected("과제 제목을 적어 주십시오.")
        if text != project.title:
            update["title"] = text
    if started_on is not UNSET and started_on != project.started_on:
        update["started_on"] = started_on
    if due_on is not UNSET and due_on != project.due_on:
        update["due_on"] = due_on
    if not update:
        return project
    data = project.model_dump()
    data.update(update, updated_at=now, edited=True)
    if "title" in update:
        data["title_edited"] = True
    return _validated(**data)


def _validated(**data: Any) -> Project:
    try:
        return Project.model_validate(data)
    except ValueError as exc:
        message = "완료예정일이 착수일보다 빠릅니다."
        if message in str(exc):
            raise ProjectRejected(message) from None
        raise ProjectRejected("과제 정보를 확인해 주십시오.") from None


def follows_proposal_title(project: Project) -> bool:
    """자동으로 만든 과제는 사용자가 제목을 고치기 전까지 제목이 제안서 제목을 따라간다."""
    return project.origin == "auto" and not project.title_edited


def is_untouched_auto(project: Project) -> bool:
    """되돌리기 대상 — 앱이 만들었고, 제목·날짜를 고치지 않았고, 문서가 그 제안서 하나뿐."""
    if project.origin != "auto" or project.edited or project.archived:
        return False
    if project.started_on is not None or project.due_on is not None:
        return False
    if len(project.documents) != 1:
        return False
    only = project.documents[0]
    return only.source == "run" and project.id == project_id_for_run(only.doc_id)


def may_delete(project: Project) -> None:
    """문서가 남아 있는 과제는 지우지 않는다 — 제안서·작업 문서를 과제와 함께 잃지 않게."""
    if project.documents:
        raise ProjectRejected(
            "문서가 남아 있는 과제는 지울 수 없습니다. 문서를 먼저 지워 주십시오."
            " 제안서는 지울 수 없습니다."
        )


# ── 작업 문서 ───────────────────────────────────────────────
def content_bytes(content: Mapping[str, Any]) -> int:
    return len(json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8"))


def check_content(content: object, max_bytes: int) -> dict[str, Any]:
    if not isinstance(content, Mapping):
        raise DocRejected("문서 내용 형식이 올바르지 않습니다.")
    try:
        size = content_bytes(content)
    except (TypeError, ValueError):
        raise DocRejected("문서 내용 형식이 올바르지 않습니다.") from None
    if size > max_bytes:
        raise DocRejected(f"문서 내용이 너무 큽니다 (상한 {max_bytes // 1024} KB).")
    return dict(content)


def check_new_doc(kind: object) -> str:
    """새 작업 문서의 종류 — 목록에 있는 종류만. 제안서는 작업 문서가 아니다(새 제안서로 만든다)."""
    if not is_known_kind(kind):
        raise DocRejected("모르는 문서 종류입니다.")
    if kind == DocKind.PROPOSAL:
        raise DocRejected("제안서는 [새 제안서]에서 만듭니다.")
    return str(kind)


def new_doc(
    doc_id: str,
    user: str,
    now: str,
    *,
    kind: object,
    title: object = "",
    project_id: str | None = None,
    form_id: str | None = None,
    content: Mapping[str, Any] | None = None,
    status: str = "draft",
    meta: Mapping[str, Any] | None = None,
    max_bytes: int = 1_048_576,
) -> WorkDoc:
    try:
        return WorkDoc(
            id=doc_id,
            user=user,
            project_id=project_id,
            kind=check_new_doc(kind),
            form_id=form_id,
            title=str(title or ""),
            status=status,  # type: ignore[arg-type]
            content=check_content(content or {}, max_bytes),
            version=1,
            created_at=now,
            updated_at=now,
            meta=check_content(meta or {}, max_bytes),
        )
    except DocRejected:
        raise
    except ValueError:
        raise DocRejected("문서 정보를 확인해 주십시오.") from None


def same_content(
    doc: WorkDoc,
    *,
    title: Any = UNSET,
    status: Any = UNSET,
    content: Any = UNSET,
    meta: Any = UNSET,
) -> bool:
    """저장하려는 값이 지금 문서와 같은가 (주지 않은 칸은 그대로로 본다)."""
    if title is not UNSET and clean_title(title) != doc.title:
        return False
    if status is not UNSET and status != doc.status:
        return False
    if content is not UNSET and _canon(content) != _canon(doc.content):
        return False
    return not (meta is not UNSET and _canon(meta) != _canon(doc.meta))


def revise(
    doc: WorkDoc,
    now: str,
    *,
    title: Any = UNSET,
    status: Any = UNSET,
    content: Any = UNSET,
    meta: Any = UNSET,
    max_bytes: int = 1_048_576,
) -> WorkDoc | None:
    """바뀐 것이 있으면 버전을 하나 올린 문서, 같은 내용이면 None (새 버전 없음)."""
    if content is not UNSET:
        content = check_content(content, max_bytes)
    if meta is not UNSET:
        meta = check_content(meta, max_bytes)
    if same_content(doc, title=title, status=status, content=content, meta=meta):
        return None
    data = doc.model_dump()
    if title is not UNSET:
        data["title"] = str(title or "")
    if status is not UNSET:
        data["status"] = status
    if content is not UNSET:
        data["content"] = content
    if meta is not UNSET:
        data["meta"] = meta
    data.update(version=doc.version + 1, updated_at=now)
    try:
        return WorkDoc.model_validate(data)
    except ValueError:
        raise DocRejected("문서 정보를 확인해 주십시오.") from None


def _canon(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
