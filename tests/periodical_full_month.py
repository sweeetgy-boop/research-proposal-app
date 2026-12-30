"""칸마다 가득 찬 월간호 — 글·기관·수는 모두 지어낸 것이다. 실제로 쓰면 나오는 길이로 만든다."""

from __future__ import annotations

from datetime import date, timedelta

from rra.domain.models.periodical import Issue, NewsItem, SourceDate
from rra.domain.models.periodical_content import (
    BigFigure,
    DayLine,
    DeepArticle,
    Highlight,
    MonthFlow,
    MonthlyContent,
    NewsRow,
    NoteBlock,
    ProjectProposal,
    Sentence,
    Stage,
    StageCase,
    WeekRow,
)
from rra.domain.models.periodical_diagram import Bar, Bars, BeforeAfter, Measure, Side
from rra.domain.rules.periodical_period import period_of

PERIOD = period_of("monthly", date(2031, 1, 16))
FIELDS = ("vehicle", "track", "signal", "safety", "ai_data")
FOREIGN = (
    "An imaginary study on the long-term behaviour of invented fasteners under repeated loads "
    "measured with made-up sensors along a fictional mountain railway line in winter conditions"
)


def said(text: str, *items: str) -> Sentence:
    return Sentence(text=text, sources=list(items))


def items(n: int, foreign: int = 5) -> list[NewsItem]:
    """`foreign` 건은 제목이 긴 외국어 논문."""
    days = [PERIOD.start + timedelta(days=(3 * k) % 28) for k in range(n)]
    out = []
    for k, day in enumerate(days, 1):
        paper = k > n - foreign
        out.append(NewsItem(
            id=f"n{k}", lane="abroad" if paper else "news", field=FIELDS[k % len(FIELDS)],
            title=f"{FOREIGN} part {k}" if paper else f"가상 노선 {k}구간의 지어낸 설비를 고치다",
            outlet="Journal of Imaginary Railway Engineering and Fictional Structures"
            if paper else "가상 매체",
            published=SourceDate(raw=str(day), value=day, precision="day"),
            summary="가상 기관이 지어낸 설비를 고쳤다. 고장이 줄었다고 밝혔다.",
        ))  # fmt: skip
    return out


def content(stages: int = 4, news: int = 10, last: int = 18) -> MonthlyContent:
    """핵심 다섯, 흐름 네 주, 상자 `stages` 개에 사례 셋씩, 소식 `news` 건, 출처는 n1~n`last`."""
    highlights = [
        Highlight(
            id=f"h{n}", figure=BigFigure(item=f"n{n}", measure=Measure(value=f"{n}8", unit="건")),
            title=said("가상 노선의 오래된 지어낸 설비를 한꺼번에 바꾸다", f"n{n}"),
            body=[said(f"가상 기관이 지어낸 설비 {n}8건을 새로 바꾸기로 하고 순서를 정했다.", f"n{n}"),  # noqa: E501
                  said("바꾸는 동안 다른 길로 돌아가는 방법도 함께 마련한다고 밝혔다.", f"n{n}")],
        ) for n in range(1, 6)
    ]  # fmt: skip
    weeks = []
    for w in range(4):
        start = PERIOD.start + timedelta(days=7 * w)
        weeks.append(WeekRow(start=start, end=start + timedelta(days=6), lines=[
            DayLine(day=start + timedelta(days=d), strong=not d,
                    text=said("가상 노선에서 지어낸 설비를 고치고 다시 여는 계획 발표", f"n{w * 3 + d + 1}"))  # noqa: E501
            for d in range(3)
        ]))  # fmt: skip
    deep = DeepArticle(
        field="track", title=said("사람이 보던 틈,\n기계가 먼저 본다", "n1"),
        body=[said("가상 노선에서는 해마다 지어낸 틈이 생겨 사람이 걸어서 하나씩 살펴 왔고, 밤에만 일할 수 "  # noqa: E501
                   "있어 다 보지 못하는 날도 많았다.", "n1") for _ in range(4)],
        stages=[Stage(id=f"s{n}", name=f"지어낸 갈래 {n}", note="무엇을 하는지 적은 지어낸 구절", cases=[  # noqa: E501
            StageCase(name=f"가상 기관 {c}", text=said(
                "지어낸 장치를 달고 다니며 틈을 재고, 사람이 다시 본 것과 견주었다.", f"n{n + c}"))
            for c in range(1, 4)]) for n in range(1, stages + 1)],
        diagrams=[
            Bars(title="지어낸 막대", condition="시험 결과", sources=["n2"], bars=[
                Bar(label=f"방법 {n}", note="지어낸 설명", measure=Measure(value=str(90 - 9 * n),
                                                                     unit="%"))
                for n in range(1, 6)]),
            BeforeAfter(title="지어낸 비교", condition="시연 결과", sources=["n3"],
                        before=Side(label="처음", measure=Measure(value="47", unit="분")),
                        after=Side(label="다시", measure=Measure(value="21", unit="분"))),
        ],
        dark=NoteBlock(id="dark", title=said("다시 재 본 지어낸 값", "n3"),
                       body=[said("같은 구간을 두 번 재어 견주었다.", "n3")]),
        notes=[NoteBlock(id=f"b{n}", title=said(f"지어낸 짧은 글 {n}", "n4"),
                         body=[said("비가 오는 날에는 재기 어려웠다고 밝혔다.", "n4")], limit=n == 1)  # noqa: E501
               for n in (1, 2)],
    )  # fmt: skip
    rows = [
        NewsRow(id=f"r{n}", lane="news", field=FIELDS[n % len(FIELDS)],
                title=said("가상 기관이 지어낸 설비를 새로 달다", f"n{last - news + n}"),
                body=[said("가상 기관이 지어낸 설비를 새로 달고 석 달 동안 살펴본 결과를 내놓았다.",
                           f"n{last - news + n}"),
                      said("또한 다음 해에 다른 노선으로 넓히는 방법을 살펴보기로 하고 순서를 정했다.",  # noqa: E501
                           f"n{last - news + n}")])
        for n in range(1, news + 1)
    ]  # fmt: skip
    basis = "가상 노선에서 지어낸 설비를 고치는 데 걸리는 시간이 줄었고 다시 고장 난 곳도 적었다."
    return MonthlyContent(
        highlights=highlights, accent="h1", deep=deep, news=rows,
        flow=MonthFlow(lead=[said("이달에는 지어낸 설비를 고치는 소식이 이어졌다.", "n1")], weeks=weeks),  # noqa: E501
        insights=[said("지어낸 설비를 고치는 차례를 살펴볼 만하다.", "n1") for _ in range(3)],
        proposals=[
            ProjectProposal(id=f"p{n}", title=f"지어낸 설비를 고치는 차례를 정하는 방법 {n}",
                            basis=[said(basis, "n1") for _ in range(3)],
                            work="가상 노선 몇 곳에서 설비를 재고, 고칠 차례를 정하는 틀을 만들어 견준다.",  # noqa: E501
                            use="점검 계획을 세울 때 쓴다.")
            for n in range(1, 4)
        ],
    )  # fmt: skip


def issue(made: MonthlyContent | None = None, count: int = 18, **changes: object) -> Issue:
    found = items(count)
    base = {
        "id": "monthly-203101", "period": PERIOD, "items": found,
        "picks": [i.id for i in found], "content": made or content(last=count),
    }  # fmt: skip
    return Issue(**(base | changes))
