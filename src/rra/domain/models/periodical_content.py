"""정기 보고서의 내용 (ADR 0147) — 주간 2~4쪽과 월간 2~8쪽에 들어가는 글.

화면·PDF·한글 파일에 나가는 글은 모두 `Sentence` 이고, 문장마다 바탕 소식의 번호(`NewsItem.id`)를
단다. 종이에 찍히는 `[1]` 은 저장하지 않는다 — 소식을 바꾸면 달라지므로 그릴 때 센다
(`rules/periodical_layout.numbering`). 쪽 번호·"자료 없음"·출처 줄도 마찬가지로 규칙이 만든다.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from rra.domain.models.periodical_diagram import Diagram, ItemId, Measure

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


class StudyEntry(_Model):
    """연구 칸의 한 건. 종류·나라 안팎·기관·날짜·연구 방법은 자료(`NewsItem.study`)에 있어 여기에
    적지 않는다. 문장의 출처는 이 자료이고, 한 사실이 다른 자료에서 나왔으면 그것도 함께 단다."""

    id: BlockId
    item: ItemId
    title: Sentence = Field(default_factory=Sentence)  # 알기 쉬운 우리말 한 줄
    body: list[Sentence] = Field(default_factory=list, max_length=4)


class Research(_Model):
    """그 쪽 대표 소식과 같은 기술의 논문·국가 과제·특허. 두 건보다 적으면 찍지 않는다."""

    topic: str = Field(default="", max_length=30)  # 주제어 "열차제어"
    entries: list[StudyEntry] = Field(default_factory=list, max_length=4)


class InfoStep(_Model):
    label: str = Field(default="", max_length=20)  # "물탱크"
    note: str = Field(default="", max_length=30)


class InfoFigure(_Model):
    """카드의 큰 수 — "7 % 넘게 줄어" 와 그 아래의 설명."""

    figure: BigFigure = Field(default_factory=BigFigure)
    after: str = Field(default="", max_length=20)  # 단위 뒤에 붙는 말
    label: Sentence = Field(default_factory=Sentence)


class InfoBar(_Model):
    """막대 하나. `against` 가 있으면 기준과 견준 비율이다: 기준에는 값을 적지 않고, 나머지는
    기준보다 몇 % 많은지(more)·적은지(less)를 적는다."""

    label: str = Field(default="", max_length=30)
    figure: BigFigure = Field(default_factory=BigFigure)
    against: Literal["", "base", "more", "less"] = ""
    strong: bool = False  # 강조색으로


class InfoCard(_Model):
    id: BlockId
    tag: str = Field(default="", max_length=20)
    title: Sentence = Field(default_factory=Sentence)
    steps: list[InfoStep] = Field(default_factory=list, max_length=4)
    figures: list[InfoFigure] = Field(default_factory=list, max_length=3)
    bars: list[InfoBar] = Field(default_factory=list, max_length=5)
    body: list[Sentence] = Field(default_factory=list, max_length=4)


class InfoSide(_Model):
    """아래의 견줌 칸 — 나은 점과 못한 점."""

    id: BlockId
    better: bool = True
    title: Sentence = Field(default_factory=Sentence)
    body: list[Sentence] = Field(default_factory=list, max_length=3)


class Infographic(_Model):
    """연구 여러 건을 견주어 보이는 칸 — 분야 쪽에서 연구 칸 대신 쓴다."""

    title: str = Field(default="", max_length=60)
    subtitle: str = Field(default="", max_length=100)
    cards: list[InfoCard] = Field(default_factory=list, max_length=6)
    sides: list[InfoSide] = Field(default_factory=list, max_length=2)
    caution: str = Field(default="", max_length=200)  # 어떤 조건의 결과인가 — 늘 있어야 한다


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
    research: Research | None = None  # 모양 research6 에만 — meaning 대신


class NewsRow(_Model):
    """분야별 소식 한 칸. `lane`·`field` 는 설정의 id."""

    id: BlockId
    lane: str = Field(default="", max_length=40)
    field: str = Field(default="", max_length=40)
    title: Sentence = Field(default_factory=Sentence)
    body: list[Sentence] = Field(default_factory=list, max_length=10)


class SeenElsewhere(_Model):
    """다른 쪽(핵심 기사·심층 주제)에 쓴 소식 — 분야 쪽에는 한 줄과 쪽 번호만 적는다."""

    text: Sentence = Field(default_factory=Sentence)
    where: Literal["lead", "deep"] = "lead"  # 쪽 번호는 그릴 때 센다


class PastNews(_Model):
    """지난 소식 — 앞서 확정된 호에 실린 것을 원래 날짜와 함께 옮긴다. 새 소식이 아니다."""

    issue: str = Field(max_length=40)
    issue_label: str = Field(default="", max_length=60)  # "2039년 5월 2주"
    published: date | None = None
    title: str = Field(default="", max_length=200)
    outlet: str = Field(default="", max_length=100)
    url: str = Field(default="", max_length=2000)


class AheadLine(_Model):
    """앞으로 볼 일정 — 실린 자료에 적힌 날짜만."""

    when: str = Field(default="", max_length=40)  # 자료에 적힌 만큼만("2039년 5월")
    text: Sentence = Field(default_factory=Sentence)


class FieldPage(_Model):
    """분야 한 쪽 — 주간과 월간이 같은 틀을 쓴다. 빈 칸은 찍지 않는다."""

    field: BlockId  # 설정 field_pages.fields 의 id
    label: str = Field(default="", max_length=30)  # 그때의 분야 이름 — 저장할 때 서버가 적는다
    summary: Sentence = Field(default_factory=Sentence)
    figure: BigFigure = Field(default_factory=BigFigure)
    figure_note: list[Sentence] = Field(default_factory=list, max_length=5)
    title: Sentence = Field(default_factory=Sentence)  # 대표 소식
    body: list[Sentence] = Field(default_factory=list, max_length=20)
    diagram: Diagram | None = None
    others: list[NewsRow] = Field(default_factory=list, max_length=10)
    elsewhere: list[SeenElsewhere] = Field(default_factory=list, max_length=10)
    # past·ahead 는 자리만 두었다 — 자료와 견주는 규칙이 생길 때까지 저장을 받지 않는다
    past: list[PastNews] = Field(default_factory=list, max_length=5)
    ahead: list[AheadLine] = Field(default_factory=list, max_length=5)
    meaning: AiProposal | None = None  # 자료가 없는 분야에는 쓰지 않는다
    research: Research | None = None  # 모양 research6 에만 — meaning 대신
    infographic: Infographic | None = None  # 모양 research6 에만 — research 대신


class WeeklyContent(_Model):
    kind: Literal["weekly"] = "weekly"
    hand_edited: bool = False  # 사람이 고쳤다 — 저장할 때 서버가 적는다
    highlights: list[Highlight] = Field(default_factory=list, max_length=10)
    accent: str = Field(default="", max_length=40)  # 강조색을 쓸 하나(Highlight.id). 비면 첫 줄
    lead: LeadArticle = Field(default_factory=LeadArticle)
    news: list[NewsRow] = Field(default_factory=list, max_length=60)
    field_pages: list[FieldPage] = Field(default_factory=list, max_length=12)


# ── 월간 ─────────────────────────────────────────────────
class DayLine(_Model):
    """흐름표의 한 줄 — 날짜와 소식."""

    day: date | None = None  # 발행일. 달까지만 아는 자료는 비운다
    text: Sentence = Field(default_factory=Sentence)
    strong: bool = False  # 중요한 소식 — 굵게
    happened: bool = False  # day 가 발행일이 아니라 자료에 적힌 그 일이 일어난 날이다


class WeekRow(_Model):
    start: date  # 그 달에서 그 주의 첫날 — 월요일이거나 1일
    end: date  # 일요일이거나 말일
    issue: str = Field(default="", max_length=40)  # 재료가 된 확정 주간호. 빠진 주는 빈칸
    lines: list[DayLine] = Field(default_factory=list, max_length=10)


class MonthFlow(_Model):
    """3쪽 한 달의 흐름 — 월~일로 자르면 4~6주다."""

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
    # 이 글을 쓸 때 고른 심층 주제의 제목 — 서버가 적는다. 옛 글은 비어 있다
    about: str = Field(default="", max_length=100)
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


class ImpliedFact(_Model):
    label: str = Field(default="", max_length=10)  # "국내"
    text: Sentence = Field(default_factory=Sentence)


class Implication(_Model):
    """시사점 하나 — 이 호의 사실과 편집자의 해석. 해석에는 출처를 달지 않지만, 그 안의 수는 위
    사실에 적힌 것이어야 한다. 담당자가 확인해야 확정할 수 있고 글을 고치면 풀린다."""

    id: BlockId
    title: str = Field(default="", max_length=100)
    facts: list[ImpliedFact] = Field(default_factory=list, max_length=3)
    reading: str = Field(default="", max_length=400)
    ai_proposal: Literal[True] = True
    checked: bool = False  # 확인하는 주소로만 바뀐다


class Implications(_Model):
    """월간의 시사점 쪽 — 모양 research6 에만. insights·proposals 를 대신한다."""

    lead: str = Field(default="", max_length=300)
    point: str = Field(default="", max_length=300)  # lead 뒤에 굵게 찍는 문장
    rows: list[Implication] = Field(default_factory=list, max_length=5)


class MonthlyContent(_Model):
    kind: Literal["monthly"] = "monthly"
    hand_edited: bool = False  # 사람이 고쳤다 — 저장할 때 서버가 적는다
    highlights: list[Highlight] = Field(default_factory=list, max_length=10)
    accent: str = Field(default="", max_length=40)
    flow: MonthFlow = Field(default_factory=MonthFlow)
    deep: DeepArticle = Field(default_factory=DeepArticle)
    news: list[NewsRow] = Field(default_factory=list, max_length=200)
    field_pages: list[FieldPage] = Field(default_factory=list, max_length=12)
    insights: list[Sentence] = Field(default_factory=list, max_length=20)  # 시사점 — AI 제안
    insights_checked: bool = False  # 확인하는 주소로만 켜지고, 글이 바뀌면 풀린다
    proposals: list[ProjectProposal] = Field(default_factory=list, max_length=10)
    implications: Implications | None = None


Content = Annotated[WeeklyContent | MonthlyContent, Field(discriminator="kind")]


class Lowered(_Model):
    """쪽에 맞추느라 앱이 내린 글 하나 — 담당자가 되찾을 수 있게 둔다. 아래에서 하나만 찬다."""

    id: Annotated[str, Field(pattern=r"^l[1-9]\d{0,3}$")]
    slot: str = Field(max_length=60)  # 있던 자리
    at: int = Field(default=0, ge=0)  # 그 자리에서 몇째였는가
    sentence: Sentence | None = None
    line: DayLine | None = None
    case: StageCase | None = None
    row: NewsRow | None = None
    note: NoteBlock | None = None
    diagram: Diagram | None = None
    proposal: ProjectProposal | None = None
