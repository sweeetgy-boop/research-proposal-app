"""제안서 "예상 연구비(안)" 규칙 (ADR 0115) — 순수 함수. 금액 단위는 모두 **천원**.

계산은 연구계획서의 엔진(`plan_budget.compute`)을 넓혀 쓴다(`derive=True` — 금액 칸이 비었을 때만
수량 × 단가·대표호봉 × 연구기간 × 참여율). 비목·세목·계산식 설명·근거·개정일·상한은 설정
(`config/budget.yaml` → `BudgetSettings`)에서 읽는다 — 설정에 없는 세목은 입력에서 거절하고 결과
에서도 뺀다.

- 빈 칸은 모르는 값이다(0 이 아니다) — 그 칸에 기대는 합계도 빈칸. '해당 없음'을 고른 비목만 0.
- "실제 소요예산(내부인건비 제외)"(`net_total`)은 내부인건비가 빈칸이어도 낸다. "총계(내부인건비
  포함)"는 하나라도 모르면 빈칸.
- 성명은 받지 않는다 — 인건비 줄의 `name` 은 무엇이 와도 비운다(저장·응답·별첨 어디에도 없다).
- 본문 "소요예산(추정액)"에 넣을 금액은 사용자가 고른다(`body_basis` net|gross|none). 고른 금액을
  낼 수 없으면 본문 금액을 바꾸지 않고 까닭을 알린다.
- 결과 칸(`budget_result`)은 늘 입력에서 다시 계산한다 — 화면 저장·공용 PUT 이 같은 함수
  (`build_content`)를 지난다.
화면 문구(요약·안내·본문 금액 상태)도 여기서 만든다 — 진입점은 그대로 옮기기만 한다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from rra.domain.models.budget import (
    APPENDIX_NAME,
    BODY_BASES,
    BODY_LABELS,
    CAP,
    DOC_KIND,
    ENGINE_CATEGORIES,
    GROSS_TITLE,
    INPUT_OF,
    MAX_ACCOUNT,
    NET_TITLE,
    SHOWN_NAME,
    UNPAID_KEY,
    UNPAID_LABEL,
    BodyAmount,
    BudgetSettings,
    EstimateContent,
    EstimateResult,
)
from rra.domain.models.plans import ACTIVITY_KEYS, BudgetInput, BudgetLine, BudgetProblem
from rra.domain.models.request import Budget
from rra.domain.rules import plan_budget as pb
from rra.domain.rules import review_flow
from rra.domain.rules.budget_help import help_view
from rra.domain.rules.project_docs import GuardRejected

__all__ = [
    "CAP",
    "DOC_KIND",
    "EstimateRejected",
    "basis_line",
    "body_amount",
    "body_block",
    "body_state",
    "build_content",
    "clean_input",
    "compute",
    "config_view",
    "for_plan",
    "guard",
    "new_content",
    "read_content",
    "same_account",
    "summary",
    "sync_message",
    "title_for",
    "unpaid_note",
]

MAX_TITLE = 80
LIST_INPUTS: tuple[str, ...] = ("internal", "external", "equipment", "commissioned", "indirect")
# 총괄표의 소계·총계 줄 — 세목 줄이 아닌 것
SUBTOTALS: dict[str, tuple[str, ...]] = {
    "labor_subtotal": ("labor_internal", "labor_external"),
    "direct_subtotal": ("direct_equipment", "direct_activity"),
}
NET_PARTS: tuple[str, ...] = (
    "labor_external",
    "direct_equipment",
    "direct_activity",
    "commissioned",
    "indirect",
)
GROSS_PARTS: tuple[str, ...] = (UNPAID_KEY, *NET_PARTS)

BAD_INPUT = "연구개발비 입력의 모양을 확인해 주십시오."
BAD_BASIS = "본문에 넣을 금액은 '실제 소요예산'·'총계'·'넣지 않음' 가운데 하나를 고릅니다."
BAD_ACCOUNT = f"예산과목은 {MAX_ACCOUNT}자 이내의 글로 넣습니다."
BAD_ATTACH = "별첨으로 붙일지는 예·아니오로 정합니다."
CREATE_REFUSED = f"{APPENDIX_NAME}은 과제 폴더의 [산출내역 쓰기]로 만듭니다."
MONTHS_MISSING = "연구기간(개월)을 넣으면 인건비를 계산합니다."
REVISED_UNKNOWN = "개정일 확인 필요"
EMPTY = "—"

# 본문 금액을 지금은 넣을 수 없는 상태 — code → "○○ 뒤 다시 저장" 안내의 ○○
NOT_YET = "본문 금액은 아직 넣지 못했습니다 — "
BLOCK_MESSAGES: dict[str, str] = {
    "legacy": "이전 양식으로 만든 제안서에는 본문 금액을 넣을 수 없습니다.",
    "no_draft": NOT_YET + "제안서 초안이 만들어진 뒤 다시 저장해 주십시오.",
    "reviewing": NOT_YET + "제안서 검토가 끝난 뒤 다시 저장해 주십시오.",
    "working": NOT_YET
    + "제안서에 저장하지 않은 임시 편집이 있습니다. 저장하거나 버린 뒤 다시 저장해 주십시오.",
    "busy": NOT_YET + "제안서를 쓰는 중입니다. 끝난 뒤 다시 저장해 주십시오.",
    "not_editable": NOT_YET + "제안서를 고칠 수 있는 상태가 된 뒤 다시 저장해 주십시오.",
    "no_run": "이 산출내역의 제안서를 찾을 수 없어 본문 금액을 넣지 못했습니다.",
    "failed": NOT_YET + "잠시 뒤 다시 저장해 주십시오.",
}
FINALIZED_NOTE = (
    "이미 마무리한 제안서입니다 — 내려받는 한글 파일에는 [최종 마무리]를 다시 해야 새 금액이 "
    "들어갑니다."
)


class EstimateRejected(ValueError):
    """받지 않는 입력 — 메시지는 화면 문구(REST 422, 공용 PUT 은 `GuardRejected` 로 바뀐다)."""


# ── 표시 ────────────────────────────────────────────────────
def money(amount: int | None) -> str:
    """천원 금액 → "1,234천원" (빈칸이면 "—" — 0 으로 보이지 않는다)."""
    return EMPTY if amount is None else f"{pb.fmt(amount)}천원"


def _name_of(settings: BudgetSettings, key: str) -> str:
    """세목 이름 — 설정의 이름, 설정에 없는 세목은 계산 규칙의 이름."""
    found = settings.category(key)
    return found.name if found is not None else pb.CATEGORY_LABELS[INPUT_OF[key]]


def unpaid_note(settings: BudgetSettings) -> str:
    name = _name_of(settings, UNPAID_KEY)
    return (
        f"{name}{pb.particle(name, '은', '는')} 계상만 하고 지급하지 않습니다({UNPAID_LABEL}) — "
        "실제 소요예산에는 들어가지 않습니다."
    )


def title_for(name: str) -> str:
    name = " ".join((name or "").split()) or "제목 없는 과제"
    text = f"{APPENDIX_NAME} — {name}"
    return text if len(text) <= MAX_TITLE else text[: MAX_TITLE - 1] + "…"


def _revised(revised: str, scope: str, name: str) -> str:
    if not revised.strip():
        return REVISED_UNKNOWN
    return f"{name} 최종 개정 {revised}" if scope == "document" else f"개정 {revised}"


def _sources(settings: BudgetSettings) -> list[Any]:
    return list(settings.basis.sources) if settings.basis is not None else []


def basis_line(settings: BudgetSettings) -> str:
    """화면 맨 위 근거 한 줄 — 문서·조항·개정일(모르면 "개정일 확인 필요")."""
    return " / ".join(
        f"{s.name} {s.article} ({_revised(s.revised, s.revised_scope, s.name)})"
        for s in _sources(settings)
    )


def config_view(settings: BudgetSettings) -> dict[str, Any]:
    """화면이 쓰는 비목·계산식·근거·개정일 — 설정 그대로(내부 계산식 이름은 뺀다)."""
    return {
        "name": SHOWN_NAME,
        "appendix_name": APPENDIX_NAME,
        "unit": "천원",
        "basis_line": basis_line(settings),
        "basis": [
            {
                "name": s.name,
                "document": s.document,
                "article": s.article,
                "revised": s.revised,
                "revised_label": _revised(s.revised, s.revised_scope, s.name),
            }
            for s in _sources(settings)
        ],
        "checked_on": settings.basis.checked_on if settings.basis is not None else "",
        "indirect_rate_percent": settings.indirect_rate_percent,
        "max_rows": settings.max_rows,
        "categories": [
            {
                "key": c.key,
                "input": INPUT_OF[c.key],
                "group": c.group,
                "name": c.name,
                "formula_text": c.formula_text,
                "basis": c.basis,
                "rule": c.rule,
                "unpaid": c.unpaid,
                "badge": UNPAID_LABEL if c.unpaid else "",
            }
            for c in settings.categories
        ],
        "activity_rows": [{"key": r.key, "name": r.name} for r in settings.activity_rows],
        "body_bases": [{"key": k, "label": BODY_LABELS[k]} for k in BODY_BASES],
        "unpaid_note": unpaid_note(settings),
        "help": help_view(settings),  # 산출근거 작성 도움말 (ADR 0119)
        "suggest": settings.suggest is not None,  # AI 품목·산출근거 제안을 쓰는가
    }


# ── 입력 ────────────────────────────────────────────────────
def _row_filled(row: Any) -> bool:
    return any(str(v or "").strip() for v in row.model_dump().values())


def _excluded_inputs(settings: BudgetSettings) -> list[str]:
    """설정에 없는 세목의 입력 묶음 이름."""
    return [name for key, name, _ in ENGINE_CATEGORIES if not settings.has(key)]


def clean_input(
    raw: Mapping[str, Any] | None, settings: BudgetSettings, *, drop_empty: bool = False
) -> BudgetInput:
    """들어온 입력 → BudgetInput. 모양이 틀리거나 줄이 너무 많거나 **설정에 없는 비목**이 들어
    있으면 `EstimateRejected`. 성명 칸은 무엇이 와도 비운다. `drop_empty` 면 빈 줄을 지운다
    (저장할 때 — 계산만 할 때는 화면의 줄 순서를 지키려고 둔다)."""
    if raw is not None and not isinstance(raw, Mapping):
        raise EstimateRejected(BAD_INPUT)
    try:
        inp = pb.coerce_input(raw, max_rows=settings.max_rows, names=settings.input_names)
    except ValidationError:
        raise EstimateRejected(BAD_INPUT) from None
    except ValueError as exc:  # 줄 수 상한·연구활동비 구분 — 엔진이 만든 화면 문구
        raise EstimateRejected(str(exc)) from None
    labels = pb.CATEGORY_LABELS
    for name in _excluded_inputs(settings):
        rows = list(inp.activity.values()) if name == "activity" else getattr(inp, name)
        if name in inp.none or any(_row_filled(r) for r in rows):
            topic = pb.particle(labels[name], "은", "는")
            raise EstimateRejected(f"{labels[name]}{topic} 이 서식에 없는 비목입니다.")
    update: dict[str, Any] = {
        # 성명은 받지 않는다 — 제안서 단계의 인건비 줄은 구분·직렬·직급·대표호봉·참여율만
        "internal": [r.model_copy(update={"name": ""}) for r in inp.internal],
        "external": [r.model_copy(update={"name": ""}) for r in inp.external],
        "single_year": None,  # 연도별 열이 없다(총괄표는 금액 한 열)
        "none": [k for k in dict.fromkeys(inp.none)],
    }
    inp = inp.model_copy(update=update)
    if drop_empty:
        inp = inp.model_copy(
            update={
                **{n: [r for r in getattr(inp, n) if _row_filled(r)] for n in LIST_INPUTS},
                "activity": {k: r for k, r in inp.activity.items() if _row_filled(r)},
            }
        )
    return inp


# ── 계산 ────────────────────────────────────────────────────
def _filled_index(rows: Sequence[Any]) -> list[int]:
    """엔진은 빈 줄을 건너뛰고 센다 — 엔진의 줄 번호 → 입력의 줄 번호."""
    return [i for i, row in enumerate(rows) if _row_filled(row)]


def _aligned(rows: Sequence[Any], amounts: Sequence[int | None]) -> list[int | None]:
    out: list[int | None] = [None] * len(rows)
    for at, amount in zip(_filled_index(rows), amounts, strict=False):
        out[at] = amount
    return out


def _remap(problems: Sequence[BudgetProblem], inp: BudgetInput) -> list[BudgetProblem]:
    """엔진의 문제 위치(빈 줄을 뺀 번호)를 화면의 줄 번호로 — 연구활동비는 구분 key 로."""
    index = {name: _filled_index(getattr(inp, name)) for name in LIST_INPUTS}
    activity = [k for k in ACTIVITY_KEYS if k in inp.activity and _row_filled(inp.activity[k])]
    out: list[BudgetProblem] = []
    for p in problems:
        head, _, rest = p.field.partition(".")
        pos, _, attr = rest.partition(".")
        where = p.field
        if pos.isdigit():
            n = int(pos)
            if head in index and n < len(index[head]):
                where = f"{head}.{index[head][n]}.{attr}"
            elif head == "activity" and n < len(activity):
                where = f"activity.{activity[n]}.{attr}"
        out.append(BudgetProblem(field=where, message=p.message))
    return out


def _missing(lines: Mapping[str, BudgetLine], parts: Sequence[str]) -> list[str]:
    out: list[str] = []
    for key in parts:
        ln = lines.get(key)
        if ln is not None and ln.amount is None:
            out.extend(m for m in ln.missing if m not in out)
    return out


def compute(inp: BudgetInput, settings: BudgetSettings) -> EstimateResult:
    """입력 → 줄 금액·총괄표·두 금액(내부인건비 제외·포함)·과학문화활동비 상한·경고. 부작용 없음.
    설정에 없는 세목은 0 으로 치고 결과 줄에서 뺀다(입력은 `clean_input` 이 이미 거절했다)."""
    excluded = _excluded_inputs(settings)
    engine_input = inp.model_copy(update={"none": [*inp.none, *excluded]}) if excluded else inp
    base = pb.compute(
        engine_input,
        rate_percent=settings.indirect_rate_percent,
        derive=True,
        max_amount=settings.max_amount_thousand,
        names=settings.input_names,
    )
    limit = settings.max_amount_thousand
    external = [
        pb.external_amount(r, base.months, max_amount=limit).amount if _row_filled(r) else None
        for r in inp.external
    ]
    equipment = [
        pb.equipment_amount(r, max_amount=limit).amount if _row_filled(r) else None
        for r in inp.equipment
    ]
    by_key = {ln.key: ln for ln in base.lines}
    hidden = {key for key, _, _ in ENGINE_CATEGORIES if not settings.has(key)}
    names = {c.key: c.name for c in settings.categories}
    lines = [
        ln.model_copy(update={"title": names.get(ln.key, ln.title)})
        for ln in base.lines
        if ln.key not in hidden
    ]
    net = pb.net_total(base)
    by_key["total"] = by_key["total"].model_copy(
        update={"missing": _missing(by_key, GROSS_PARTS) if by_key["total"].amount is None else []}
    )
    lines = [by_key["total"] if ln.key == "total" else ln for ln in lines]
    warnings = [MONTHS_MISSING if w == pb.MONTHS_MISSING else w for w in base.warnings]
    return EstimateResult(
        months=base.months,
        internal_amounts=_aligned(inp.internal, base.internal_amounts),
        external_amounts=external,
        equipment_amounts=equipment,
        lines=lines,
        net_total=BudgetLine(
            key="net_total",
            title=NET_TITLE,
            amount=net,
            missing=[] if net is not None else _missing(by_key, NET_PARTS),
        ),
        indirect_cap=base.indirect_cap,
        indirect_over=base.indirect_over,
        indirect_rate_percent=settings.indirect_rate_percent,
        problems=_remap(base.problems, inp),
        warnings=warnings,
    )


def body_amount(result: EstimateResult, basis: str) -> BodyAmount:
    """본문 "소요예산(추정액)"에 넣을 금액 — 고른 기준의 금액, 낼 수 없으면 None + 까닭."""
    if basis not in ("net", "gross"):
        return BodyAmount(basis="none")
    line = result.net_total if basis == "net" else result.line("total")
    amount = line.amount if line is not None else None
    if amount is not None:
        return BodyAmount(basis=basis, amount=amount)  # type: ignore[arg-type]
    label = NET_TITLE if basis == "net" else GROSS_TITLE
    gaps = "; ".join((line.missing if line is not None else [])[:3])
    reason = f"{label}을 아직 낼 수 없어 본문 금액을 바꾸지 않았습니다"
    return BodyAmount(basis=basis, reason=reason + (f" — {gaps}." if gaps else "."))  # type: ignore[arg-type]


def summary(result: EstimateResult, settings: BudgetSettings) -> dict[str, Any]:
    """화면 아래 요약 — 총괄표 줄(미지급 표시), 두 금액, 과학문화활동비 상한, 빈 비목 안내."""
    groups = {c.key: c.group for c in settings.categories}
    rows = []
    for ln in result.lines:
        kind = "total" if ln.key == "total" else "subtotal" if ln.key in SUBTOTALS else "item"
        rows.append(
            {
                "key": ln.key,
                "title": GROSS_TITLE if ln.key == "total" else ln.title,
                "group": groups.get(ln.key, ""),
                "kind": kind,
                "amount": ln.amount,
                "text": money(ln.amount),
                "missing": list(ln.missing),
                "note": UNPAID_LABEL if ln.key == UNPAID_KEY else "",
            }
        )
    total = result.line("total")
    cap = result.indirect_cap
    return {
        "lines": rows,
        "net": {
            "title": NET_TITLE,
            "amount": result.net_total.amount,
            "text": money(result.net_total.amount),
            "missing": list(result.net_total.missing),
        },
        "gross": {
            "title": GROSS_TITLE,
            "amount": total.amount if total is not None else None,
            "text": money(total.amount if total is not None else None),
            "missing": list(total.missing) if total is not None else [],
        },
        "indirect_cap": {
            "amount": cap,
            "text": money(cap),
            "rate_percent": result.indirect_rate_percent,
            "over": result.indirect_over,
            "label": f"{_name_of(settings, 'indirect')} 상한"
            f"(인건비 소계의 {result.indirect_rate_percent}%)",
        },
        "unpaid_note": unpaid_note(settings) if settings.has(UNPAID_KEY) else "",
        "warnings": list(result.warnings),
        "problems": [p.model_dump() for p in result.problems],
    }


# ── 문서 내용 ───────────────────────────────────────────────
def _account(value: Any) -> str:
    if not isinstance(value, str):
        raise EstimateRejected(BAD_ACCOUNT)
    text = " ".join("".join(ch if ch >= " " else " " for ch in value).split())
    if len(text) > MAX_ACCOUNT:
        raise EstimateRejected(BAD_ACCOUNT)
    return text


def build_content(
    settings: BudgetSettings, current: Mapping[str, Any] | None, incoming: Mapping[str, Any]
) -> dict[str, Any]:
    """문서 내용 다시 맞추기 — 화면 저장·공용 PUT 이 같이 쓴다. 사람이 바꿀 수 있는 것은 입력
    (`budget`)·본문 금액 기준(`body_basis`)·예산과목(`account`)·별첨 여부(`attach`)뿐이고
    `budget_result` 는 늘 다시 계산한다. 지금 문서의 그 밖의 칸은 그대로 둔다. 받지 않는 값은
    `EstimateRejected`."""
    current = current if isinstance(current, Mapping) else {}
    if not isinstance(incoming, Mapping):
        raise EstimateRejected(BAD_INPUT)
    inp = clean_input(incoming.get("budget", current.get("budget")), settings, drop_empty=True)
    basis = incoming.get("body_basis", current.get("body_basis", "none"))
    if basis not in BODY_BASES:
        raise EstimateRejected(BAD_BASIS)
    account = _account(incoming.get("account", current.get("account", "")))
    attach = incoming.get("attach", current.get("attach", True))
    if not isinstance(attach, bool):
        raise EstimateRejected(BAD_ATTACH)
    out = dict(current)
    out["budget"] = inp.model_dump(mode="json")
    out["budget_result"] = compute(inp, settings).model_dump(mode="json")
    out["body_basis"] = basis
    out["account"] = account
    out["attach"] = attach
    return out


def new_content(
    settings: BudgetSettings, *, months: int | None = None, account: str = "", has_amount: bool
) -> dict[str, Any]:
    """새 산출내역 — 연구기간은 과제 날짜가 꼭 달 단위일 때 그 달 수를 먼저 넣어 둔다(고칠 수
    있다). 제안서에 손으로 적은 금액이 이미 있으면 본문 금액은 '넣지 않음'에서 시작한다(적은 값을
    말없이 덮지 않는다) — 없으면 '실제 소요예산'."""
    try:
        account = _account(account)
    except EstimateRejected:
        account = ""
    return build_content(
        settings,
        None,
        {
            "budget": {"months": str(months) if months else ""},
            "body_basis": "none" if has_amount else "net",
            "account": account,
            "attach": True,
        },
    )


def guard(
    settings: BudgetSettings, current: Mapping[str, Any] | None, incoming: Mapping[str, Any]
) -> dict[str, Any]:
    """공용 문서 경로의 저장 규칙 — 만들기는 거절, 고치기는 화면과 같은 규칙(`build_content`).
    본문 금액은 이 경로로 바뀌지 않는다(산출내역 화면의 [저장]만 제안서에 써 넣는다)."""
    if current is None:
        raise GuardRejected(CREATE_REFUSED)
    try:
        return build_content(settings, current, incoming)
    except EstimateRejected as exc:
        raise GuardRejected(str(exc)) from None


def read_content(raw: Mapping[str, Any] | None, settings: BudgetSettings) -> EstimateContent:
    """저장된 내용 → EstimateContent. 결과는 저장된 입력에서 다시 계산한다(저장된 결과 칸을 믿지
    않는다). 입력이 깨졌으면 빈 입력으로 연다(문서는 열린다)."""
    raw = raw if isinstance(raw, Mapping) else {}
    try:
        inp = clean_input(raw.get("budget"), settings, drop_empty=True)
    except EstimateRejected:
        inp = BudgetInput()
    basis = raw.get("body_basis")
    account = raw.get("account")
    return EstimateContent(
        budget=inp,
        budget_result=compute(inp, settings),
        body_basis=basis if basis in BODY_BASES else "none",
        account=account[:MAX_ACCOUNT] if isinstance(account, str) else "",
        attach=raw.get("attach") is not False,
    )


def for_plan(inp: BudgetInput, settings: BudgetSettings) -> dict[str, Any]:
    """연구계획서로 넘길 입력 — 산식으로 낸 줄 금액(수량 × 단가·외부인건비)을 금액 칸에 적어 둔다.
    연구계획서의 엔진은 그 두 비목의 금액 칸만 읽는다(직전 버전의 코드도 같은 합계를 낸다)."""
    result = compute(inp, settings)

    def filled(rows: Sequence[Any], amounts: Sequence[int | None]) -> list[Any]:
        return [
            row.model_copy(update={"amount": str(amount)})
            if amount is not None and not str(row.amount or "").strip()
            else row
            for row, amount in zip(rows, amounts, strict=True)
        ]

    out = inp.model_copy(
        update={
            "external": filled(inp.external, result.external_amounts),
            "equipment": filled(inp.equipment, result.equipment_amounts),
        }
    )
    return out.model_dump(mode="json")


# ── 본문 "소요예산(추정액)" ─────────────────────────────────
def body_block(*, status: str, draft_version: int, legacy: bool, working: bool) -> str | None:
    """제안서 요청의 양식 칸(소요예산)을 지금 고칠 수 없는 까닭 — 고칠 수 있으면 None.
    (`RunManager.regenerate` 의 "입력만 저장" 갈래가 거절하는 상태와 같은 순서.)"""
    if legacy:
        return "legacy"
    status = review_flow.normalize_status(status)
    if status in review_flow.REVIEWING:
        return "reviewing"
    if status in ("queued", "running"):
        return "busy"
    if draft_version < 1:
        return "no_draft"
    if not review_flow.can_edit(status):
        return "not_editable"  # 초안은 있는데 멈춘 제안서 등 — 편집할 수 없는 상태
    if working:
        return "working"
    return None


def same_account(a: str, b: str) -> bool:
    """예산과목이 같은가 — 공백만 다른 것은 같다(제안서 쪽 저장도 공백만 바뀐 것은 바뀌지 않은
    것으로 본다)."""
    return " ".join((a or "").split()) == " ".join((b or "").split())


def sync_message(before: Budget, after: Budget) -> str:
    """제안서 본문 칸을 실제로 고쳐 쓴 뒤의 한 줄 — 무엇을 무엇으로 바꿨는지. 바뀐 것이 없으면
    빈 글."""
    parts: list[str] = []
    old, new = before.amount_thousand_krw, after.amount_thousand_krw
    if new != old and new is not None:
        parts.append(
            f"본문 소요예산에 {money(new)}을 넣었습니다."
            if old is None
            else f"본문 소요예산을 {money(old)}에서 {money(new)}으로 바꿨습니다."
        )
    if not same_account(before.account, after.account):
        had = bool(before.account.strip())
        parts.append(f"본문 예산과목을 {'바꿨' if had else '넣었'}습니다.")
    return " ".join(parts)


def block_message(code: str) -> str:
    return BLOCK_MESSAGES.get(code, BLOCK_MESSAGES["failed"])


def body_state(
    content: EstimateContent,
    *,
    run_found: bool,
    run_amount: int | None = None,
    run_account: str = "",
) -> dict[str, Any]:
    """본문 금액이 실제로 제안서에 들어가 있는가 — 화면이 그대로 보이는 상태와 문구.
    state: matched(들어가 있다) · differs(산출내역과 다르다) · unknown(고른 금액을 낼 수 없다) ·
    manual(넣지 않음을 골랐다) · no_run(제안서가 없다)."""
    wanted = body_amount(content.budget_result, content.body_basis)
    out: dict[str, Any] = {
        "basis": content.body_basis,
        "basis_label": BODY_LABELS[content.body_basis],
        "wanted": wanted.amount,
        "wanted_text": money(wanted.amount),
        "current": run_amount if run_found else None,
        "current_text": money(run_amount) if run_found else EMPTY,
        "current_account": run_account if run_found else "",
    }
    if not run_found:
        return out | {"state": "no_run", "message": BLOCK_MESSAGES["no_run"]}
    account_differs = bool(content.account) and not same_account(content.account, run_account)
    account_hint = "예산과목이 제안서와 다릅니다 — [저장]하면 맞춥니다."
    if content.body_basis == "none":
        message = (
            f"본문 소요예산(추정액)은 입력 화면에서 적은 값을 그대로 씁니다(지금 "
            f"{money(run_amount) if run_amount is not None else '빈칸'})."
        )
        if account_differs:
            message += f" {account_hint}"
        return out | {"state": "differs" if account_differs else "manual", "message": message}
    if wanted.amount is None and account_differs:  # 금액은 몰라도 예산과목은 맞출 수 있다
        return out | {"state": "differs", "message": f"{wanted.reason} {account_hint}"}
    if wanted.amount is None:
        return out | {"state": "unknown", "message": wanted.reason}
    if run_amount == wanted.amount and not account_differs:
        return out | {
            "state": "matched",
            "message": f"본문 소요예산(추정액)에 {money(run_amount)}이 들어가 있습니다.",
        }
    if run_amount != wanted.amount:
        now = money(run_amount) if run_amount is not None else "빈칸"
        message = (
            f"본문 금액이 산출내역과 다릅니다 — 본문 {now}, 산출내역 {money(wanted.amount)}. "
            "[저장]하면 산출내역 금액으로 맞춥니다."
        )
    else:
        message = account_hint
    return out | {"state": "differs", "message": message}
