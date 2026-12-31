"""주간·월간 정기 보고서의 한 호 (ADR 0147).

호 하나 = 기간 하나. 번호(`id`)가 기간에서 정해져 같은 기간의 호가 둘 생기지 않는다. 주인이 없다 —
누가 만들고 고쳤는지는 소유자 키로만 적고 응답·화면·로그에 내보내지 않는다.

두 가지 셈을 나눈다: `version` 은 저장할 때마다 하나씩 느는 번호(모든 저장의 `base_version`),
`edition` 은 판(확정본 1판, 다시 고치면 2판). 호수(`number`)는 첫 확정 때 매기고 판이 바뀌어도 같다.

자료의 글(초록·보도자료 본문)은 `FoundItem.text` 로 메모리에만 있다. 저장하는 `NewsItem` 에는 그
글이 들어갈 자리가 없다.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rra.domain.models.periodical_content import Content, Lowered
from rra.domain.models.periodical_diagram import ItemId, Measure

IssueKind = Literal["weekly", "monthly"]
ISSUE_KINDS: tuple[IssueKind, ...] = ("weekly", "monthly")
# fields6: 분야마다 한 쪽. research6: 거기에 연구 칸·쪽 아래 출처·시사점
IssueLayout = Literal["", "fields6", "research6"]
IssueStatus = Literal["draft", "fixed"]
DatePrecision = Literal["day", "month", "year"]
ISSUE_ID = r"^(?:weekly-\d{8}|monthly-\d{6})$"
FORMAT = 4  # 저장 모양의 판 — 칸이나 고를 값을 더하면 올린다. 이보다 큰 것은 읽기만 한다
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
        days = (self.end - self.start).days + 1
        whole = self.start.weekday() == 0 and days == 7
        if self.kind == "monthly":
            whole = (
                self.start.day == 1
                and self.end.day == monthrange(self.start.year, self.start.month)[1] == days
            )
        if not whole:
            raise ValueError("주간은 월요일~일요일, 월간은 1일~말일입니다.")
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


StudyMethod = Literal["", "수식 계산", "최적화 계산", "모의실험", "실험실 시험", "현장 시험"]


class KeyDevice(_Model):
    """그 소식 기술의 핵심 장치라는 근거 — 기사나 문서와 그 구절. 종이에는 나오지 않는다."""

    device: str = Field(min_length=1, max_length=60)
    title: str = Field(default="", max_length=300)
    link: str = Field(default="", max_length=2000)
    quote: str = Field(default="", max_length=300)


class Fit(_Model):
    """대표 소식과 견준 결과 — 담당자가 고를 때만 보인다."""

    same: bool  # 같은 기술이거나 그 핵심 장치
    why: str = Field(default="", max_length=200)
    device: KeyDevice | None = None
    clear: bool = False  # 결과가 초록에 분명하다
    pro: str = Field(default="", max_length=200)
    con: str = Field(default="", max_length=200)


class Study(_Model):
    """연구 칸에 싣는 논문·국가 과제·특허의 서지 — 자료원이 준 값 그대로."""

    kind: Literal["paper", "project", "patent"]
    side: Literal["world", "home"]
    # DOI·과제번호·특허의 공개(등록)번호. 겹침을 여기로 본다
    number: str = Field(min_length=1, max_length=200)
    org: str = Field(default="", max_length=100)  # 찍는 기관 이름. 출원인이 개인이면 "개인"
    issue: str = Field(default="", max_length=60)  # 논문의 권(호), 쪽 "9(10), 199"
    started: date | None = None  # 국가 과제의 연구기간
    ended: date | None = None
    # 특허의 상태와 날짜 — 공고일은 등록일이 아니므로 따로 둔다
    status: Literal["", "opened", "registered"] = ""
    opened: date | None = None
    registered: date | None = None
    announced: date | None = None
    # 논문의 연구 방법과 그 근거가 된 초록 구절 — 구절이 초록에 그대로 있어야 받는다
    method: StudyMethod = ""
    method_basis: str = Field(default="", max_length=300)
    results: bool = False  # 과제 요약에 결과가 적혀 있다 — 아니면 목표만 쓴다
    fit: Fit | None = None

    @model_validator(mode="after")
    def _dated_patent(self) -> Study:
        """공개·등록이라고 적으려면 바로 그 날짜가 있어야 한다."""
        if self.kind == "patent" and self.status_day is None:
            raise ValueError("특허에는 공개 또는 등록 상태와 그 날짜가 있어야 합니다.")
        return self

    @property
    def status_day(self) -> date | None:
        return {"opened": self.opened, "registered": self.registered}.get(self.status)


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
    # 분야마다 한 쪽씩인 호에만 — 그 분야에 넣은 까닭, 따로 다는 꼬리표, 함께 걸리는 다른 분야
    field_reason: str = Field(default="", max_length=200)
    tags: list[Key] = Field(default_factory=list, max_length=5)
    related: list[Key] = Field(default_factory=list, max_length=5)
    title: str = Field(min_length=1, max_length=1000)
    short_title: str = Field(default="", max_length=60)  # 쪽 아래 출처에 — 비면 매체와 날짜만
    study: Study | None = None  # Issue.studies 에만
    outlet: str = Field(default="", max_length=300)
    published: SourceDate
    url: str = Field(default="", max_length=2000)
    summary: str = Field(default="", max_length=1000)  # 비어 있으면 요약하지 못한 것
    facts: list[Fact] = Field(default_factory=list, max_length=1000)
    also: list[OtherPlace] = Field(default_factory=list, max_length=20)
    # 찾은 자료의 글에 있던 내세우는 말과 기관 이름 — 글에 없던 말인지 알리는 데만 쓴다. 직접 넣은
    # 기사는 담지 않는다
    terms: list[Annotated[str, Field(max_length=60)]] = Field(default_factory=list, max_length=30)
    # 자료가 하기로 했다고 한 일과 이미 했다고 한 일의 낱말("고시") — `periodical_ahead`
    ahead: list[Annotated[str, Field(max_length=20)]] = Field(default_factory=list, max_length=60)
    done: list[Annotated[str, Field(max_length=20)]] = Field(default_factory=list, max_length=60)
    retitled: bool = False  # 담당자가 제목에서 말을 뺐다 — 다시 찾아도 고친 제목을 둔다
    title_before: str = Field(default="", max_length=1000)  # 빼기 전의 제목. 사람 이름은 ○○○
    # 확정한 주간호에서 온 소식의 무게 — 2 그 주의 핵심 기사, 1 '이번 주 한눈에', 0 나머지
    weight: int = Field(default=0, ge=0, le=2)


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
    kept: str = Field(default="", max_length=60)  # 바뀐 것을 알고도 그대로 두기로 한 때의 상태


class WeekChoice(_Model):
    """확정된 주간호가 없는 주를 어떻게 할지 — 담당자가 고른다."""

    start: date  # 그 달에서 그 주의 첫날 — 월요일이거나 1일
    choice: Literal["", "find", "skip"] = ""
    looked: bool = False  # 그 주의 자료를 새로 찾아 담았다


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
# 앞 버전의 앱도 아는 일. 나머지는 보관함이 다른 파일에 둔다 — 되돌려도 호가 열리게
OLD_JOBS = ("find", "plan", "write", "topics", "paint", "compare")
JobKind = Literal[
    "find", "plan", "write", "topics", "paint", "compare", "studies", "study_text", "implied"
]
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
TryResult = Literal[
    "running", "made", "existed", "taken", "no_items", "no_weeklies", "cost_cap", "failed"
]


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


class SeenName(_Model):
    """사람 이름으로 보이는 말 하나 — `key` 는 자리·말·앞뒤 글의 지문이라 글이 바뀌면 달라진다."""

    key: Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")]
    word: str = Field(min_length=1, max_length=10)
    near: str = Field(max_length=80)  # 앞뒤 글


class NotAName(SeenName):
    """담당자가 사람 이름이 아니라고 확인한 말 — 되돌려도 지우지 않고 줄을 더한다."""

    slot: str = Field(max_length=60)
    checked: bool = True
    by: str = Field(default="", repr=False)
    at: str = ""


# ── 호 ───────────────────────────────────────────────────
class Issue(_Model):
    id: IssueId
    format: int = Field(default=FORMAT, ge=1)
    period: Period
    # 쪽의 모양 — 비면 옛 모양(4쪽·8쪽). 새 호를 만들 때 정하고, 초안은 담당자가 바꿀 수 있다
    layout: IssueLayout = ""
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
    # 끝나지 않은 달에 만들었으면 어느 때까지의 자료인가 (UTC). 표지와 마지막 쪽에 찍는다
    as_of: str = Field(default="", max_length=40)
    lanes: list[LaneResult] = Field(default_factory=list, max_length=20)
    items: list[NewsItem] = Field(default_factory=list, max_length=2000)
    # 연구 칸의 자료 — 소식 고르기에 섞이지 않게 따로. 번호는 items 와 이어 센다(next_item)
    studies: list[NewsItem] = Field(default_factory=list, max_length=200)
    next_item: int = Field(default=1, ge=1)
    picks: list[ItemId] = Field(default_factory=list, max_length=1000)
    lead: ItemId | Literal[""] = ""  # 핵심 기사로 고른 소식. 비우면 AI 가 고른다
    cover: Cover = Field(default_factory=Cover)
    content: Content | None = None
    # 다른 모양으로 쓴 글 — 모양을 되돌리면 그것이 돌아온다
    shelves: dict[IssueLayout, Content] = Field(default_factory=dict)
    compared: list[Compared] = Field(default_factory=list, max_length=3000)
    not_names: list[NotAName] = Field(default_factory=list, max_length=500)
    # 월간에만
    made_from: list[MadeFrom] = Field(default_factory=list, max_length=6)
    weeks: list[WeekChoice] = Field(default_factory=list, max_length=6)  # 빠진 주
    plan: MonthPlan | None = None
    lowered: list[Lowered] = Field(default_factory=list, max_length=200)
    # 글쓰기에 든 비용의 합. 단가를 모르는 호출은 세기만 한다
    text_cost_usd: float = Field(default=0, ge=0)
    unpriced_calls: int = Field(default=0, ge=0)

    @model_validator(mode="before")
    @classmethod
    def _one_shelf(cls, data: object) -> object:
        """판 3까지는 모양이 둘이라 다른 모양의 글을 `shelved` 하나에 두었다."""
        if isinstance(data, dict) and "shelved" in data:
            data = dict(data)
            if (old := data.pop("shelved")) is not None:
                data["shelves"] = {"" if data.get("layout") else "fields6": old}
        return data

    @property
    def kind(self) -> IssueKind:
        return self.period.kind

    @property
    def known(self) -> dict[str, NewsItem]:
        """글이 가리킬 수 있는 자료 모두 — 소식과 연구."""
        return {i.id: i for i in (*self.items, *self.studies)}

    @property
    def cleared(self) -> frozenset[str]:
        """사람 이름이 아니라고 확인한 말의 지문 — 같은 것은 마지막 줄이 이긴다."""
        last = {n.key: n.checked for n in self.not_names}
        return frozenset(k for k, checked in last.items() if checked)


class Overflow(_Model):
    """칸을 넘친 글 — 글자를 줄이지 않고 알린다.

    자리 이름(`rules/periodical_layout.slots`): `cover.title` · `cover.subtitle` ·
    `highlights.<id>` · `news.<id>` · `sources` · `notes`, 쪽 전체가 넘치면 `page.<쪽>`.
    주간 `lead.title` · `lead.body` · `lead.diagram` · `lead.figure` · `lead.meaning`.
    월간 `flow` · `flow.<그 주의 첫날>` · `deep.title` · `deep.body` · `deep.stages.<id>` ·
    `deep.diagram<1부터>` · `deep.dark` · `deep.notes.<id>` · `insights` · `proposals.<id>`.
    분야 한 쪽 `fields.<분야>.summary|figure|main|diagram|others.<id>|elsewhere|meaning|research`.
    연구 칸의 한 건 `….research.<id>`(주간 3쪽은 `lead.research`), 시사점 `implications` ·
    `implications.<id>`."""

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
    names: list[SeenName] = Field(default_factory=list)  # 사람 이름으로 보이는 말
