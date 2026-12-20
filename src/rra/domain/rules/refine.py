"""문서 다듬기 규칙 (ADR 0099) — 순수 함수.

- `lenient_spec`: 올린 파일을 읽을 때 쓰는 서식 — 하나만 고르는 선택 칸도 여러 개를 받아
  둔다(둘 이상 표시한 것을 **형식 문제로 보이려고**). 직접 고칠 때는 원래 서식 규칙(하나만).
- `check`: AI 없이 항목마다 문제를 찾는다(판정이 아니라 표시).
  ① 빠진 항목 — 세칙 제13조② 필수 기재사항(B1 규칙 `feasibility.required_checks` 그대로)과
  서식 필수 항목(`forms.missing_required`), 파일에서 제목을 찾지 못한 항목.
  ② 근거 부족 — 수치(비율·금액·건수 등)·정책·계획 이름(`grounding.named_references`)이 있는데
  출처·근거 표현이 없는 문장은 "확인 필요"로 표시. 정책적 중요도 칸에 정책 근거가 없을 때.
  ③ 형식 문제 — 문장 규칙(`style` — 개조식 끝맺음·긴 문장), 기호(마크다운 기호·한자·가나),
  같은 문장 되풀이, 서식 글자 수(`rules.yaml max_chars`·`slots.yaml line_limits`), 선택 칸이
  비었거나 둘 이상.
- `draft_targets`·`parse_draft`: AI 보완 초안 — 문제가 있고 원문 글이 있는 여러 문장 칸만.
  원문에 없는 수치(`numbers`)·정책 이름(`grounding`)·기관 이름·실적 낱말·출처 표현이 든 문장은
  **버린다**(허용 글 = 올린 원문 전체). 빠진 항목은 AI 가 채우지 않는다 — 규칙 안내만.
- `apply_decisions`·`build_final`: 받아들인 항목만 초안, 원문 유지·결정 없음은 원문, 직접 고침은
  그 글.
- `guard`: 공용 문서 경로(`POST …/docs`·`PUT /v1/docs/{id}`)의 저장 규칙 — 만들기 거절,
  고치기는 화면의 결정과 같은 규칙(원문·점검·초안 칸은 지금 값 그대로).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from rra.domain.models.form import FormSection, FormSpec
from rra.domain.models.refine import (
    PROBLEM_LABELS,
    CheckReport,
    Decision,
    DraftOutcome,
    ItemCheck,
    ItemDraft,
    Problem,
    RefineContent,
    RequiredItem,
)
from rra.domain.rules import feasibility as feas_rules
from rra.domain.rules import forms as form_rules
from rra.domain.rules import grounding, style
from rra.domain.rules import numbers as num_rules
from rra.domain.rules import proposal_values as pv
from rra.domain.rules.doc_refs import has_internal_id
from rra.domain.rules.foreign_script import foreign_script_chars
from rra.domain.rules.llm_output import clean_sentence
from rra.domain.rules.project_docs import GuardRejected

FORM_ID = "bylaw_annex02"
KIND = "refined_proposal"
EXCERPT_CHARS = 40
MAX_DRAFT_SENTENCE_CHARS = 400

# ── 항목 ──────────────────────────────────────────────────
# 비교·점검하지 않는 칸 — 개인정보·날인·제안일자(읽지도 않고, 내려받는 파일에서도 빈칸)
SKIPPED: frozenset[str] = pv.PERSONAL_KEYS


def lenient_spec(spec: FormSpec) -> FormSpec:
    """하나만 고르는 선택 칸도 여러 개를 받는 서식 사본 (읽기·원문 저장용)."""
    sections = tuple(
        s.model_copy(update={"multiple": True}) if s.kind == "choice" and not s.multiple else s
        for s in spec.sections
    )
    return spec.model_copy(update={"sections": sections})


def items(spec: FormSpec) -> list[FormSection]:
    """비교 화면에 보이는 항목 — 개인정보·날인·제안일자를 뺀 서식 순서."""
    return [s for s in spec.sections if s.kind != "blank" and s.key not in SKIPPED]


def lines_of(value: Any) -> list[str]:
    """항목 값 → 문장(줄) 목록. 글 칸은 한 문장."""
    if isinstance(value, str):
        text = " ".join(value.split())
        return [text] if text and not pv.is_blank_text(text) else []
    if isinstance(value, list | tuple):
        out = [" ".join(str(v).split()) for v in value if isinstance(v, str)]
        return [t for t in out if t and not pv.is_blank_text(t)]
    return []


def _excerpt(text: str) -> str:
    return text if len(text) <= EXCERPT_CHARS else text[: EXCERPT_CHARS - 1] + "…"


def _problem(kind: str, text: str, sentence: int | None = None, line: str = "") -> Problem:
    return Problem(
        kind=kind,  # type: ignore[arg-type]
        kind_label=PROBLEM_LABELS[kind],
        text=text,
        sentence=sentence,
        excerpt=_excerpt(line) if line else "",
    )


# ── 무엇을 써야 하는가 (빠진 항목 안내 — 규칙 문장, 앱이 내용을 채우지 않는다) ─────
GUIDES: dict[str, str] = {
    "title": "연구할 내용을 한 줄로 나타내는 과제명",
    "budget_account": "소요예산의 예산과목",
    "budget_amount": "추정 소요예산(천원 단위 숫자). 모르면 비워 두고 예산 담당과 확인",
    "task_type": "기초연구·응용연구·개발연구 가운데 하나",
    "policy_importance": "이 연구와 관련된 정부·공사 정책이나 계획의 이름과 그 내용",
    "tech_importance": "현장의 기술적 문제와 이 연구가 기술적으로 필요한 이유",
    "strategy_alignment": "공사 경영전략과 이 연구가 이어지는 점",
    "strategy_direction": "공사 전략체계의 전략방향 이름",
    "strategy_task": "공사 전략체계의 전략과제 이름",
    "objective": "연구로 이루려는 목표",
    "method": "연구를 어떤 순서와 방법으로 진행하는지, 주요 연구 내용",
    "expected_management": "경영혁신 측면에서 기대되는 효과",
    "expected_technology": "기술혁신 측면에서 기대되는 효과",
    "expected_standing": "대외위상 측면에서 기대되는 효과",
    "utilization_methods": "연구결과를 활용하는 방법(해당 항목에 표시)",
    "utilization": "연구결과를 실제 업무에 적용하는 계획",
    "overlap_review": "유사과제 검토 결과 등 특이사항",
    "department": "제안부서 이름",
}
GUIDE_MISSING = "이 항목에 들어갈 내용: {what}. 앱은 이 칸을 채우지 않습니다 — 직접 적어 주십시오."
GUIDE_GROUNDS = (
    "근거를 덧붙여 주십시오 — 표시한 문장의 수치·이름이 어디서 왔는지(자료 이름·발표 기관·연도)를 "
    "적어 주십시오. AI 초안은 표현만 다듬고 근거를 만들지 않습니다."
)
GUIDE_POLICY = (
    "정책 근거를 덧붙여 주십시오 — 관련 정책·계획·법령의 정확한 이름을 적어 주십시오. AI 는 정책 "
    "이름을 만들지 않습니다."
)
GUIDE_FORMAT = "표시한 곳의 형식을 다듬어 주십시오."

# ── ② 근거 부족 ───────────────────────────────────────────
# 출처·근거를 밝히는 표현 — 이것이 있으면 수치·이름이 있어도 표시하지 않는다
SOURCE_MARKERS = re.compile(
    r"출처|자료\s*[:：]|에\s*따르면|에\s*의하면|에\s*의한|에\s*따른|에\s*따라|에\s*근거|근거\s*[:：]"
    r"|조사\s*결과|통계|보고서|발표|백서|고시|공고|기준\s*[)）]|[(（]\s*['’]?\d{2,4}\s*[.,)）]"
    r"|\[\s*\d{1,3}\s*\]"
)
# 근거가 필요한 수치 — 비율·금액·개수(건·회·개·명·대·톤·km). 연도·차수·기간·단위 없는 숫자는 계획의
# 일정·단계라 표시하지 않는다
_CLAIM_KINDS = ("pct", "won")


def claim_numbers(text: str) -> list[str]:
    return [
        shown
        for shown, (kind, _v) in num_rules.numbers(text)
        if kind in _CLAIM_KINDS or kind.startswith("unit:")
    ]


_PURE_NUMBER = re.compile(r"(?:제\s?\d+\s?차|\d{2,})")


_BARE_SUFFIX = re.compile(r"(?:기본계획|계획|전략|정책|로드맵|규정|지침|비전|법률|시행령|시행규칙)")


def named_terms(text: str) -> list[str]:
    """정책·계획·법령 이름과 「」 안의 이름. 숫자만인 것, "점검 계획" 처럼 일반어 뒤에 맨 접미사만
    붙은 것은 이름으로 보지 않는다(표시용이라 놓치는 쪽을 택한다)."""
    out: list[str] = []
    for term in grounding.named_references(text):
        if _PURE_NUMBER.fullmatch(term):
            continue
        quoted = f"「{term}」" in text or f"『{term}』" in text
        if not quoted and _BARE_SUFFIX.fullmatch(term.split()[-1]):
            continue
        out.append(term)
    return out


def needs_grounds(text: str) -> bool:
    """수치·이름이 있는데 출처·근거 표현이 없는 문장인가 (표시용 — 판정이 아니다)."""
    if SOURCE_MARKERS.search(text):
        return False
    return bool(claim_numbers(text) or named_terms(text))


# ── ③ 형식 ────────────────────────────────────────────────
_ODD_MARKS = re.compile(r"\*\*|__|##|```|`|\[\[|\]\]|[!?]{2,}|[\U0001F300-\U0001FAFF\u2600-\u27BF]")
_FREE_STYLE: frozenset[str] = frozenset(
    {
        "title",
        "department",
        "budget_account",
        "budget_amount",
        "strategy_direction",
        "strategy_task",
    }
)
# slots.yaml line_limits 의 칸 이름 → 서식 항목 key (개인정보 칸은 점검하지 않는다)
LINE_LIMIT_KEYS: dict[str, str] = {
    "budget.account": "budget_account",
    "budget.amount_thousand_krw": "budget_amount",
    "strategy_alignment:direction": "strategy_direction",
    "strategy_alignment:task": "strategy_task",
    "department": "department",
}


def char_limits(
    spec: FormSpec, max_chars: Mapping[str, int], line_limits: Mapping[str, int]
) -> dict[str, int]:
    """서식 항목 key → 글자 수 상한. `rules.yaml max_chars`(섹션 key = 항목 key)와 `slots.yaml
    line_limits`(한 줄 칸). 선택 칸·서식에 없는 key 는 뺀다."""
    out: dict[str, int] = {}
    for key, limit in max_chars.items():
        section = spec.section(key)
        if section is not None and section.kind in ("text", "paragraphs"):
            out[key] = int(limit)
    for name, limit in line_limits.items():
        key = LINE_LIMIT_KEYS.get(name)
        if key and spec.section(key) is not None:
            out[key] = int(limit)
    return out


def _squash(text: str) -> str:
    return re.sub(r"[\s.。]+", "", text)


def _format_problems(
    section: FormSection, lines: Sequence[str], limit: int | None, max_sentence: int
) -> list[Problem]:
    out: list[Problem] = []
    seen: set[str] = set()
    for i, line in enumerate(lines):
        if section.kind == "paragraphs":
            if style.is_prose(line):
                out.append(
                    _problem(
                        "format",
                        "서술형(~다)으로 끝납니다 — 개조식(~함·~임)으로 맞춰 주십시오.",
                        i,
                        line,
                    )
                )
            if len(line) > max_sentence:
                out.append(
                    _problem(
                        "format",
                        f"문장이 {len(line)}자로 깁니다 — {max_sentence}자 안으로 나눠 주십시오.",
                        i,
                        line,
                    )
                )
            key = _squash(line)
            if key in seen:
                out.append(_problem("format", "같은 문장이 되풀이됩니다.", i, line))
            seen.add(key)
        if _ODD_MARKS.search(line):
            out.append(_problem("format", "문서에 맞지 않는 기호가 섞여 있습니다.", i, line))
        if foreign_script_chars(line):
            out.append(_problem("format", "한자·가나가 섞여 있습니다.", i, line))
    if limit is not None:
        total = len(" ".join(lines)) if section.kind == "text" else sum(len(t) for t in lines)
        if total > limit:
            out.append(
                _problem("format", f"글자 수가 {total}자로 양식 기준({limit}자)을 넘습니다.")
            )
    return out


def _choice_problems(section: FormSection, picked: Sequence[str], required_empty: bool) -> list:
    if not picked:
        if required_empty:  # 빠진 항목으로 이미 표시했다
            return []
        return [_problem("format", "선택한 항목이 없습니다 — 해당하는 것에 표시해 주십시오.")]
    if not section.multiple and len(picked) > 1:
        return [_problem("format", f"하나만 골라야 하는데 {len(picked)}개를 골랐습니다.")]
    return []


# ── 점검 ──────────────────────────────────────────────────
# 세칙 제13조② 필수 기재사항을 적는 항목 (B1 규칙의 표)
RULE_KEYS: frozenset[str] = frozenset(
    k for *_, keys, _mode in feas_rules.REQUIRED_ITEMS for k in keys
)


def required_summary(spec: FormSpec, values: Mapping[str, Any]) -> list[RequiredItem]:
    return [
        RequiredItem(
            label=c.label,
            status=c.status,
            status_label=c.status_label,
            empty_titles=list(c.empty_titles),
        )
        for c in feas_rules.required_checks(spec, values)
    ]


def check(
    spec: FormSpec,
    values: Mapping[str, Any],
    not_found: Iterable[str] = (),
    *,
    limits: Mapping[str, int] | None = None,
    max_sentence_chars: int = style.DEFAULT_MAX_SENTENCE_CHARS,
) -> CheckReport:
    """원문 항목 값 → 항목별 문제. `values` 는 `lenient_spec` 으로 맞춘 값(선택 칸 여러 개 가능)."""
    loose = lenient_spec(spec)
    values = form_rules.normalize(loose, values)
    limits = dict(limits or {})
    absent = set(not_found)
    rules_checks = feas_rules.required_checks(spec, values)
    by_rule: dict[str, list[str]] = {}
    for c in rules_checks:
        for key in c.empty if c.status != "filled" else []:
            by_rule.setdefault(key, []).append(c.label)
    form_missing = set(form_rules.missing_required(loose, values))
    report: list[ItemCheck] = []
    for section in items(spec):
        key = section.key
        value = values.get(key)
        problems: list[Problem] = []
        lines = lines_of(value) if section.kind != "choice" else []
        empty = not (value if section.kind == "choice" else lines)
        required = section.required or key in RULE_KEYS
        guides: list[str] = []
        # ① 빠진 항목
        if empty:
            why: list[str] = []
            if key in by_rule:
                why.append("세칙 제13조② 필수 기재사항(" + "·".join(by_rule[key]) + ")")
            if key in form_missing:
                why.append("서식 필수 항목")
            if why:
                problems.append(_problem("missing", f"비어 있습니다 — {', '.join(why)}."))
            elif key in absent:
                problems.append(
                    _problem(
                        "missing",
                        "파일에서 이 항목을 찾지 못했습니다(비워 둘 수 있는 항목). 양식의 항목 "
                        "제목을 확인해 주십시오.",
                    )
                )
            if problems and key in GUIDES:
                guides.append(GUIDE_MISSING.format(what=GUIDES[key]))
        # ② 근거 부족
        if key == "policy_importance":
            if empty:
                problems.append(_problem("grounds", "정책 근거가 적혀 있지 않습니다."))
                guides.append(GUIDE_POLICY)
            elif not any(named_terms(t) for t in lines):
                problems.append(
                    _problem("grounds", "정책·계획·법령의 이름이 보이지 않습니다 — 확인 필요.")
                )
                guides.append(GUIDE_POLICY)
        flagged = False
        if section.kind == "paragraphs":
            for i, line in enumerate(lines):
                if needs_grounds(line):
                    flagged = True
                    problems.append(
                        _problem(
                            "grounds",
                            "수치·이름이 있는데 출처·근거 표현이 없습니다 — 확인 필요.",
                            i,
                            line,
                        )
                    )
        if flagged and GUIDE_GROUNDS not in guides:
            guides.append(GUIDE_GROUNDS)
        # ③ 형식
        if section.kind == "choice":
            picked = list(value or [])
            problems += _choice_problems(section, picked, required_empty=bool(problems) and empty)
        elif lines:
            free = key in _FREE_STYLE
            problems += _format_problems(
                section if not free else section.model_copy(update={"kind": "text"}),
                lines,
                limits.get(key),
                max_sentence_chars,
            )
        if not guides and any(p.kind == "format" for p in problems):
            guides.append(GUIDE_FORMAT)
        report.append(
            ItemCheck(
                key=key,
                title=section.title,
                group=section.group,
                kind=section.kind,
                required=required,
                problems=problems,
                guide=" ".join(guides),
            )
        )
    counts = {
        k: sum(1 for it in report for p in it.problems if p.kind == k) for k in PROBLEM_LABELS
    }
    return CheckReport(items=report, required=required_summary(spec, values), counts=counts)


# ── AI 보완 초안 ──────────────────────────────────────────
def draft_targets(report: CheckReport, original: Mapping[str, Any], limit: int) -> list[str]:
    """AI 초안을 받을 항목 — 근거 부족·형식 문제가 있고 원문 글이 있는 여러 문장 칸
    (서식 순서, 상한)."""
    out: list[str] = []
    for it in report.items:
        if it.kind != "paragraphs" or not lines_of(original.get(it.key)):
            continue
        if any(p.kind in ("grounds", "format") for p in it.problems):
            out.append(it.key)
    return out[:limit]


# 기관 이름처럼 보이는 어절 — 원문에 없으면 AI 문장을 버린다
_ORG_SUFFIX = (
    r"(?:부|청|처|공단|공사|연구원|연구소|위원회|협회|학회|대학교|대학|재단|진흥원|센터|본부"
    r"|은행|공기업)"
)
# 어절 뒤 조사 (grounding 과 같은 꼴)
_PARTICLE = (
    r"(?:은|는|이|가|을|를|의|에|에서|에는|에도|에만|도|와|과|와의|과의|로|으로|로서|으로서|로써|으로써"
    r"|로의|으로의|만|부터|까지|처럼|보다|이며|며|이고|고|이다|다|입니다|이라|라|인|이란|란|임|이자)"
)
_ORG = re.compile(rf"\A([가-힣A-Za-z]{{2,}}{_ORG_SUFFIX}){_PARTICLE}{{0,2}}\Z")
_NOT_ORG: frozenset[str] = frozenset(
    {
        "내부",
        "외부",
        "일부",
        "전부",
        "세부",
        "대부",
        "상부",
        "하부",
        "중앙부",
        "부분",
        "대처",
        "조처",
        "출처",
        "용처",
        "요청",
        "신청",
        "민원처",
        "보수공사",
        "개량공사",
        "건설공사",
        "시설공사",
        "공사기간",
    }
)
# 실적을 나타내는 낱말 — 원문에 없으면 AI 문장을 버린다(실적을 지어내지 않는다)
ACHIEVEMENT_TERMS: tuple[str, ...] = ("특허", "논문", "수상", "인증", "실적", "표창", "선정")


def org_names(text: str) -> list[str]:
    out: list[str] = []
    for word in text.split():
        word = word.strip("()[]{}<>,.;:!?'\"「」『』“”‘’·")
        m = _ORG.match(word)
        if m and m.group(1) not in _NOT_ORG and m.group(1) not in out:
            out.append(m.group(1))
    return out


def _squeeze(text: str) -> str:
    return "".join(text.split())


DROP_NUMBER = "number"
DROP_NAME = "name"
DROP_ORG = "org"
DROP_ACHIEVEMENT = "achievement"
DROP_SOURCE = "source"
DROP_SHAPE = "shape"


def drop_reason(text: str, allowed: Sequence[str]) -> str | None:
    """AI 문장을 버려야 하는 이유(없으면 None). 허용 글 = 올린 원문 전체."""
    if not text or len(text) > MAX_DRAFT_SENTENCE_CHARS or has_internal_id(text):
        return DROP_SHAPE
    if foreign_script_chars(text) or _ODD_MARKS.search(text):
        return DROP_SHAPE
    if num_rules.unsupported_numbers(text, allowed):
        return DROP_NUMBER
    if grounding.ungrounded(text, allowed):
        return DROP_NAME
    haystack = _squeeze(" ".join(allowed))
    if any(_squeeze(o) not in haystack for o in org_names(text)):
        return DROP_ORG
    if any(term in text and term not in haystack for term in ACHIEVEMENT_TERMS):
        return DROP_ACHIEVEMENT
    if SOURCE_MARKERS.search(text) and not any(SOURCE_MARKERS.search(t) for t in allowed):
        return DROP_SOURCE
    return None


def _draft_lines(raw: Any) -> list[str] | None:
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, list) and all(isinstance(v, str) for v in raw):
        return list(raw)
    return None


def parse_draft(
    data: Any,
    *,
    spec: FormSpec,
    original: Mapping[str, Any],
    targets: Sequence[str],
) -> tuple[dict[str, ItemDraft], int] | None:
    """AI 응답 객체 `{"items": [{"key": "...", "sentences": ["..."]}]}` → (항목 초안, 버린 문장 수).
    객체가 아니면 None(형식 오류). 대상이 아닌 항목·빠진 항목의 글은 받지 않는다(버린 수에 든다)."""
    if not isinstance(data, Mapping):
        return None
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        return None
    allowed = pv.all_texts(original)
    wanted = set(targets)
    out: dict[str, ItemDraft] = {}
    dropped = 0
    for item in raw_items:
        if not isinstance(item, Mapping):
            dropped += 1
            continue
        key = item.get("key")
        lines = _draft_lines(item.get("sentences"))
        if not isinstance(key, str) or lines is None:
            dropped += 1
            continue
        if key not in wanted or key in out:
            dropped += len(lines) or 1
            continue
        kept: list[str] = []
        lost = 0
        for line in lines:
            text = " ".join(clean_sentence(line).split())
            if not text:
                continue
            if drop_reason(text, allowed) is not None:
                lost += 1
                continue
            if text not in kept:
                kept.append(text)
        dropped += lost
        if not kept:
            out[key] = ItemDraft(key=key, value=None, dropped=lost)
            continue
        section = spec.section(key)
        value: Any = " ".join(kept) if section is not None and section.kind == "text" else kept
        out[key] = ItemDraft(key=key, value=value, dropped=lost)
    return out, dropped


def has_draft(draft: DraftOutcome | None, key: str) -> bool:
    found = draft.items.get(key) if draft is not None else None
    return found is not None and found.value not in (None, "", [])


# ── 결정 → 최종 글 ────────────────────────────────────────
DECISION_UNKNOWN_ITEM = "모르는 항목입니다."
DECISION_NO_DRAFT = "받아들일 초안이 없는 항목입니다."
DECISION_BAD = "항목별 결정을 확인해 주십시오."
DECISION_TOO_LONG = "직접 고친 글이 너무 깁니다."


def _edit_value(spec: FormSpec, key: str, value: Any, max_chars: int) -> Any:
    section = spec.section(key)
    if section is None:
        raise GuardRejected(DECISION_UNKNOWN_ITEM)
    try:
        clean = form_rules.normalize_value(section, value)  # 원래 서식 규칙 — 과제유형은 하나만
    except form_rules.FormValueError as exc:
        raise GuardRejected(str(exc)) from None
    size = len(clean) if isinstance(clean, str) else sum(len(str(v)) for v in clean)
    if size > max_chars:
        raise GuardRejected(DECISION_TOO_LONG)
    return clean


def apply_decisions(
    spec: FormSpec,
    content: RefineContent,
    incoming: Mapping[str, Any],
    *,
    max_edit_chars: int = 20_000,
) -> dict[str, Decision]:
    """지금 결정 + 들어온 결정 → 새 결정 표. 값이 None 인 항목은 결정을 지운다(원문으로).
    받아들이기는 초안이 있는 항목만, 직접 고침은 원래 서식 규칙으로 맞춘다. 잘못되면
    GuardRejected(화면 문구)."""
    keys = {s.key for s in items(spec)}
    out = dict(content.decisions)
    for key, raw in incoming.items():
        if key not in keys:
            raise GuardRejected(DECISION_UNKNOWN_ITEM)
        if raw is None:
            out.pop(key, None)
            continue
        try:
            found = raw if isinstance(raw, Decision) else Decision.model_validate(raw)
        except ValueError:
            raise GuardRejected(DECISION_BAD) from None
        if found.choice == "accept":
            if not has_draft(content.draft, key):
                raise GuardRejected(DECISION_NO_DRAFT)
            found = Decision(choice="accept")
        elif found.choice == "keep":
            found = Decision(choice="keep")
        else:
            found = Decision(
                choice="edit", value=_edit_value(spec, key, found.value, max_edit_chars)
            )
        out[key] = found
    return out


def build_final(
    spec: FormSpec,
    original: Mapping[str, Any],
    draft: DraftOutcome | None,
    decisions: Mapping[str, Decision],
) -> dict[str, Any]:
    """최종 글 — 받아들인 항목은 초안, 직접 고친 항목은 그 글, 나머지(원문 유지·결정 없음)는 원문.
    개인정보·날인·제안일자 칸은 늘 빈칸."""
    loose = lenient_spec(spec)
    base = form_rules.normalize(loose, original)
    out: dict[str, Any] = {}
    for section in loose.sections:
        key = section.key
        value = base[key]
        found = decisions.get(key)
        if found is not None and found.choice == "accept" and has_draft(draft, key):
            value = draft.items[key].value  # type: ignore[union-attr]
        elif found is not None and found.choice == "edit":
            value = found.value
        if key in SKIPPED:
            value = form_rules.empty_value(section)
        out[key] = value
    return form_rules.normalize(loose, out)


def reset_accepts(decisions: Mapping[str, Decision]) -> dict[str, Decision]:
    """초안을 새로 받으면 '받아들임' 은 지운다(다른 글이 되었다) — 원문 유지·직접 고침은 남긴다."""
    return {k: d for k, d in decisions.items() if d.choice != "accept"}


def counts(content: RefineContent) -> dict[str, int]:
    """예시·목록용 숫자 — 문제 수·초안 항목 수·받아들인 항목 수·버린 문장 수."""
    drafted = sum(
        1 for k in (content.draft.items if content.draft else {}) if has_draft(content.draft, k)
    )
    return {
        **content.check.counts,
        "drafted": drafted,
        "accepted": sum(1 for d in content.decisions.values() if d.choice == "accept"),
        "edited": sum(1 for d in content.decisions.values() if d.choice == "edit"),
        "kept": sum(1 for d in content.decisions.values() if d.choice == "keep"),
        "dropped": content.draft.dropped if content.draft else 0,
    }


# ── 공용 문서 경로 저장 규칙 ──────────────────────────────
CREATE_REFUSED = "다듬을 문서는 [문서 다듬기] 화면에서 한글 파일을 올려 만듭니다."
CONTENT_BROKEN = "다듬는 문서의 내용을 읽을 수 없습니다."


def load(content: Mapping[str, Any] | None) -> RefineContent:
    try:
        return RefineContent.model_validate(content or {})
    except ValueError:
        raise GuardRejected(CONTENT_BROKEN) from None


def _final_edits(spec: FormSpec, current: RefineContent, incoming: Any) -> dict[str, Any]:
    """공용 PUT 에 실린 `final` 가운데 지금 최종 글과 달라진 항목 → 직접 고침 결정."""
    if not isinstance(incoming, Mapping):
        return {}
    keys = {s.key for s in items(spec)}
    loose = lenient_spec(spec)  # 비교는 원문을 받아 둔 모양으로 — 고친 값의 검사는 apply_decisions
    out: dict[str, Any] = {}
    for key, value in incoming.items():
        if key not in keys or key in SKIPPED:
            continue
        section = loose.section(key)
        try:
            now = form_rules.normalize_value(section, value)  # type: ignore[arg-type]
        except form_rules.FormValueError as exc:
            raise GuardRejected(str(exc)) from None
        if now != current.final.get(key):
            out[key] = {"choice": "edit", "value": now}
    return out


def guard(
    spec: FormSpec,
    current: Mapping[str, Any] | None,
    incoming: Mapping[str, Any],
    *,
    max_edit_chars: int = 20_000,
) -> dict[str, Any]:
    """공용 경로로 다듬는 문서를 저장할 때 — 만들기 거절. 고치기는 화면과 같은 규칙: 사람이
    바꿀 수 있는 것은 항목별 결정(`decisions`)과 최종 글(`final` — 달라진 칸은 '직접 고침'
    결정이 된다)뿐이고, 원문·점검·초안·출처 칸은 지금 값 그대로. 최종 글은 늘 결정에서
    다시 만든다."""
    if current is None:
        raise GuardRejected(CREATE_REFUSED)
    doc = load(current)
    wanted: dict[str, Any] = {}
    raw = incoming.get("decisions")
    if raw is not None:
        if not isinstance(raw, Mapping):
            raise GuardRejected(DECISION_BAD)
        # 화면이 보낸 결정 표 전체 — 지금 표에 있는데 빠진 항목은 결정을 지운 것
        wanted.update({k: None for k in doc.decisions if k not in raw})
        wanted.update({k: v for k, v in raw.items() if not _same(doc.decisions.get(k), v)})
    wanted.update(_final_edits(spec, doc, incoming.get("final")))
    decisions = apply_decisions(spec, doc, wanted, max_edit_chars=max_edit_chars)
    final = build_final(spec, doc.original, doc.draft, decisions)
    return doc.model_copy(update={"decisions": decisions, "final": final}).model_dump(mode="json")


def _same(current: Decision | None, raw: Any) -> bool:
    if current is None:
        return raw is None
    try:
        other = raw if isinstance(raw, Decision) else Decision.model_validate(raw)
    except ValueError:
        return False
    return other == current


# ── 항목별 비교 보기 (화면 응답) ──────────────────────────
def _shown(section: FormSection, value: Any) -> Any:
    """선택 칸은 선택지 이름 목록, 나머지는 값 그대로."""
    if section.kind == "choice":
        labels = {o.key: o.label for o in section.options}
        return [labels.get(v, v) for v in value or []]
    return value


def view_items(spec: FormSpec, content: RefineContent) -> list[dict[str, Any]]:
    """항목마다 원문 | 보완 초안 | 문제 목록 | 결정 | 최종 글 (서식 순서)."""
    loose = lenient_spec(spec)
    checks = {it.key: it for it in content.check.items}
    original = form_rules.normalize(loose, content.original)
    out: list[dict[str, Any]] = []
    for section in items(spec):
        key = section.key
        check_item = checks.get(key)
        found = content.draft.items.get(key) if content.draft else None
        decision = content.decisions.get(key)
        out.append(
            {
                "key": key,
                "title": section.title,
                "group": section.group,
                "kind": section.kind,
                "multiple": section.multiple,
                "required": check_item.required if check_item else section.required,
                "options": [{"key": o.key, "label": o.label} for o in section.options],
                "original": original[key],
                "original_shown": _shown(section, original[key]),
                "problems": [p.model_dump() for p in check_item.problems] if check_item else [],
                "guide": check_item.guide if check_item else "",
                "asked": bool(content.draft and key in content.draft.asked),
                "draft": found.value if has_draft(content.draft, key) else None,
                "draft_dropped": found.dropped if found else 0,
                "decision": decision.choice if decision else None,
                "final": content.final.get(key),
                "final_shown": _shown(section, content.final.get(key)),
            }
        )
    return out
