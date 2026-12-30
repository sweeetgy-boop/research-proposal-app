"""과제 폴더의 문서 연결·작업 문서 버전·권한 규칙 (ADR 0092) — 순수 함수.

- 연결: 과제에 문서를 달고(`attach`) 뗀다(`detach`). 읽을 때는 `resolve_links` 가 제안서(run)의
  지금 제목·상태·수정 시각을 채우고, 없어진 제안서·문서의 연결은 빼고, 과제를 가리키는데 연결이
  빠진 작업 문서는 뒤에 붙인다(문서가 있으면 폴더에 보인다).
- 버전: `revise` 는 바뀐 것이 있을 때만 버전을 하나 올린 문서를 돌려준다. 같은 내용이면 None —
  저장소는 새 버전 파일을 만들지 않는다.
- 권한: `access(owner, user, admin=, shared=)` 한 곳이 판정한다 — 소유자(와 관리자: 제안서와 같은
  규칙, 전부 볼 수 있다)는 모든 것을, 공유받은 사람(`shared`)은 `SHARED_READS`(지금 버전의 본문과
  한글 파일)만, 그 밖은 아무것도. 진입점은 `allows(access, 무엇)` 만 묻는다.
- 날짜: 착수일·완료예정일은 `DATE_MIN`~`DATE_MAX` 안, 완료예정일은 착수일보다 앞설 수 없다
  (`check_dates` — 만들 때·고칠 때만 본다. 이미 저장된 값은 읽을 때 따지지 않는다).
- 자동으로 만든 과제: `auto_project` 가 제안서 하나를 담은 과제를 만든다(제목 = 제안서 제목).
  사용자가 제목·날짜를 고치기 전에는 제목이 제안서 제목을 따라간다. 되돌리기는 손대지 않은
  것(`is_untouched_auto`)만 지운다.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from rra.domain.models.project import (
    DocKind,
    DocLink,
    Project,
    WorkDoc,
    is_known_kind,
    kind_label,
)
from rra.domain.rules.project_ids import project_id_for_run

UNTITLED_PROJECT = "제목 미정"
DATE_MIN = date(2000, 1, 1)
DATE_MAX = date(2100, 12, 31)
# 올린 파일 이름·근거 자리가 든 문서 — 관리자에게도 공유와 같은 칸만, 고치기는 주인만
OWNER_ONLY_KINDS = frozenset({"final_report"})
MAX_CONTENT_DEPTH = 32  # 문서 내용(JSON)의 겹침 깊이 상한

Access = Literal["owner", "shared"]
# 공유받은 사람이 열 수 있는 것 — 지금 버전의 본문과 한글 파일뿐
# (옛 버전·버전 목록·첨부·소유자의 과제는 아니다)
SHARED_READS: frozenset[str] = frozenset({"body", "hwpx"})


class _Unset:
    """ "그대로 둔다" 표시 — None(지우기)과 구분한다."""

    def __repr__(self) -> str:
        return "UNSET"


UNSET: Any = _Unset()


class ProjectRejected(ValueError):
    """과제를 그렇게 바꿀 수 없다 (메시지는 화면에 그대로 보인다)."""


class GuardRejected(ValueError):
    """기능의 문서 저장 규칙(`ApiContext.add_doc_guard`)이 내용을 받지 않음.

    메시지는 **화면 문구**다. 규칙은 이 예외로만 거절 이유를 사용자에게 보인다
    (다른 예외는 내부 문구가 새지 않게 일반 문구로 바뀐다)."""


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
def access(owner: str, user: str, *, admin: bool = False, shared: bool = False) -> Access | None:
    """그 사람이 이 과제·문서에 갖는 권한 — "owner"(소유자 본인·관리자), "shared"(공유받음),
    None(없음). 과제에는 공유가 없다(`shared` 를 주지 않는다)."""
    if admin or (bool(owner) and owner == user):
        return "owner"
    return "shared" if shared else None


def allows(level: Access | None, what: str) -> bool:
    """그 권한으로 `what` 을 할 수 있는가. 소유자는 전부, 공유받은 사람은 `SHARED_READS` 만.
    what: body(지금 버전 본문)·hwpx(지금 버전 한글 파일)·version(옛 버전)·versions(버전 목록)·
    files(첨부)·project(달린 과제)·write(고치기·지우기)."""
    if level == "owner":
        return True
    return level == "shared" and what in SHARED_READS


# ── 날짜 ────────────────────────────────────────────────────
def check_dates(started_on: date | None, due_on: date | None) -> None:
    """착수일·완료예정일 — 범위 안이고 순서가 맞아야 한다. 아니면 ProjectRejected(화면 문구)."""
    for label, value in (("착수일", started_on), ("완료예정일", due_on)):
        if value is not None and not DATE_MIN <= value <= DATE_MAX:
            raise ProjectRejected(
                f"{label}은 {DATE_MIN.year}년부터 {DATE_MAX.year}년 사이의 날짜로 적어 주십시오."
            )
    if started_on is not None and due_on is not None and due_on < started_on:
        raise ProjectRejected("완료예정일이 착수일보다 빠릅니다.")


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


def doc_link(doc: WorkDoc, *, lock: str = "") -> DocLink:
    """작업 문서의 문서 줄. lock 은 잠긴 까닭(열거값 글자) — 비어 있으면 잠기지 않은 문서."""
    return DocLink(
        doc_id=doc.id,
        kind=doc.kind,
        title=doc.title,
        status=doc.status,
        source="doc",
        updated_at=doc.updated_at,
        locked=bool(lock),
        lock_reason=str(lock or ""),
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
    locked: Mapping[str, str] | Collection[str] = (),
) -> Project:
    """읽을 때의 과제 — 문서 줄을 지금 값으로 채운다 (저장하지 않는다).

    runs: 이 사용자의 제안서 {run_id: RunBrief}, docs: 이 사용자의 작업 문서 {doc_id: WorkDoc},
    locked: 잠긴 작업 문서 {id: 잠긴 까닭}(ADR 0108 — 줄은 보이되 `locked` 표시가 붙는다. id 만
    주면 까닭은 `unknown_need`).
    """

    def lock_of(doc_id: str) -> str:
        if doc_id not in locked:
            return ""
        return str(locked[doc_id]) if isinstance(locked, Mapping) else "unknown_need"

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
            documents.append(doc_link(doc, lock=lock_of(doc.id)))
        seen.add(link.doc_id)
    for doc in sorted(docs.values(), key=lambda d: (d.created_at, d.id)):
        if doc.project_id == project.id and doc.id not in seen:
            documents.append(doc_link(doc, lock=lock_of(doc.id)))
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
    check_dates(started_on, due_on)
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
    if "started_on" in update or "due_on" in update:  # 날짜를 건드릴 때만 본다
        check_dates(
            update.get("started_on", project.started_on), update.get("due_on", project.due_on)
        )
    data = project.model_dump()
    data.update(update, updated_at=now, edited=True)
    if "title" in update:
        data["title_edited"] = True
    return _validated(**data)


def _validated(**data: Any) -> Project:
    try:
        return Project.model_validate(data)
    except ValueError:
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


def too_deep(value: Any, limit: int = MAX_CONTENT_DEPTH) -> bool:
    """dict·list 가 limit 겹보다 깊게 들어 있는가 (재귀 없이 센다 — 스택을 넘기지 않게)."""
    layer = [value]
    for _ in range(limit + 1):
        nxt: list[Any] = []
        for item in layer:
            if isinstance(item, Mapping):
                nxt.extend(item.values())
            elif isinstance(item, list | tuple):
                nxt.extend(item)
        if not nxt:
            return False
        layer = nxt
    return True


def check_content(content: object, max_bytes: int) -> dict[str, Any]:
    if not isinstance(content, Mapping):
        raise DocRejected("문서 내용 형식이 올바르지 않습니다.")
    if too_deep(content):
        raise DocRejected("문서 내용의 구조가 너무 깊습니다.")
    try:
        size = content_bytes(content)
    except (TypeError, ValueError, RecursionError):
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


def check_form_kind(kind: object, form_doc_kind: str, form_renderer: str) -> None:
    """문서 종류와 서식의 짝 — 서식이 만드는 문서 종류가 정해져 있으면 그 종류로만 만든다.
    제안서 서식(`renderer: proposal`)으로는 작업 문서를 만들지 않는다. 서식의 문서 종류가
    비어 있으면 어느 종류든 된다."""
    if form_renderer == "proposal":
        raise DocRejected("제안서 서식의 문서는 [새 제안서]에서 만듭니다.")
    if form_doc_kind and kind != form_doc_kind:
        raise DocRejected(f"이 서식으로는 {kind_label(form_doc_kind)} 문서만 만들 수 있습니다.")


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
