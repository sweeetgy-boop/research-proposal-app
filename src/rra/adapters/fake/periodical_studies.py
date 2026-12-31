"""연구 칸의 가짜 부품 — 가짜 모드에서 후보 찾기부터 글까지 끝까지 된다. 연구는 지어낸 것이다."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import timedelta

from rra.application.ports.periodical_studies import Place, Told
from rra.application.ports.periodical_writer import Spending
from rra.domain.models.periodical import Fit, Issue, Period, SourceDate, Study
from rra.domain.models.periodical_content import Research, Sentence
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.models.periodical_studies import (
    Candidate,
    FoundStudy,
    Implied,
    Seat,
    SeatFailure,
    Span,
    StudyFind,
    StudyQuery,
)
from rra.domain.rules import periodical_implied as implied_rules
from rra.domain.rules import periodical_seats as rules

# (종류, 어디, 기관, 제목, 초록)
_ROWS = (
    ("paper", "world", "Imaginary University", "An Imaginary Study of {topic}",
     "가상 노선을 본뜬 모의실험으로 점검 간격을 견주었다. 점검 간격을 늘려도 고장은 늘지 않았다."),
    ("paper", "world", "Made-up Institute", "A Second Imaginary Study of {topic}",
     "가상 장비를 실험실 시험에서 살폈다. 온도가 낮을수록 반응이 느려졌다."),
    ("paper", "home", "가상대학교", "{topic}의 지어낸 국내 논문",
     "가상 구간의 기록을 살폈다. 습도가 높은 날에 이상 신호가 많았다."),
    ("project", "home", "가상연구원", "{topic}의 지어낸 국가 과제",
     "[연구목표] 가상 장비를 점검하는 방법을 마련하는 것이 목표다."),
    ("patent", "home", "지어낸 회사", "{topic}의 지어낸 특허",
     "가상 장비의 이상을 소리로 찾는 기술이다. 마이크 신호를 견주어 이상을 가린다."),
)  # fmt: skip


class FakeStudySource:
    """`StudySourcePort` — 자리의 주제어마다 다른 연구 다섯 건."""

    id = "fake"
    label = "가상 자료원"

    async def find(self, query: StudyQuery, span: Span) -> StudyFind:
        topic = query.topic or (query.ko or query.en or ["가상 기술"])[0]
        rows = [
            self._row(n, topic, span)
            for n, r in enumerate(_ROWS)
            if span.projects or r[0] != "project"
        ]
        return StudyFind(rows=rows)

    def _row(self, n: int, topic: str, span: Span) -> FoundStudy:
        kind, side, org, title, text = _ROWS[n]
        day = span.until - timedelta(days=n % 3)
        mark = sum(map(ord, topic)) % 100_000 * 10 + n
        number = f"10-{2_000_000 + mark}" if kind == "patent" else f"10.0000/fake.{mark}"
        when = {}
        if kind == "patent":
            when = {"status": "registered", "registered": day}
        if kind == "project":
            when = {"started": day - timedelta(days=400), "ended": day + timedelta(days=300)}
        return FoundStudy(
            source=self.id,
            title=title.format(topic=topic),
            outlet="가상 학술지" if kind == "paper" else "",
            published=SourceDate(raw=day.isoformat(), value=day, precision="day"),
            url=f"https://example.org/studies/{mark}",
            text=text,
            study=Study(kind=kind, side=side, number=number, org=org, **when),
        )


class FakeStudyEditor:
    """`StudyEditorPort` — 묻지 않고 초록의 문장을 그대로 쓴다."""

    def __init__(self, cfg: PeriodicalSettings, *, cost_usd: float = 0.01):
        self._cfg, self._cost, self._source = cfg, cost_usd, FakeStudySource()

    def _pay(self, spending: Spending) -> None:
        spending.check()
        spending.add(self._cost)

    async def queries(
        self, places: Sequence[Place], *, spending: Spending
    ) -> dict[str, StudyQuery]:
        self._pay(spending)
        return {
            p.slot: StudyQuery(topic=p.label, ko=[f"{p.label} 점검"], en=["imaginary inspection"])
            for p in places
        }

    async def look(
        self,
        place: Place,
        query: StudyQuery,
        period: Period,
        *,
        taken: Collection[str],
        spending: Spending,
    ) -> Seat:
        self._pay(spending)
        got = await self._source.find(query, rules.span(period))
        rows, out = rules.to_judge(got.rows, period, taken, self._cfg)
        fit = Fit(same=True, why="지어낸 까닭 — 같은 가상 기술을 다룬다.", clear=True,
                  pro="지어낸 장점", con="지어낸 단점")  # fmt: skip
        judged = [
            c.model_copy(
                update={
                    "item": c.item.model_copy(
                        update={"study": c.item.study.model_copy(update={"fit": fit})}
                    )
                }
            )
            for c in rows
        ]
        return Seat(
            slot=place.slot,
            about=[i.id for i in place.items],
            query=query,
            candidates=rules.offered(judged, period, taken, self._cfg),
            found=len(got.rows),
            left_out=out,
            failed=[
                SeatFailure(source="fake_down", label="가상의 끊긴 자료원", reason="connection")
            ],
        )

    async def tell(
        self,
        place: Place,
        topic: str,
        chosen: Sequence[Candidate],
        period: Period,
        *,
        spending: Spending,
    ) -> Told:
        self._pay(spending)
        items = [c.item.model_copy(update={"id": f"n{n}"}) for n, c in enumerate(chosen, 1)]

        def body(text: str) -> list[str]:
            return [f"{x.strip().rstrip('.')}." for x in text.split("] ")[-1].split(". ") if x]

        rows = []
        for item, c in zip(items, chosen, strict=True):
            said = [Sentence(text=t, sources=[item.id], by="ai") for t in body(c.text)]
            method = next((m for m in ("모의실험", "실험실 시험") if m in c.text), "")
            if method:
                item = rules.method_from({"method": method, "method_basis": method}, item, c.text)
            title = Sentence(text="지어낸 연구 한 건", sources=[item.id], by="ai")
            rows.append((item, title, said))
        return Told(Research(topic=topic, entries=list(rules.entries(rows))), [r[0] for r in rows])


class FakeImplier:
    """`ImplierPort` 의 가짜 — 이 호의 문장을 앞에서부터 둘씩 묶는다."""

    def __init__(self, cfg: PeriodicalSettings):
        self._cfg = cfg

    _pay = FakeStudyEditor._pay
    _cost = 0.01

    async def imply(self, issue: Issue, *, spending: Spending) -> Implied:
        self._pay(spending)
        rows, left = [], dict(implied_rules.lines(issue.content))
        while left and len(rows) < self._cfg.studies.implied:
            first = next(iter(left))
            line = left.pop(first)
            other = next((k for k, x in left.items() if not {*x.sources} & {*line.sources}), "")
            if not other:
                continue
            left.pop(other)
            said = {
                "title": "지어낸 시사점의 제목이다",
                "facts": [{"id": first, "label": "국내"}, {"id": other, "label": "해외"}],
                "reading": "두 가상 소식을 묶어 본 첫 문장이다. 이어지는 둘째 문장이다.",
                "reason": "지어낸 까닭",
            }
            known = implied_rules.lines(issue.content)
            rows.append(implied_rules.row_from(said, known, len(rows) + 1))
        return Implied(lead="지어낸 앞말이다.", point="지어낸 이달의 한 문장이다.", rows=rows)
