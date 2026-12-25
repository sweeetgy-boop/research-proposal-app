"""연구계획서 이어 쓰기·평가 기준 자가 점검 규칙 (ADR 0095) — 순수 함수.

- `carry`: 제안서 값(별지 제2호 항목) → 별지 제3호 초기값(`forms.carry_over`). 과제명은 양식이
  "____ 연구" 꼴이라 "…연구"로 끝나는 제목은 끝의 "연구"를 뗀다("연구 연구"가 되지 않게). 서명·날인·
  제출자 칸은 빈칸.
- `period_text`: 연구기간 칸 — 과제의 착수일·완료예정일이 있으면 "YYYY.MM.DD ~ YYYY.MM.DD"(앱이
  채운 칸, `PlanInfo.from_project`), 없으면 빈칸. 사람이 고칠 수 있는 칸이다.
- 선행연구 표·판정사유: 유사과제 엔진 결과(`feasibility.overlap_rows` 의 행) 그대로 — 행을 지어내지
  않는다. 중복성 여부 표시 칸(`overlap_status`)은 양식이 "하나에 서명"하는 칸이라 **늘 빈칸**이고,
  앱이 본 참고 판단은 화면에만.
- `parse_draft`: AI 초안(JSON) 검증 — 근거 항목 key 가 제안서에 없거나 비었으면, 지어낸 수치
  (`numbers.unsupported_numbers`)가 있으면, 등급·점수·판정 말투면, 내부 번호가 섞이면 그 문장을
  버린다.
  연도별 목표 칸은 **정량 수치(제안서에 있는 수치)가 든 목표만** 넣고, 없으면 칸은 빈칸 + 안내(예시
  수치를 칸에 넣지 않는다).
- `parse_self_eval`: 수행기준 별지 제4호 10개 항목의 참고 점수 — 배점 범위(1~10) 밖이거나 근거가
  그 항목을 보는 연구계획서 칸(글이 있는 것)이 아니면 점수는 빈칸. 칸이 모두 빈 항목은 AI 를 믿지
  않고 빈칸 + 규칙 권고. 합계는 10개가 모두 있을 때만 "참고 합계".
- `guard_plan`·`guard_self_eval`: 공용 문서 경로(`ctx.add_doc_guard`)의 저장 규칙 — 화면의 편집과
  같다.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from pydantic import ValidationError

from rra.domain.models.feasibility import OverlapRow
from rra.domain.models.form import FormSpec
from rra.domain.models.plans import (
    EVAL_ITEMS,
    MAX_BUDGET_ROWS,
    MIN_SCORE,
    BudgetInput,
    BudgetResult,
    EvalRow,
    GoalHint,
    SelfEval,
    eval_fill_keys,
)
from rra.domain.rules import feasibility as feas
from rra.domain.rules import forms as form_rules
from rra.domain.rules import plan_budget as pb
from rra.domain.rules import proposal_values as pv
from rra.domain.rules.doc_refs import has_internal_id
from rra.domain.rules.invented_claims import invented
from rra.domain.rules.llm_output import clean_sentence
from rra.domain.rules.numbers import numbers, unsupported_numbers
from rra.domain.rules.planned_lines import drop_planned
from rra.domain.rules.project_docs import GuardRejected

# 서명·날인·제출자 칸 + 중복성 여부 표시(양식: "하나에 서명") — 앱은 늘 비운다
SIGN_KEYS: tuple[str, ...] = (
    "overlap_status",
    "submitter_affiliation",
    "submitter_name",
    "seal",
)
# 앱이 유사과제 엔진 결과로 채우는 칸 — 공용 경로로 고쳐도 지금 값 유지
APP_KEYS: tuple[str, ...] = ("prior_research", "overlap_reason")
# AI 초안을 받는 여러 문장 칸 (제안서에서 옮긴 값이 있으면 덮지 않는다)
DRAFT_KEYS: tuple[str, ...] = (
    "importance_economic",
    "importance_technical",
    "importance_other",
    "differentiation",
    "final_goal",
    "effect_economic",
    "effect_technical",
    "effect_other",
    "utilization_plan",
    "dissemination",
)
# 전문가 활용·타 기관 협조 칸은 AI 초안을 쓰지 않는다 — 기관·전문가 이름을 지어내기 가장 쉬운 칸
# (메인 판단, ADR 0095). 사람이 적도록 안내만 한다.
NO_DRAFT_KEYS: tuple[str, ...] = ("cooperation",)
COOPERATION_HINT = (
    "3-다. 전문가 활용 또는 타 기관과의 협조방안 칸은 비워 둡니다 — "
    "협조 기관·전문가를 적어 주십시오."
)
GOAL_HINT = "정량 목표 수치를 넣어 주십시오(예: 단위·기준)."
TITLE_SUFFIX = "연구"
# 과제의 착수일·완료예정일에서 앱이 채우는 칸 (6. 연구추진계획 — 연구기간). 사람이 고칠 수 있다.
PERIOD_KEY = "period"


# ── 이어 쓰기 ─────────────────────────────────────────────
def form_title(title: str) -> str:
    """과제명 칸 값 — 양식 칸 뒤에 "연구"가 인쇄되어 있으므로 "…연구"로 끝나면 뗀다. 제목이
    "연구" 한 낱말뿐이면 그대로 둔다(빈칸이 되지 않게)."""
    text = " ".join((title or "").split())
    if text.endswith(TITLE_SUFFIX) and len(text) > len(TITLE_SUFFIX):
        return text[: -len(TITLE_SUFFIX)].rstrip()
    return text


def period_text(started_on: date | None, due_on: date | None) -> str:
    """연구기간 칸 값 — 과제 착수일·완료예정일이 모두 있고 순서가 맞으면
    "YYYY.MM.DD ~ YYYY.MM.DD", 아니면 빈칸(날짜를 짐작하지 않는다)."""
    if started_on is None or due_on is None or due_on < started_on:
        return ""
    return f"{started_on:%Y.%m.%d} ~ {due_on:%Y.%m.%d}"


def carry(spec: FormSpec, proposal: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """(별지 제3호 초기값, 제안서에서 옮긴 항목 key). 개인정보·서명 칸은 빈칸."""
    values = form_rules.carry_over(spec, {"proposal": dict(proposal)})
    values["project_title"] = form_title(values.get("project_title") or "")
    for key in SIGN_KEYS:
        section = spec.section(key)
        if section is not None:
            values[key] = form_rules.empty_value(section)
    clean = form_rules.normalize(spec, values)
    carried = [
        s.key
        for s in spec.sections
        if s.key not in SIGN_KEYS and not form_rules.is_empty(s, clean[s.key])
    ]
    return clean, carried


# ── 선행연구 표·판정사유 (엔진 결과 그대로) ─────────────────
def prior_table(
    rows: Sequence[OverlapRow], weak_ids: Collection[str] = (), *, limit: int = 8
) -> list[dict[str, str]]:
    """엔진 결과 → 선행연구 표. 확인 필요·[유사함] 행 먼저, 그다음 접히지 않은 행, 엔진 순서대로
    `limit` 줄. 연구수행기관·활용현황은 엔진이 모르므로 빈칸(지어내지 않는다)."""
    flagged = [r for r in rows if r.blocking or r.similar]
    rest = [r for r in rows if r not in flagged and r.doc_id not in weak_ids]
    return [
        {"org": "", "content": f"{r.title} ({r.source_label})", "usage": ""}
        for r in [*flagged, *rest][:limit]
    ]


def overlap_reason(rows: Sequence[OverlapRow], status: str) -> str:
    """판정사유 칸 — 엔진이 센 건수와 확인이 필요한 과제 제목(앱 규칙 문장)."""
    if status != "checked":
        return ""
    if not rows:
        return "유사과제 검색에서 비슷한 과제를 찾지 못했습니다."
    flagged = [r for r in rows if r.blocking or r.similar][:3]
    titles = ", ".join(f"「{r.title}」" for r in flagged)
    return feas.overlap_summary(rows) + (f" — {titles}" if titles else "")


def overlap_reading(rows: Sequence[OverlapRow], status: str) -> str:
    """앱이 본 중복 여부(참고, 화면에만). 서식의 표시 칸은 제출자가 서명한다."""
    if status != "checked":
        return "유사과제 검색을 하지 못해 중복 여부를 보지 않았습니다."
    _, blocking, similar = feas.overlap_counts(rows)
    if not blocking and not similar:
        return "확인이 필요한 과제가 없습니다(참고: 중복되지 않음). 표시는 제출자가 서명합니다."
    return (
        f"확인이 필요한 과제 {blocking}건, 유사함으로 본 과제 {similar}건이 있습니다 — 일부중복·"
        "상당중복 여부는 제출자가 정해 서명합니다."
    )


# ── AI 글 검증 ─────────────────────────────────────────────
# 점수·판정 말투 — 계획서 초안·자가 점검 근거 문장에 두지 않는다
_VERDICT_TALK = re.compile(
    r"\d+\s*점|점수|배점|선정\s*(?:가능|대상|될|됨|된다|기준)|보류\s*(?:대상|될|됨|된다)|합격|불합격"
    r"|평가\s*(?:결과|등급)|우수\s*과제|적합\s*판정|부적합\s*판정"
)


@dataclass
class Grounds:
    """기댈 수 있는 것 — 항목 key(글이 있는 것)와 **항목별** 허용 글(수치 대조).

    수치는 그 문장이 근거로 가리킨 항목의 글에 있어야 한다(제안서 전체가 아니다). 앱이 쓴 칸
    (`NUMBER_EXCLUDED` — 유사과제 판정 문구 등)의 글은 근거로 가리킬 수는 있어도 수치 근거는
    아니다."""

    keys: frozenset[str]
    filled: frozenset[str]
    texts: dict[str, list[str]]
    # 입력에 있는 기관·부서 이름 — 지어낸 이름 검사(`invented_claims`)에서 허용한다
    terms: tuple[str, ...] = ()

    def allowed_for(self, keys: Iterable[str]) -> list[str]:
        return [t for k in keys for t in self.texts.get(k, [])]


# 수치 근거에서 빼는 칸 — 앱이 규칙으로 쓴 글(판정 기준·건수 문구)이 목표 수치로 옮겨지지 않게
NUMBER_EXCLUDED: frozenset[str] = frozenset({"overlap_review", *APP_KEYS})


def _texts(value: Any) -> list[str]:
    """값의 글들 — 앱이 넣은 "예상 성과(안): …" 줄은 근거가 아니라 뺀다(줄 단위)."""
    if isinstance(value, str):
        text = drop_planned(value)
        return [text] if text.strip() else []
    if isinstance(value, list | tuple):
        out: list[str] = []
        for v in value:
            out.extend(_texts(v))
        return out
    if isinstance(value, Mapping):
        out = []
        for v in value.values():
            out.extend(_texts(v))
        return out
    return []


def proposal_grounds(proposal_spec: FormSpec, proposal: Mapping[str, Any]) -> Grounds:
    keys = frozenset(proposal_spec.keys())
    filled = frozenset(k for k in keys if k not in pv.NON_BODY_KEYS and pv.filled(proposal, k))
    texts = {k: _texts(proposal.get(k)) for k in keys if k not in NUMBER_EXCLUDED}
    amount = pv.item_text(proposal, "budget_amount")
    if amount:  # 금액 칸은 천원 단위 숫자만 — 단위를 붙인 표기도 같은 값으로 본다
        texts["budget_amount"] = [*texts.get("budget_amount", []), f"{amount}천원"]
    terms = tuple(t for t in (pv.item_text(proposal, k) for k in PROPOSAL_TERM_KEYS) if t)
    return Grounds(keys, filled, texts, terms)


BUDGET_GROUND_KEYS: tuple[str, ...] = ("budget_total", "budget_year")
# 기관 이름으로 허용할 입력 칸 — 제안서의 제안부서, 계획서의 관계부서
PROPOSAL_TERM_KEYS: tuple[str, ...] = ("department",)
PLAN_TERM_KEYS: tuple[str, ...] = ("dept_proposer", "dept_cooperating", "dept_user")


def plan_grounds(
    plan_spec: FormSpec, plan: Mapping[str, Any], budget_lines: Iterable[str] = ()
) -> Grounds:
    keys = frozenset(plan_spec.keys())
    filled = frozenset(
        s.key
        for s in plan_spec.sections
        if s.key not in SIGN_KEYS
        and s.kind != "blank"
        and not form_rules.is_empty(s, plan.get(s.key, form_rules.empty_value(s)))
    )
    texts = {k: _texts(plan.get(k)) for k in keys if k not in NUMBER_EXCLUDED}
    lines = list(budget_lines)
    for k in BUDGET_GROUND_KEYS:  # 앱이 계산한 연구개발비 요약은 연구개발비 칸의 글로 본다
        texts[k] = [*texts.get(k, []), *lines]
    terms = tuple(t for k in PLAN_TERM_KEYS for t in _texts(plan.get(k)))
    return Grounds(keys, filled, texts, terms)


def _basis(value: Any) -> list[str] | None:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return list(value)
    return None


def checked_sentence(
    item: Any, grounds: Grounds, *, within: Collection[str] | None = None
) -> tuple[str, list[str]] | None:
    """AI 문장 하나 → (글, 근거 key) 또는 None(버림). `within` 을 주면 근거가 그 안(글이 있는
    것)에 하나는 있어야 한다."""
    if not isinstance(item, Mapping):
        return None
    text, basis = item.get("text"), _basis(item.get("basis"))
    if not isinstance(text, str) or basis is None:
        return None
    text = " ".join(clean_sentence(text).split())
    if not text or len(text) > 600 or has_internal_id(text):
        return None
    if feas.mentions_grade(text) or _VERDICT_TALK.search(text):
        return None
    if any(k not in grounds.keys for k in basis):
        return None
    keys = [k for k in dict.fromkeys(basis) if k in grounds.filled]
    if within is not None:
        keys = [k for k in keys if k in within]
    if not keys:
        return None
    allowed = grounds.allowed_for(keys)
    if unsupported_numbers(text, allowed):
        return None
    # 지어낸 출처·한글 수사·기관/회사·정책/법령 이름·실적형 표현 — 근거 항목 글에 없으면 버린다
    if invented(text, allowed, terms=grounds.terms) is not None:
        return None
    return text, keys


def quantitative(text: str) -> bool:
    """정량 수치가 든 글인가 — 연도("2027년")·차수("1차년도")만 있는 글은 아니다."""
    return any(kind not in ("ord", "year") for _, (kind, _v) in numbers(text or ""))


@dataclass
class Draft:
    """검증을 지난 AI 초안."""

    items: dict[str, list[str]] = field(default_factory=dict)
    yearly: list[dict[str, str]] = field(default_factory=list)
    hints: list[GoalHint] = field(default_factory=list)
    dropped: int = 0


def year_label(index: int) -> str:
    return f"{index + 1}차년도"


def empty_yearly(years: int) -> tuple[list[dict[str, str]], list[GoalHint]]:
    """AI 없이 — 연도 칸만 두고 목표는 빈칸 + 안내."""
    rows = [{"year": year_label(i)} for i in range(years)]
    return rows, [GoalHint(year=year_label(i), hint=GOAL_HINT) for i in range(years)]


def parse_draft(
    data: Any,
    *,
    grounds: Grounds,
    targets: Sequence[str],
    years: int,
    max_sentences: int = 6,
) -> Draft | None:
    """AI 응답 → Draft. 객체가 아니면 None(형식 오류). `targets` 밖의 항목은 읽지 않는다."""
    if not isinstance(data, Mapping):
        return None
    out = Draft()
    items = data.get("items")
    items = items if isinstance(items, Mapping) else {}
    for key in targets:
        raw = items.get(key)
        sentences = raw if isinstance(raw, list) else ([] if raw is None else [raw])
        kept: list[str] = []
        for s in sentences:
            found = checked_sentence(s, grounds)
            if found is None:
                out.dropped += 1
                continue
            if found[0] not in kept and len(kept) < max_sentences:
                kept.append(found[0])
        if kept:
            out.items[key] = kept
    raw_years = data.get("yearly_goals")
    raw_years = raw_years if isinstance(raw_years, list) else []
    for i in range(years):
        raw = raw_years[i] if i < len(raw_years) and isinstance(raw_years[i], Mapping) else {}
        row = {"year": year_label(i)}
        for col in ("content", "scope"):
            if raw.get(col) is None:
                continue
            found = checked_sentence(raw.get(col), grounds)
            if found is None:
                out.dropped += 1
            else:
                row[col] = found[0]
        goal = checked_sentence(raw.get("goal"), grounds) if raw.get("goal") is not None else None
        if raw.get("goal") is not None and goal is None:
            out.dropped += 1
        if goal is not None and quantitative(goal[0]):
            row["goal"] = goal[0]
        else:
            out.hints.append(
                GoalHint(year=year_label(i), draft=goal[0] if goal else "", hint=GOAL_HINT)
            )
        out.yearly.append(row)
    return out


def yearly_hints(rows: Sequence[Mapping[str, str]]) -> list[GoalHint]:
    """저장된 연도별 목표 표에서 — 목표 칸이 비었거나 정량 수치가 없는 행마다 안내."""
    out = []
    for i, row in enumerate(rows):
        goal = str(row.get("goal") or "")
        if not goal or not quantitative(goal):
            out.append(GoalHint(year=str(row.get("year") or year_label(i)), hint=GOAL_HINT))
    return out


# ── 연구개발비 칸 ───────────────────────────────────────────
@dataclass
class BudgetContext:
    """과제 날짜에서 정한 기본값 — 문서에 `budget_ctx` 로 둔다(공용 경로 저장 규칙이 다시 쓴다)."""

    project_months: int | None = None
    single_year: bool | None = None
    proposal_budget: str = ""
    rate_percent: int = 5
    max_rows: int = MAX_BUDGET_ROWS
    year_note: str = ""

    @classmethod
    def of(cls, raw: Any) -> BudgetContext:
        raw = raw if isinstance(raw, Mapping) else {}
        months = raw.get("project_months")
        single = raw.get("single_year")
        rate = raw.get("rate_percent")
        rows = raw.get("max_rows")
        return cls(
            project_months=months if isinstance(months, int) and months > 0 else None,
            single_year=single if isinstance(single, bool) else None,
            proposal_budget=str(raw.get("proposal_budget") or ""),
            rate_percent=rate if isinstance(rate, int) and 1 <= rate <= 100 else 5,
            max_rows=rows if isinstance(rows, int) and 0 < rows <= 200 else MAX_BUDGET_ROWS,
            year_note=str(raw.get("year_note") or ""),
        )

    def dump(self) -> dict[str, Any]:
        return {
            "project_months": self.project_months,
            "single_year": self.single_year,
            "proposal_budget": self.proposal_budget,
            "rate_percent": self.rate_percent,
            "max_rows": self.max_rows,
            "year_note": self.year_note,
        }


def compute_budget(inp: BudgetInput, ctx: BudgetContext) -> BudgetResult:
    return pb.compute(
        inp,
        project_months=ctx.project_months,
        project_single_year=ctx.single_year,
        proposal_budget=ctx.proposal_budget,
        rate_percent=ctx.rate_percent,
        year_note=ctx.year_note,
    )


def with_budget(
    spec: FormSpec, values: Mapping[str, Any], inp: BudgetInput, ctx: BudgetContext
) -> tuple[dict[str, Any], BudgetResult]:
    """서식 값의 연구개발비 칸을 입력에서 다시 계산한 값으로 바꾼다."""
    result = compute_budget(inp, ctx)
    merged = dict(values) | pb.form_values(inp, result)
    return form_rules.normalize(spec, merged), result


# ── 평가 기준 자가 점검 ──────────────────────────────────────
def _title(spec: FormSpec, key: str) -> str:
    s = spec.section(key)
    return s.title if s is not None else key


def parse_self_eval(
    data: Any, *, plan_spec: FormSpec, grounds: Grounds, max_advice: int = 3
) -> tuple[list[EvalRow], int] | None:
    """AI 응답 → (10개 항목, 버린 수). 객체가 아니면 None. 항목은 늘 10줄·서식 순서."""
    if not isinstance(data, Mapping):
        return None
    raw_items = data.get("items")
    raw_items = raw_items if isinstance(raw_items, Mapping) else {}
    rows: list[EvalRow] = []
    dropped = 0
    for key, _label, points, related in EVAL_ITEMS:
        row = empty_eval_row(plan_spec, grounds, key)
        if row.empty:
            rows.append(row)
            continue
        item = raw_items.get(key)
        if not isinstance(item, Mapping):
            rows.append(row)
            continue
        score = item.get("score")
        found = checked_sentence({**item, "text": item.get("reason")}, grounds, within=related)
        valid_score = (
            isinstance(score, int) and not isinstance(score, bool) and MIN_SCORE <= score <= points
        )
        if found is None or not valid_score:
            dropped += 1  # 근거 없는 점수·범위 밖 점수는 빈칸
        else:
            row = row.model_copy(
                update={
                    "score": score,
                    "reason": found[0],
                    "basis": found[1],
                    "basis_titles": [_title(plan_spec, k) for k in found[1]],
                }
            )
        advice = item.get("advice")
        advice = advice if isinstance(advice, list) else ([] if advice is None else [advice])
        kept: list[str] = []
        for a in advice:
            ok = checked_sentence(a, grounds, within=related)
            if ok is None:
                dropped += 1
            elif ok[0] not in kept and len(kept) < max_advice:
                kept.append(ok[0])
        rows.append(row.model_copy(update={"advice": kept}))
    return rows, dropped


def empty_eval_row(plan_spec: FormSpec, grounds: Grounds, key: str) -> EvalRow:
    """AI 없이 — 점수 빈칸. 그 항목을 볼 칸(`eval_fill_keys` — 연구기간처럼 빈칸 판정에 세지
    않는 칸은 빼고)이 모두 비었으면 `empty` + 규칙 권고."""
    _, label, points, related = next(i for i in EVAL_ITEMS if i[0] == key)
    counted = eval_fill_keys(key, related)  # 앱이 채운 연구기간만으로는 점수 대상이 아니다
    empty = not any(k in grounds.filled for k in counted)
    advice = []
    if empty:
        names = "·".join(_title(plan_spec, k) for k in counted)
        advice = [f"연구계획서의 {names} 칸이 비어 있어 점수를 내지 않았습니다 — 채워 주십시오."]
    return EvalRow(key=key, label=label, points=points, empty=empty, advice=advice)


def self_eval(rows: Sequence[EvalRow], **extra: Any) -> SelfEval:
    """참고 합계는 10개 항목 모두 점수가 있을 때만."""
    scores = [r.score for r in rows if r.score is not None]
    total = sum(scores) if len(scores) == len(EVAL_ITEMS) else None
    return SelfEval(rows=list(rows), reference_total=total, scored=len(scores), **extra)


def eval_form_values(
    spec: FormSpec, plan: Mapping[str, Any], result: SelfEval, budget: BudgetResult | None
) -> dict[str, Any]:
    """별지 제4호 칸 값 — 머리 칸은 연구계획서에서, 평가 줄은 '참고 n' 과 보완 권고(없으면 근거
    문장). 종합 판정 점수·판정·위원 서명·보안등급(blank)은 늘 빈칸."""
    values = form_rules.carry_over(spec, {"research_plan": dict(plan)})
    title = " ".join(str(plan.get("project_title") or "").split())
    if title:
        values["project_title"] = f"{title} {TITLE_SUFFIX}"
    total = budget.line("total") if budget is not None else None
    if total is not None and total.amount is not None:
        values["cost"] = f"{pb.fmt(total.amount)}천원"
    for dst, src in (("user_department", "dept_user"), ("proposer_department", "dept_proposer")):
        if spec.section(dst) is not None:
            values[dst] = str(plan.get(src) or "")
    by_key = {r.key: r for r in result.rows}
    values["evaluation"] = {
        key: {
            "score": f"참고 {by_key[key].score}" if by_key[key].score is not None else "",
            "opinion": " ".join(by_key[key].advice) or by_key[key].reason,
        }
        for key, *_ in EVAL_ITEMS
        if key in by_key
    }
    return form_rules.normalize(spec, values)


# ── 공용 문서 경로의 저장 규칙 ───────────────────────────────
PLAN_CREATE_REFUSED = "연구계획서는 과제 폴더의 [연구계획서로 이어 쓰기]로 만듭니다."
SELF_EVAL_CREATE_REFUSED = (
    "평가 기준 자가 점검은 연구계획서 화면의 [평가 기준으로 자가 점검]으로 만듭니다."
)
PLAN_VALUES_REFUSED = "연구계획서의 서식 칸 값을 확인해 주십시오."
BUDGET_REFUSED = "연구개발비 입력의 모양을 확인해 주십시오."


def plan_content(
    spec: FormSpec,
    current: Mapping[str, Any] | None,
    values: Mapping[str, Any],
    budget: Any,
    *,
    project_period: str | None = None,
) -> dict[str, Any]:
    """연구계획서 내용 다시 맞추기 — 화면 저장·공용 경로가 같이 쓴다.
    앱 칸(선행연구 표·판정사유)은 `current` 값 유지, 서명 칸은 빈칸, 연구개발비 칸은 입력에서
    다시 계산. 연도별 목표 안내도 저장된 표에서 다시 만든다.
    `project_period`(지금 과제 날짜의 `period_text`)를 주면, 연구기간 칸이 그 값과 다를 때
    "앱이 채운 칸" 표시(`plan.from_project`)를 지운다 — 사람이 고친 칸을 앱이 채운 칸으로 보이지
    않게."""
    current = current or {}
    ctx = BudgetContext.of(current.get("budget_ctx"))
    try:  # 행 수 상한은 계산 경로와 같은 값(문서를 만들 때 설정에서 옮긴 `budget_ctx.max_rows`)
        inp = pb.coerce_input(budget if isinstance(budget, Mapping) else {}, max_rows=ctx.max_rows)
    except (ValidationError, ValueError):
        raise GuardRejected(BUDGET_REFUSED) from None
    try:
        merged = form_rules.normalize(spec, dict(current.get("values") or {}) | dict(values))
    except form_rules.FormValueError:
        raise GuardRejected(PLAN_VALUES_REFUSED) from None
    now = current.get("values") if isinstance(current.get("values"), Mapping) else {}
    for key in APP_KEYS:
        if key in now:
            merged[key] = now[key]
    for key in SIGN_KEYS:
        section = spec.section(key)
        if section is not None:
            merged[key] = form_rules.empty_value(section)
    try:
        clean, result = with_budget(spec, merged, inp, ctx)
    except form_rules.FormValueError:
        raise GuardRejected(BUDGET_REFUSED) from None
    out = dict(current)
    out["values"] = clean
    out["budget"] = inp.model_dump(mode="json")
    out["budget_result"] = result.model_dump(mode="json")
    plan = dict(out.get("plan") or {})
    plan["goal_hints"] = [h.model_dump() for h in _merged_hints(plan, clean)]
    marked = plan.get("from_project")
    if project_period is not None and isinstance(marked, list) and PERIOD_KEY in marked:
        if str(clean.get(PERIOD_KEY) or "") != project_period or not project_period:
            plan["from_project"] = [k for k in marked if k != PERIOD_KEY]
    out["plan"] = plan
    return out


def _merged_hints(plan: Mapping[str, Any], values: Mapping[str, Any]) -> list[GoalHint]:
    """저장된 표의 안내 — AI 가 남긴 참고 초안(수치 없는 문장)은 같은 연도면 이어 둔다."""
    drafts = {
        str(h.get("year")): str(h.get("draft") or "")
        for h in plan.get("goal_hints") or []
        if isinstance(h, Mapping)
    }
    rows = values.get("yearly_goals") or []
    return [h.model_copy(update={"draft": drafts.get(h.year, "")}) for h in yearly_hints(rows)]


def guard_plan(
    spec: FormSpec,
    current: Mapping[str, Any] | None,
    incoming: Mapping[str, Any],
    *,
    project_period: str | None = None,
) -> dict[str, Any]:
    """공용 경로 — 만들기는 거절, 고치기는 화면과 같은 규칙(`plan_content`). 사람이 바꿀 수 있는
    것은 서식 칸 값(`values`)과 연구개발비 입력(`budget`)뿐 — 나머지(`plan`·`source`·`budget_ctx`·
    `budget_result`)는 지금 값(앱이 채운 칸 표시는 `project_period` 와 다르면 지운다)."""
    if current is None:
        raise GuardRejected(PLAN_CREATE_REFUSED)
    values = incoming.get("values")
    if values is not None and not isinstance(values, Mapping):
        raise GuardRejected(PLAN_VALUES_REFUSED)
    budget = incoming.get("budget", current.get("budget"))
    return plan_content(spec, current, values or {}, budget, project_period=project_period)


def guard_self_eval(
    spec: FormSpec, current: Mapping[str, Any] | None, incoming: Mapping[str, Any]
) -> dict[str, Any]:
    """공용 경로 — 만들기 거절. 머리 칸(과제명·연구기간 …)만 고칠 수 있고 평가 줄(참고 점수·의견)과
    화면 내용(`eval`)은 지금 값, 확정 칸(blank)은 빈칸."""
    if current is None:
        raise GuardRejected(SELF_EVAL_CREATE_REFUSED)
    values = incoming.get("values")
    if values is not None and not isinstance(values, Mapping):
        raise GuardRejected(PLAN_VALUES_REFUSED)
    now = dict(current.get("values") or {})
    merged = now | dict(values or {})
    if "evaluation" in now:
        merged["evaluation"] = now["evaluation"]
    try:
        clean = form_rules.normalize(spec, merged)
    except form_rules.FormValueError:
        raise GuardRejected(PLAN_VALUES_REFUSED) from None
    out = dict(current)
    out["values"] = clean
    return out
