"""연구계획서(세칙 별지 제3호서식)와 평가 기준 자가 점검(수행기준 별지 제4호서식) (ADR 0095).

- 연구계획서 문서(`research_plan`, 서식 `bylaw_annex03`) 내용:
  `{"values": 서식 칸 값, "budget": BudgetInput, "plan": PlanInfo, "source": {...}}`.
  `values` 의 연구개발비 칸(총괄표·당해연도 총괄표·소요명세서)은 **`budget` 에서 늘 다시 계산한다**
  (`domain/rules/plan_budget`). 선행연구 표·판정사유는 유사과제 엔진 결과로 앱이 채우고(지금 값
  유지), 중복성 여부 표시(서명하는 칸)·제출자 소속·직·성명·날인은 늘 빈칸.
- 자가 점검 문서(`plan_self_eval`, 서식 `standard_annex04`) 내용:
  `{"values": 서식 칸 값, "eval": SelfEval, "source": {...}}`. 점수는 **참고**다 — 서식의 종합 판정
  점수·판정·위원 서명·보안등급 칸은 blank(늘 빈칸), 화면의 합계는 "참고 합계".
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PLAN_FORM = "bylaw_annex03"
SELF_EVAL_FORM = "standard_annex04"
PROPOSAL_FORM = "bylaw_annex02"

# ── 수행기준 별지 제4호서식 평가 항목 (항목 이름·배점만 — 평가내용 문장은 옮기지 않는다) ──
EVAL_BASIS = "수행기준 별지 제4호서식"
# (서식 행 key, 화면 이름, 배점, 그 항목을 보는 연구계획서 항목 key)
EVAL_ITEMS: tuple[tuple[str, str, int, tuple[str, ...]], ...] = (
    ("title", "연구 과제명", 10, ("project_title",)),
    (
        "need_1",
        "연구개발 필요성 — 경제·기술·정책적 측면",
        10,
        ("importance_economic", "importance_technical"),
    ),
    (
        "need_2",
        "연구개발 필요성 — 안전 및 고객서비스 측면",
        10,
        ("importance_economic", "importance_technical", "importance_other"),
    ),
    ("need_3", "연구개발 필요성 — 기타 공사전략 연계 등", 10, ("importance_other",)),
    ("goal", "목표 및 내용", 10, ("final_goal", "yearly_goals")),
    (
        "system",
        "추진체계",
        10,
        ("dept_proposer", "dept_cooperating", "dept_user", "staff", "cooperation"),
    ),
    ("effect", "기대효과", 10, ("effect_economic", "effect_technical", "effect_other")),
    (
        "utilization",
        "활용방안",
        10,
        ("task_type", "utilization_methods", "utilization_plan", "dissemination"),
    ),
    ("plan", "연구추진 계획", 10, ("period", "schedule", "progress")),
    ("budget", "연구 개발비", 10, ("budget_total", "budget_year")),
)
EVAL_KEYS: tuple[str, ...] = tuple(k for k, *_ in EVAL_ITEMS)
# 빈칸 판정에 세지 않는 칸 — 그 칸만 차 있어서는 점수 대상이 아니다(근거로 가리킬 수는 있다).
# 연구기간은 과제 날짜로 앱이 채우는 칸이고, 날짜 범위로는 "연구추진계획이 적정한가"를 볼 수 없다
# (연구추진 계획은 추진일정·추진경과 가운데 하나가 차 있어야 점수 대상 — 메인 결정 2026-12-21).
EVAL_FILL_EXCLUDED: dict[str, tuple[str, ...]] = {"plan": ("period",)}


def eval_fill_keys(key: str, related: tuple[str, ...]) -> tuple[str, ...]:
    """그 평가 항목의 빈칸 판정에 세는 연구계획서 칸."""
    skip = EVAL_FILL_EXCLUDED.get(key, ())
    return tuple(k for k in related if k not in skip)


MAX_BUDGET_ROWS = 30  # 연구개발비 표 한 개의 행 수 상한 기본값
MIN_SCORE = 1  # 서식 눈금의 맨 아래(부적합 1점)
# 규정의 선정 기준 — 화면에 "참고" 문구로만 보인다(앱이 선정·보류를 판정하지 않는다)
SELECTION_NOTE = (
    "수행기준 별지 제4호서식은 위원별 종합점수 80점 이상을 '선정', 80점 미만을 '보류'로 적습니다. "
    "이 화면의 점수는 AI가 낸 참고 점수이며 판정이 아닙니다."
)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ── 설정 (config/plans.yaml) ────────────────────────────────
class PlansSettings(_Model):
    enabled: bool = True
    max_item_chars: int = Field(default=3000, ge=200, le=20000)  # AI 에 보내는 항목 하나의 글자
    max_sentences: int = Field(default=6, ge=1, le=20)  # AI 초안 한 칸의 문장 수 상한
    max_years: int = Field(default=5, ge=1, le=10)  # 연도별 목표 행 수 상한
    max_prior_rows: int = Field(default=8, ge=1, le=30)  # 선행연구 표에 옮기는 엔진 결과 행
    max_tokens: int = Field(default=4000, ge=500, le=32000)
    # 연구개발비 표 한 개의 행 수 상한 — 계산 경로·공용 PUT 저장 규칙이 같은 값을 쓴다
    max_budget_rows: int = Field(default=MAX_BUDGET_ROWS, ge=1, le=200)
    indirect_rate_percent: int = Field(default=5, ge=1, le=100)  # 과학문화활동비 상한(인건비의 %)


# ── 연구개발비 입력 (사람이 화면 표에 넣는다 — 금액은 모두 천원) ─────────
class LaborRow(_Model):
    """내부인건비 한 줄 — 금액 = 대표호봉(월) × 연구기간(개월) × 참여율(%)."""

    kind: str = Field(default="", max_length=40)  # 구분 (책임연구원·참여연구원 …)
    name: str = Field(default="", max_length=40)
    series: str = Field(default="", max_length=40)  # 직렬
    rank: str = Field(default="", max_length=40)  # 직급
    base: str = Field(default="", max_length=20)  # 대표호봉(월, 천원)
    rate: str = Field(default="", max_length=10)  # 참여율(%)
    note: str = Field(default="", max_length=80)


class ExternalRow(_Model):
    """외부인건비 한 줄 — 금액은 사람이 넣는다(산식이 규정에 없다)."""

    kind: str = Field(default="", max_length=40)
    name: str = Field(default="", max_length=40)
    series: str = Field(default="", max_length=40)
    rank: str = Field(default="", max_length=40)
    base: str = Field(default="", max_length=20)
    rate: str = Field(default="", max_length=10)
    amount: str = Field(default="", max_length=20)
    note: str = Field(default="", max_length=80)


class EquipmentRow(_Model):
    kind: str = Field(default="", max_length=40)
    item: str = Field(default="", max_length=80)
    spec: str = Field(default="", max_length=80)
    unit: str = Field(default="", max_length=20)
    quantity: str = Field(default="", max_length=20)
    price: str = Field(default="", max_length=20)
    amount: str = Field(default="", max_length=20)
    note: str = Field(default="", max_length=80)


class ActivityRow(_Model):
    basis: str = Field(default="", max_length=200)  # 산출근거
    amount: str = Field(default="", max_length=20)
    note: str = Field(default="", max_length=80)


class CommissionedRow(_Model):
    task: str = Field(default="", max_length=80)
    type: str = Field(default="", max_length=20)  # 용역/공동
    start: str = Field(default="", max_length=20)
    end: str = Field(default="", max_length=20)
    months: str = Field(default="", max_length=10)
    total: str = Field(default="", max_length=20)
    note: str = Field(default="", max_length=80)


class IndirectRow(_Model):
    item: str = Field(default="", max_length=80)
    basis: str = Field(default="", max_length=200)
    amount: str = Field(default="", max_length=20)
    note: str = Field(default="", max_length=80)


ACTIVITY_KEYS: tuple[str, ...] = ("domestic_travel", "conference", "printing", "advisory")
NONE_KEYS = ("internal", "external", "equipment", "activity", "commissioned", "indirect")
NoneKey = Literal["internal", "external", "equipment", "activity", "commissioned", "indirect"]


class BudgetInput(_Model):
    """연구개발비 입력. 빈 칸 = 모르는 값(합계도 빈칸), `none` 에 든 비목 = '해당 없음'(0)."""

    months: str = Field(default="", max_length=10)  # 연구기간(개월)
    internal: list[LaborRow] = Field(default_factory=list, max_length=200)
    external: list[ExternalRow] = Field(default_factory=list, max_length=200)
    equipment: list[EquipmentRow] = Field(default_factory=list, max_length=200)
    activity: dict[str, ActivityRow] = Field(default_factory=dict)
    commissioned: list[CommissionedRow] = Field(default_factory=list, max_length=200)
    indirect: list[IndirectRow] = Field(default_factory=list, max_length=200)
    none: list[NoneKey] = Field(default_factory=list, max_length=6)
    # 총괄표 '계' 열 — 한 해 과제면 당해연도와 같다. None 이면 과제 날짜로 정한다
    single_year: bool | None = None


# ── 연구개발비 계산 결과 ─────────────────────────────────────
class BudgetProblem(_Model):
    field: str  # 화면 칸 위치 ("months", "internal.0.rate" …)
    message: str


class BudgetLine(_Model):
    key: str  # 총괄표 행 key (labor_internal … total)
    title: str
    amount: int | None = None  # 천원 — None = 빈칸(모르는 값이 있다)
    missing: list[str] = Field(default_factory=list)  # 빈칸인 까닭 (화면 문구)


class BudgetResult(_Model):
    months: int | None = None
    months_source: Literal["input", "project", "none"] = "none"
    internal_amounts: list[int | None] = Field(default_factory=list)  # 내부인건비 줄마다
    lines: list[BudgetLine] = Field(default_factory=list)
    # 과학문화활동비 상한(천원 미만 버림) — 인건비 소계를 모르면 None
    indirect_cap: int | None = None
    indirect_over: bool = False  # 넣은 과학문화활동비가 상한을 넘는다 (경고 — 저장은 막지 않는다)
    single_year: bool = False
    problems: list[BudgetProblem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    proposal_budget: str = ""  # 제안서 소요예산(추정액) — 참고로만 보인다(총괄표에 넣지 않는다)
    # 금액이 어느 해의 것인가 — 총괄표 '연도별 1'·당해연도 칸은 1차년도 금액이다
    # ("1차년도(2027년) 기준")
    year_note: str = ""

    def line(self, key: str) -> BudgetLine | None:
        return next((ln for ln in self.lines if ln.key == key), None)


# ── 연구계획서 문서의 덧붙임 ─────────────────────────────────
class GoalHint(_Model):
    """정량 수치가 없어 비운 연도별 목표 칸의 안내 — 칸에는 넣지 않는다(화면에만)."""

    year: str
    draft: str = ""  # AI 가 쓴 목표 문장(수치 없음) — 참고
    hint: str


class PlanInfo(_Model):
    """화면에만 보이는 것 — 서식 칸이 아니다."""

    proposal_title: str = ""
    proposal_budget: str = ""  # 제안서 소요예산(추정액) — 참고
    overlap_status: Literal["checked", "failed", "skipped"] = "skipped"
    overlap_summary: str = ""
    overlap_reading: str = ""  # 앱이 본 중복 여부(참고) — 서식의 표시 칸은 서명하는 칸이라 비운다
    overlap_rows: list[dict] = Field(default_factory=list)  # 엔진 결과 행(OverlapRow 모양)
    goal_hints: list[GoalHint] = Field(default_factory=list)
    ai: dict = Field(default_factory=dict)  # {status, reason, dropped}
    notices: list[str] = Field(default_factory=list)
    drafted: list[str] = Field(default_factory=list)  # AI 초안이 들어간 항목 key
    carried: list[str] = Field(default_factory=list)  # 제안서에서 옮긴 항목 key
    from_project: list[str] = Field(default_factory=list)  # 과제 날짜에서 앱이 채운 항목 key


# ── 평가 기준 자가 점검 ──────────────────────────────────────
class EvalRow(_Model):
    key: str
    label: str
    points: int  # 배점
    score: int | None = None  # 참고 점수 — None = 빈칸(근거 없음·AI 실패)
    reason: str = ""
    basis: list[str] = Field(default_factory=list)  # 연구계획서 항목 key
    basis_titles: list[str] = Field(default_factory=list)
    advice: list[str] = Field(default_factory=list)  # 보완 권고
    empty: bool = False  # 그 항목을 볼 연구계획서 칸이 모두 비었다


class SelfEval(_Model):
    plan_title: str = ""
    rows: list[EvalRow] = Field(default_factory=list)
    reference_total: int | None = None  # 참고 합계 — 10개 항목 모두 점수가 있을 때만
    scored: int = 0  # 점수가 있는 항목 수
    max_total: int = 100
    selection_note: str = SELECTION_NOTE
    ai: dict = Field(default_factory=dict)
    notices: list[str] = Field(default_factory=list)
