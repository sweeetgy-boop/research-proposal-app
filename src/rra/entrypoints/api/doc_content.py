"""작업 문서 내용을 저장하기 전에 지나는 길 — 공용 `/v1/docs` 와 편집 화면 `/v1/editor` 가 함께 쓴다
(ADR 0092·0136). 규칙은 모두 다른 곳의 것이고 여기는 순서만 정한다: 글자 정리 → 서식 값의 모양 →
기능이 건 저장 규칙(`ctx.add_doc_guard`) → 보고서 규칙(`rules/report_phase`).
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from rra.domain.models import Principal
from rra.domain.models.form import FormSpec
from rra.domain.models.project import WorkDoc
from rra.domain.rules import forms as form_rules
from rra.domain.rules import report_phase as report_rules
from rra.entrypoints.api.context import ApiContext

VALUES = "values"  # 서식이 있는 문서의 내용에서 항목 값이 든 칸


def form_values(form: FormSpec, values: Any) -> dict[str, Any]:
    """서식 값 맞추기 — 맞지 않으면 422. 안내에는 서식 이름과 항목 제목만 쓴다(서식 id·항목 key 같은
    내부 이름은 내보내지 않는다)."""
    if not isinstance(values, dict):
        raise HTTPException(422, f"{form.name} — 항목 값의 모양이 올바르지 않습니다.")
    if any(form.section(str(key)) is None for key in values):
        raise HTTPException(422, f"{form.name} — 서식에 없는 항목이 들어 있습니다.")
    out: dict[str, Any] = {}
    for section in form.sections:
        try:
            out[section.key] = form_rules.normalize_value(section, values.get(section.key))
        except form_rules.FormValueError:
            detail = f"{form.name} — '{section.title}' 항목의 값을 확인해 주십시오."
            raise HTTPException(422, detail) from None
    return out


def checked_content(
    ctx: ApiContext,
    kind: str,
    form: FormSpec | None,
    doc: WorkDoc | None,
    content: dict[str, Any] | None,
    who: Principal,
) -> dict[str, Any]:
    """저장할 내용 — 받지 않으면 HTTPException(422, 화면 문구). doc 이 None 이면 새 문서."""

    def tidy(value: dict[str, Any]) -> dict[str, Any]:
        cleaned = ctx.clean_data(value)
        if form is not None and VALUES in cleaned:
            cleaned[VALUES] = form_values(form, cleaned[VALUES])
        return cleaned

    if content is None:
        content = {VALUES: {}} if form is not None else {}
    # 규칙이 돌려준 값도 같은 정리(제어 문자·서식 값)
    made = tidy(ctx.guard_content(kind, doc, tidy(content), who))
    # 보고서의 중간·완료(보내지 않으면 지금 값)·글 길이 (견줄 서식이 붙어 있지 않으면 별지 제6호)
    spec = form if form is not None else ctx.forms.get(report_rules.REPORT_FORM)
    try:
        return report_rules.report_content(
            kind, made, doc.content if doc is not None else None, spec=spec
        )
    except report_rules.ReportPhaseError as exc:
        raise HTTPException(422, str(exc)) from exc
