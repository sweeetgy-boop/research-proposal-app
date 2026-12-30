"""문서 다듬기 — 사용자가 올린 제안서 HWPX 를 별지 제2호서식 항목으로 옮겨 점검하고, 받아들인 초안만
최종 글에 넣는다 (ADR 0099).

작업 문서 하나(종류 `refined_proposal`, 서식 없음)의 내용(`WorkDoc.content`)은 `RefineContent`:

- `original` — 올린 파일에서 읽은 항목 값(별지 제2호 key, `forms.normalize` 모양).
  **바뀌지 않는다.**
- `not_found` — 파일에서 항목 제목을 찾지 못한 항목 key.
- `check` — 규칙 점검 결과(`domain/rules/refine.check` — AI 없이). 항목마다 문제 목록.
- `draft` — AI 보완 초안(사용자가 [보완 초안 받기]를 눌렀을 때만). 검증을 지난 문장만 남는다.
- `decisions` — 항목별 결정(받아들이기·원문 유지·직접 고치기). 사람이 바꾸는 것은 이것뿐이다.
- `final` — 원문·초안·결정에서 도메인 함수(`rules/refine.build_final`)가 만든 최종 글. 내려받는
  한글 파일은 이 값만 채운다.

올린 글·AI 글은 비신뢰 텍스트다 — 화면은 글자로만 그리고 AI 에는 비신뢰 구획으로 보낸다.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ProblemKind = Literal["missing", "grounds", "format"]
PROBLEM_LABELS: dict[str, str] = {
    "missing": "빠진 항목",
    "grounds": "근거 부족",
    "format": "형식 문제",
}
DraftStatus = Literal["ok", "failed", "skipped"]
DecisionChoice = Literal["accept", "keep", "edit"]
DECISION_LABELS: dict[str, str] = {
    "accept": "받아들임",
    "keep": "원문 유지",
    "edit": "직접 고침",
}


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RefineSettings(_Model):
    """`config/refine.yaml`."""

    enabled: bool = True
    max_upload_bytes: int = Field(default=20 * 1024 * 1024, ge=1024, le=20 * 1024 * 1024)
    # 격리 자식(올린 제안서 HWPX 파서)을 동시에 몇 개까지 띄우나 — 넘는 올리기는 차례를 기다린다
    max_parallel: int = Field(default=2, ge=1, le=16)
    # 차례를 기다리는 시간 상한(초) — 넘으면 "지금 올리는 파일이 많습니다"(503) (ADR 0113)
    queue_wait_sec: float = Field(default=20.0, gt=0, le=120)
    max_item_chars: int = Field(default=3000, ge=200, le=20_000)  # AI 에 보내는 항목 하나의 글자 수
    max_draft_items: int = Field(default=8, ge=1, le=30)  # AI 초안을 받는 항목 수 상한
    max_sentence_chars: int = Field(default=180, ge=40, le=1000)  # 긴 문장 기준 (style 과 같다)
    max_edit_chars: int = Field(default=20_000, ge=100, le=20_000)  # 직접 고친 글 한 항목 상한
    max_tokens: int = Field(default=4000, ge=500, le=32_000)


class Problem(_Model):
    """항목 하나의 문제 — 판정이 아니라 **표시**다(확인할 곳을 알려 준다)."""

    kind: ProblemKind
    kind_label: str
    text: str  # 한국어 설명 (내부 코드 없음)
    sentence: int | None = None  # 몇 번째 문장(0부터) — 항목 전체면 None
    excerpt: str = ""  # 그 문장의 앞부분 (화면에서 위치를 보이는 용도)


class ItemCheck(_Model):
    """서식 항목 하나의 점검 결과."""

    key: str
    title: str
    group: str = ""
    kind: str  # 서식 항목 종류 (text·paragraphs·choice)
    required: bool = False
    problems: list[Problem] = Field(default_factory=list)
    guide: str = ""  # 무엇을 써야 하는지·무엇을 덧붙일지 안내 (규칙 문장 — AI 아님)


class RequiredItem(_Model):
    """세칙 제13조② 필수 기재사항 하나 (B1 규칙 `feasibility.required_checks` 결과의 요약)."""

    label: str
    status: str  # filled | partial | missing
    status_label: str
    empty_titles: list[str] = Field(default_factory=list)


class CheckReport(_Model):
    items: list[ItemCheck] = Field(default_factory=list)
    required: list[RequiredItem] = Field(default_factory=list)
    counts: dict[str, int] = Field(default_factory=dict)  # {missing, grounds, format}


class ItemDraft(_Model):
    """AI 보완 초안 — 항목 하나. 검증을 지난 문장만. `dropped` 는 버린 문장 수."""

    key: str
    value: Any = None  # text → str, paragraphs → list[str]
    dropped: int = 0


class DraftOutcome(_Model):
    status: DraftStatus
    reason: str = ""  # 실패·생략 사유 (화면 문구)
    items: dict[str, ItemDraft] = Field(default_factory=dict)
    asked: list[str] = Field(default_factory=list)  # AI 에 보낸 항목 key
    dropped: int = 0  # 버린 문장 수 (모든 항목)
    model: str = ""  # 응답한 쪽 (외부·로컬 — 화면에는 "AI" 로만)
    made_at: str = ""
    # 답을 낸 모델(이름표·대신했는지) — 내용에는 저장하지 않고 meta 로 옮긴다 (rules/ai_record)
    made_by: dict[str, Any] | None = Field(default=None, exclude=True, repr=False)


class Decision(_Model):
    choice: DecisionChoice
    value: Any = None  # choice=edit 일 때 사람이 고친 글(또는 선택지 key 목록)


class RefineContent(_Model):
    """작업 문서 내용. 이 모델로 저장한다 — 모르는 칸은 받지 않는다."""

    original: dict[str, Any]
    not_found: list[str] = Field(default_factory=list)
    # 제목은 찾았는데 값을 알아보지 못해 공용 입구가 비운 칸 {항목 key: 사유 코드}
    # (ParsedProposal.unclear)
    unclear: dict[str, str] = Field(default_factory=dict)
    truncated: bool = False
    check: CheckReport
    draft: DraftOutcome | None = None
    decisions: dict[str, Decision] = Field(default_factory=dict)
    final: dict[str, Any]
    source: dict[str, Any] = Field(default_factory=dict)
