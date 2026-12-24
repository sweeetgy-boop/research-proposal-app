"""연구과제 타당성 검토서 (ADR 0094) — 수행기준 별지 제2호서식 `standard_annex02` + 화면용 덧붙임.

- 서식 칸의 값(`values`)은 `config/forms/standard_annex02.yaml` 의 항목 key 를 쓴다. 한글 파일에는
  이것만 들어간다. **검토결과 등급(`grade`)은 blank** — 앱이 채우지 않는다(확정은 검토자).
- 화면에만 보이는 것: 참고 등급 제안(`suggested_grade`·`grade_reason` — "참고 제안"), 세칙 제14조①
  4개 기준 표(`criteria`), 세칙 제13조② 필수 기재사항 점검(`required`), 중복성 표(`overlap` —
  유사과제 엔진 결과 그대로), 보완 권고(`advice`), 안내(`notices`).
- **자가 점검**(`SelfCheck`)은 같은 내용에서 등급·사유를 뺀 모양이다 — 그 칸이 모델에 아예 없다.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Grade = Literal["A", "B", "C"]
GRADES: tuple[str, ...] = ("A", "B", "C")
# 별지 제2호서식 범례를 짧게
GRADE_LABELS: dict[str, str] = {
    "A": "반드시 연구과제로 수행할 필요가 있는 제안",
    "B": "수행 여부를 세부적으로 검토할 필요가 있는 제안",
    "C": "A·B등급 이외의 제안으로 연구과제로 부적합한 제안",
}

CriterionKey = Literal["scope", "overlap", "method", "practical"]
# 세칙 제14조① 1~4호 (항목 이름)
CRITERIA: tuple[tuple[str, str], ...] = (
    ("scope", "연구과제 제안범위의 적정성"),
    ("overlap", "추진하였거나 추진 중인 연구과제와의 중복 여부"),
    ("method", "연구수행 방법의 적정성"),
    ("practical", "연구결과물을 반영한 실용화 추진 여부"),
)
CRITERIA_BASIS = "세칙 제14조①"

# met·partly·not_met·unknown = AI 참고 판단(1·3·4호).
# needs_check·partial_overlap·no_overlap = '중복 여부'(2호) 전용 — 유사과제 엔진 결과로만 정한다
# (규칙, AI 가 쓰지 않는다)
Verdict = Literal[
    "met", "partly", "not_met", "unknown", "needs_check", "partial_overlap", "no_overlap"
]
AI_VERDICTS: frozenset[str] = frozenset({"met", "partly", "not_met", "unknown"})
VERDICT_LABELS: dict[str, str] = {
    "met": "충족",
    "partly": "일부 충족",
    "not_met": "미흡",
    "unknown": "판단 보류",
    "needs_check": "확인 필요",
    "partial_overlap": "일부 겹침",
    "no_overlap": "확인된 유사 과제 없음",
}

RequiredKey = Literal["method", "content", "necessity", "utilization", "effects", "budget"]
RequiredStatus = Literal["filled", "partial", "missing"]
REQUIRED_BASIS = "세칙 제13조②"
REQUIRED_STATUS_LABELS: dict[str, str] = {
    "filled": "기재됨",
    "partial": "일부 빈칸",
    "missing": "누락",
}

AiStatus = Literal["ok", "failed", "skipped"]
OverlapStatus = Literal["checked", "failed", "skipped"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FeasibilitySettings(_Model):
    """`config/feasibility.yaml`."""

    enabled: bool = True
    # 자가 점검도 사번 계정(과 관리자)만 — false 면 공용 계정도 자기 제안서를 점검할 수 있다
    self_check_staff_only: bool = True
    max_upload_bytes: int = Field(default=20 * 1024 * 1024, ge=1024, le=20 * 1024 * 1024)
    # 격리 자식(올린 제안서 HWPX 파서)을 동시에 몇 개까지 띄우나 — 넘는 올리기는 차례를 기다린다
    max_parallel: int = Field(default=2, ge=1, le=16)
    # 차례를 기다리는 시간 상한(초) — 넘으면 "지금 올리는 파일이 많습니다"(503) (ADR 0113)
    queue_wait_sec: float = Field(default=20.0, gt=0, le=120)
    max_item_chars: int = Field(default=3000, ge=200, le=20_000)  # AI 에 보내는 항목 하나의 글자 수
    max_overlap_rows: int = Field(default=10, ge=0, le=30)  # AI 에 보내는 중복성 행 수
    max_opinions: int = Field(default=6, ge=1, le=20)  # 칸 하나에 남기는 AI 의견 문장 수
    max_tokens: int = Field(default=4000, ge=500, le=32_000)


class CriterionRow(_Model):
    """제14조① 기준 하나 — 충족 여부는 **참고 판단**(AI), 근거 문장과 근거가 된 제안서 항목."""

    key: CriterionKey
    label: str
    verdict: Verdict = "unknown"
    verdict_label: str = VERDICT_LABELS["unknown"]
    reason: str = ""
    basis: list[str] = Field(default_factory=list)  # 제안서 항목 key (bylaw_annex02)
    basis_titles: list[str] = Field(default_factory=list)  # 그 항목의 화면 이름
    rows: list[str] = Field(default_factory=list)  # 근거가 된 중복성 행 doc_id (overlap 기준)


class RequiredCheck(_Model):
    """제13조② 필수 기재사항 하나 — 제안서 값에서 빈 항목을 찾은 결과(규칙)."""

    key: RequiredKey
    label: str
    status: RequiredStatus
    status_label: str
    items: list[str] = Field(default_factory=list)  # 이 사항을 적는 제안서 항목 key
    empty: list[str] = Field(default_factory=list)  # 그 가운데 빈 항목 key
    empty_titles: list[str] = Field(default_factory=list)


class OverlapRow(_Model):
    """중복성 표 한 줄 — 유사과제 엔진(PrecheckOverlap) 결과 그대로. 화면은 doc_id 를 보이지 않는다
    (제목·자료원 이름·원문 링크 — DocRef 모양)."""

    doc_id: str
    title: str
    source: str = ""
    source_label: str = ""
    url: str | None = None
    tier: str = ""
    similarity: float = 0.0
    rerank_score: float | None = None
    blocking: bool = False  # 엔진의 차단(확인 필요) 판정
    judgment: str | None = None  # same | partial | different (AI 같음 판정)
    judgment_label: str = ""
    similar: bool = False  # 유효 [유사함] (제안자 선택, 없으면 AI 판정 기본 선택)
    status: str | None = None  # 사내 과제 기록의 상태
    keywords: list[str] = Field(default_factory=list)


class Opinion(_Model):
    """AI 의견 한 문장과 그 근거(제안서 항목 key·중복성 행 doc_id)."""

    text: str
    basis: list[str] = Field(default_factory=list)
    rows: list[str] = Field(default_factory=list)


class AiInfo(_Model):
    status: AiStatus = "skipped"
    reason: str = ""  # 화면 안내 (내부 코드·모델 이름 없음)
    dropped: int = 0  # 근거가 없거나 지어낸 수치가 있어 버린 문장 수


class ReviewBody(_Model):
    """검토서·자가 점검이 함께 쓰는 내용 (등급 없음)."""

    origin: Literal["run", "upload"]
    proposal_title: str = ""
    proposal: dict[str, Any] = Field(default_factory=dict)  # 제안서 항목 값 (bylaw_annex02)
    proposal_not_found: list[str] = Field(default_factory=list)  # 올린 파일에서 못 찾은 항목 key
    criteria: list[CriterionRow] = Field(default_factory=list)
    required: list[RequiredCheck] = Field(default_factory=list)
    overlap: list[OverlapRow] = Field(default_factory=list)
    overlap_status: OverlapStatus = "skipped"
    necessity: list[Opinion] = Field(default_factory=list)
    rd_cost: list[Opinion] = Field(default_factory=list)
    advice: list[Opinion] = Field(default_factory=list)  # 보완 권고
    ai: AiInfo = Field(default_factory=AiInfo)
    notices: list[str] = Field(default_factory=list)


class FeasibilityReview(ReviewBody):
    """타당성 검토서 — 검토서 화면에만 보이는 참고 등급 제안이 더 있다."""

    suggested_grade: Grade | None = None  # 참고 제안 (확정 칸은 서식의 blank — 늘 빈칸)
    grade_reason: str = ""
    grade_basis: list[str] = Field(default_factory=list)

    @field_validator("suggested_grade", mode="before")
    @classmethod
    def _grade(cls, value: object) -> object:
        if value is None or value == "":
            return None
        text = str(value).strip().upper()
        if text not in GRADES:
            raise ValueError("등급은 A·B·C 가운데 하나입니다.")
        return text


class SelfCheck(ReviewBody):
    """제출 전 자가 점검 — 등급·사유 칸이 없다(어떤 입력에서도 나가지 않는다)."""
