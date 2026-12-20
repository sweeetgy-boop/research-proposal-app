"""사용 실적 집계 (ADR 0101) — 관리자 화면 "사용 실적" 탭의 모양.

새로 쌓는 사용 기록은 없다. 이미 저장된 것(제안서 상태 파일·작업 문서·과제 파일·② 선택 기록·
오류·건의 접수)에서 **건수만** 센다. 이 모듈의 모델에는 소유자 키·제목·과제명·본문이 들어갈 자리가
없다 — 사건(`UsageMark`)의 소유자 키는 서로 다른 사람 수를 세는 데만 쓰이고 결과(`UsageSummary`)로
나가지 않는다.

U8 시범운영 측정(`models/usage.py`, run 의 usage.json)과는 다른 것이다 — 이름이 겹치지 않게
`usage_stats` 로 둔다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

UsageGroup = Literal["day", "week", "month"]
MarkKind = Literal["created", "finalized", "touched", "similar", "deadline"]
AccountKind = Literal["staff", "guest", "admin", "other"]

GROUPS: tuple[UsageGroup, ...] = ("day", "week", "month")
MAX_DAYS_LIMIT = 366  # 설정으로도 넘길 수 없는 최대 기간(일)


class UsageSettings(BaseModel):
    """`config/usage.yaml` — 모르는 키는 시작할 때 거절된다(config_loader.feature_config)."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    default_days: int = Field(default=30, ge=1, le=MAX_DAYS_LIMIT)  # 기간을 안 주면 최근 n일
    default_group: UsageGroup = "day"  # 묶음을 안 주면
    max_days: int = Field(default=MAX_DAYS_LIMIT, ge=1, le=MAX_DAYS_LIMIT)  # 한 번에 볼 최대 기간
    memo_seconds: int = Field(default=60, ge=0, le=3600)  # 같은 질의를 다시 읽지 않는 시간


@dataclass(frozen=True)
class Period:
    """한국 날짜 기간 — 양끝 포함."""

    since: date
    until: date

    @property
    def days(self) -> int:
        return (self.until - self.since).days + 1

    def holds(self, day: date) -> bool:
        return self.since <= day <= self.until


@dataclass(frozen=True)
class UsageMark:
    """저장된 기록 하나에서 읽은 사건 하나 (한국 날짜).

    - created: 제안서(doc_kind="proposal")·작업 문서(doc_kind=종류)를 만들었다
    - finalized: 제안서를 마무리했다
    - touched: 제안서·작업 문서를 고쳤다(마지막 저장 시각)
    - similar: ② 유사과제 확인 한 번([선택 적용] 또는 생성 요청 한 번) — 소유자 모름
    - deadline: 착수일·완료예정일을 정한 과제(과제의 마지막 저장 시각)

    owner 는 소유자 키(폴더 이름) — 사람 수를 셀 때만 쓰고 밖으로 내보내지 않는다. repr 에도 없다.
    """

    day: date
    kind: MarkKind
    doc_kind: str = ""
    owner: str | None = field(default=None, repr=False)


class UserCounts(BaseModel):
    total: int = 0
    staff: int = 0
    guest: int = 0
    admin: int = 0


class DocCount(BaseModel):
    kind: str
    label: str
    count: int | None  # None = 셀 수 없음(과제 폴더가 꺼져 있다)


class FeatureCount(BaseModel):
    feature: str
    label: str
    count: int | None  # None = 셀 수 없음(그 기록이 없다·과제 폴더가 꺼져 있다)


class SeriesRow(BaseModel):
    start: date
    end: date
    users: int
    proposals: int
    documents: int | None  # 작업 문서 만든 건수 — 과제 폴더가 꺼져 있으면 None


class ProposalCounts(BaseModel):
    created: int = 0
    finalized: int = 0


class UsageSummary(BaseModel):
    """한 기간의 사용 실적 — 건수만. 소유자 키·제목·본문 없음."""

    since: date
    until: date
    group: UsageGroup
    include_test: bool = False
    users: UserCounts
    proposals: ProposalCounts
    documents: list[DocCount]
    features: list[FeatureCount]
    series: list[SeriesRow]
    work_docs: bool = True  # False = 과제 폴더가 꺼져 작업 문서를 세지 않았다
    # 오류·건의 `{"bug": n, "idea": n}` — 그 기능이 꺼져 있거나 읽지 못하면 None(빈칸)
    feedback: dict[str, int] | None = None
