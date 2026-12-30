"""편집 화면(ADR 0132) 시험 도우미 — 가짜 모드 앱과 저장·읽기 손잡이."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

from tests.entrypoints.test_projects_api import TODAY, make_settings, new_run

ROOT = Path(__file__).parents[2]
FORM_LIKE = ROOT / "tests" / "fixtures" / "hwpx" / "proposal_form_like.hwpx"
# 지어낸 연구계획서 값
PLAN_VALUES = {
    "project_title": "배수 상태 점검 연구",
    "final_goal": ["배수 상태를 자동으로 살피는 방법을 만든다.", "현장 두 곳에서 시험한다."],
    "effect_other": ["점검에 드는 시간을 줄인다."],
    "yearly_goals": [{"year": "1차년도", "goal": "점검 방법을 정한다"}],
    "prior_research": [{"org": "지어낸 기관"}],
    "overlap_reason": "",
    "staff": [{"name": "가나다"}],
}


def switch(path: Path, on: bool, ai: bool = True) -> None:
    """편집 화면과 AI 고치기의 스위치 — 저장소의 값과 관계없이 정한다."""
    text = path.read_text("utf-8")
    for pattern, value in ((r"(?m)^(enabled:) \w+", on), (r"(?m)^(ai:\n  enabled:) \w+", ai)):
        text, count = re.subn(pattern, rf"\1 {str(value).lower()}", text)
        assert count == 1
    path.write_text(text, "utf-8")


def editor_settings(tmp_path, *, on: bool = True, ai: bool = True, form: bool = False):
    settings = make_settings(tmp_path)
    path = settings.config_dir / "editor.yaml"
    switch(path, on, ai)
    if form:
        target = settings.config_dir / "templates" / "proposal_korail.hwpx"
        target.write_bytes(FORM_LIKE.read_bytes())
    return settings


def editor_app(tmp_path, **kw):
    from rra.composition import build_api

    return build_api(editor_settings(tmp_path, **kw), sse_poll_sec=0.01, today=lambda: TODAY)


async def drafted(c, headers) -> str:
    """초안이 완성되고 그림까지 다 그린 제안서."""
    rid = await new_run(c, headers)
    await figures_done(c, headers, rid)
    return rid


async def figures_done(c, headers, rid) -> None:
    for _ in range(3000):
        state = (await c.get(f"/v1/runs/{rid}", headers=headers)).json()
        if state.get("figures_status") not in ("pending", "drawing"):
            return
        await asyncio.sleep(0.01)
    raise AssertionError("그림이 끝나지 않았다")


async def opened(c, headers, ref, version=None) -> dict:
    query = f"?version={version}" if version else ""
    r = await c.get(f"/v1/editor/{ref}{query}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def cell(doc: dict, key: str) -> dict:
    return next(x for x in doc["cells"] if x["key"] == key)


def texts(doc_cell: dict) -> list[str]:
    """칸의 문단 글 (그림·앱이 덧붙인 글은 빼고)."""
    return [
        "".join(r["text"] for r in b["runs"])
        for b in doc_cell["blocks"]
        if b["kind"] == "paragraph" and not b["locked"]
    ]


def para(text: str, id_: str = "n:1", **kw) -> dict:
    return {"kind": "paragraph", "id": id_, "runs": [{"text": text}], **kw}


def body(doc: dict, cells=None, **kw) -> dict:
    """저장 요청 본문 — cells = {칸: 블록}."""
    return {
        "base_version": doc["version"],
        "base_rev": doc["rev"],
        "cells": [{"key": k, "blocks": b} for k, b in (cells or {}).items()],
        **kw,
    }
