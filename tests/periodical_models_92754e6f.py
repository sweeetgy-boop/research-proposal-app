"""직전 main(92754e6f)이 저장된 호를 읽던 모델과 파서 — 옮겨 온 그대로 (ADR 0147).

새 코드가 저장한 호를 옛 코드가 "아는 칸만 읽고 저장은 막음"으로 여는지 고정한다. 운영 모듈을
import 하지 않는다 — 그 모듈이 바뀌어도 이 파서는 그때의 것이어야 한다.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

DiagramKind = Literal["before_after", "flow", "principle", "bars"]
DIAGRAM_KINDS: tuple[DiagramKind, ...] = ("before_after", "flow", "principle", "bars")
ItemId = Annotated[str, Field(pattern=r"^n[1-9]\d{0,4}$")]
Line = Annotated[str, Field(max_length=200)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Measure(_Model):
    """출처에 있는 값 하나 — 글자 그대로("42"·"km"). 셈하거나 환산하지 않는다."""

    value: str = Field(default="", max_length=30)
    unit: str = Field(default="", max_length=20)

    @property
    def text(self) -> str:
        return f"{self.value} {self.unit}".strip() if self.value else ""


class _Diagram(_Model):
    title: Line = ""
    caption: Line = ""  # 제목 옆의 작은 설명
    condition: Line = ""  # 제목 아래의 조건 — "최댓값", "시연 결과", "해당 기관 발표"
    sources: list[ItemId] = Field(default_factory=list, max_length=20)


class Side(_Model):
    label: Line = ""  # "전"·"후" 대신 쓸 이름
    measure: Measure = Field(default_factory=Measure)
    lines: list[Line] = Field(default_factory=list, max_length=10)


class BeforeAfter(_Diagram):
    """전후 비교 — 왼쪽과 오른쪽."""

    kind: Literal["before_after"] = "before_after"
    before: Side = Field(default_factory=Side)
    after: Side = Field(default_factory=Side)


class FlowStep(_Model):
    label: Line = ""
    note: Line = ""
    measure: Measure = Field(default_factory=Measure)


class Flow(_Diagram):
    """흐름 — 왼쪽에서 오른쪽으로 이어지는 단계."""

    kind: Literal["flow"] = "flow"
    steps: list[FlowStep] = Field(default_factory=list, max_length=10)


class PrincipleRow(_Model):
    """원리의 한 상태 — 왼쪽에 이름과 설명, 오른쪽에 모양과 화살표, 그 위에 상태."""

    name: Line = ""  # "상태 이름"
    note: Line = ""  # 이름 아래의 작은 글
    state: Line = ""  # 화살표 위의 글
    arrows: Literal["none", "in", "out", "left", "right"] = "none"  # in: 가운데로 모임
    shape: Literal["straight", "bent", "gap"] = "straight"  # 곧음·휨·벌어짐
    tone: Literal["neutral", "warm", "cool"] = "neutral"


class Principle(_Diagram):
    """원리 — 상태마다 한 줄."""

    kind: Literal["principle"] = "principle"
    rows: list[PrincipleRow] = Field(default_factory=list, max_length=10)


class Bar(_Model):
    label: Line = ""
    note: Line = ""  # 이름 아래의 작은 글
    measure: Measure = Field(default_factory=Measure)
    strong: bool = False  # 강조색으로


class Bars(_Diagram):
    """막대 — 단위가 같은 값끼리."""

    kind: Literal["bars"] = "bars"
    bars: list[Bar] = Field(default_factory=list, max_length=20)


Diagram = Annotated[BeforeAfter | Flow | Principle | Bars, Field(discriminator="kind")]


BlockId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Sentence(_Model):
    text: str = Field(default="", max_length=1000)
    sources: list[ItemId] = Field(default_factory=list, max_length=20)
    by: Literal["ai", "person"] = "ai"  # 저장할 때 서버가 적는다
    # 굵게 찍을 구절 — `text` 에 그대로 있는 것만, 두 곳까지(`rules/periodical_text.bold_in`)
    bold: list[Annotated[str, Field(max_length=100)]] = Field(default_factory=list, max_length=20)


class BigFigure(_Model):
    """큰 숫자. `measure` 는 `item` 의 facts 에 있는 값, 없으면 짧은 낱말 `word`."""

    item: ItemId | Literal[""] = ""
    measure: Measure = Field(default_factory=Measure)
    word: str = Field(default="", max_length=40)


class Highlight(_Model):
    """'한눈에' 의 한 줄 — 큰 숫자, 제목, 한두 문장."""

    id: BlockId
    figure: BigFigure = Field(default_factory=BigFigure)
    title: Sentence = Field(default_factory=Sentence)
    body: list[Sentence] = Field(default_factory=list, max_length=10)


class AiProposal(_Model):
    """AI 가 낸 제안 — 담당자가 확인(`checked`)해야 확정할 수 있다. 글을 고치면 확인이 풀린다."""

    id: BlockId
    heading: str = Field(default="", max_length=100)
    sentences: list[Sentence] = Field(default_factory=list, max_length=10)
    ai_proposal: Literal[True] = True
    checked: bool = False  # 확인하는 주소로만 바뀐다


class LeadArticle(_Model):
    """핵심 기사 — 제목, 짧은 글, 도해 하나, 큰 숫자와 설명, 우리 연구원에 주는 의미."""

    field: str = Field(default="", max_length=40)
    title: Sentence = Field(default_factory=Sentence)
    body: list[Sentence] = Field(default_factory=list, max_length=20)
    diagram: Diagram | None = None
    figure: BigFigure = Field(default_factory=BigFigure)
    figure_note: list[Sentence] = Field(default_factory=list, max_length=5)
    meaning: AiProposal = Field(default_factory=lambda: AiProposal(id="meaning"))


class NewsRow(_Model):
    """분야별 소식 한 칸. `lane`·`field` 는 설정의 id."""

    id: BlockId
    lane: str = Field(default="", max_length=40)
    field: str = Field(default="", max_length=40)
    title: Sentence = Field(default_factory=Sentence)
    body: list[Sentence] = Field(default_factory=list, max_length=10)


class WeeklyContent(_Model):
    kind: Literal["weekly"] = "weekly"
    hand_edited: bool = False  # 사람이 고쳤다 — 저장할 때 서버가 적는다
    highlights: list[Highlight] = Field(default_factory=list, max_length=10)
    accent: str = Field(default="", max_length=40)  # 강조색을 쓸 하나(Highlight.id). 비면 첫 줄
    lead: LeadArticle = Field(default_factory=LeadArticle)
    news: list[NewsRow] = Field(default_factory=list, max_length=60)


# ── 월간 ─────────────────────────────────────────────────
class DayLine(_Model):
    """흐름표의 한 줄 — 날짜와 소식."""

    day: date | None = None  # 발행일. 달까지만 아는 자료는 비운다
    text: Sentence = Field(default_factory=Sentence)
    strong: bool = False  # 중요한 소식 — 굵게


class WeekRow(_Model):
    start: date  # 그 주의 월요일
    end: date
    issue: str = Field(default="", max_length=40)  # 재료가 된 확정 주간호. 빠진 주는 빈칸
    lines: list[DayLine] = Field(default_factory=list, max_length=10)


class MonthFlow(_Model):
    """3쪽 한 달의 흐름 — 4주인 달과 5주인 달이 있다."""

    lead: list[Sentence] = Field(default_factory=list, max_length=5)
    weeks: list[WeekRow] = Field(default_factory=list, max_length=6)


class StageCase(_Model):
    name: str = Field(default="", max_length=100)
    text: Sentence = Field(default_factory=Sentence)


class Stage(_Model):
    """4쪽 단계 상자. 이름과 설명은 사례들의 출처를 바탕으로 한다."""

    id: BlockId
    name: str = Field(default="", max_length=100)
    note: str = Field(default="", max_length=200)
    cases: list[StageCase] = Field(default_factory=list, max_length=6)


class NoteBlock(_Model):
    """5쪽의 짧은 글 상자. `limit` 은 한계나 반대되는 결과를 담았다는 표시 — 하나도 없으면
    담당자에게 "찾지 못함"이라고 알린다."""

    id: BlockId
    title: Sentence = Field(default_factory=Sentence)
    body: list[Sentence] = Field(default_factory=list, max_length=10)
    limit: bool = False


class DeepArticle(_Model):
    """심층 주제 두 쪽 — 앞쪽은 글과 단계 상자, 뒤쪽은 도해와 짧은 글."""

    field: str = Field(default="", max_length=40)
    title: Sentence = Field(default_factory=Sentence)
    body: list[Sentence] = Field(default_factory=list, max_length=20)
    stages: list[Stage] = Field(default_factory=list, max_length=8)
    diagrams: list[Diagram] = Field(default_factory=list, max_length=4)
    dark: NoteBlock = Field(default_factory=lambda: NoteBlock(id="dark"))  # 어두운 상자
    notes: list[NoteBlock] = Field(default_factory=list, max_length=6)


class ProjectProposal(_Model):
    """과제 제안 — 근거에는 출처가 있어야 한다. 할 일과 쓰임은 제안이라 출처가 없어도 되지만, 그
    안의 수는 근거가 가리킨 소식의 것이어야 한다."""

    id: BlockId
    title: str = Field(default="", max_length=200)
    basis: list[Sentence] = Field(default_factory=list, max_length=5)
    work: str = Field(default="", max_length=600)
    use: str = Field(default="", max_length=600)
    ai_proposal: Literal[True] = True
    checked: bool = False  # 확인하는 주소로만 바뀐다


class MonthlyContent(_Model):
    kind: Literal["monthly"] = "monthly"
    hand_edited: bool = False  # 사람이 고쳤다 — 저장할 때 서버가 적는다
    highlights: list[Highlight] = Field(default_factory=list, max_length=10)
    accent: str = Field(default="", max_length=40)
    flow: MonthFlow = Field(default_factory=MonthFlow)
    deep: DeepArticle = Field(default_factory=DeepArticle)
    news: list[NewsRow] = Field(default_factory=list, max_length=200)
    insights: list[Sentence] = Field(default_factory=list, max_length=20)
    proposals: list[ProjectProposal] = Field(default_factory=list, max_length=10)


Content = Annotated[WeeklyContent | MonthlyContent, Field(discriminator="kind")]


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
    """주는 월요일~일요일. 달은 그 달에 드는 주(목요일로 정한다)를 모두 합친 것 — 2027년 1월은
    1월 4일~31일이다. 주간과 월간 사이에 빠지거나 겹치는 날이 없다. 양 끝 날짜를 포함한다."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: IssueKind
    start: date
    end: date

    @model_validator(mode="after")
    def _whole(self) -> Period:
        days = (self.end - self.start).days + 1
        whole = self.start.weekday() == 0 and days == 7
        if self.kind == "monthly":
            first, last = self.start + timedelta(days=3), self.end - timedelta(days=3)
            whole = (
                self.start.weekday() == 0
                and days in (28, 35)
                and first.day <= 7
                and (first.year, first.month) == (last.year, last.month)
                and (last + timedelta(days=7)).month != last.month
            )
        if not whole:
            raise ValueError("주간은 월요일~일요일, 월간은 그 달에 드는 주를 모두 합친 기간입니다.")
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
    """그 글에 있는 수와 단위, 그 수에 붙은 조건. 앞뒤 글은 담지 않는다."""

    text: str = Field(max_length=60)  # 글에 적힌 꼴 "600 km"
    measure: Measure
    conditions: list[Key] = Field(default_factory=list, max_length=20)  # 설정 conditions[].id


class OtherPlace(_Model):
    """같은 소식이 실린 다른 곳."""

    outlet: str = Field(default="", max_length=300)
    url: str = Field(default="", max_length=2000)


class NewsItem(_Model):
    """저장하는 소식 한 건 — 제목·매체·날짜·링크·우리말 요약과 `facts` 뿐이다.

    담당자가 직접 넣은 것(`entered`)도 같은 모양이다. 본문 없이 넣으면 `facts` 가 비어 그 소식의
    문장에는 수를 쓸 수 없다."""

    id: ItemId  # 이 호 안에서 바뀌지 않는 번호. 문장이 이것을 가리킨다
    origin: Literal["found", "entered"] = "found"
    # 기간 안에 나왔다고 확인되지 않은 것 — 직접 넣은 것만. 마지막 쪽에 밝힌다
    outside: bool = False
    why: str = Field(default="", max_length=100)  # 기간 밖인데 넣은 까닭(담당자가 적는다, 선택)
    source: Key | Literal[""] = ""  # 직접 넣은 것은 빈칸
    lane: Key
    field: str = Field(default="", max_length=40)
    title: str = Field(min_length=1, max_length=1000)
    outlet: str = Field(default="", max_length=300)
    published: SourceDate
    url: str = Field(default="", max_length=2000)
    summary: str = Field(default="", max_length=1000)  # 비어 있으면 요약하지 못한 것
    facts: list[Fact] = Field(default_factory=list, max_length=1000)
    also: list[OtherPlace] = Field(default_factory=list, max_length=20)
    # 찾은 자료의 글에 있던 내세우는 말과 기관 이름 — 글에 없던 말인지 알리는 데만 쓴다. 직접 넣은
    # 기사는 담지 않는다
    terms: list[Annotated[str, Field(max_length=60)]] = Field(default_factory=list, max_length=30)
    retitled: bool = False  # 담당자가 제목에서 말을 뺐다 — 다시 찾아도 고친 제목을 둔다
    title_before: str = Field(default="", max_length=1000)  # 빼기 전의 제목. 사람 이름은 ○○○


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
    # 그림의 주인공 — 소식이 말하는 변화를 보여 주는 물건 하나씩, 서로 다른 물건과 구도로
    scenes: list[Annotated[str, Field(max_length=300)]] = Field(default_factory=list, max_length=6)
    palette: str = Field(default="", max_length=40)  # 어울리는 색 묶음 — 고르면 표지로 옮긴다


class Strip(_Model):
    """2쪽 머리 띠를 표지 그림의 어디에서 자를지 — CSS `background-position` 과 같은 비율
    (0 은 왼쪽·위, 1 은 오른쪽·아래 끝). 비우면 그 종류의 기본 자리."""

    x: float = Field(default=0.5, ge=0, le=1, allow_inf_nan=False)
    y: float = Field(default=0.5, ge=0, le=1, allow_inf_nan=False)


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
    lost_usd: float = Field(default=0, ge=0)  # 받지 못했거나 쓸 수 없어 버린 그림의 비용
    drawn: int = 0  # 그려 받은 장수 — 판이 바뀌어도 이어 센다
    palette: str = Field(default="", max_length=40)  # 색 묶음(설정 palettes[].id). 비면 기본
    strip: Strip | None = None


# ── 월간의 재료 ──────────────────────────────────────────
class MadeFrom(_Model):
    """재료가 된 확정 주간호 — 그때의 판."""

    issue: IssueId
    number: int | None = None
    edition: int = Field(ge=1)


class WeekChoice(_Model):
    """확정된 주간호가 없는 주를 어떻게 할지 — 담당자가 고른다."""

    start: date  # 그 주의 월요일
    choice: Literal["", "find", "skip"] = ""


class Suggestion(_Model):
    """AI 가 낸 후보 하나 — 이달의 핵심 또는 심층 주제."""

    id: Annotated[str, Field(pattern=r"^[hd][1-9]\d{0,3}$")]
    title: str = Field(max_length=100)
    reason: str = Field(default="", max_length=400)
    items: list[ItemId] = Field(default_factory=list, max_length=40)


class MonthPlan(_Model):
    """글을 쓰기 전에 고르는 것. `picks` 는 고른 핵심(차례대로), `topic` 은 고른 심층 주제."""

    highlights: list[Suggestion] = Field(default_factory=list, max_length=20)
    topics: list[Suggestion] = Field(default_factory=list, max_length=20)
    picks: list[str] = Field(default_factory=list, max_length=20)
    topic: str = Field(default="", max_length=10)


# ── 뒤에서 도는 일 ───────────────────────────────────────
JobKind = Literal["find", "plan", "write", "topics", "paint", "compare"]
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
    cost_usd: float = 0  # 이 일에 든 글쓰기 비용
    started_at: str = ""
    updated_at: str = ""


# ── 예약 실행 ────────────────────────────────────────────
NoticeState = Literal["", "mailed", "done"]  # 아직 · 메일만 나갔다 · 알림함에 넣었다
TryResult = Literal["running", "made", "existed", "taken", "no_items", "cost_cap", "failed"]


class ScheduledTry(_Model):
    """예약 실행이 해 본 차례 하나 — 실패해도 같은 차례를 저절로 다시 하지 않는다."""

    issue: IssueId
    at: str = ""  # 시작한 때
    result: TryResult = "running"
    cost_usd: float = 0
    told: bool = False  # 알렸거나 알릴 것이 없다. 거짓으로 남으면 다음 실행이 알린다
    # 받는 사람(소유자 키 또는 "admin")마다 어디까지 갔는가. 못 간 것만 다시 보낸다
    notices: dict[str, NoticeState] = Field(default_factory=dict)


# ── 자료와 견준 결과 ─────────────────────────────────────
class CompareFound(_Model):
    """자료와 다르다고 본 곳 하나."""

    kind: Key  # 갈래(`rules/periodical_compare.KINDS`)
    text: str = Field(max_length=200)  # 화면에 보이는 까닭
    mine: str = Field(default="", max_length=300)  # 글에서 따온 구절
    theirs: str = Field(default="", max_length=300)  # 저장된 제목·요약·수에서 따온 구절


class Compared(_Model):
    """글 하나를 자료와 견준 결과. `key` 는 글과 자료의 지문이라 어느 쪽이든 바뀌면 다시 견준다."""

    key: Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")]
    # unknown: 답을 받지 못했다 / unread: 본문을 다시 읽지 못해 소식의 요약을 믿고 견주었다
    state: Literal["same", "different", "unknown", "unread"]
    found: list[CompareFound] = Field(default_factory=list, max_length=20)
    item: ItemId | Literal[""] = ""  # 소식의 요약이면 그 소식
    confirmed: bool = False  # 담당자가 보고 "확인함" 을 눌렀다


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
    picks: list[ItemId] = Field(default_factory=list, max_length=1000)
    lead: ItemId | Literal[""] = ""  # 핵심 기사로 고른 소식. 비우면 AI 가 고른다
    cover: Cover = Field(default_factory=Cover)
    content: Content | None = None
    compared: list[Compared] = Field(default_factory=list, max_length=3000)
    # 월간에만
    made_from: list[MadeFrom] = Field(default_factory=list, max_length=6)
    weeks: list[WeekChoice] = Field(default_factory=list, max_length=6)  # 빠진 주
    plan: MonthPlan | None = None
    # 글쓰기에 든 비용의 합. 단가를 모르는 호출은 세기만 한다
    text_cost_usd: float = Field(default=0, ge=0)
    unpriced_calls: int = Field(default=0, ge=0)

    @property
    def kind(self) -> IssueKind:
        return self.period.kind


class Overflow(_Model):
    """칸을 넘친 글 — 글자를 줄이지 않고 알린다.

    자리 이름(`rules/periodical_layout.slots`): `cover.title` · `cover.subtitle` ·
    `highlights.<id>` · `news.<id>` · `sources` · `notes`, 쪽 전체가 넘치면 `page.<쪽>`.
    주간 `lead.title` · `lead.body` · `lead.diagram` · `lead.figure` · `lead.meaning`.
    월간 `flow` · `flow.<월요일>` · `deep.title` · `deep.body` · `deep.stages.<id>` ·
    `deep.diagram<1부터>` · `deep.dark` · `deep.notes.<id>` · `insights` · `proposals.<id>`."""

    slot: str
    by_px: float = Field(default=0, ge=0)  # 견본의 1240×1754 자로 잰 넘친 길이
    longest: str = ""  # 쪽이 아래로 넘쳤을 때 그 쪽에서 가장 긴 글 칸 — 밀려난 칸과 다를 수 있다


class Problem(_Model):
    """확정할 수 없는 까닭 하나."""

    code: str  # 수가 어긋나면 "number", 조건이 빠지면 "condition"
    text: str
    slot: str = ""
    label: str = ""  # 자리의 이름 — 화면에 보이는 말
    quote: str = ""  # 걸린 문장
    key: str = ""  # 자료와 견준 결과의 것이면 그 지문 — "확인함" 에 보낸다


def old_read(data: Any) -> tuple[Issue, bool]:
    """(읽은 호, 고칠 수 있는가) — 그때의 `file_store._loaded` 와 `_current`."""
    newer = isinstance(data, dict) and int(data.get("format", 1)) > FORMAT
    return Issue.model_validate(data, extra="ignore" if newer else None), not newer
