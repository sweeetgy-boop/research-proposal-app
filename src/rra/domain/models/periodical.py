"""주간·월간 정기 보고서의 한 호 (ADR 0147).

호 하나 = 기간 하나. 번호(`id`)가 기간에서 정해져 같은 기간의 호가 둘 생기지 않는다. 주인이 없다 —
누가 만들고 고쳤는지는 소유자 키로만 적고 응답·화면·로그에 내보내지 않는다.

두 가지 셈을 나눈다: `version` 은 저장할 때마다 하나씩 느는 번호(모든 저장의 `base_version`),
`edition` 은 판(확정본 1판, 다시 고치면 2판). 호수(`number`)는 첫 확정 때 매기고 판이 바뀌어도 같다.

자료의 글(초록·보도자료 본문)은 `FoundItem.text` 로 메모리에만 있다. 저장하는 `NewsItem` 에는 그
글이 들어갈 자리가 없다.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rra.domain.models.periodical_content import Content
from rra.domain.models.periodical_diagram import ItemId, Measure

IssueKind = Literal["weekly", "monthly"]
ISSUE_KINDS: tuple[IssueKind, ...] = ("weekly", "monthly")
IssueStatus = Literal["draft", "fixed"]
DatePrecision = Literal["day", "month", "year"]
ISSUE_ID = r"^(?:weekly-\d{8}|monthly-\d{6})$"
FORMAT = 1  # 저장 모양의 판. 이보다 큰 것은 읽기만 한다
DEFAULT_COVER = "default"  # Cover.image — 기본 표지를 골랐다

IssueId = Annotated[str, Field(pattern=ISSUE_ID)]
Key = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
Sha = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Period(_Model):
    """주는 월요일~일요일, 달은 1일~말일. 양 끝 날짜를 포함한다."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: IssueKind
    start: date
    end: date

    @model_validator(mode="after")
    def _whole(self) -> Period:
        if self.kind == "weekly":
            whole = self.start.weekday() == 0 and self.end - self.start == timedelta(days=6)
        else:
            whole = (
                self.start.day == 1
                and (self.end + timedelta(days=1)).day == 1
                and (self.start.year, self.start.month) == (self.end.year, self.end.month)
            )
        if not whole:
            raise ValueError("주간은 월요일~일요일, 월간은 1일~말일이어야 합니다.")
        return self


# ── 자료 ─────────────────────────────────────────────────
class SourceDate(_Model):
    """자료원이 준 날짜. `precision` 은 자료원이 정말 아는 데까지 — "2026" 을 1월 1일로 채우지
    않는다. 모르면 셋 다 비운다."""

    raw: str = Field(default="", max_length=60)  # 받은 글자 그대로
    value: date | None = None  # 모르는 월·일은 1 — precision 과 함께만 읽는다
    precision: DatePrecision | None = None


class FoundItem(_Model):
    """자료원이 돌려준 한 건 — **저장하지 않는다**. `text` 는 초록·보도자료 본문."""

    source: Key  # 설정 sources[].id
    lane: Key
    title: str = Field(min_length=1, max_length=1000)
    outlet: str = Field(default="", max_length=300)  # 매체·기관·학술지
    published: SourceDate = Field(default_factory=SourceDate)
    url: str = Field(default="", max_length=2000)
    text: str = Field(default="", repr=False)
    field: str = Field(default="", max_length=40)  # 분야 id — 모르면 빈칸


FailReason = Literal["connection", "timeout", "refused", "quota", "no_key", "bad_answer"]


class SourceFailure(_Model):
    source: Key
    reason: FailReason


class SourceFind(_Model):
    """한 갈래를 찾은 결과. 0건인 자료원은 `asked` 에만, 묻지 못한 자료원은 `failed` 에도 있다."""

    items: list[FoundItem] = Field(default_factory=list)
    asked: list[Key] = Field(default_factory=list)
    failed: list[SourceFailure] = Field(default_factory=list)
    capped: list[Key] = Field(default_factory=list)  # 상한에 닿아 뒤를 받지 않은 자료원


class Fact(_Model):
    """그 글에 있는 수와 단위 — 앞뒤 글은 담지 않는다."""

    text: str = Field(max_length=60)  # 글에 적힌 꼴 "600 km"
    measure: Measure


class OtherPlace(_Model):
    """같은 소식이 실린 다른 곳."""

    outlet: str = Field(default="", max_length=300)
    url: str = Field(default="", max_length=2000)


class NewsItem(_Model):
    """저장하는 소식 한 건 — 제목·매체·날짜·링크·우리말 요약과 `facts` 뿐이다."""

    id: ItemId  # 이 호 안에서 바뀌지 않는 번호. 문장이 이것을 가리킨다
    source: Key
    lane: Key
    field: str = Field(default="", max_length=40)
    title: str = Field(min_length=1, max_length=1000)
    outlet: str = Field(default="", max_length=300)
    published: SourceDate
    url: str = Field(default="", max_length=2000)
    summary: str = Field(default="", max_length=1000)  # 비어 있으면 요약하지 못한 것
    facts: list[Fact] = Field(default_factory=list, max_length=200)
    also: list[OtherPlace] = Field(default_factory=list, max_length=20)


class LaneResult(_Model):
    """갈래마다 찾은 결과 — 못 찾은 것과 연결하지 못한 것을 나눈다."""

    lane: Key
    found: int = 0  # 기간 안이라 남은 건수
    asked: list[Key] = Field(default_factory=list)
    failed: list[SourceFailure] = Field(default_factory=list)
    capped: list[Key] = Field(default_factory=list)
    no_date: int = 0  # 날짜를 모르거나 정밀도가 모자라 뺀 것
    outside: int = 0  # 기간 밖
    merged: int = 0  # 같은 소식이라 합친 것
    over: int = 0  # 갈래마다 두는 상한을 넘어 뺀 것


# ── 표지 ─────────────────────────────────────────────────
class CoverTopic(_Model):
    """AI 가 낸 주제 후보."""

    id: Annotated[str, Field(pattern=r"^t[1-9]\d{0,3}$")]
    title: str = Field(max_length=60)
    subtitle: str = Field(default="", max_length=120)
    reason: str = Field(default="", max_length=400)
    items: list[ItemId] = Field(default_factory=list, max_length=20)  # 바탕 소식


class CoverImage(_Model):
    sha: Sha
    topic: str = ""
    width: int = 0
    height: int = 0
    cost_usd: float | None = None  # 단가를 모르면 None — 0 으로 적지 않는다
    notices: list[str] = Field(default_factory=list, max_length=10)  # "그림에 글자가 보입니다"
    created_at: str = ""


class Cover(_Model):
    topics: list[CoverTopic] = Field(default_factory=list, max_length=60)
    topic: str = ""  # 고른 후보
    title: str = Field(default="", max_length=60)  # 앱이 그림 위에 쓰는 글
    subtitle: str = Field(default="", max_length=120)
    images: list[CoverImage] = Field(default_factory=list, max_length=60)
    image: str = Field(default="", pattern=r"^(?:|default|[0-9a-f]{64})$")
    drawn: int = 0  # 그려 받은 장수 — 판이 바뀌어도 이어 센다


# ── 뒤에서 도는 일 ───────────────────────────────────────
JobKind = Literal["find", "write", "topics", "paint"]
JobStatus = Literal["running", "stopping", "done", "failed", "stopped", "interrupted"]
ACTIVE_JOB: tuple[JobStatus, ...] = ("running", "stopping")


class PeriodicalJob(_Model):
    id: str
    kind: JobKind
    status: JobStatus = "running"
    done: int = 0
    total: int = 0
    message: str = ""  # 화면에 그대로 보이는 말
    notices: list[str] = Field(default_factory=list, max_length=50)
    started_at: str = ""
    updated_at: str = ""


# ── 호 ───────────────────────────────────────────────────
class Issue(_Model):
    id: IssueId
    format: int = Field(default=FORMAT, ge=1)
    period: Period
    status: IssueStatus = "draft"
    version: int = Field(default=1, ge=1)
    number: int | None = Field(default=None, ge=1)  # 호수
    edition: int = Field(default=1, ge=1)
    published: int = Field(default=0, ge=0)  # 가장 새 확정본의 판. 0 이면 아직 없다
    created_by: str = Field(default="", repr=False)
    updated_by: str = Field(default="", repr=False)
    created_at: str = ""
    updated_at: str = ""
    fixed_at: str = ""
    found_at: str = ""  # 자료를 찾은 때. 비어 있으면 아직 찾지 않았다
    lanes: list[LaneResult] = Field(default_factory=list, max_length=20)
    items: list[NewsItem] = Field(default_factory=list, max_length=2000)
    next_item: int = Field(default=1, ge=1)
    picks: list[ItemId] = Field(default_factory=list, max_length=200)
    lead: ItemId | Literal[""] = ""  # 핵심 기사로 고른 소식. 비우면 AI 가 고른다
    cover: Cover = Field(default_factory=Cover)
    content: Content | None = None

    @property
    def kind(self) -> IssueKind:
        return self.period.kind


class Overflow(_Model):
    """칸을 넘친 글 — 글자를 줄이지 않고 알린다.

    자리 이름(`rules/periodical_layout.slots`): `cover.title` · `cover.subtitle` ·
    `highlights.<id>` · `lead.title` · `lead.body` · `lead.diagram` · `lead.figure` ·
    `lead.meaning` · `news.<id>` · `sources`, 쪽 전체가 넘치면 `page.<쪽>`."""

    slot: str
    by_px: float = Field(default=0, ge=0)  # 견본의 1240×1754 자로 잰 넘친 길이


class Problem(_Model):
    """확정할 수 없는 까닭 하나."""

    code: str
    text: str
    slot: str = ""
