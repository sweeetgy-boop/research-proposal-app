"""산출근거 작성 도움말의 화면 값 (ADR 0119) — 순수 함수. 문구는 모두 설정(`help`)에서 온다."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Any

from rra.domain.models.budget_help import HelpSource

if TYPE_CHECKING:
    from rra.domain.models.budget import BudgetSettings

EFFECTIVE_UNKNOWN = "시행일 확인 필요"


def effective_label(source: HelpSource) -> str:
    """ "시행 2026. 5. 6." — 빈칸이면 "시행일 확인 필요"(추측하지 않는다)."""
    if not source.effective_on:
        return EFFECTIVE_UNKNOWN
    d = date.fromisoformat(source.effective_on)
    return f"시행 {d.year}. {d.month}. {d.day}."


def place_names(settings: BudgetSettings) -> dict[str, str]:
    """세목·연구활동비 구분 key → 화면 이름, 서식 순서. 설정에서 뺀 세목은 없다."""
    out: dict[str, str] = {}
    for c in settings.categories:
        out[c.key] = c.name
        if c.key == "direct_activity":
            out.update({r.key: f"{c.name}({r.name})" for r in settings.activity_rows})
    return out


def help_view(settings: BudgetSettings) -> dict[str, Any] | None:
    """도움말 — 설정에 없으면 None(화면에 자리가 없다)."""
    found = settings.help
    if found is None:
        return None
    lines = {t.key: t.lines for t in found.tips}
    return {
        "sources": [
            {
                "title": s.title,
                "notice_no": s.notice_no,
                "effective_label": effective_label(s),
                "checked_label": f"{s.checked_on} 확인" if s.checked_on else "",
                "url": s.url,
            }
            for s in found.sources
        ],
        "note": found.note,
        "tips": [
            {
                "key": key,
                "name": name,
                "lines": [{"text": ln.text, "article": ln.article} for ln in lines[key]],
            }
            for key, name in place_names(settings).items()
            if key in lines
        ],
    }
