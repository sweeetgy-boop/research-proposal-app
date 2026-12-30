"""편집 화면의 칸 판정 (ADR 0132) — 순수 함수. 어느 칸을 고칠 수 있는가와 그 까닭.

칸 목록을 여기서 만들지 않는다: 서식 등록(`FormSpec` 의 kind·blank)과, 부르는 쪽(조립)이 넘기는
기존 저장 규칙의 상수(`rules/plans` 의 SIGN_KEYS·APP_KEYS, `rules/plan_budget.BUDGET_KEYS`), 렌더
설정(`slots.yaml text`)에서만 판정한다. 규칙 쪽 상수가 바뀌면 화면의 판정도 함께 바뀐다.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field

from rra.domain.models.edit_doc import CellState, Shape
from rra.domain.models.form import MAX_TITLE, FormSection
from rra.domain.rules import review_flow

SEAL = "서명·날인 칸이라 비워 둡니다."
PERSONAL = "마무리할 때 적는 칸이며 저장하지 않습니다."
CONFIRMED = "사람이 확정하는 칸이라 비워 둡니다."
COMPUTED = "연구개발비 입력에서 계산하는 칸입니다."
APP_FILLED = "유사과제 확인 결과로 앱이 채우는 칸입니다."
BY_APP = "앱이 정하는 칸이라 볼 수만 있습니다."
FROM_REQUEST = "제안 입력에서 고치는 칸입니다."
FROM_CHOICE = "마무리 단계에서 고르는 칸입니다."

LOCK_WRITING = "초안을 작성하고 있습니다. 끝나면 고칠 수 있습니다."
LOCK_REVIEW = "AI 검토 중입니다. 끝나면 고칠 수 있습니다."
LOCK_NO_DRAFT = "초안이 완성된 뒤 고칠 수 있습니다."
LOCK_LEGACY = "이전 양식으로 만든 제안서라 볼 수만 있습니다."
NOT_WRITTEN = "아직 작성되지 않은 항목입니다. 기존 화면에서 먼저 작성해 주십시오."
UNREADABLE = "내용을 읽지 못한 칸이라 볼 수만 있습니다."
UNREADABLE_DOC = "문서의 내용을 읽지 못해 볼 수만 있습니다."
OLD_VERSION = "이전 버전이라 볼 수만 있습니다."

MAX_NAME = MAX_TITLE  # 칸·행·열 이름의 글자 수

Verdict = tuple[CellState, str]
OPEN: Verdict = (CellState.EDITABLE, "")


@dataclass(frozen=True)
class CellRules:
    """작업 문서 종류 하나의 저장 규칙이 정한 칸 — 그 규칙의 상수를 그대로 넘긴다."""

    app: frozenset[str] = frozenset()  # 앱이 채우고 저장 때 지금 값을 지키는 칸
    computed: frozenset[str] = frozenset()  # 저장 때 다시 계산하는 칸
    signature: frozenset[str] = frozenset()  # 저장 때 늘 비우는 칸
    reasons: Mapping[str, str] = field(default_factory=dict)  # {칸: 까닭} — 없으면 아래 문구


def shape_of(section: FormSection) -> Shape:
    return {
        "text": "line",
        "paragraphs": "lines",
        "table": "table",
        "choice": "choice",
        "blank": "blank",
    }[section.kind]  # type: ignore[return-value]


def form_cell(section: FormSection, rules: CellRules) -> Verdict:
    """서식 값을 두는 작업 문서의 칸."""
    said = rules.reasons.get(section.key, "")
    if section.kind == "blank":
        return CellState.SIGNATURE, said or SEAL
    if section.key in rules.signature:
        return CellState.SIGNATURE, said or CONFIRMED
    if section.key in rules.computed:
        return CellState.COMPUTED, said or COMPUTED
    if section.key in rules.app:
        return CellState.FIXED, said or APP_FILLED
    return OPEN


def proposal_cell(
    section: FormSection,
    *,
    body: Collection[str],
    personal: Collection[str],
    chosen: Collection[str],
) -> Verdict:
    """제안서의 칸. body = 초안 문장이 들어가는 칸(slots.yaml text), personal = 저장하지 않는
    제안자 정보 칸, chosen = 마무리 때 고른 값이 들어가는 글 칸(전략방향·전략과제)."""
    if section.kind == "blank":
        return CellState.SIGNATURE, SEAL
    if section.key in personal:
        return CellState.SIGNATURE, PERSONAL
    if section.kind == "choice" or section.key in chosen:
        return CellState.FIXED, FROM_CHOICE
    if section.key in body:
        return OPEN
    return CellState.FIXED, FROM_REQUEST


def proposal_lock(status: str, version: int, *, legacy: bool) -> str:
    """제안서 전체를 지금 고칠 수 없는 까닭(화면 문구). 고칠 수 있으면 빈 글. 판정은 검토 흐름의
    규칙(`review_flow`) 그대로이고 여기서는 문구만 고른다(상태 이름을 화면에 내지 않는다)."""
    status = review_flow.normalize_status(status)
    if legacy:
        return LOCK_LEGACY
    if status in review_flow.REVIEWING:
        return LOCK_REVIEW
    if status in ("queued", "running"):
        return LOCK_WRITING
    if version < 1 or not review_flow.can_edit(status):
        return LOCK_NO_DRAFT
    return ""
