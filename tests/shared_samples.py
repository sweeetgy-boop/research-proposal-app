"""공유 점검용 시험 자료 (ADR 0125) — 문서 종류마다 **저장될 수 있는 모든 칸**에 서로 다른 표식을
넣은 content·meta 와, 그 가운데 공유받은 사람에게 보여도 되는 칸의 이름(`shown`).

새 문서 종류를 만들면 `SAMPLES` 에 한 줄을 더해야 한다(없으면 `test_shared_view` 가 실패한다).
저장 칸을 더하면 여기에도 더한다(저장 모델과 견주는 `shared_stored.gaps` 가 빠진 칸을 말한다) —
보일 칸이면 `shown` 에도. 자료는 모두 지어낸 것이다.

틀(template)의 자리: `S` 글 · `N` 정수 · `F` 소수 · `U` 링크. 그 밖의 값은 그대로
들어간다(열거값·숫자 글)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from rra.domain.rules.proposal_values import PERSONAL_KEYS

S, N, U, F = object(), object(), object(), object()


@dataclass(frozen=True)
class Sample:
    content: dict[str, Any]
    shown: tuple[str, ...]  # 보여도 되는 칸 — `[]` 는 아무 줄, `*` 는 이름 하나
    meta: dict[str, Any] = field(default_factory=dict)
    form_id: str | None = None
    hide: tuple[str, ...] = ()  # `shown` 이 가리키는 칸 가운데 그래도 빼는 것


@dataclass
class Marked:
    """표식을 넣은 문서 — marks: {표식: 칸 이름}."""

    content: dict[str, Any]
    meta: dict[str, Any]
    marks: dict[str, str]
    shown: tuple[str, ...]
    hide: tuple[str, ...] = ()

    def is_shown(self, path: str) -> bool:
        def hit(names: tuple[str, ...]) -> bool:
            return any(re.fullmatch(_pattern(p), path) for p in names)

        return hit(self.shown) and not hit(self.hide)

    @property
    def hidden(self) -> dict[str, str]:
        return {m: p for m, p in self.marks.items() if not self.is_shown(p)}

    @property
    def visible(self) -> dict[str, str]:
        return {m: p for m, p in self.marks.items() if self.is_shown(p)}


def _pattern(name: str) -> str:
    return re.escape(name).replace(r"\[\]", r"\[\d+\]").replace(r"\*", r"[^.\[\]]+")


def form_template(form: Any, *, listed: bool = False) -> dict[str, Any]:
    """서식 → 모든 칸(서명·확정 같은 빈칸 항목 포함)에 표식을 넣을 값. 행이 정해진 표는 저장 규칙이
    받는 두 꼴 가운데 하나다 — 행 이름마다(기본) 또는 줄 목록(`listed` — 운영에 저장되는 꼴)."""
    out: dict[str, Any] = {}
    for s in form.sections:
        if s.kind == "paragraphs":
            out[s.key] = [S, S]
        elif s.kind == "choice":
            out[s.key] = [s.options[0].key]
        elif s.kind == "table":
            row = {c.key: S for c in s.columns}
            if s.rows and not listed:
                out[s.key] = {r.key: dict(row) for r in s.rows}
            else:
                out[s.key] = [dict(row) for _ in s.rows or (None,)]
        else:
            out[s.key] = S
    return out


def mark(template: Any, prefix: str, marks: dict[str, str], *, extra: bool = False) -> Any:
    """틀 → 표식을 넣은 값. `extra` 면 모든 dict 에 모르는 칸(`zz_extra`)을 하나씩 끼운다."""
    if template is S or template is U:
        token = f"ZQ{len(marks) + 1:04d}K"
        marks[token] = prefix
        return token if template is S else f"https://example.com/{token}"
    if template is N or template is F:
        number = 730_100_000 + len(marks) + 1
        value = number if template is N else number / 1_000_000_000
        marks[str(value)] = prefix
        return value
    if isinstance(template, Mapping):
        out = {k: mark(v, f"{prefix}.{k}", marks, extra=extra) for k, v in template.items()}
        if extra:
            out["zz_extra"] = mark({"text": S, "title": S}, f"{prefix}.zz_extra", marks)
        return out
    if isinstance(template, list):
        return [mark(v, f"{prefix}[{i}]", marks, extra=extra) for i, v in enumerate(template)]
    return template


def marked(kind: str, forms: Mapping[str, Any], *, extra: bool = False) -> Marked:
    sample = SAMPLES[kind]
    marks: dict[str, str] = {}
    content = _with_forms(sample.content, forms)
    return Marked(
        content=mark(content, "content", marks, extra=extra),
        meta=mark(sample.meta, "meta", marks, extra=extra),
        marks=marks,
        shown=tuple(p for name in sample.shown for p in _expand(name, forms, sample.form_id)),
        hide=sample.hide,
    )


def _expand(name: str, forms: Mapping[str, Any], form_id: str | None) -> tuple[str, ...]:
    """`@form:<칸>[:<서식 id>]` → 그 서식의 보여도 되는 칸 전부."""
    if not name.startswith("@form:"):
        return (name,)
    prefix, _, other = name.removeprefix("@form:").partition(":")
    return form_shown(forms[other or form_id], prefix)


@dataclass(frozen=True)
class FormValues:
    form_id: str
    listed: bool = False


def _with_forms(value: Any, forms: Mapping[str, Any]) -> Any:
    if isinstance(value, FormValues):
        return form_template(forms[value.form_id], listed=value.listed)
    if isinstance(value, dict):
        return {k: _with_forms(v, forms) for k, v in value.items()}
    if isinstance(value, list):
        return [_with_forms(v, forms) for v in value]
    return value


def form_shown(form: Any, prefix: str) -> tuple[str, ...]:
    """서식 값에서 보여도 되는 칸 — 빈칸 항목(서명·확정)과 선택지에 없는 key 는 뺀다."""
    out = []
    for s in form.sections:
        if s.kind == "paragraphs":
            out.append(f"{prefix}.{s.key}[]")
        elif s.kind == "table":
            rows = (f"{prefix}.{s.key}[]", *([f"{prefix}.{s.key}.*"] if s.rows else []))
            out.extend(f"{row}.{c.key}" for row in rows for c in s.columns)
        elif s.kind == "text":
            out.append(f"{prefix}.{s.key}")
    return tuple(out)


# 연구보고서 — 출처는 참고문헌 번호와 쪽(쪽을 모르면 제목)만 보인다. 올린 파일·조각의 번호는 아니다
_REPORT_REF = {"source": "src1", "block": S, "page": N, "heading": S}
_REPORT_FAR = {"source": S, "block": S, "page": N, "heading": S}
_REPORT_REFS = [_REPORT_REF, {"source": "src1", "block": S, "page": None, "heading": S},
                {"source": S, "block": S, "page": None, "heading": S}]  # fmt: skip
_REPORT_SHOWN = (
    *("text", "title", "notes[]", "rows[][].text"),
    *("refs[0].page", "refs[1].heading"),
)
_REPORT_PLAN = {
    "chapters": [
        {
            "id": "c1",
            "title": S,
            "role": "body",
            "sections": [{"id": "s1", "title": S, "level": 1, "units": [S], "objects": [S]}],
        }
    ],
    "appendices": [{"id": "a1", "title": S, "units": [S]}],
    "practical": [S],
    "by": "ai",
    "note": S,
}


def _report_text(block_id: str) -> dict[str, Any]:
    return {
        "kind": "paragraph",
        "id": block_id,
        "text": S,
        "bold": [S],
        "refs": _REPORT_REFS,
        "quote": False,
        "origin": "ai",
        "needs": [S],
        "checks": [{"text": S, "reason": S}],
    }


def _report_table(block_id: str) -> dict[str, Any]:
    cell = {"text": S, "rowspan": 1, "colspan": 1, "header": True, "align": "center"}
    return {
        "kind": "table",
        "id": block_id,
        "title": S,
        "rows": [[cell, cell]],
        "notes": [S],
        "refs": _REPORT_REFS,
        "origin": "user",
    }


_AI = {"called": True, "ok": False, "reason": S}
_COUNT = {"label": S, "count": N, "status": "timeout"}
_SEARCH = {
    "searched_at": "2026-12-20T01:02:03Z",
    "queries": [S, S],
    "live_status": "partial",
    "live": [_COUNT],
}
_OVERLAP_ROW = {
    "doc_id": S,
    "title": S,
    "source": S,
    "source_label": S,
    "url": U,
    "tier": S,
    "similarity": F,
    "rerank_score": F,
    "blocking": True,
    "judgment": S,
    "judgment_label": S,
    "similar": True,
    "status": S,
    "keywords": [S],
}
_LINE = {"key": S, "title": S, "amount": N, "missing": [S]}
_PROBLEM = {"field": S, "message": S}
_REVIEW = {
    "origin": "run",
    "proposal_title": S,
    "proposal": FormValues("bylaw_annex02"),
    "proposal_not_found": [S],
    "criteria": [
        {
            "key": "scope",
            "label": S,
            "verdict": "met",
            "verdict_label": S,
            "reason": S,
            "basis": [S],
            "basis_titles": [S],
            "rows": [S],
        }
    ],
    "required": [
        {
            "key": "title",
            "label": S,
            "status": "missing",
            "status_label": S,
            "items": [S],
            "empty": [S],
            "empty_titles": [S],
        }
    ],
    "overlap": [_OVERLAP_ROW],
    "overlap_status": "checked",
    "necessity": [{"text": S, "basis": [S], "rows": [S]}],
    "rd_cost": [{"text": S, "basis": [S], "rows": [S]}],
    "advice": [{"text": S, "basis": [S], "rows": [S]}],
    "ai": {"status": "failed", "reason": S, "dropped": N},
    "notices": [S],
}
_BUDGET = {
    "months": "12",
    "internal": [
        {
            "kind": S,
            "name": S,
            "series": S,
            "rank": S,
            "base": "5123",
            "rate": "37",
            "note": S,
        }
    ],
    "external": [
        {
            "kind": S,
            "name": S,
            "series": S,
            "rank": S,
            "base": "4321",
            "rate": "41",
            "amount": "777",
            "note": S,
        }
    ],
    "equipment": [
        {
            "kind": S,
            "item": S,
            "spec": S,
            "unit": S,
            "quantity": "3",
            "price": "1250",
            "amount": "",
            "note": S,
        }
    ],
    "activity": {"domestic_travel": {"basis": S, "amount": "900", "note": S}},
    "commissioned": [
        {
            "task": S,
            "type": "용역",
            "start": "2027.01",
            "end": "2027.06",
            "months": "6",
            "total": "3000",
            "note": S,
        }
    ],
    "indirect": [{"item": S, "basis": S, "amount": "50", "note": S}],
    "none": [],
    "single_year": True,
}
_BUDGET_SHOWN = tuple(
    f"content.budget.{name}"
    for name in (
        *(f"internal[].{k}" for k in ("kind", "series", "rank", "note")),
        *(f"external[].{k}" for k in ("kind", "series", "rank", "note")),
        *(f"equipment[].{k}" for k in ("kind", "item", "spec", "unit", "note")),
        "activity.*.basis",
        "activity.*.note",
        "commissioned[].task",
        "commissioned[].note",
        *(f"indirect[].{k}" for k in ("item", "basis", "note")),
    )
)
_VALUE = {  # 다른 과제의 제목·연구비 (유사과제 연구비 참고)
    "doc_id": S,
    "title": S,
    "year": N,
    "kind": S,
    "amount": N,
    "checked_krw": N,
    "budget_text": S,
    "status": S,
    "state": "ok",
}
_PATENT_SOURCE = {
    "origin": "run",
    "run_id": S,
    "plan_doc_id": S,
    "prior_art_doc_id": S,
    "disclosure_doc_id": S,
    "title": S,
}
_PATENT_BASIS = [{"key": S, "title": S, "text": S}]
_REF = "aaaabbbbcccc"  # 자료 지문 — 문서 번호가 아니다
_OTHER_REF = "b2c3d4e5f6a1"
_CATALOG = {
    "ref": _REF,
    "title": S,
    "by": S,
    "year": N,
    "source_label": S,
    "url": U,
    "category": "domestic",
}
_DISCLOSURE = {
    "invention_title": S,
    "tech_field": [S],
    "background": [S],
    "problem": [S],
    "solution": [S],
    "embodiment": [S],
    "effects": [S],
    "prior_art": [S],
    "related_project": S,
    "disclosure_status": S,
    "inventors": S,
    "contribution": S,
}

SAMPLES: dict[str, Sample] = {
    # 제안서는 작업 문서가 아니라 공유할 수 없다 — 그래도 저장돼 있으면 아무것도 나가지 않는다
    "proposal": Sample(content={"values": FormValues("bylaw_annex02"), "title": S}, shown=()),
    "feasibility_review": Sample(
        form_id="standard_annex02",
        content={
            "values": FormValues("standard_annex02"),
            "generated": FormValues("standard_annex02"),
            "review": {
                **_REVIEW,
                "suggested_grade": "B",
                "grade_reason": S,
                "grade_basis": [S],
            },
            "upload": {
                "origin": "upload",
                "values": FormValues("bylaw_annex02"),
                "not_found": [S],
                "unclear": {"title": S},
                "title": S,
                "run_id": S,
                "version": N,
                "line_count": N,
                "truncated": True,
            },
            "source": {"origin": "run", "run_id": S, "version": N, "file": S},
        },
        meta={"origin": S},
        shown=("@form:content.values",),
    ),
    "self_check": Sample(
        content={
            "check": _REVIEW,
            "source": {"origin": "run", "run_id": S, "version": N},
        },
        shown=(
            "content.check.criteria[].label",
            "content.check.criteria[].verdict_label",
            "content.check.criteria[].reason",
            "content.check.criteria[].basis_titles[]",
            "content.check.required[].label",
            "content.check.required[].status_label",
            "content.check.required[].empty_titles[]",
            "content.check.necessity[].text",
            "content.check.rd_cost[].text",
            "content.check.advice[].text",
        ),
    ),
    "research_plan": Sample(
        form_id="bylaw_annex03",
        content={
            "values": FormValues("bylaw_annex03"),
            "budget_ctx": {
                "project_months": N,
                "single_year": True,
                "proposal_budget": S,
                "rate_percent": 5,
                "max_rows": 40,
                "year_note": S,
            },
            "budget": _BUDGET,
            "budget_result": {
                "months": 12,
                "months_source": "input",
                "internal_amounts": [N],
                "lines": [_LINE],
                "indirect_cap": N,
                "indirect_over": True,
                "single_year": True,
                "problems": [_PROBLEM],
                "warnings": [S],
                "proposal_budget": S,
                "year_note": S,
            },
            "plan": {
                "proposal_title": S,
                "proposal_budget": S,
                "overlap_status": "checked",
                "overlap_summary": S,
                "overlap_reading": S,
                "overlap_rows": [_OVERLAP_ROW],
                "goal_hints": [{"year": S, "draft": S, "hint": S}],
                "ai": {"status": "ok", "reason": S, "dropped": N},
                "notices": [S],
                "drafted": [S],
                "carried": [S],
                "from_project": [S],
            },
            "source": {"origin": "run", "run_id": S, "version": N, "title": S},
        },
        shown=("@form:content.values",),
    ),
    "plan_self_eval": Sample(
        form_id="standard_annex04",
        content={
            "values": FormValues("standard_annex04", listed=True),
            "eval": {
                "plan_title": S,
                "rows": [
                    {
                        "key": "need_1",
                        "label": S,
                        "points": 10,
                        "score": 7,
                        "reason": S,
                        "basis": [S],
                        "basis_titles": [S],
                        "advice": [S],
                        "empty": False,
                    }
                ],
                "reference_total": N,
                "scored": 1,
                "max_total": 100,
                "selection_note": S,
                "ai": {"status": "ok", "reason": S, "dropped": N},
                "notices": [S],
            },
            "source": {"origin": "plan", "doc_id": S, "version": N},
        },
        shown=("@form:content.values",),
    ),
    "expected_outcomes": Sample(
        content={
            "source": {"origin": "run", "run_id": S, "plan_doc_id": S, "title": S},
            "basis": [{"key": S, "title": S, "text": S}],
            "candidates": [
                {
                    "id": "patent-1",
                    "branch": "patent",
                    "title": S,
                    "basis": [S],
                    "basis_titles": [S],
                    "similar": [
                        {
                            "ref": _REF,
                            "title": S,
                            "by": S,
                            "year": N,
                            "source_label": S,
                            "url": U,
                            "branch": "patent",
                        }
                    ],
                    "difference": S,
                    "quote": S,
                    "department": S,
                    "target": S,
                },
                {"id": "paper-1", "branch": "paper", "title": S, "difference": S, "quote": S},
            ],
            "chosen": ["patent-1"],
            "search": {**_SEARCH, "found": {"patent": N}},
            "dropped": {"shape": N},
            "ai": _AI,
            "applied": [{"plan_doc_id": S, "plan_version": 1, "ids": ["patent-1"], "at": S}],
            "more": [
                {
                    "id": "manual-1",
                    "kind": "manual",
                    "kind_label": S,
                    "title": S,
                    "basis": [S],
                    "basis_titles": [S],
                    "quote": S,
                    "department": S,
                    "target": S,
                    "pre_filing": True,
                },
                {"id": "manual-2", "kind": "manual", "kind_label": S, "title": S, "quote": S},
            ],
            "more_chosen": ["manual-1"],
            "asked": [{"key": "manual", "label": S, "ok": True, "reason": S}],
            "field_guess": {"field": "technology", "why": S},
            "checked": [{"target": "proposal", "id": S, "keys": ["manual"], "at": S}],
            "applied_proposals": [{"run_id": S, "version": N, "ids": ["patent-1"], "at": S}],
        },
        shown=(
            "content.source.title",
            # 근거 항목 key 는 글이 아니라 항목 이름이라 함께 나간다 (ADR 0123)
            "content.candidates[0].title",
            "content.candidates[0].basis_titles[]",
            "content.candidates[0].similar[].*",
            "content.candidates[0].difference",
            "content.candidates[0].department",
            "content.candidates[0].target",
            "content.more[0].title",
            "content.more[0].kind_label",
            "content.more[0].basis_titles[]",
            "content.more[0].department",
            "content.more[0].target",
        ),
    ),
    "refined_proposal": Sample(
        content={
            "original": FormValues("bylaw_annex02"),
            "not_found": [S],
            "unclear": {"title": S},
            "truncated": True,
            "check": {
                "items": [
                    {
                        "key": "title",
                        "title": S,
                        "group": S,
                        "kind": "text",
                        "required": True,
                        "problems": [
                            {
                                "kind": "missing",
                                "kind_label": S,
                                "text": S,
                                "sentence": 1,
                                "excerpt": S,
                            }
                        ],
                        "guide": S,
                    }
                ],
                "required": [
                    {"label": S, "status": "missing", "status_label": S, "empty_titles": [S]}
                ],
                "counts": {"missing": N},
            },
            "draft": {
                "status": "ok",
                "reason": S,
                "items": {"title": {"key": "title", "value": S, "dropped": N}},
                "asked": [S],
                "dropped": N,
                "model": S,
                "made_at": S,
            },
            "decisions": {"title": {"choice": "edit", "value": S}},
            "final": FormValues("bylaw_annex02"),
            "source": {"file": S, "project_title": S},
        },
        meta={"ai_model": {"tier": S, "model": S, "backup": True}},
        shown=("@form:content.final:bylaw_annex02",),
        # 제안자 표의 개인정보·날짜 칸은 저장돼 있어도 보이지 않는다
        hide=tuple(f"content.final.{k}" for k in sorted(PERSONAL_KEYS)),
    ),
    "trend_report": Sample(
        content={
            "schema_version": 1,
            "topic": S,
            "keywords": [S],
            "search": {**_SEARCH, "found": [_COUNT]},
            "sections": [
                {
                    "key": "summary",
                    "status": "ok",
                    "found": N,
                    "sentences": [{"text": S, "sources": [1]}],
                    "materials": [{**_CATALOG, "n": 1, "ref": "c3d4e5f6a1b2"}],
                },
                {
                    "key": "own",
                    "status": "ai_failed",
                    "found": N,
                    "sentences": [],
                    "materials": [{**_CATALOG, "n": 1, "ref": _OTHER_REF}],
                },
            ],
            # 저장된 표시 글은 믿지 않는다 — 원본 출처 목록(meta)의 글만 보인다
            "sources": [
                {**_CATALOG, "n": 1},
            ],
            "dropped": {
                "no_source": N,
                "unknown_source": N,
                "number": N,
                "grounding": N,
                "empty": N,
            },
            "ai": _AI,
            "edited": True,
        },
        meta={
            "trends_catalog": [
                _CATALOG,
                {**_CATALOG, "ref": _OTHER_REF},
                {**_CATALOG, "ref": "c3d4e5f6a1b2"},
            ],
            "other": S,
        },
        shown=(
            "content.topic",
            "content.keywords[]",
            "content.sections[].sentences[].text",
            # 본문이 쓴 출처(첫 줄)와 AI 실패로 목록만 보이는 자료(둘째 줄)만
            *(
                f"meta.trends_catalog[{i}].{k}"
                for i in (0, 1)
                for k in ("title", "by", "year", "source_label", "url")
            ),
        ),
    ),
    "prior_art": Sample(
        content={
            "banner": S,
            "source": _PATENT_SOURCE,
            "basis": _PATENT_BASIS,
            "summary": [S],
            "search": {**_SEARCH, "found": N},
            "patents": [
                {
                    "ref": _REF,
                    "marker": S,
                    "number": S,
                    "title": S,
                    "applicant": S,
                    "gist": S,
                    "year": N,
                    "source_label": S,
                    "url": U,
                    "internal": True,
                }
            ],
            "comparisons": [{"ref": _REF, "common": S, "difference": S}],
            "dropped": {"number": N},
            "ai": _AI,
        },
        shown=(
            "content.source.title",
            "content.summary[]",
            *(
                f"content.patents[].{k}"
                for k in ("number", "title", "applicant", "gist", "year", "source_label", "url")
            ),
            "content.comparisons[].common",
            "content.comparisons[].difference",
        ),
    ),
    "invention_disclosure": Sample(
        content={
            "banner": S,
            "source": _PATENT_SOURCE,
            "basis": _PATENT_BASIS,
            "values": _DISCLOSURE,
            "empty": ["effects", S],
            "dropped": {"result": N},
            "ai": _AI,
            "internal_sections": ["background", S],
        },
        shown=(
            "content.source.title",
            *(
                f"content.values.{k}[]" if isinstance(v, list) else f"content.values.{k}"
                for k, v in _DISCLOSURE.items()
                if k not in ("inventors", "contribution")
            ),
        ),
    ),
    "patent_spec": Sample(
        content={
            "banner": S,
            "source": _PATENT_SOURCE,
            "basis": [S],
            "sections": {
                k: [S]
                for k in (
                    "tech_field",
                    "background",
                    "problem",
                    "solution",
                    "effects",
                    "drawings",
                    "embodiment",
                )
            },
            "reference_signs": [{"sign": "10", "name": S}],
            "claims": [
                {"n": 1, "kind": "independent", "refers": None, "text": S},
                {"n": 2, "kind": "dependent", "refers": 1, "text": S},
            ],
            "check": [
                {
                    "code": "claim_unsupported",
                    "message": S,
                    "sign": S,
                    "name": S,
                    "values": [S],
                    "where": [S],
                }
            ],
            "checked_at": "2026-12-20T01:02:03Z",
            "empty": ["effects", S],
            "dropped": {"effect": N},
            "ai": _AI,
        },
        shown=(
            "content.source.title",
            "content.sections.*[]",
            "content.reference_signs[].name",
            "content.claims[].text",
        ),
    ),
    "slides": Sample(
        content={
            "meeting": "kickoff",
            "title": S,
            "slides": [
                {
                    "key": "goal",
                    "title": S,
                    "basis": [
                        {"ref": S, "source": "research_plan", "key": S, "title": S, "text": S}
                    ],
                    "bullets": [{"text": S, "origin": "ai", "basis": [S]}],
                    "table": {
                        "title": S,
                        "source": "research_plan",
                        "key": S,
                        "columns": [S, S],
                        "rows": [[S, S]],
                        "truncated": False,
                    },
                    "placeholder": "",
                    "needs_results": False,
                    "extra": False,
                },
                {  # 글머리가 없는 슬라이드 — 대신 안내 글이 나간다
                    "key": "cooperation",
                    "title": S,
                    "basis": [],
                    "bullets": [],
                    "table": None,
                    "placeholder": S,
                    "needs_results": False,
                    "extra": False,
                },
            ],
            "sources": [{"source": "research_plan", "doc_id": S, "version": N, "title": S}],
            "dropped": {"number": N},
            "ai": _AI,
            "made_at": S,
        },
        meta={"ai_model": {"tier": S, "model": S, "backup": True}},
        shown=(
            "content.title",
            "content.slides[].title",
            "content.slides[].basis[].title",
            "content.slides[].bullets[].text",
            "content.slides[].placeholder",
            "content.slides[].table.title",
            "content.slides[].table.columns[]",
            "content.slides[].table.rows[][]",
        ),
    ),
    "promo": Sample(
        content={
            "stage": "start",
            "kinds": ["press", "news", "video"],
            "press": {"title": S, "subtitle": S, "body": [S], "contact": ""},
            "news": {"title": S, "body": [S]},
            "video": {"scenes": [{"scene": S, "caption": S, "narration": S}]},
            "ai": _AI,
            "dropped": {"by_reason": {"contact": N}},
            "edited": True,
        },
        meta={
            "promo_source": {"doc_id": S, "title": S, "year": N, "department": S},
            "promo_stage": {
                "stage": "start",
                "basis": "project",
                "project_id": S,
                "sources": [{"kind": "research_plan", "doc_id": S, "version": N, "title": S}],
                "caution": True,
                "method_terms": [S],
            },
            "promo_confirm": {"at": "2026-12-20T01:02:03Z"},
            "ai_model": {"tier": S, "model": S, "backup": True},
            "needs": ["promo.confirm"],
        },
        shown=(
            "content.press.title",
            "content.press.subtitle",
            "content.press.body[]",
            "content.news.title",
            "content.news.body[]",
            "content.video.scenes[].*",
            "meta.promo_source.title",
            "meta.promo_source.year",
            "meta.promo_source.department",
            "meta.promo_stage.sources[].title",
        ),
    ),
    "report": Sample(
        form_id="bylaw_annex06",
        content={"values": FormValues("bylaw_annex06"), "report_phase": "interim", "memo": S},
        meta={
            "report_upload": {
                "file": S,
                "layout": S,
                "read": [S],
                "not_found": [S],
                "unclear": {"title": S},
                "caution": {"title": S},
                "caution_marks": {"title": S},
                "too_long": [S],
                "file_phase": S,
                "truncated": True,
                "guides_unfiltered": True,
            }
        },
        shown=("@form:content.values",),
    ),
    "final_report": Sample(
        content={
            "report_kind": "final",
            "field": "technology",
            "front": {
                **{
                    key: S
                    for key in (
                        *("title", "title_en", "period", "year", "department", "publisher"),
                        *("publish_date", "printer", "registration_no", "classification_no"),
                        *("submit_date", "organization"),
                    )
                },
                "researchers": [{"role": S, "rank": S, "affiliation": S, "name": S}],
                "advisors": [{"organization": S, "name": S}],
                "participation": [{"name": S, "part": S, "note": S}],
                "bibliographic": {"abstract": S},
            },
            "front_refs": {"title": [_REPORT_FAR]},
            "summary": {
                key: [_report_text(f"sum-{key}")]
                for key in ("title", "period", "purpose", "content", "result")
            },
            "chapters": [
                {
                    "id": "c1",
                    "title": S,
                    "status": "written",
                    "sections": [
                        {
                            "id": "s1",
                            "title": S,
                            "level": 1,
                            "blocks": [
                                _report_text("p1"),
                                {**_report_text("p2"), "text": "", "needs": [S]},
                                _report_table("t1"),
                                {
                                    "kind": "figure",
                                    "id": "f1",
                                    "title": S,
                                    "image": "",
                                    "width_mm": 730.1,
                                    "height_mm": 730.1,
                                    "notes": [S],
                                    "refs": [_REPORT_REF],
                                    "origin": "user",
                                },
                            ],
                        }
                    ],
                }
            ],
            "references": [
                {"id": "r1", "text": S, "source_id": "src1", "lang": "ko"},
                {"id": "r2", "text": S, "source_id": S, "lang": "en"},
            ],
            "practical": [_report_text("pr1")],
            "appendices": [
                {"id": "a1", "title": S, "blocks": [_report_text("ap1"), _report_table("t2")]}
            ],
        },
        meta={
            "final_report": {
                "sources": [
                    {
                        "id": "src1",
                        "name": S,  # 올린 파일 이름
                        "title": S,
                        "format": S,
                        "pages": N,
                        "sha": S,
                        "size": N,
                        "blocks": N,
                        "tables": N,
                        "figures": N,
                        "issues": [S],
                    }
                ],
                "outline_draft": _REPORT_PLAN,
                "outline": _REPORT_PLAN,
                "number_conflicts": [
                    {
                        "id": "n1",
                        "item": S,
                        "unit": S,
                        "sides": [{"value": S, "refs": [_REPORT_FAR]}],
                        "sure": True,
                        "chosen": S,
                        "cleared": True,
                        "hidden": True,
                    }
                ],
                "gone": [{"id": "src9", "sha": S, "reader": N}],
                "wrote": {"p1": S},
                "dismissed": {"p1": [S]},  # 사람이 지운 표시의 지문
                "others": {"p1": [S]},
                "moved": {"p1": [S]},  # 옮겨 온 문장의 지문
                "missing": [
                    {
                        "kind": "sentence",
                        "reason": S,
                        "name": S,
                        "where": S,
                        "source": S,
                        "block": S,
                    }
                ],
                "found": [
                    {
                        "id": "v1",
                        "key": "title",
                        "label": S,
                        "value": S,
                        "role": S,
                        "ref": _REPORT_FAR,
                    }
                ],
                "next_source": N,
                "last_parts": {"c": N},
                "displaced": [{"id": "d1", "title": S, "text": S}],
                "saved": {"version": N, "by": "edit", "job": S},
            }
        },
        shown=(
            "content.front.*",
            "content.front.*.abstract",
            "content.front.*[].*",
            *(
                f"content.{where}.{part}"
                for where in (
                    "summary.*[]",
                    "practical[]",
                    "chapters[].sections[].blocks[]",
                    "appendices[].blocks[]",
                )
                for part in _REPORT_SHOWN
            ),
            "content.chapters[].title",
            "content.chapters[].sections[].title",
            "content.appendices[].title",
            "content.references[].text",
        ),
    ),
    "budget_estimate": Sample(
        content={
            "budget": _BUDGET,
            "budget_result": {
                "months": 12,
                "internal_amounts": [N],
                "external_amounts": [N],
                "equipment_amounts": [N],
                "lines": [_LINE],
                "net_total": _LINE,
                "indirect_cap": N,
                "indirect_over": True,
                "indirect_rate_percent": 5,
                "problems": [_PROBLEM],
                "warnings": [S],
            },
            "body_basis": "net",
            "account": S,
            "attach": True,
        },
        meta={
            "run_id": S,
            "budget_reference": {
                "found_at": S,
                "status": "found",
                "items": [{**_VALUE, "similar": True, "others": [_VALUE], "others_hidden": N}],
                "stats": {"count": N, "min": N, "max": N, "median": N},
                **dict.fromkeys(
                    ("similar_used", "table_used", "excluded", "unreadable", "partly_checked"), N
                ),
                **dict.fromkeys(
                    ("items_hidden", "chosen_unread", "without_value", "min_krw", "max_krw"), N
                ),
                "widened": True,
            },
            "needs": ["budget.estimate"],
        },
        shown=_BUDGET_SHOWN,
    ),
}
