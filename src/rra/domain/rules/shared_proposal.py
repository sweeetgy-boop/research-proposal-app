"""공유받은 사람에게 보이는 제안서 — **허용 목록** (ADR 0128). 순수 함수.

    doc = shared_proposal(run_id=…, owner=…, version=…, confirmation=…, form=…, labels=…)

저장된 지금 버전(`DraftVersion` + 상태 표시)에서 아래 것만 골라 새로 만든다. 저장 모델을 통째로
옮기지 않으므로 저장 칸이 새로 생겨도 여기에 적기 전에는 나가지 않는다.

- 항목 제목·묶음 이름: 서식 등록(별지 제2호)의 것. 서식에 없는 항목은 보내지 않는다.
- 문장 글과 굵게 보일 구절: 화면·한글 파일과 같은 정리(`clean_sentence`·`emphasis.shown_all`).
  고르는 항목(과제유형)의 문장은 한글 파일에 없는 설명이라 보내지 않는다.
- 제안자가 **고른** 선택지의 이름(확정값). 확정하지 않은 AI 제안은 보내지 않는다.
- 제안서에 넣었고 제안자가 확인한 그림의 설명 줄, 현황 사진의 설명·이름표. 그림·사진의 번호는 한글
  파일과 같다(확인 전이라 빠진 그림의 번호는 건너뛴다).

근거와 인용 자료·유사과제 판정·연구비·검토 점수와 의견·알림·누가 썼는지(AI·로컬)·모델·단계·횟수·
입력 원문·버전 번호·안쪽 번호(그림 id·사진 id·파일 해시)·파일 이름은 만들지 않는다. 그림·사진 파일은
`images` 의 열쇠로만 찾는다 — 열쇠는 내용에서 만든 값이라 그림이 바뀌면 옛 열쇠는 없는 것이 된다.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

from rra.domain.models.draft import Section
from rra.domain.models.figure import Figure
from rra.domain.models.form import FormSection, FormSpec
from rra.domain.models.photo import PhotoGroup
from rra.domain.models.review import DraftVersion
from rra.domain.models.selection import Confirmation
from rra.domain.models.shared_proposal import (
    ProposalForm,
    SharedImage,
    SharedProposal,
    StoredProposal,
)
from rra.domain.models.shares import WHOLE_KEY, WHOLE_TITLE, ShareItem
from rra.domain.rules import emphasis
from rra.domain.rules import photos as photo_rules
from rra.domain.rules.figure_job import with_job
from rra.domain.rules.llm_output import clean_sentence
from rra.domain.rules.proposal_values import DRAFT_READY
from rra.domain.rules.review_flow import normalize_status
from rra.domain.rules.share_items import NOTHING_YET, UNREADABLE, SharedBody, unreadable
from rra.domain.rules.status_marks import apply_marks

GENERATING = "제안서를 만들고 있습니다. 초안이 나온 뒤에 볼 수 있습니다."
NO_DRAFT = "아직 초안이 없는 제안서입니다. 초안이 나온 뒤에 공유하고 볼 수 있습니다."
LEGACY = "이전 양식으로 만든 제안서는 공유할 수 없습니다."

_WAITING = frozenset({"queued", "running"})


def shared_body(doc: SharedProposal) -> SharedBody:
    """의견을 달 항목(본문 항목 + 문서 전체)과 머리 안내. 볼 수 없는 제안서는 안내만 — 읽지 못한
    것은 작업 문서와 같다(`share_items.unreadable`)."""
    if doc.blocked == UNREADABLE:
        return unreadable()
    if doc.blocked:
        return SharedBody([], (doc.blocked,))
    rows = [ShareItem(key=i["key"], title=i["title"], group=i["group"]) for i in doc.items]
    whole = ShareItem(key=WHOLE_KEY, title=WHOLE_TITLE)
    return SharedBody([*rows, whole], () if rows else (NOTHING_YET,))


def blocked(run_id: str, owner: str, why: str) -> SharedProposal:
    return SharedProposal(id=run_id, user=owner, blocked=why)


def view_of(
    *, run_id: str, owner: str, stored: StoredProposal, current: ProposalForm, form: FormSpec
) -> SharedProposal:
    """저장된 것 → 공유 보기. 초안이 없거나 이전 양식이면 안내만."""
    legacy = (stored.template, stored.section_keys) != (current.template, current.section_keys)
    why = not_ready(stored.status, stored.draft_version, legacy=legacy)
    if why or stored.version is None:
        return blocked(run_id, owner, why or UNREADABLE)
    version = with_job(stored.version, stored.figure_job)
    return shared_proposal(
        run_id=run_id,
        owner=owner,
        version=apply_marks(version, stored.marks),
        confirmation=stored.confirmation,
        form=form,
        labels=current.labels,
    )


def not_ready(status: str, draft_version: int, *, legacy: bool) -> str:
    """볼 수 없는 까닭(화면 문구). 볼 수 있으면 ""."""
    status = normalize_status(status)
    if status in _WAITING:
        return GENERATING
    if status not in DRAFT_READY:
        return NO_DRAFT
    return LEGACY if legacy or draft_version < 1 else ""


def image_key(run_id: str, *parts: object) -> str:
    text = "\x1f".join([run_id, *map(str, parts)])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def _body(section: Section, spec: FormSection) -> Section:
    """한글 파일에 실리는 문장만. 고르는 항목(과제유형)의 문장은 AI 가 그 유형을 권한 설명이라
    양식에 없다 — 보내면 확정하지 않은 제안이 드러나고 확정한 이름과 어긋난다."""
    if spec.kind == "choice":
        return section.model_copy(update={"sentences": []})
    sentences = [s.model_copy(update={"text": clean_sentence(s.text)}) for s in section.sentences]
    return section.model_copy(update={"sentences": sentences})


def shared_proposal(
    *,
    run_id: str,
    owner: str,
    version: DraftVersion,
    confirmation: Confirmation | None,
    form: FormSpec,
    labels: Mapping[str, Mapping[str, str]],
) -> SharedProposal:
    known = {s.key: s for s in form.sections}
    order = [s.key for s in version.sections]
    sections = [_body(s, known[s.key]) for s in version.sections if s.key in known]
    bold = emphasis.shown_all(sections)
    chosen = confirmation.choices if confirmation is not None else {}
    images: dict[str, SharedImage] = {}
    figures = _figures(run_id, version.figures, images)
    photos = _photos(run_id, version.photos, order, images)
    items = []
    for sec in sections:
        names = labels.get(sec.key, {})
        count = len(sec.sentences)
        items.append(
            {
                "key": sec.key,
                "title": known[sec.key].title,
                "group": known[sec.key].group,
                "sentences": [
                    {"text": s.text, "bold": list(b)}
                    for s, b in zip(sec.sentences, bold[sec.key], strict=True)
                ],
                "choices": [names[c] for c in chosen.get(sec.key, []) if c in names],
                "figures": figures.get(sec.key, []),
                "photos": [
                    {**p, "after": None if p["after"] is None or p["after"] > count else p["after"]}
                    for p in photos.get(sec.key, [])
                ],
            }
        )
    title = next((s for s in sections if s.key == "title"), None)
    shown = {i["image"] for item in items for i in item["figures"]}
    shown |= {p["image"] for item in items for g in item["photos"] for p in g["photos"]}
    return SharedProposal(
        id=run_id,
        user=owner,
        title=" ".join(s.text for s in title.sentences if s.text) if title else "",
        updated_at=version.created_at or "",
        items=tuple(items),
        images={k: v for k, v in images.items() if k in shown},
    )


def _figures(
    run_id: str, figures: list[Figure], images: dict[str, SharedImage]
) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    included = [f for f in figures if f.included and f.image_sha]
    for number, fig in enumerate(included, start=1):
        if not fig.confirmed or fig.undecided or not fig.image_sha:
            continue
        key = image_key(run_id, "figure", fig.image_sha)
        images[key] = SharedImage("figure", fig.image_sha)
        line = f"그림 {number}. {fig.caption}".strip()
        out.setdefault(fig.section, []).append({"caption": line, "image": key})
    return out


def _photos(
    run_id: str, groups: list[PhotoGroup], order: list[str], images: dict[str, SharedImage]
) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for number, group in enumerate(photo_rules.ordered(groups, order), start=1):
        grid = photo_rules.layout_for(group)
        aspect = photo_rules.cell_aspect(group.photos)
        cells = []
        for i, p in enumerate(group.photos):
            key = image_key(run_id, "photo", p.id, aspect, p.focus_x, p.focus_y)
            images[key] = SharedImage("photo", p.id, aspect, p.focus_x, p.focus_y)
            cells.append({"image": key, "label": photo_rules.label_text(group, i)})
        out.setdefault(group.section or photo_rules.DEFAULT_SECTION, []).append(
            {
                "number": number,
                "kind": group.kind,
                "caption": group.caption,
                "after": group.after,
                "aspect": round(aspect, 6),
                "block_share": round(grid.block_share, 6),
                "columns": [[kind, round(share, 6)] for kind, share in grid.columns],
                "cells": [[[kind, index] for kind, index in row] for row in grid.cells],
                "photos": cells,
            }
        )
    return out
