"""예상 연구비(안)의 "유사과제 연구비 참고" (ADR 0118) — 산출내역 문서 `meta.budget_reference` 의
꼴.

서버만 쓴다(사람 입력으로 받지 않는다). 읽을 때는 이 모델로 다시 맞추고, 맞지 않으면 없는 것으로
본다. 금액은 **천원**(원 단위 값에서 천원 미만 버림). 제목·연구비 글자는 수집 문서의 글(비신뢰)이다.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# check = 값이 지나치게 작거나 크다(0·음수 포함) / unreadable = 정수가 아니다
ValueState = Literal["ok", "check", "unreadable"]
# found: 유사과제 표를 봤다 / no_rows: 표에 비슷한 과제가 하나도 없다
ReferenceStatus = Literal["found", "no_rows"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


class ReferenceValue(_Model):
    """자료 하나에 적힌 연구비."""

    doc_id: str  # 저장만 한다 — 화면 응답에는 내지 않는다
    title: str
    year: int | None = None
    kind: str  # 자료 종류 (사내 과제 목록 · 공시 요약문)
    amount: int | None = None  # 천원 — state 가 ok 일 때만
    checked_krw: int | None = None  # 원 — state 가 check 일 때 적힌 값 그대로
    budget_text: str = ""  # 원문에 적힌 글자 (공시 요약문)
    status: str = ""  # 수행 상태 (있으면)
    state: ValueState = "ok"


class ReferenceItem(ReferenceValue):
    """근거 과제 하나 — 대표 값 + 같은 과제의 다른 값(다른 연도·다른 자료)."""

    similar: bool = False  # [유사함]으로 본 과제 / False 면 표에 나온 사내 과제
    others: list[ReferenceValue] = Field(default_factory=list)
    others_hidden: int = 0  # 상한을 넘어 싣지 않은 다른 값


class ReferenceStats(_Model):
    count: int
    min: int
    max: int
    median: int


class BudgetReference(_Model):
    found_at: str
    status: ReferenceStatus = "found"
    items: list[ReferenceItem] = Field(default_factory=list)
    stats: ReferenceStats | None = None  # 쓰는 값이 3건 이상일 때만
    similar_used: int = 0  # 쓰는 값 가운데 [유사함]으로 본 과제
    table_used: int = 0  # 넓혀서 넣은, 표에 나온 사내 과제
    widened: bool = False
    excluded: int = 0  # 값이 지나치게 작거나 커서 뺀 과제
    unreadable: int = 0  # 적힌 값이 숫자가 아니라 뺀 과제
    partly_checked: int = 0  # 쓰는 값이 있지만 다른 연도·자료의 값은 확인이 필요한 과제
    items_hidden: int = 0  # 상한을 넘어 싣지 않은 과제 (통계에는 들었다)
    chosen_unread: int = 0  # 상한을 넘어 읽지 않은, 따로 고른 과제
    without_value: int = 0  # 연구비가 적혀 있지 않은 사내 과제
    min_krw: int = 0  # 찾을 때 쓴 하한·상한 (원)
    max_krw: int = 0
