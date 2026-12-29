"""제안서 공유의 시험 자료 (ADR 0128) — 제안서 폴더에 저장될 수 있는 모든 칸에 서로 다른 표식을
넣고, 그 가운데 공유받은 사람에게 보여도 되는 칸만 `SHOWN` 에 적는다. 저장 모델에 칸이 생기면
`shared_stored.STORED_PROPOSAL` 과 견주는 시험이 이 자료에 더하라고 말한다. 모두 지어낸 것이다."""

from __future__ import annotations

import hashlib
import io
from typing import Any

from tests.shared_samples import F, Marked, N, S, mark

SECTION = "tech_importance"


def sha(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()


def photo_id(name: str) -> str:
    return sha(name)[:32]


# 응답 어디에도 없어야 하는 안쪽 번호 — 값마다 이름
FIGURES = ("shown", "unconfirmed", "excluded", "undecided", "job", "old")
PHOTOS = ("first", "second", "old")
SECRET_IDS = {sha(n): f"그림 파일 해시({n})" for n in FIGURES}
SECRET_IDS |= {sha(f"{n}-base"): f"밑그림 해시({n})" for n in FIGURES}
SECRET_IDS |= {photo_id(n): f"사진 번호({n})" for n in PHOTOS}
SECRET_IDS |= {
    "0.2537": "자른 자리",
    "0.7461": "자른 자리",
    "pgsecret01": "사진 묶음 번호",
    f"f:{SECTION}:1": "그림 번호",
}


def _figure(name: str, n: int, **over: Any) -> dict[str, Any]:
    return {
        "id": f"f:{SECTION}:{n}",
        "kind": "concept",
        "section": SECTION,
        "caption": S,
        "alt": S,
        "spec": {"kind": "concept", "boxes": [{"label": S, "lines": [S]} for _ in range(4)]},
        "renderer": "nano_banana",
        "model": S,
        "calls": N,
        "included": True,
        "confirmed": True,
        "internal": True,
        "source_caption": S,
        "image_sha": sha(name),
        "baseline_sha": sha(f"{name}-base"),
        "error": S,
        "edit_requests": [{"text": S, "at": S, "ok": True}],
        "spec_model": S,
        "last_change": {"kind": "content", "summary": [S], "style": S, "model": S, "at": S},
        "recommendation": {
            "technique": S,
            "reason": S,
            "status": "accepted",
            "model": S,
            "swapped_from": S,
            "at": S,
        },
        "fit": {
            "width_mm": F,
            "height_mm": F,
            "ratio": "16:9",
            "fits": True,
            "min_text_pt": F,
            "text_ok": True,
            "text_method": "svg",
            "redraws": N,
            "shortened": N,
            "widened": False,
        },
        "created_at": S,
        "updated_at": S,
        **over,
    }


_PENDING = {
    "technique": S,
    "reason": S,
    "status": "pending",
    "model": S,
    "swapped_from": S,
    "at": S,
}


def _sentence() -> dict[str, Any]:
    return {"text": S, "evidence": [S], "origin": "argon", "bold": [S]}


def _photo(name: str) -> dict[str, Any]:
    size = {"width": 800, "height": 600}
    return {
        "id": photo_id(name),
        "label": S,
        "note": S,
        "focus_x": 0.2537,
        "focus_y": 0.7461,
        **size,
    }


def version(number: int = 3) -> dict[str, Any]:
    keys = ("title", "task_type", SECTION, "objective", "overlap_review")
    return {
        "version": number,
        "origin": "edit",
        "sections": [
            {"key": k, "sentences": [_sentence(), _sentence()], "choices": [S]} for k in keys
        ],
        "created_at": "2026-12-28T00:00:00+00:00",
        "based_on_review": N,
        "reverted_from": N,
        "note": S,
        "changed_sections": [S],
        "alerts": N,
        "annotations": [_annotation()],
        "evidence_decisions": [_decision()],
        "figures": [
            _figure("excluded", 9, included=False),
            _figure("unconfirmed", 2, confirmed=False),
            _figure("undecided", 3, recommendation=_PENDING),
            _figure("shown", 1),
        ],
        "photos": [
            {
                "id": "pgsecret01",
                "kind": "sequence",
                "caption": S,
                "section": SECTION,
                "after": 1,
                "photos": [_photo("first"), _photo("second")],
            }
        ],
    }


def _annotation() -> dict[str, Any]:
    mine = {"id": S, "section": S, "sentence": N, "kind": "opinion", "text": S}
    return {**mine, "reason": S, "status": "open"}


def _decision() -> dict[str, Any]:
    return {"sentence_id": S, "evidence_id": S, "action": "approve", "replacement": S}


SAMPLE: dict[str, Any] = {
    "version": version(),
    "confirmation": {
        "choices": {"task_type": ["applied", S], "utilization": ["manual"]},
        "updated_at": S,
    },
    "marks": {
        "version": 3,
        "figures": {
            f"f:{SECTION}:2": {
                "image_sha": sha("old"),  # 전 그림에 남긴 [확인함] — 지금 그림에는 적용하지 않는다
                "confirmed": True,
                "included": True,
                "recommendation_status": "accepted",
                "recommendation_at": S,
            }
        },
        "evidence_decisions": [_decision()],
        "log": [{"kind": "figure_confirm", "target": S, "label": S, "at": S}],
        "updated_at": S,
    },
    "job": {
        "status": "done",
        "base_version": 1,
        "slots": [
            {
                "slot_id": S,
                "kind": S,
                "section": S,
                "display_name": S,
                "status": "failed",
                "figure_id": S,
                "reason": S,
            }
        ],
        "figures": [_figure("job", 7, confirmed=False)],
        "techniques": {"reason": S},
        "created_at": S,
        "started_at": S,
        "finished_at": S,
        "submitted_at": S,
        "draft_visible_seconds": F,
        "figures_done_seconds": F,
        "error": S,
        "applied": False,
    },
    "state": {
        "run_id": S,
        "user": S,
        "status": "drafted",
        "steps": [
            {
                "name": S,
                "status": "done",
                "started_at": S,
                "finished_at": S,
                "error": S,
                "sentences": N,
                "dropped": N,
                "evidence": [S],
                "prompt_hash": S,
                "parse": S,
                "raw_chars": N,
                "retries": N,
                "fallback": S,
            }
        ],
        "problems": [{"code": S, "section": SECTION, "sentence": None, "message": S}],
        "model": S,
        "template": S,
        "created_at": S,
        "updated_at": S,
        "draft_version": 3,
        "review_rounds": N,
        "review_skipped": True,
        "review_error": S,
        "review_model": S,
        "review_from": S,
        "finalized_at": S,
        "draft_review_skipped": S,
        "final_reviews": N,
        "final_reviewed_version": N,
        "stale_edits": N,
        "differentiation": {"model": S},
        "recommendations": {"model": S},
        "scope": "all",
        "failed_sections": [{"key": SECTION, "reason": S}],
        "fallback_sections": [{"key": SECTION, "reason": S, "model": S}],
        "figures": [{"id": S, "model": S}],
        "figure_techniques": {"reason": S},
        "writer": "gemini",
        "writers": {SECTION: {"model": S, "public_doc_ids": [S]}},
        "local_check": {"mismatches": N, "mismatch_hashes": [S]},
        "live_search": {"keywords": [S]},
        "live_doc_ids": [S],
        "hwpx_format": {"fixed": N},
        "photos": {"groups": N},
        "photo_refs": {"removed": N},
        "photo_placements": [{"width_mm": F}],
        "figures_status": "done",
        "figure_slots": [{"slot_id": S}],
        "draft_visible_seconds": F,
        "figures_done_seconds": F,
    },
    # 공유 보기가 읽지 않는 파일 — 입력 원문·보강 답·검토·임시 저장·자료 …
    "request": {
        **dict.fromkeys(
            ("current_state", "root_cause", "limitation", "goal", "constraints", "title_hint"), S
        ),
        **dict.fromkeys(("policy_basis", "beneficiaries", "remarks", "differentiation"), S),
        **dict.fromkeys(("supplement", "method", "scope", "department"), S),
        "reference_ids": [S],
    },
    "review": {
        "round": 1,
        "kind": "final",
        "draft_version": 3,
        "comments": [
            {"id": "r1-1", "section": SECTION, "sentence": 0, "comment": S, "revised_text": S}
        ],
        "scores": [{"criterion": "필요성", "score": 2, "reason": S}],
    },
    "working": {"base_version": 3, "sections": [{"key": SECTION, "sentences": [{"text": S}]}]},
    "outline": {"sections": [{"key": SECTION, "points": [S]}]},
    "candidates": {SECTION: [{"text": S}]},
    "recommendations": {"cards": [{"title": S}]},
    "notes": {"memo": S},
}

# 표식을 넣을 수 없어 정해진 값을 쓰는 칸 — 뜻이 맞아야 읽히는 것. 새 칸을 여기에 적지 않는다
FIXED = {
    "version": ("version", "created_at", "photos.section", "photos.after"),
    "version.photos.photos": ("focus_x", "focus_y", "width", "height"),
    "version.figures": ("section", "image_sha", "baseline_sha", "fit.ratio"),
    "job.figures": ("section", "image_sha", "baseline_sha", "fit.ratio"),
    "job": ("base_version",),
    "state": ("draft_version",),
    "marks": ("version", "figures.image_sha"),
}

_P = "version.photos[]"
SHOWN = (
    "version.sections[].sentences[].text",
    "version.figures[3].caption",
    f"{_P}.caption",
    f"{_P}.photos[].label",
    f"{_P}.photos[].note",
)


def marked_proposal() -> Marked:
    marks: dict[str, str] = {}
    root = {name: mark(value, name, marks) for name, value in SAMPLE.items()}
    keys = [s["key"] for s in SAMPLE["version"]["sections"]]
    hide = (f"version.sections[{keys.index('task_type')}].sentences[].text",)  # 유형을 권한 설명
    return Marked(content=root, meta={}, marks=marks, shown=SHOWN, hide=hide)


def png(name: str, note: str = "") -> bytes:
    """이름마다 색이 다른 진짜 PNG. `note` 는 파일 안에 숨긴 글(Comment·XMP)."""
    from PIL import Image, PngImagePlugin

    info = PngImagePlugin.PngInfo()
    if note:
        info.add_text("Comment", note)
        info.add_itxt("XML:com.adobe.xmp", note)
    out = io.BytesIO()
    Image.new("RGB", (32, 18), f"#{sha(name)[:6]}").save(out, format="PNG", pnginfo=info)
    return out.getvalue()


def jpeg(color: str, size: tuple[int, int] = (800, 600), note: str = "") -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, format="JPEG", comment=note.encode())
    return out.getvalue()
