"""공유받은 사람에게 나가는 것 — **허용 목록 한 곳** (ADR 0125). 순수 함수.

    doc  = shared_doc(doc, forms)        # 저장된 문서 → 받은 사람이 보아도 되는 칸만 든 새 문서
    view = shared_response("slides", view)   # 화면 응답 → 받은 사람에게 보낼 칸만

뺄 칸을 적지 않는다. **보낼 칸을 적고 그것만으로 새로 만든다** — 그래서 저장 칸이나 응답 칸이 새로
생겨도 여기에 적기 전에는 나가지 않는다. 규칙은 `ApiContext.read_doc` 이 공유로 열린 문서마다 늘
적용하므로(기능이 꺼져 있어도) 경로가 따로 거르지 않는다. 주인·관리자의 응답은 이 모듈을 지나지
않는다.

- 문서 종류마다 `RULES` 에 한 줄. 공유할 수 없는 종류는 `NOT_SHARED`. **둘 다에 없는 종류는 닫힌다**
  — 내용이 비고, 공유를 새로 만들 수도 없다(`shareable`).
- 서식이 있는 문서는 서식 등록의 항목·열만 나간다(서명·확정 칸은 뺀다).
- 연구계획서·산출내역의 대표호봉·참여율은 보인다(소유자 결정 — 시험이 고정한다).
- 근거로 쓴 제안서 원문, 다른 과제의 제목·연구비, 고르지 않은 제안, 버린 수·AI 상태·검색 기록,
  과제·제안서·다른 문서의 번호는 적지 않는다.

모양(shape): `TEXT` 글·수 하나 · `TEXTS` 글 하나나 글 목록 · `{칸: 모양}` · `[모양]` 목록. 모양과
다른 값은 버린다(글 자리에 든 묶음이 통째로 나가지 않게).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from pydantic import ValidationError

from rra.domain.models.form import FormSection, FormSpec
from rra.domain.models.plans import ACTIVITY_KEYS
from rra.domain.models.project import DocKind, WorkDoc
from rra.domain.rules import outcomes_share, report_share
from rra.domain.rules import patents as patent_rules
from rra.domain.rules import trend_report as trend_rules
from rra.domain.rules.proposal_values import PERSONAL_KEYS

TEXT, TEXTS, WHOLE = object(), object(), object()  # WHOLE: 이미 걸러진 값(문서 내용)만
_NOTHING = object()

Forms = Mapping[str, FormSpec]
Body = dict[str, Any]
Rule = Callable[[WorkDoc, Forms], tuple[Body, Body]]  # (content, meta)


def _scalar(value: Any) -> bool:
    return value is None or isinstance(value, str | int | float)


def pick(value: Any, shape: Any) -> Any:
    """값에서 모양에 적힌 칸만 새로 만든다. 맞지 않으면 `_NOTHING`(그 칸은 없는 것)."""
    if shape is WHOLE:
        return value
    if shape is TEXT:
        return value if _scalar(value) else _NOTHING
    if shape is TEXTS:
        if isinstance(value, list | tuple):
            return [v for v in value if _scalar(v)]
        return value if _scalar(value) else _NOTHING
    if value is None:
        return None
    if isinstance(shape, Mapping):
        if not isinstance(value, Mapping):
            return _NOTHING
        found = ((k, pick(value[k], inner)) for k, inner in shape.items() if k in value)
        return {k: v for k, v in found if v is not _NOTHING}
    if not isinstance(value, list | tuple):
        return _NOTHING
    return [v for v in (pick(x, shape[0]) for x in value) if v is not _NOTHING]


def _picked(value: Any, shape: Mapping[str, Any]) -> Body:
    out = pick(value, shape)
    return out if isinstance(out, dict) else {}


def _texts(*names: str) -> dict[str, Any]:
    return dict.fromkeys(names, TEXT)


# ── 서식 문서 ──────────────────────────────────────────────
PROPOSAL_FORM = "bylaw_annex02"
# 서식 번호가 없거나 모르는 서식인 문서는 그 종류의 서식으로 거른다(서식 없이 붙인 보고서)
DEFAULT_FORM: dict[str, str] = {
    DocKind.FEASIBILITY_REVIEW: "standard_annex02",
    DocKind.RESEARCH_PLAN: "bylaw_annex03",
    DocKind.PLAN_SELF_EVAL: "standard_annex04",
    DocKind.REPORT: "bylaw_annex06",
}


def _form_value(section: FormSection, value: Any) -> Any:
    if section.kind in ("text", "paragraphs"):
        return pick(value, TEXTS)
    if section.kind == "choice":
        known = {o.key for o in section.options}
        items = value if isinstance(value, list | tuple) else [value]
        return [v for v in items if isinstance(v, str) and v in known]
    if section.kind == "table":
        row = _texts(*(c.key for c in section.columns))
        if section.rows and isinstance(value, Mapping):
            return pick(value, {r.key: row for r in section.rows})
        return pick(value, [row])
    return _NOTHING  # 서명·확정처럼 비워 두는 칸


def form_values(form: FormSpec | None, values: Any, *, skip: frozenset[str] = frozenset()) -> Body:
    if form is None or not isinstance(values, Mapping):
        return {}
    found = (
        (s.key, _form_value(s, values[s.key]))
        for s in form.sections
        if s.key in values and s.key not in skip
    )
    return {k: v for k, v in found if v is not _NOTHING}


def _form_doc(doc: WorkDoc, forms: Forms) -> tuple[Body, Body]:
    form = forms.get(doc.form_id or "") or forms.get(DEFAULT_FORM.get(doc.kind, ""))
    if "values" not in doc.content:
        return {}, {}
    return {"values": form_values(form, doc.content["values"])}, {}


def _refined(doc: WorkDoc, forms: Forms) -> tuple[Body, Body]:
    """받아들인 최종 글만 — 올린 원문·문제 목록·고르지 않은 제안은 없다."""
    final = form_values(forms.get(PROPOSAL_FORM), doc.content.get("final"), skip=PERSONAL_KEYS)
    return {"final": final}, {}


# ── 그 밖의 종류 ────────────────────────────────────────────
_OPINIONS = [_texts("text")]
_SELF_CHECK = {
    "check": {
        "criteria": [
            {**_texts("key", "label", "verdict", "verdict_label", "reason"), "basis_titles": TEXTS}
        ],
        "required": [{**_texts("key", "label", "status", "status_label"), "empty_titles": TEXTS}],
        "necessity": _OPINIONS,
        "rd_cost": _OPINIONS,
        "advice": _OPINIONS,
    }
}


def _self_check(doc: WorkDoc, _forms: Forms) -> tuple[Body, Body]:
    return _picked(doc.content, _SELF_CHECK), {}


def _outcomes(doc: WorkDoc, _forms: Forms) -> tuple[Body, Body]:
    content = outcomes_share.shared_content(doc.content)
    for row in (*content["candidates"], *content["more"]):  # 화면에 없는 식별자 — 자리만 남긴다
        row["basis"] = [""] * len(row["basis"])
        for near in row.get("similar") or []:
            near["ref"] = ""
    return content, {}


_TREND = {
    **_texts("schema_version", "topic"),
    "keywords": TEXTS,
    "search": _texts("searched_at"),
    "sections": [
        {
            **_texts("key", "status"),
            "sentences": [{"text": TEXT, "sources": TEXTS}],
            "materials": [_texts("n", "ref", "title")],
        }
    ],
    "sources": [
        _texts("n", "ref", "title", "by", "year", "source_label", "url", "category"),
    ],
}


def _trend(doc: WorkDoc, _forms: Forms) -> tuple[Body, Body]:
    """화면과 같은 대조(`verified`)를 지난 문장과, 본문이 쓴 출처·화면에 보이는 자료 목록만."""
    catalog = trend_rules.read_catalog(doc.meta)
    shown = trend_rules.verified(trend_rules.read_content(doc.content), catalog)
    listed = [m for s in shown.sections for m in s.materials]
    content = _picked(shown.model_dump(mode="json"), _TREND)
    if listed:  # 자료 목록은 AI 가 실패했을 때만 그린다 — 화면 규칙이 이 두 값을 본다
        content["ai"] = {"called": True, "ok": False}
    refs = dict.fromkeys(e.ref for e in (*shown.sources, *listed) if e.ref in catalog)
    entry = _texts("ref", "title", "by", "year", "source_label", "url", "category")
    rows = [_picked(catalog[r].model_dump(mode="json"), entry) for r in refs]
    return content, {trend_rules.META_KEY: rows}


_PATENT_SOURCE = _texts("origin", "title")  # 앞 문서·제안서의 번호 없이
_PRIOR_ART = {
    "source": _PATENT_SOURCE,
    "summary": TEXTS,
    "search": _texts("searched_at"),
    "patents": [
        _texts("ref", "number", "title", "applicant", "gist", "year", "source_label", "url")
    ],
    "comparisons": [_texts("ref", "common", "difference")],
}
_DISCLOSURE = {
    "source": _PATENT_SOURCE,
    # 발명자·기여도(blank)는 저장돼 있어도 나가지 않는다
    "values": {
        key: TEXTS for key, _, kind, _, _ in patent_rules.DISCLOSURE_ITEMS if kind != "blank"
    },
}
_SPEC = {
    "source": _PATENT_SOURCE,
    "sections": {key: TEXTS for key, _ in patent_rules.SPEC_SECTIONS},
    "reference_signs": [_texts("sign", "name")],
    "claims": [_texts("n", "kind", "refers", "text")],
}


def _prior_art(doc: WorkDoc, _forms: Forms) -> tuple[Body, Body]:
    content = _picked(doc.content, _PRIOR_ART)
    refs = {p.get("ref") for p in content.get("patents") or []}
    rows = content.get("comparisons") or []
    content["comparisons"] = [c for c in rows if c.get("ref") in refs]
    return content, {}


def _disclosure(doc: WorkDoc, _forms: Forms) -> tuple[Body, Body]:
    return _picked(doc.content, _DISCLOSURE), {}


def _spec(doc: WorkDoc, _forms: Forms) -> tuple[Body, Body]:
    return _picked(doc.content, _SPEC), {}


_SLIDES = {
    **_texts("meeting", "title"),
    "slides": [
        {
            **_texts("key", "title", "placeholder", "needs_results", "extra"),
            # 근거 항목의 이름만 — 글은 공유하지 않은 문서의 것
            "basis": [_texts("source", "title")],
            "bullets": [_texts("text", "origin")],
            "table": {
                **_texts("title", "source", "truncated"),
                "columns": TEXTS,
                "rows": [TEXTS],
            },
        }
    ],
    "sources": [_texts("source")],  # 읽은 문서의 갈래만 — 제목은 어느 화면에도 없다
}


def _slides(doc: WorkDoc, _forms: Forms) -> tuple[Body, Body]:
    content = _picked(doc.content, _SLIDES)
    for slide in content.get("slides") or []:
        if slide.get("bullets"):
            slide.pop("placeholder", None)  # 글머리가 있으면 화면에 없는 문구
        # 읽는 모델이 꼭 요구하는 칸 — 값 없이
        slide["basis"] = [{**b, "ref": "", "key": ""} for b in slide.get("basis") or []]
        if slide.get("table"):
            slide["table"]["key"] = ""
    return content, {}


_PROMO = {
    "stage": TEXT,
    "kinds": TEXTS,
    "press": {**_texts("title", "subtitle"), "body": TEXTS},
    "news": {"title": TEXT, "body": TEXTS},
    "video": {"scenes": [_texts("scene", "caption", "narration")]},
}
_PROMO_META = {
    "promo_source": _texts("title", "year", "department"),
    # project_id 는 응답에 싣지 않는다 — 특허 출원 전 주의(안전 안내)를 서버가 셈하는 데만 쓴다
    "promo_stage": {
        **_texts("stage", "basis", "project_id"),
        "sources": [_texts("kind", "title")],
    },
    "promo_confirm": _texts("at"),
}


def _promo(doc: WorkDoc, _forms: Forms) -> tuple[Body, Body]:
    content = _picked(doc.content, _PROMO)
    kinds = content.get("kinds") or []
    for name in ("press", "news", "video"):
        if name not in kinds:
            content.pop(name, None)
    meta = _picked(doc.meta, _PROMO_META)
    stage = meta.setdefault("promo_stage", {})
    stage["project_id"] = stage.get("project_id") or doc.project_id
    stage["sources"] = [{**s, "doc_id": ""} for s in stage.get("sources") or []]
    return content, meta


_LABOR = _texts("kind", "series", "rank", "base", "rate", "note")  # 성명 없음, 대표호봉·참여율 있음
BUDGET_INPUT: dict[str, Any] = {
    "months": TEXT,
    "internal": [_LABOR],
    "external": [{**_LABOR, "amount": TEXT}],
    "equipment": [
        _texts("kind", "item", "spec", "unit", "quantity", "price", "amount", "note"),
    ],
    "activity": dict.fromkeys(ACTIVITY_KEYS, _texts("basis", "amount", "note")),
    "commissioned": [_texts("task", "type", "start", "end", "months", "total", "note")],
    "indirect": [_texts("item", "basis", "amount", "note")],
    "none": TEXTS,
}


def _budget(doc: WorkDoc, _forms: Forms) -> tuple[Body, Body]:
    """입력만 — 금액은 읽을 때 입력에서 다시 셈한다. 본문 금액 기준·예산과목·별첨 여부와
    유사과제 연구비 참고(meta)는 주인의 것."""
    budget = _picked(doc.content.get("budget"), BUDGET_INPUT)
    for name in budget.get("none") or []:
        if name in BUDGET_INPUT and name not in ("none", "months"):
            budget.pop(name, None)  # '해당 없음'이라 화면에 보이지 않는 줄
    return {"budget": budget}, {}


def _final_report(doc: WorkDoc, _forms: Forms) -> tuple[Body, Body]:
    """보고서의 글·표·그림과 앞붙이. 올린 파일의 목록·조각 번호·목차·확인할 숫자·빠진 것은 주인의 것
    — 출처는 글로 푼 것만(`report_share`)."""
    if not doc.content:
        return {}, {}
    try:
        return report_share.shared(doc.content, doc.meta), {}
    except ValidationError:  # 모르는 칸이 든 문서는 통째로 닫는다
        return {}, {}


RULES: dict[str, Rule] = {
    DocKind.FEASIBILITY_REVIEW: _form_doc,
    DocKind.SELF_CHECK: _self_check,
    DocKind.RESEARCH_PLAN: _form_doc,
    DocKind.PLAN_SELF_EVAL: _form_doc,
    DocKind.EXPECTED_OUTCOMES: _outcomes,
    DocKind.REFINED_PROPOSAL: _refined,
    DocKind.TREND_REPORT: _trend,
    DocKind.PRIOR_ART: _prior_art,
    DocKind.INVENTION_DISCLOSURE: _disclosure,
    DocKind.PATENT_SPEC: _spec,
    DocKind.SLIDES: _slides,
    DocKind.PROMO: _promo,
    DocKind.REPORT: _form_doc,
    DocKind.BUDGET_ESTIMATE: _budget,
    DocKind.FINAL_REPORT: _final_report,
}
# 공유할 수 없는 종류 — 제안서는 작업 문서가 아니다(공유 기능이 없다)
NOT_SHARED: frozenset[str] = frozenset({DocKind.PROPOSAL})


def shareable(kind: str) -> bool:
    return kind in RULES and kind not in NOT_SHARED


def closed(doc: WorkDoc) -> WorkDoc:
    """내용 없이 — 규칙이 없는 종류이거나 거르지 못한 문서."""
    return doc.model_copy(update={"content": {}, "meta": {}, "project_id": None})


def shared_doc(doc: WorkDoc, forms: Forms) -> WorkDoc:
    """저장된 문서 → 받은 사람의 문서(내용·meta 를 새로 만들고 과제 번호를 뺀다)."""
    if not shareable(doc.kind):
        return closed(doc)
    content, meta = RULES[doc.kind](doc, forms)
    return closed(doc).model_copy(update={"content": content, "meta": meta})


# ── 화면 응답 ──────────────────────────────────────────────
_COMMON = _texts("doc_id", "version", "title", "updated_at", "shared", "editable", "trust")
_LABELLED = _texts("origin", "label", "title")
_SOURCE_ROW = _texts("n", "title", "by", "year", "source_label", "url", "category_label")
_AMOUNT = {**_texts("title", "amount", "text"), "missing": TEXTS}
_LINE = {**_texts("key", "title", "amount"), "missing": TEXTS}
_PROBLEM = _texts("field", "message")

# 응답 이름 → 보낼 칸. 이름은 그 응답을 만드는 기능(`doc` 은 공용 `GET /v1/docs/{id}`)
RESPONSES: dict[str, dict[str, Any]] = {
    "doc": {
        **_texts("id", "kind", "kind_label", "title", "version", "form_id", "form_name"),
        **_texts("shared", "updated_at"),
        "content": WHOLE,  # `shared_doc` 이 거른 내용
    },
    "trends": {
        **_COMMON,
        **_texts("topic", "notice", "searched_at"),
        "keywords": TEXTS,
        "parts": [{**_texts("key", "title"), "sections": TEXTS}],
        "sections": [
            {
                **_texts("key", "title", "part", "status", "status_label"),
                "sentences": [{"text": TEXT, "sources": TEXTS}],
                # 자료 목록은 제목·출처만 보인다(링크는 출처 목록에만)
                "materials": [{k: v for k, v in _SOURCE_ROW.items() if k != "url"}],
            }
        ],
        "sources": [_SOURCE_ROW],
    },
    "patents": {
        **_COMMON,
        **_texts("kind", "kind_label", "step", "banner"),
        "prior_art": {
            "source": _LABELLED,
            "summary": TEXTS,
            "search": _texts("searched_at"),
            "patents": [
                _texts(
                    *("ref", "no", "number", "title", "applicant", "gist", "year"),
                    *("source_label", "url", "common", "difference", "no_comparison"),
                )
            ],
        },
        "disclosure": {
            **_texts("form_note", "blank_note"),
            "source": _LABELLED,
            "items": [{**_texts("key", "title", "kind", "who", "group"), "value": TEXTS}],
        },
        "spec": {
            **_texts("drawings_note", "independent"),
            "source": _LABELLED,
            "sections": [{**_texts("key", "title"), "lines": TEXTS}],
            "reference_signs": [_texts("sign", "name")],
            "claims": [_texts("n", "kind", "refers", "text", "line")],
        },
    },
    "final_report": {
        **_COMMON,
        **_texts("kind_label"),
        "report": WHOLE,  # `shared_doc` 이 거른 내용
        "numbers": [_texts("id", "number", "heading", "caption", "inline", "text")],
        "labels": {"front": WHOLE, "summary": WHOLE, "bibliographic": WHOLE},  # 설정의 칸 이름
        "notes": [_texts("id", "text")],
    },
    "slides": {
        **_COMMON,
        **_texts("name", "meeting", "meeting_label", "notice", "order_note", "basis_note"),
        "cover": _texts("title", "subtitle"),
        "presenter": [_texts("label", "value")],
        "slides": [
            {
                **_texts("key", "number", "title", "placeholder", "extra"),
                "bullets": [_texts("text", "origin", "origin_label")],
                "basis": [_texts("source_label", "title")],
                "table": {**_texts("title", "truncated"), "columns": TEXTS, "rows": [TEXTS]},
            }
        ],
        "sources": [_texts("label")],
    },
    "promo": {
        **_COMMON,
        **_texts("stage", "stage_label", "stage_line", "notice"),
        "source": _texts("title", "line"),  # 부서·연도는 줄(line)에 보일 때만
        "caution": _texts("patent", "on", "title", "text", "filed_notice"),
        "confirm": _texts("needed", "confirmed", "label"),
        "kinds": [_texts("key", "label")],
        "press": {**_texts("title", "subtitle", "contact"), "body": TEXTS},
        "news": {"title": TEXT, "body": TEXTS},
        "video": {"scenes": [_texts("scene", "caption", "narration")]},
    },
    "budget": {
        **_COMMON,
        **_texts("name", "appendix_name"),
        "input": BUDGET_INPUT,
        "result": {
            **_texts("months", "indirect_cap", "indirect_over", "indirect_rate_percent"),
            "internal_amounts": TEXTS,
            "external_amounts": TEXTS,
            "equipment_amounts": TEXTS,
            "lines": [_LINE],
            "net_total": _LINE,
            "problems": [_PROBLEM],
            "warnings": TEXTS,
        },
        "summary": {
            "lines": [{**_AMOUNT, **_texts("key", "group", "kind", "note")}],
            "net": _AMOUNT,
            "gross": _AMOUNT,
            "indirect_cap": _texts("amount", "text", "rate_percent", "over", "label"),
            "unpaid_note": TEXT,
            "warnings": TEXTS,
            "problems": [_PROBLEM],
        },
    },
    "outcomes": {
        **_COMMON,
        **_texts("name", "notice"),
        "source": _LABELLED,
        "branches": [
            {
                **_texts("key", "label", "rule"),
                "candidates": [
                    {
                        **_texts("id", "title", "department", "target", "chosen"),
                        **_texts("no_similar", "difference"),
                        "basis": [_texts("title")],
                        "similar": [_texts("title", "by", "year", "source_label", "url")],
                    }
                ],
            }
        ],
        "chosen": TEXTS,
    },
}


def shared_response(name: str, view: Mapping[str, Any]) -> Body:
    """화면 응답 → 받은 사람에게 보낼 칸만."""
    return _picked(view, RESPONSES[name])
