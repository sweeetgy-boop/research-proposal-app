"""과제 폴더 응답 모양 (ADR 0092) — REST 가 쓰는 직렬화. 로직 없음(규칙은 domain).

사용자 글(과제·문서 제목, 문서 내용)과 AI 글은 `clean` 을 거쳐 나간다.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from datetime import date
from typing import Any

from rra.domain.models.form import KIND_LABEL as FORM_KIND_LABEL
from rra.domain.models.form import FormSpec
from rra.domain.models.project import (
    DOC_STATUS_LABEL,
    STAGE_LABEL,
    STAGE_ORDER,
    Deadline,
    DocLink,
    Project,
    WorkDoc,
    kind_label,
)
from rra.domain.rules import project_deadlines as deadline_rules
from rra.domain.rules.project_docs import last_updated
from rra.domain.rules.project_stage import stage_label, stage_of, stage_steps

Clean = Callable[[str], str]


def stages_payload() -> list[dict[str, str]]:
    """단계 순서와 이름 — 화면의 진행 막대가 쓴다."""
    return [{"key": str(s.value), "label": STAGE_LABEL[s]} for s in STAGE_ORDER]


def deadline_payload(item: Deadline, today: date, clean: Clean) -> dict[str, Any]:
    return {
        "key": item.key,
        "label": clean(item.label),
        "date": item.date.isoformat(),
        "basis": clean(item.basis),
        "days_left": deadline_rules.days_left(item, today),
    }


def doc_link_payload(link: DocLink, clean: Clean) -> dict[str, Any]:
    return {
        "doc_id": link.doc_id,
        "kind": link.kind,
        "kind_label": kind_label(link.kind),
        "title": clean(link.title),
        "status": link.status,
        # 작업 문서만 — 제안서의 상태 이름은 화면이 제안서 목록과 같은 표로 바꾼다
        "status_label": DOC_STATUS_LABEL.get(link.status, "") if link.source == "doc" else "",
        "source": link.source,
        "updated_at": link.updated_at,
    }


def project_payload(
    project: Project,
    *,
    today: date,
    clean: Clean,
    deadlines: Iterable[Deadline] = (),
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """과제 한 건. `deadlines` 는 이미 합쳐 정렬한 목록, `extra` 는 확장이 더한 칸
    (기본 칸과 겹치면 오류)."""
    items = list(deadlines)
    stage = stage_of(project, today)
    coming = deadline_rules.next_deadline(items, today)
    out: dict[str, Any] = {
        "id": project.id,
        "title": clean(project.title),
        "started_on": project.started_on.isoformat() if project.started_on else None,
        "due_on": project.due_on.isoformat() if project.due_on else None,
        "created_at": project.created_at,
        "updated_at": last_updated(project),
        "archived": project.archived,
        "origin": project.origin,
        "stage": str(stage.value),
        "stage_label": stage_label(stage),
        "stage_steps": stage_steps(stage),
        "documents": [doc_link_payload(d, clean) for d in project.documents],
        "doc_count": len(project.documents),
        "deadlines": [deadline_payload(d, today, clean) for d in items],
        "next_deadline": deadline_payload(coming, today, clean) if coming else None,
    }
    for key, value in (extra or {}).items():
        if key in out:
            raise ValueError(f"과제 응답에 이미 있는 칸입니다: {key}")
        out[key] = value
    return out


def doc_payload(
    doc: WorkDoc,
    *,
    clean: Clean,
    clean_data: Callable[[Any], Any],
    project: Project | None = None,
    form: FormSpec | None = None,
    files: Iterable[str] = (),
    latest: int | None = None,
) -> dict[str, Any]:
    """작업 문서 한 건 (내용 포함). `latest` 는 옛 버전을 볼 때의 지금 버전 번호."""
    return {
        "id": doc.id,
        "kind": doc.kind,
        "kind_label": kind_label(doc.kind),
        "title": clean(doc.title),
        "status": doc.status,
        "status_label": DOC_STATUS_LABEL.get(doc.status, ""),
        "version": doc.version,
        "latest_version": latest if latest is not None else doc.version,
        "form_id": doc.form_id,
        "form_name": clean(form.name) if form is not None else None,
        "project": {"id": project.id, "title": clean(project.title)} if project else None,
        "content": clean_data(doc.content),
        "meta": clean_data(doc.meta),
        "files": [clean(name) for name in files],
        "created_at": doc.created_at,
        "updated_at": doc.updated_at,
    }


def doc_version_payload(doc: WorkDoc, clean: Clean) -> dict[str, Any]:
    return {
        "version": doc.version,
        "title": clean(doc.title),
        "status": doc.status,
        "status_label": DOC_STATUS_LABEL.get(doc.status, ""),
        "updated_at": doc.updated_at,
    }


def form_payload(spec: FormSpec, listing: Any | None = None) -> dict[str, Any]:
    """서식 한 건 — 번호·이름·근거와 항목 구조(화면이 입력 칸을 그린다). 양식 원본의 칸 위치
    (anchor)는 내보내지 않는다."""
    return {
        "id": spec.id,
        "number": spec.number,
        "name": spec.name,
        "regulation": spec.regulation,
        "basis": spec.basis,
        "revised": spec.revised,
        "doc_kind": spec.doc_kind,
        "renderer": spec.renderer,
        "has_original": bool(getattr(listing, "has_original", False)),
        "original_status": str(getattr(listing, "original_status", "")),
        "inherits": [inh.source for inh in spec.inherits],
        "sections": [
            {
                "key": s.key,
                "title": s.title,
                "kind": s.kind,
                "kind_label": FORM_KIND_LABEL.get(s.kind, ""),
                "required": s.required,
                "group": s.group,
                "multiple": s.multiple,
                "columns": [{"key": c.key, "title": c.title} for c in s.columns],
                "rows": [{"key": r.key, "title": r.title} for r in s.rows],
                "options": [{"key": o.key, "title": o.label} for o in s.options],
            }
            for s in spec.sections
        ],
    }
