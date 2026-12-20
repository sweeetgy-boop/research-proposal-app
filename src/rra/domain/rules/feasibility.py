"""타당성 검토서·제출 전 자가 점검 규칙 (ADR 0094) — 순수 함수.

- `required_checks`: 세칙 제13조② 필수 기재사항(연구방법·연구내용·연구의 필요성·활용계획·기대효과·
  필요한 예산)을 제안서 값에서 찾는다. 항목이 비었거나 양식 예시 글자뿐이면 누락.
- `overlap_rows`: 유사과제 엔진 결과(OverlapAlert) → 중복성 표. **행을 더하거나 빼거나 순서를 바꾸지
  않는다** — 새 판정을 만들지 않는다. [유사함] 여부는 `usecases/similar_rows` 가 정한 집합을 받는다.
- `parse_ai`: AI 응답(JSON) → 의견·4개 기준 참고 판단·참고 등급. 근거 항목 key 가 제안서에 없거나
  비었으면, 중복성 행 번호가 표에 없으면, 지어낸 수치(`numbers.unsupported_numbers`)가 있으면 그
  문장을 버린다. 예산이 없으면 연구개발비 의견은 모두 버린다.
- `criteria_table`: 제14조① 4개 기준 표 — AI 판단이 없어도 늘 4줄, 정해진 순서.
- `form_values`: 별지 제2호서식(standard_annex02) 칸 값. 과제개요·제안내용은 제안서에서 옮기고,
  선행연구(중복성검토)는 엔진 결과로 쓰고, 연구필요성·연구개발비는 AI 의견. **등급(blank)·사유·
  기타의견은 비워 둔다**(확정은 검토자 — 참고 등급은 화면에만).
- `self_check_view`: 자가 점검 보기 = 같은 내용에서 등급·사유를 뺀 것(어떤 입력에서도 그 칸이 없다).
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from rra.domain.models.feasibility import (
    AI_VERDICTS,
    CRITERIA,
    GRADES,
    REQUIRED_STATUS_LABELS,
    VERDICT_LABELS,
    CriterionRow,
    FeasibilityReview,
    Opinion,
    OverlapRow,
    RequiredCheck,
    ReviewBody,
    SelfCheck,
)
from rra.domain.models.form import FormSpec
from rra.domain.models.gap import OverlapAlert
from rra.domain.rules import forms as form_rules
from rra.domain.rules import proposal_values as pv
from rra.domain.rules.doc_refs import doc_ref, has_internal_id
from rra.domain.rules.llm_output import clean_sentence
from rra.domain.rules.numbers import unsupported_numbers
from rra.domain.rules.project_docs import GuardRejected

# ── 제13조② 필수 기재사항 ─────────────────────────────────
# (key, 화면 이름, 그 사항을 적는 제안서 항목 key, all = 모두 있어야 기재됨 / any = 하나라도)
REQUIRED_ITEMS: tuple[tuple[str, str, tuple[str, ...], str], ...] = (
    ("method", "연구방법", ("method",), "any"),
    ("content", "연구내용", ("method",), "any"),
    ("necessity", "연구의 필요성", ("policy_importance", "tech_importance"), "any"),
    ("utilization", "활용계획", ("utilization_methods", "utilization"), "any"),
    (
        "effects",
        "기대효과",
        ("expected_management", "expected_technology", "expected_standing"),
        "all",
    ),
    ("budget", "필요한 예산", ("budget_amount",), "any"),
)


def _title(spec: FormSpec | None, key: str) -> str:
    section = spec.section(key) if spec is not None else None
    return section.title if section is not None else key


def required_checks(spec: FormSpec, values: Mapping[str, Any]) -> list[RequiredCheck]:
    """제13조② 여섯 사항 — 늘 6줄, 정해진 순서. `empty` 는 누락·일부 빈칸일 때의 빈 항목."""
    out: list[RequiredCheck] = []
    for key, label, items, mode in REQUIRED_ITEMS:
        present = [k for k in items if pv.filled(values, k)]
        empty = [k for k in items if k not in present]
        if not present:
            status = "missing"
        elif mode == "all" and empty:
            status = "partial"
        else:
            status, empty = "filled", []
        out.append(
            RequiredCheck(
                key=key,  # type: ignore[arg-type]
                label=label,
                status=status,  # type: ignore[arg-type]
                status_label=REQUIRED_STATUS_LABELS[status],
                items=list(items),
                empty=empty,
                empty_titles=[_title(spec, k) for k in empty],
            )
        )
    return out


def missing_required(checks: Iterable[RequiredCheck]) -> list[RequiredCheck]:
    """누락·일부 빈칸인 사항만 (순서 유지)."""
    return [c for c in checks if c.status != "filled"]


def required_advice(checks: Iterable[RequiredCheck]) -> list[Opinion]:
    """누락 사항마다 보완 권고 한 줄 (규칙 문장 — AI 아님)."""
    out: list[Opinion] = []
    for c in missing_required(checks):
        where = "·".join(c.empty_titles)
        state = "비어 있습니다" if c.status == "missing" else "일부 비어 있습니다"
        out.append(
            Opinion(
                text=f"'{c.label}' 기재가 {state} — {where} 항목을 채워 주십시오.", basis=c.empty
            )
        )
    return out


# ── 중복성 표 (유사과제 엔진 결과 그대로) ──────────────────
JUDGMENT_LABELS = {"same": "같음", "partial": "일부 겹침", "different": "다름"}


def overlap_rows(alerts: Sequence[OverlapAlert], similar_ids: Collection[str]) -> list[OverlapRow]:
    """엔진 결과 → 중복성 표. 행 수·순서는 입력 그대로(더하지도 빼지도 않는다)."""
    rows: list[OverlapRow] = []
    for a in alerts:
        ref = doc_ref(a.doc_id, a.title)
        rows.append(
            OverlapRow(
                doc_id=a.doc_id,
                title=ref["title"],
                source=ref["source"],
                source_label=ref["source_label"],
                url=None,
                tier=str(a.tier),
                similarity=float(a.similarity),
                rerank_score=a.rerank_score,
                blocking=bool(a.blocking),
                judgment=a.judgment,
                judgment_label=JUDGMENT_LABELS.get(a.judgment or "", ""),
                similar=a.doc_id in similar_ids,
                status=a.status,
                keywords=list(a.keywords),
            )
        )
    return rows


def overlap_counts(rows: Sequence[OverlapRow]) -> tuple[int, int, int]:
    """(전체 행, 확인 필요 행, [유사함] 행) — 한 행이 둘 다일 수 있다(각각 센다). 선행연구 칸 글과
    '중복 여부' 기준이 이 함수 하나로 센다."""
    return len(rows), sum(1 for r in rows if r.blocking), sum(1 for r in rows if r.similar)


def overlap_summary(rows: Sequence[OverlapRow]) -> str:
    total, blocking, similar = overlap_counts(rows)
    return (
        f"유사과제 검색 결과 {total}건 가운데 확인이 필요한 과제 {blocking}건, "
        f"유사함으로 본 과제 {similar}건"
    )


def overlap_lines(rows: Sequence[OverlapRow], *, limit: int = 8) -> list[str]:
    """선행연구(중복성검토) 칸의 글 — 엔진 결과를 옮긴 규칙 문장(건수는 앱이 센 것)."""
    if not rows:
        return ["유사과제 검색에서 비슷한 과제를 찾지 못했습니다."]
    lines = [overlap_summary(rows)]
    for r in [r for r in rows if r.blocking or r.similar][:limit]:
        note = r.judgment_label or ("확인 필요" if r.blocking else "유사함")
        lines.append(f"「{r.title}」({r.source_label}) — {note}")
    return lines


# ── AI 응답 검증 ──────────────────────────────────────────
_ROW_REF = re.compile(r"\bS(\d{1,2})\b")
_BRACKET_REF = re.compile(r"\[\s*S\d{1,2}(?:\s*,\s*S\d{1,2})*\s*\]")


def row_ref(index: int) -> str:
    """AI 에 보이는 중복성 행 번호 (S1, S2 …) — 내부 문서 번호를 보내지 않는다."""
    return f"S{index + 1}"


@dataclass
class Grounds:
    """의견이 기댈 수 있는 것 — 제안서 항목(빈 항목 제외)·중복성 행·허용 글(수치 대조)."""

    keys: frozenset[str]  # 제안서 서식의 모든 항목 key
    filled: frozenset[str]  # 그 가운데 글이 있는 것
    rows: dict[str, str]  # "S1" → doc_id
    allowed: list[str]  # 지어낸 수치 검사의 허용 글
    # 등급 표현이 제안서 본문에 있으면 남길 수 있는가 — 자가 점검은 False(판정 말투는 무조건 버린다)
    grade_from_body: bool = True

    @classmethod
    def of(cls, spec: FormSpec, proposal: Mapping[str, Any], rows: Sequence[OverlapRow]) -> Grounds:
        keys = frozenset(spec.keys())
        # 제목·제안부서·개인정보 칸은 근거가 아니다(본문이 아니다) — 그것만 가리키는 의견은 버린다
        filled = frozenset(k for k in keys if k not in pv.NON_BODY_KEYS and pv.filled(proposal, k))
        allowed = pv.all_texts(proposal) + [r.title for r in rows]
        amount = pv.item_text(proposal, "budget_amount")
        if amount:  # 금액 칸은 천원 단위 숫자만 — 단위를 붙인 표기도 같은 값으로 본다
            allowed.append(f"{amount}천원")
        return cls(keys, filled, {row_ref(i): r.doc_id for i, r in enumerate(rows)}, allowed)


@dataclass
class AiReview:
    """검증을 지난 AI 의견. `dropped` = 버린 문장 수."""

    necessity: list[Opinion] = field(default_factory=list)
    rd_cost: list[Opinion] = field(default_factory=list)
    advice: list[Opinion] = field(default_factory=list)
    criteria: dict[str, CriterionRow] = field(default_factory=dict)
    grade: str | None = None
    grade_reason: str = ""
    grade_basis: list[str] = field(default_factory=list)
    dropped: int = 0


def _str_list(value: Any) -> list[str] | None:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return list(value)
    return None


# 검토 등급 **판정 말투**만 거른다 (등급은 참고 등급 카드에만 둔다) — "B등급 수준", "A등급에 해당",
# "C등급으로 판단", "B등급을 부여", "등급은 A", "참고 등급", "검토결과 등급". 시설물 안전등급·선로
# 등급·노선 나열("C등급 이하 교량", "선로 등급 A 구간", "A, B, C 노선", "KTX-A 등급")은 판정이
# 아니다.
_GRADE_LETTER = r"(?<![A-Za-z0-9\-])[ABC]"
_GRADE_TALK = re.compile(
    _GRADE_LETTER + r"\s*등급\s*(?:"
    r"수준|정도|에\s*해당|해당|에\s*가깝|에\s*가까"
    r"|이\s*(?:적절|타당|적당|맞)|가\s*(?:적절|타당|적당|맞)"
    r"|으로\s*(?:판단|평가|분류|보|봄|볼|제안|검토)|로\s*(?:판단|평가|분류|보|봄|볼|제안|검토)"
    r"|을\s*(?:받|부여|주|매기|제안)|를\s*(?:받|부여|주|매기|제안)|부여|판정"
    r"|(?:이|입)(?:다|니다|며|고)?\s*[.。]?\s*$|임\s*[.。]?\s*$)"
    r"|등급\s*(?:은|는|을|를|이|가|으로|로|[:：])\s*[ABC](?![A-Za-z0-9\-])"
    r"|참고\s*등급|검토\s*결과\s*등급|검토\s*등급"
    r"|등급\s*(?:의\s*)?제안|평가\s*등급\s*(?:은|는|이|가|[:：])?\s*[ABC](?![A-Za-z0-9\-])"
    r"|" + _GRADE_LETTER + r"\s*급\s*(?:의\s*)?(?:제안|과제)"
)
# 이 제안 자체를 가리키는 말 — 같은 문장에 있으면 본문에 같은 등급 표현이 있어도 판정으로 본다
_SELF_REFERENCE = re.compile(r"제안|본\s*과제|이\s*과제|본\s*연구|이\s*연구")
_SPACES = re.compile(r"\s+")


def mentions_grade(text: str, allowed: Iterable[str] = ()) -> bool:
    """검토 등급(A·B·C)을 판정하는 문장인가 — 등급 사유 밖의 모든 글 칸에서 이런 문장은 버린다.
    그 등급 표현이 제안서 본문(allowed)에 이미 있으면 제안서의 말을 옮긴 것으로 보고 거르지
    않는다 — 단 같은 문장에 이 제안을 가리키는 말("제안"·"본 과제"·"이 과제")이 있으면 판정이다.
    자가 점검은 allowed 를 주지 않는다."""
    found = [m.group(0) for m in _GRADE_TALK.finditer(text or "")]
    if not found:
        return False
    if _SELF_REFERENCE.search(text or ""):  # 이 제안을 등급 매기는 문장 — 본문 허용 없음
        return True
    pool = [_SPACES.sub("", t) for t in allowed if t]
    return not all(any(_SPACES.sub("", f) in p for p in pool) for f in found)


def opinion(item: Any, grounds: Grounds, *, allow_grade: bool = False) -> Opinion | None:
    """AI 의견 한 개 검증 → Opinion 또는 None(버림).

    버리는 경우: 모양이 틀림 / 글이 빔 / 근거 항목 key 가 서식에 없음(하나라도) / 중복성 행 번호가
    표에 없음(하나라도) / 기댈 근거(글이 있는 본문 항목 또는 표의 행)가 하나도 없음 —
    제목·제안부서만은 근거가 아니다 / 지어낸 수치 / 내부 번호가 섞임 / 등급을 가리킴
    (allow_grade=False — 등급 사유만 True)."""
    if not isinstance(item, Mapping):
        return None
    text = item.get("text")
    basis, refs = _str_list(item.get("basis")), _str_list(item.get("rows"))
    if not isinstance(text, str) or basis is None or refs is None:
        return None
    text = clean_sentence(_BRACKET_REF.sub("", text))
    text = " ".join(text.split())
    if not text or len(text) > 600 or has_internal_id(text) or _ROW_REF.search(text):
        return None
    body = grounds.allowed if grounds.grade_from_body else ()
    if not allow_grade and mentions_grade(text, body):
        return None
    if any(k not in grounds.keys for k in basis) or any(r not in grounds.rows for r in refs):
        return None
    keys = [k for k in dict.fromkeys(basis) if k in grounds.filled]
    rows = [grounds.rows[r] for r in dict.fromkeys(refs)]
    if not keys and not rows:
        return None
    if unsupported_numbers(text, grounds.allowed):
        return None
    return Opinion(text=text, basis=keys, rows=rows)


def _opinions(raw: Any, grounds: Grounds, limit: int) -> tuple[list[Opinion], int]:
    items = raw if isinstance(raw, list) else ([] if raw is None else [raw])
    kept: list[Opinion] = []
    dropped = 0
    for item in items:
        found = opinion(item, grounds)
        if found is None or any(o.text == found.text for o in kept):
            dropped += found is None
            continue
        if len(kept) < limit:
            kept.append(found)
    return kept, dropped


def parse_ai(
    data: Any,
    *,
    spec: FormSpec,
    proposal: Mapping[str, Any],
    rows: Sequence[OverlapRow],
    max_opinions: int = 6,
    want_grade: bool = True,
) -> AiReview | None:
    """AI 응답 객체 → AiReview. 객체가 아니면 None(형식 오류).

    - '중복 여부'(2호) 기준은 AI 가 쓴 것을 받지 않는다 — 엔진 결과로만 정한다(`overlap_criterion`).
    - 판단 값은 AI 참고 판단 값(met·partly·not_met·unknown)만, 그 밖은 판단 보류.
    - want_grade=False(자가 점검)면 등급 칸을 읽지도 않는다."""
    if not isinstance(data, Mapping):
        return None
    grounds = Grounds.of(spec, proposal, rows)
    grounds.grade_from_body = want_grade
    out = AiReview()
    out.necessity, n1 = _opinions(data.get("necessity"), grounds, max_opinions)
    out.rd_cost, n2 = _opinions(data.get("rd_cost"), grounds, max_opinions)
    out.advice, n3 = _opinions(data.get("advice"), grounds, max_opinions)
    out.dropped = n1 + n2 + n3
    if not has_budget(proposal):  # 예산을 모르면 연구개발비 의견을 두지 않는다
        out.dropped += len(out.rd_cost)
        out.rd_cost = []
    raw_criteria = data.get("criteria")
    if isinstance(raw_criteria, Mapping):
        for key, label in CRITERIA:
            item = raw_criteria.get(key)
            if key == OVERLAP_KEY or not isinstance(item, Mapping):
                continue
            verdict = item.get("verdict")
            found = opinion({**item, "text": item.get("reason")}, grounds)
            if found is None:
                out.dropped += 1
                continue
            v = verdict if verdict in AI_VERDICTS else "unknown"
            out.criteria[key] = CriterionRow(
                key=key,  # type: ignore[arg-type]
                label=label,
                verdict=v,
                verdict_label=VERDICT_LABELS[v],
                reason=found.text,
                basis=found.basis,
                rows=found.rows,
            )
    grade = data.get("grade") if want_grade else None
    if isinstance(grade, Mapping):
        value = str(grade.get("value") or "").strip().upper()
        found = opinion({**grade, "text": grade.get("reason")}, grounds, allow_grade=True)
        if value in GRADES and found is not None:
            out.grade, out.grade_reason, out.grade_basis = value, found.text, found.basis
        elif value in GRADES:
            out.dropped += 1
    return out


def has_budget(proposal: Mapping[str, Any]) -> bool:
    return pv.filled(proposal, "budget_amount")


# ── '중복 여부' 기준 (엔진 결과로만) ─────────────────────────
OVERLAP_KEY = "overlap"


def overlap_criterion(rows: Sequence[OverlapRow], status: str) -> CriterionRow:
    """제14조① 2호 — 유사과제 엔진 결과로만 정한다(AI 판단을 쓰지 않는다). 확인 필요(차단) 행이
    있으면 '확인 필요', [유사함] 행만 있으면 '일부 겹침', 둘 다 없으면 '확인된 유사 과제 없음'.
    검색을 못 했으면 판단 보류. 근거는 표의 행."""
    label = dict(CRITERIA)[OVERLAP_KEY]
    if status != "checked":
        return CriterionRow(
            key=OVERLAP_KEY,  # type: ignore[arg-type]
            label=label,
            reason="유사과제 검색을 하지 못해 판단하지 않았습니다.",
        )
    _, blocking, similar = overlap_counts(rows)
    if blocking:
        verdict = "needs_check"
    elif similar:
        verdict = "partial_overlap"
    else:
        verdict = "no_overlap"
    reason = overlap_summary(rows)
    return CriterionRow(
        key=OVERLAP_KEY,  # type: ignore[arg-type]
        label=label,
        verdict=verdict,  # type: ignore[arg-type]
        verdict_label=VERDICT_LABELS[verdict],
        reason=reason,
        rows=[r.doc_id for r in rows if r.blocking or r.similar],
    )


# ── 다시 검토할 때 사람이 고친 칸 남기기 ────────────────────
def keep_human_edits(
    spec: FormSpec,
    *,
    generated: Mapping[str, Any] | None,
    current: Mapping[str, Any],
    fresh: Mapping[str, Any],
) -> dict[str, Any]:
    """새로 만든 칸 값(fresh)에 사람이 고친 칸(current 가 지난번 앱 값 generated 와 다른 칸)을
    덮는다.
    generated 가 없으면(옛 문서) 앱이 채우지 않는 칸(검토자·검토일·연락처·사유·기타의견)에 적힌 값만
    남긴다. 확정 칸(blank)은 늘 빈칸."""
    out = dict(fresh)
    for section in spec.sections:
        if section.kind == "blank" or section.key not in current:
            continue
        mine = current.get(section.key)
        if generated is None:
            if section.key in HUMAN_KEYS and not form_rules.is_empty(section, mine):
                out[section.key] = mine
            continue
        if mine != generated.get(section.key, form_rules.empty_value(section)):
            out[section.key] = mine
    return form_rules.normalize(spec, out)


# ── 4개 기준 표 ───────────────────────────────────────────
def criteria_table(
    found: Mapping[str, CriterionRow] | None, proposal_spec: FormSpec | None = None
) -> list[CriterionRow]:
    """제14조① 4개 기준 — 늘 4줄, 1~4호 순서. AI 판단이 없는 기준은 '판단 보류' + 빈 근거."""
    found = found or {}
    out: list[CriterionRow] = []
    for key, label in CRITERIA:
        row = found.get(key) or CriterionRow(key=key, label=label)  # type: ignore[arg-type]
        out.append(
            row.model_copy(
                update={
                    "label": label,
                    "verdict_label": VERDICT_LABELS[row.verdict],
                    "basis_titles": [_title(proposal_spec, k) for k in row.basis],
                }
            )
        )
    return out


# ── 서식 칸 값 ────────────────────────────────────────────
# 앱이 채우지 않는 칸 — 검토자가 적는다
HUMAN_KEYS: tuple[str, ...] = (
    "reviewer",
    "reviewed_on",
    "contact",
    "result_reason",
    "other_opinion",
)


def review_background(proposal: Mapping[str, Any]) -> list[str]:
    """검토배경 — 제안부서·과제명으로 만든 규칙 문장(근거 조항: 수행기준 제11조)."""
    title = pv.item_text(proposal, "title")
    dept = pv.item_text(proposal, "department")
    if not title:
        return []
    who = f"{dept}에서 제안한" if dept else "제안된"
    return [f"{who} 「{title}」 과제의 연구과제 타당성 검토 (수행기준 제11조)"]


def rd_cost_lines(proposal: Mapping[str, Any], opinions: Sequence[Opinion]) -> list[str]:
    """연구개발비 소요 검토 칸 — 제안서의 소요예산(추정액) 한 줄 + AI 의견. 예산이 없으면 빈칸."""
    if not has_budget(proposal):
        return []
    account = pv.item_text(proposal, "budget_account")
    amount = pv.item_text(proposal, "budget_amount")
    head = f"제안서 소요예산(추정액): {account + ' ' if account else ''}{amount}천원"
    return [head, *(o.text for o in opinions)]


def form_values(
    spec: FormSpec,
    proposal: Mapping[str, Any],
    *,
    rows: Sequence[OverlapRow],
    overlap_checked: bool,
    necessity: Sequence[Opinion] = (),
    rd_cost: Sequence[Opinion] = (),
) -> dict[str, Any]:
    """별지 제2호서식 칸 값 {모든 항목 key: 맞춘 값}. 등급·사유·기타의견·검토자·검토일·연락처는
    빈칸."""
    values = form_rules.carry_over(spec, {"proposal": dict(proposal)})
    values["review_background"] = review_background(proposal)
    values["prior_research"] = overlap_lines(rows) if overlap_checked else []
    values["necessity"] = [o.text for o in necessity]
    values["rd_cost"] = rd_cost_lines(proposal, rd_cost)
    for key in HUMAN_KEYS:
        if spec.section(key) is not None:
            values[key] = form_rules.empty_value(spec.section(key))  # type: ignore[arg-type]
    return form_rules.normalize(spec, {k: v for k, v in values.items() if spec.section(k)})


# ── 자가 점검 보기 ─────────────────────────────────────────
_BODY_FIELDS = frozenset(ReviewBody.model_fields)


def self_check_view(review: FeasibilityReview | ReviewBody | Mapping[str, Any]) -> SelfCheck:
    """같은 내용에서 등급·사유를 뺀 자가 점검. 입력에 등급 칸이 있어도(어떤 모양이든) 나가지
    않는다 — 자가 점검 모델에는 그 칸이 없고, 여기서 검토서 공통 칸만 골라 옮긴다. 글 칸에서 등급을
    가리키는 문장(`mentions_grade`)도 버린다(의견은 빼고, 기준의 근거 문장은 비우고 판단 보류)."""
    if isinstance(review, ReviewBody):
        data = review.model_dump(include=_BODY_FIELDS)
    else:
        data = {k: v for k, v in dict(review).items() if k in _BODY_FIELDS}
    view = SelfCheck.model_validate(data)

    def graded(text: str) -> bool:  # 자가 점검은 본문 허용 없이 — 판정 말투는 무조건 버린다
        return mentions_grade(text)

    unknown = VERDICT_LABELS["unknown"]
    criteria = [
        c.model_copy(update={"reason": "", "verdict": "unknown", "verdict_label": unknown})
        if graded(c.reason)
        else c
        for c in view.criteria
    ]
    return view.model_copy(
        update={
            "criteria": criteria,
            "necessity": [o for o in view.necessity if not graded(o.text)],
            "rd_cost": [o for o in view.rd_cost if not graded(o.text)],
            "advice": [o for o in view.advice if not graded(o.text)],
            "notices": [n for n in view.notices if not graded(n)],
        }
    )


# ── 공용 문서 경로의 저장 규칙 (ctx.add_doc_guard, 메인 #227) ────────
REVIEW_CREATE_REFUSED = "타당성 검토서는 [제안서 검토] 화면에서 만듭니다."
SELF_CHECK_CREATE_REFUSED = "제출 전 자가 점검은 과제 폴더의 [제출 전 자가 점검]으로 만듭니다."
SELF_CHECK_GRADE_REFUSED = "제출 전 자가 점검에는 등급을 넣을 수 없습니다."
SELF_CHECK_READ_ONLY = "제출 전 자가 점검은 고칠 수 없습니다. 다시 점검해 주십시오."
REVIEW_VALUES_REFUSED = "타당성 검토서의 서식 칸 값을 확인해 주십시오."
GRADE_KEYS: frozenset[str] = frozenset({"suggested_grade", "grade_reason", "grade_basis", "grade"})


def _keys_deep(value: Any) -> set[str]:
    if isinstance(value, Mapping):
        return {str(k) for k in value} | {k for v in value.values() for k in _keys_deep(v)}
    if isinstance(value, list | tuple):
        return {k for v in value for k in _keys_deep(v)}
    return set()


def guard_review(
    spec: FormSpec, current: Mapping[str, Any] | None, incoming: Mapping[str, Any]
) -> dict[str, Any]:
    """공용 경로로 검토서 내용을 저장할 때 — 만들기는 거절, 고치기는 화면과 같은 규칙: 사람이 바꿀
    수 있는 것은 서식 칸 값(`values`)뿐이고 `normalize`(확정 칸 blank 는 빈칸)를 거친다. 참고 등급·
    4개 기준 표·중복성 표·`generated`·`upload`·`source` 같은 앱이 정한 칸은 지금 문서의 값을 그대로
    둔다."""
    if current is None:
        raise GuardRejected(REVIEW_CREATE_REFUSED)
    out = dict(current)
    values = incoming.get("values")
    if values is None:
        return out
    if not isinstance(values, Mapping):
        raise GuardRejected(REVIEW_VALUES_REFUSED)
    merged = dict(current.get("values") or {}) | dict(values)
    try:
        out["values"] = form_rules.normalize(spec, merged)
    except form_rules.FormValueError:
        raise GuardRejected(REVIEW_VALUES_REFUSED) from None
    return out


def guard_self_check(
    current: Mapping[str, Any] | None, incoming: Mapping[str, Any]
) -> dict[str, Any]:
    """공용 경로로 자가 점검 내용을 저장할 때 — 만들기 거절, 등급 키가 어디든 있으면 거절, 그 밖의
    변경은 받지 않는다(화면이 고치는 칸이 없다). 바뀐 것이 없으면 지금 내용 그대로."""
    if current is None:
        raise GuardRejected(SELF_CHECK_CREATE_REFUSED)
    if GRADE_KEYS & _keys_deep(incoming):
        raise GuardRejected(SELF_CHECK_GRADE_REFUSED)
    if dict(incoming) != dict(current):
        raise GuardRejected(SELF_CHECK_READ_ONLY)
    return dict(current)
