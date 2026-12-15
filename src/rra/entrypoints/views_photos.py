"""현황 사진 응답 모양 (ADR 0086, 계약 5절) — REST·초안 응답(`views.version_payload`)이 함께 쓴다.

파일 경로·원래 파일 이름은 없다. 사진은 `url`(로그인·소유자 확인을 거치는 같은 출처 경로)로만
받는다.
설명·이름표는 제안자 입력이다 — 화면은 HTML 로 넣지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from typing import Any

from rra.domain.models.photo import KIND_LABEL, PhotoGroup
from rra.domain.rules import photos as photo_rules
from rra.domain.rules.photo_intake import PRIVACY_NOTICE, PhotoSettings

API = "v1"
_FORMAT_LABEL = {"jpeg": "JPG", "png": "PNG", "heic": "HEIC"}
_ACCEPT = {"jpeg": ["image/jpeg"], "png": ["image/png"], "heic": ["image/heic", "image/heif"]}


def _same(text: str) -> str:
    return text


def staged_url(photo_id: str) -> str:
    return f"/{API}/photos/{photo_id}/image"


def run_photo_url(run_id: str, photo_id: str) -> str:
    return f"/{API}/runs/{run_id}/photos/{photo_id}/image"


def photo_meta_payload(meta: Any, expires_at: datetime | None) -> dict[str, Any]:
    """보관함 사진 한 장 (PhotoMetaOut)."""
    return {
        "id": meta.id,
        "width": meta.width,
        "height": meta.height,
        "bytes": meta.bytes,
        "format": meta.format,
        "source_format": meta.source_format,
        "url": staged_url(meta.id),
        "expires_at": expires_at.isoformat(timespec="seconds") if expires_at else None,
    }


def photo_limits_payload(settings: PhotoSettings, titles: Mapping[str, str]) -> dict[str, Any]:
    """PhotoLimitsOut — 화면 안내·검사 값."""
    return {
        "enabled": settings.enabled,
        "formats": [_FORMAT_LABEL[f] for f in settings.formats],
        "accept": ",".join(m for f in settings.formats for m in _ACCEPT[f]),
        "max_upload_mb": settings.max_upload_mb,
        "max_side_px": settings.max_side_px,
        "staging_hours": settings.staging_hours,
        "sections": [{"key": k, "title": titles.get(k, k)} for k in settings.sections],
        "default_section": settings.default_section,
        "privacy_notice": PRIVACY_NOTICE,
    }


def _grid(group: PhotoGroup) -> dict[str, Any]:
    grid = photo_rules.layout_for(group)
    return {
        "rows": [list(r) for r in grid.rows],
        "per_row": grid.per_row,
        "columns": [[kind, round(share, 6)] for kind, share in grid.columns],
        "cells": [[[kind, idx] for kind, idx in row] for row in grid.cells],
        "block_share": round(grid.block_share, 6),
        "photo_share": round(grid.photo_share, 6),
        "aspect": round(photo_rules.cell_aspect(group.photos), 6),
    }


def groups_payload(
    groups: Sequence[PhotoGroup],
    sections: Sequence[Any],
    order: Sequence[str],
    *,
    run_id: str,
    titles: Mapping[str, str] | None = None,
    clean: Callable[[str], str] = _same,
) -> list[dict[str, Any]]:
    """묶음 목록 (PhotoGroupOut, 문서 순서)."""
    titles = titles or {}
    numbers = photo_rules.numbering(groups, order)
    out = []
    for g in photo_rules.ordered(groups, order):
        n = numbers[g.id]
        section = g.section or photo_rules.DEFAULT_SECTION
        out.append(
            {
                "id": g.id,
                "number": n,
                "kind": g.kind,
                "kind_label": KIND_LABEL[g.kind],
                "caption": clean(g.caption),
                "caption_line": clean(photo_rules.caption_line(n, g)),
                "section": section,
                "section_title": titles.get(section, section),
                "after": g.after,
                "referenced": photo_rules.referenced(sections, g, n),
                "grid": _grid(g),
                "photos": [
                    {
                        "id": p.id,
                        "label": clean(p.label),
                        "note": clean(p.note),
                        "label_text": clean(photo_rules.label_text(g, i)),
                        "focus_x": p.focus_x,
                        "focus_y": p.focus_y,
                        "width": p.width,
                        "height": p.height,
                        "url": run_photo_url(run_id, p.id),
                    }
                    for i, p in enumerate(g.photos)
                ],
            }
        )
    return out


def run_photos_payload(
    data: Mapping[str, Any],
    *,
    titles: Mapping[str, str] | None = None,
    clean: Callable[[str], str] = _same,
) -> dict[str, Any]:
    """RunPhotosOut — `RunManager.run_photos` 의 결과."""
    groups = list(data["groups"])
    return {
        "run_id": data["run_id"],
        "version": data["version"],
        "editable": bool(data["editable"]),
        "total": sum(len(g.photos) for g in groups),
        "groups": groups_payload(
            groups,
            data["sections"],
            data["order"],
            run_id=data["run_id"],
            titles=titles,
            clean=clean,
        ),
    }


def version_photos(
    version: Any, *, run_id: str, clean: Callable[[str], str] = _same
) -> list[dict[str, Any]]:
    """초안·버전 응답의 `photos` — 섹션 순서는 그 버전의 본문 순서로 센다."""
    groups = list(getattr(version, "photos", []) or [])
    if not groups:
        return []
    order = [s.key for s in version.sections]
    for g in groups:  # 본문에 아직 없는 항목도 번호를 매길 수 있게 끝에 붙인다
        if g.section and g.section not in order:
            order.append(g.section)
    return groups_payload(groups, version.sections, order, run_id=run_id, clean=clean)


def photos_diff(from_v: Any, to_v: Any) -> list[dict[str, Any]]:
    """버전 비교의 `photos_changed` — {number, change, caption}."""
    old = list(getattr(from_v, "photos", []) or [])
    new = list(getattr(to_v, "photos", []) or [])
    if not old and not new:
        return []
    order = [s.key for s in to_v.sections]
    for g in [*old, *new]:
        if g.section and g.section not in order:
            order.append(g.section)
    labels = {"added": "추가", "removed": "삭제", "changed": "변경", "moved": "순서 변경"}
    return [
        {**row, "change_label": labels.get(str(row["change"]), "변경")}
        for row in photo_rules.photo_diff(old, new, order)
    ]
