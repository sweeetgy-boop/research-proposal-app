"""종이에 찍을 글을 정한다 (ADR 0147) — 출처 번호, 쪽, 빈 갈래, 자리 이름. 순수 함수."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from datetime import date

from rra.domain.models.periodical import Issue, LaneResult, NewsItem
from rra.domain.models.periodical_content import (
    AiProposal,
    Content,
    DeepArticle,
    FieldPage,
    Highlight,
    Implication,
    MonthlyContent,
    NewsRow,
    NoteBlock,
    ProjectProposal,
    Sentence,
    WeeklyContent,
)
from rra.domain.models.periodical_diagram import Diagram
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.models.periodical_sheet import PeriodicalSheet, SheetField, SheetGap, SheetSource
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_month as month
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_research as research
from rra.domain.rules.periodical_colors import palette_of

NO_NUMBER = "호수 미정"
INSIGHTS = "시사점"
LEAD_PAGE = {"weekly": 3, "monthly": 4}
NEWS_PAGE = {"weekly": 4, "monthly": 6}
_HANGUL = re.compile("[가-힣]")


Piece = tuple[str, str, list[str]]  # (자리, 글, 바탕 소식)


def sentences_of(content: Content) -> Iterator[Piece]:
    """찍는 차례대로. 도해와 큰 숫자도 바탕 소식이 있어 함께 센다."""
    for h in content.highlights:
        yield from _highlight(h)
    if isinstance(content, WeeklyContent):
        lead = content.lead
        yield _said("lead.title", lead.title)
        yield from (_said("lead.body", s) for s in lead.body)
        yield from _drawn("lead.diagram", lead.diagram)
        yield "lead.figure", lead.figure.measure.text or lead.figure.word, _one(lead.figure.item)
        yield from (_said("lead.figure", s) for s in lead.figure_note)
        yield from (_said("lead.meaning", s) for s in lead.meaning.sentences)
        yield from (_said(*x) for x in fields.studies_in("lead.research", lead.research))
        yield from _news(content)
        return
    yield from (_said("flow", s) for s in content.flow.lead)
    for w in content.flow.weeks:
        yield from (_said(f"flow.{w.start.isoformat()}", line.text) for line in w.lines)
    deep = content.deep
    yield _said("deep.title", deep.title)
    yield from (_said("deep.body", s) for s in deep.body)
    for stage in deep.stages:
        yield from (_said(f"deep.stages.{stage.id}", c.text) for c in stage.cases)
    for n, d in enumerate(deep.diagrams, 1):
        yield from _drawn(f"deep.diagram{n}", d)
    for slot, note in notes_of(deep):
        yield _said(slot, note.title)
        yield from (_said(slot, s) for s in note.body)
    yield from _news(content)
    yield from (_said("insights", s) for s in content.insights)
    for p in content.proposals:
        yield from (_said(f"proposals.{p.id}", s) for s in p.basis)
    for r in content.implications.rows if content.implications else []:
        yield from (_said(f"implications.{r.id}", f.text) for f in r.facts)


def _said(slot: str, s: Sentence) -> Piece:
    return slot, s.text, s.sources


def _one(item: str) -> list[str]:
    return [item] if item else []


def _drawn(slot: str, d: Diagram | None) -> Iterator[Piece]:
    if d is not None:
        yield slot, d.title or "도해", d.sources


def _highlight(h: Highlight) -> Iterator[Piece]:
    slot = f"highlights.{h.id}"
    yield slot, h.figure.measure.text or h.figure.word, _one(h.figure.item)
    yield _said(slot, h.title)
    yield from (_said(slot, s) for s in h.body)


def _news(content: Content) -> Iterator[Piece]:
    for row in content.news:
        yield from _row(row)
    for page in content.field_pages:
        yield from _field(page)


def _field(p: FieldPage) -> Iterator[Piece]:
    """분야 한 쪽 — 요약, 큰 숫자와 설명, 대표 소식, 도해, 나머지."""
    said = [_said(*x) for x in fields.sentences(p)]
    after = 1 + len(p.figure_note) + 1 + len(p.body)
    yield said[0]
    figure = p.figure.measure.text or p.figure.word
    yield fields.slot(p, "figure"), figure, _one(p.figure.item)
    yield from said[1:after]
    yield from _drawn(fields.slot(p, "diagram"), p.diagram)
    yield from said[after:]


def _row(row: NewsRow) -> Iterator[Piece]:
    yield _said(f"news.{row.id}", row.title)
    yield from (_said(f"news.{row.id}", s) for s in row.body)


def notes_of(deep: DeepArticle) -> list[tuple[str, NoteBlock]]:
    """심층 주제 뒤쪽의 짧은 글 — 어두운 상자가 먼저."""
    return [("deep.dark", deep.dark), *((f"deep.notes.{n.id}", n) for n in deep.notes)]


def diagrams_of(content: Content | None) -> list[tuple[str, Diagram]]:
    if content is None:
        return []
    own = [(fields.slot(p, "diagram"), p.diagram) for p in content.field_pages if p.diagram]
    if isinstance(content, WeeklyContent):
        lead = content.lead.diagram
        return [*([("lead.diagram", lead)] if lead else []), *own]
    return [*((f"deep.diagram{n}", d) for n, d in enumerate(content.deep.diagrams, 1)), *own]


Proposal = AiProposal | ProjectProposal | Implication


def proposals_of(content: Content | None) -> list[tuple[str, Proposal]]:
    """AI 제안 — (자리, 제안)."""
    if content is None:
        return []
    own = [(fields.slot(p, "meaning"), p.meaning) for p in content.field_pages if p.meaning]
    if isinstance(content, WeeklyContent):
        return [("lead.meaning", content.lead.meaning), *own]
    if content.implications:
        return [*own, *((f"implications.{r.id}", r) for r in content.implications.rows)]
    insights = AiProposal(
        id="insights",
        heading=INSIGHTS,
        sentences=content.insights[:10],
        checked=content.insights_checked,
    )
    ideas = ((f"proposals.{p.id}", p) for p in content.proposals)
    return [*own, ("insights", insights), *ideas]


def proposal_text(p: Proposal) -> str:
    """제안에 적힌 글 모두 — 비었는지와 바뀌었는지를 본다."""
    if isinstance(p, AiProposal):
        parts = [p.heading, *(s.text for s in p.sentences)] if p.sentences else []
    elif isinstance(p, Implication):
        parts = [p.title, *(t for f in p.facts for t in (f.label, f.text.text)), p.reading]
    else:
        parts = [p.title, *(s.text for s in p.basis), p.work, p.use]
    return "\n".join(t for t in parts if t)


def numbering(content: Content, items: Mapping[str, NewsItem]) -> dict[str, int]:
    """소식 id → 찍는 번호. 처음 나오는 차례로 1부터 — 없는 소식은 세지 않는다."""
    cited = (i for _, text, sources in sentences_of(content) if text for i in sources)
    return {i: n for n, i in enumerate(dict.fromkeys(i for i in cited if i in items), 1)}


def slots(content: Content) -> dict[str, str]:
    """자리 이름 → 화면에 보이는 이름."""
    out = {"cover.title": "표지 제목", "cover.subtitle": "표지 부제"}
    for n, h in enumerate(content.highlights, 1):
        out[f"highlights.{h.id}"] = f"한눈에 {n}번째 소식"
    if isinstance(content, WeeklyContent):
        out |= {
            "lead.title": "핵심 기사 제목",
            "lead.body": "핵심 기사 글",
            "lead.diagram": "핵심 기사 도해",
            "lead.figure": "핵심 기사 큰 숫자",
            "lead.meaning": "우리 연구원에 주는 의미",
        }
        out |= fields.study_names("lead.research", "핵심 기사 연구", content.lead.research)
    else:
        out["flow"] = "한 달의 흐름"
        for w in content.flow.weeks:
            name = f"{periods.number_in_month(w.start)}주"
            out[f"flow.{w.start.isoformat()}"] = f"한 달의 흐름 {name}"
        deep = content.deep
        out |= {"deep.title": "심층 주제 제목", "deep.body": "심층 주제 글"}
        for n, stage in enumerate(deep.stages, 1):
            out[f"deep.stages.{stage.id}"] = f"심층 주제 단계 {n}"
        for n, _ in enumerate(deep.diagrams, 1):
            out[f"deep.diagram{n}"] = f"심층 주제 도해 {n}"
        for n, (slot, _) in enumerate(notes_of(deep)):
            out[slot] = f"심층 주제 짧은 글 {n}" if n else "심층 주제 어두운 상자"
        out["insights"] = INSIGHTS
        for n, p in enumerate(content.proposals, 1):
            out[f"proposals.{p.id}"] = f"과제 제안 {n}"
        out["implications"] = INSIGHTS
        for n, r in enumerate(content.implications.rows if content.implications else [], 1):
            out[f"implications.{r.id}"] = f"{INSIGHTS} {n}"
    for n, row in enumerate(content.news, 1):
        out[f"news.{row.id}"] = f"분야별 소식 {n}번째"
    out |= fields.names(content)
    pages = fields.last_page(content) + bool(content.field_pages)  # 출처가 넘치면 한 쪽 더
    out |= {"sources": "출처", "notes": "마지막 쪽의 안내"}
    return out | {f"page.{n}": f"{n}쪽" for n in range(1, pages + 1)}


_IDEAS = ("insights", "proposals", "implications")


def page_of(kind: str, content: Content | None, slot: str) -> int:
    """그 자리가 있는 쪽. 모르는 자리는 출처의 쪽."""
    head = slot.partition(".")[0]
    pages = {"cover": 1, "highlights": 2, "lead": 3, "flow": 3, **dict.fromkeys(_IDEAS, 7)}
    page = pages.get(head, 4 if kind == "weekly" else 8)
    if content is not None and content.field_pages:
        if head in _IDEAS:
            page = fields.ideas_page(content)
        elif head == "fields":
            page = fields.pages(content).get(slot.split(".")[1], page)
        elif head not in pages:
            page = fields.last_page(content)
    if head == "news":
        page = NEWS_PAGE[kind]
    elif head == "deep":
        page = 4 if slot.startswith(("deep.title", "deep.body", "deep.stages")) else 5
    return page


def place(issue: Issue, slot: str) -> str:
    """쪽과 칸의 이름 — "3쪽 핵심 기사 제목"."""
    head, page = slot.partition(".")[0], page_of(issue.kind, issue.content, slot)
    name = {"cover.title": "표지 제목", "cover.subtitle": "표지 부제", "items": "출처"}
    named = slots(issue.content) if issue.content else {}
    return f"{page}쪽 {named.get(slot) or name.get(slot) or name.get(head, '글')}"


source_line = research.source_line


def cited_on(content: Content) -> dict[int, list[str]]:
    """쪽 → 그 쪽의 글이 단 자료."""
    out: dict[int, dict[str, None]] = {}
    for slot, text, sources in sentences_of(content):
        if text:
            page = page_of(content.kind, content, slot)
            out.setdefault(page, {}).update(dict.fromkeys(sources))
    return {page: list(ids) for page, ids in out.items()}


def _pages(content: Content, items: Mapping[str, NewsItem]) -> dict[str, int]:
    """'한눈에' 의 소식이 이어지는 쪽 — 핵심 기사가 먼저, 다음이 분야별 소식."""
    lead: set[str] = set()
    news: dict[str, list[int]] = {}  # 소식 → 쪽들
    at = fields.pages(content)
    for slot, text, sources in sentences_of(content):
        if text and slot.startswith(("lead.", "deep.")):
            lead.update(sources)
        elif text and slot.startswith("news."):
            news.update({i: [NEWS_PAGE[content.kind]] for i in sources})
        elif text and slot.startswith("fields."):
            for i in sources:
                news.setdefault(i, []).append(at[slot.split(".")[1]])
    out: dict[str, int] = {}
    for h in content.highlights:
        own = {i for _, _, sources in _highlight(h) for i in sources}
        if own & lead:
            out[h.id] = LEAD_PAGE[content.kind]
        elif found := [page for i, on in news.items() if i in own for page in on]:
            home = [at[items[i].field] for i in own if i in items and items[i].field in at]
            out[h.id] = next((p for p in home if p in found), found[0])
    return out


def lane_note(result: LaneResult | None, picked: bool, kind: str, cfg: PeriodicalSettings) -> str:
    """고른 소식이 없는 갈래에 적는 말. 못 찾은 것과 확인하지 못한 것을 나눈다."""
    if picked:
        return ""
    words = cfg.wording
    if result is None or not set(result.asked) - {f.source for f in result.failed}:
        note = words.not_reached if result is None or not result.found else words.not_picked
    else:
        note = words.not_picked if result.found else words.nothing_found
    return note.format(period=periods.THIS[kind])


def gaps(issue: Issue, cfg: PeriodicalSettings) -> list[SheetGap]:
    picked = {i.lane for i in issue.items if i.id in issue.picks}
    results = {r.lane: r for r in issue.lanes}
    out = []
    for lane in cfg.lanes:
        text = lane_note(results.get(lane.id), lane.id in picked, issue.kind, cfg)
        if text:
            out.append(SheetGap(lane=lane.id, label=lane.label, text=text))
    return out


def _eun(number: int) -> str:
    """번호 뒤의 은/는 — "[2]는", "[3]은"."""
    return "는" if number % 10 in (2, 4, 5, 9) else "은"


def _closed(word: str) -> bool:
    """받침으로 끝나는 말인가 — "은"과 "는"을 가린다."""
    return not "가" <= word[-1] <= "힣" or (ord(word[-1]) - ord("가")) % 28 != 0


def _outside(issue: Issue, numbers: Mapping[str, int], cfg: PeriodicalSettings) -> list[str]:
    """조사 기간 밖의 자료 — 날짜와 까닭이 같으면 한 줄에."""
    items = issue.known
    groups: dict[tuple[bool, str, str], list[int]] = {}
    for i, n in numbers.items():
        if items[i].outside:
            may = periods.may_be_within(items[i].published, issue.period)
            key = (may, periods.date_label(items[i].published), items[i].why)
            groups.setdefault(key, []).append(n)
    out = []
    for (may, day, why), found in groups.items():
        said = (cfg.wording.unsure_date if may else cfg.wording.outside).format(
            number="·".join(f"[{n}]" for n in found),
            eun=_eun(found[-1]),
            date=day,
        )
        out.append(f"{said} {why}".strip())
    return out


def reading_notes(issue: Issue, numbers: Mapping[str, int], cfg: PeriodicalSettings) -> list[str]:
    """마지막 쪽의 "읽기 전에" — 언제의 자료인지, 찾지 않은 것, 기간 밖의 자료, 표지는 삽화."""
    words = cfg.wording
    content = issue.content
    items = issue.known
    out = [words.period_note.format(range=periods.range_label(issue.period))]
    if issue.as_of:
        out.append(words.as_of_note.format(as_of=periods.as_of_label(issue.as_of)))
    if issue.kind == "monthly":  # 주간은 빈 갈래를 소식 자리에 적는다
        if made := "·".join(str(m.number) for m in issue.made_from if m.number):
            out.append(words.made_from.format(numbers=f"제{made}호"))
        if skipped := skipped_weeks(issue):
            names = "·".join(w.name for w in skipped)
            out.append(words.skipped_weeks.format(names=names))
        if searched := searched_weeks(issue):
            names = "·".join(w.name for w in searched)
            out.append(words.searched_weeks.format(names=names))
        if waiting := month.waiting(issue):
            names = "·".join(w.name for w in waiting)
            out.append(words.waiting_weeks.format(names=names))
        have = {items[i].lane for i in numbers}
        asked = {r.lane for r in issue.lanes if _reached(r)}
        lanes = [x for x in cfg.lanes if x.id not in have]
        said = {items[i].field for i in numbers}
        if isinstance(content, MonthlyContent):
            said |= {r.field for r in content.news} | {content.deep.field}
        # 분야마다 한 쪽이면 제 쪽에 적는다
        by_field = fields.by_field(issue.layout)
        unsaid = [] if by_field else [x.label for x in cfg.fields if x.id not in said]
        found = {r.lane for r in issue.lanes if r.found} | {i.lane for i in issue.items}
        for text, names in (
            (words.not_searched, [x.label for x in lanes if x.id not in asked | found]),
            (words.empty_lanes, [x.label for x in lanes if x.id in asked - found]),
            (words.unused_lanes, [x.label for x in lanes if x.id in found]),
            (words.empty_fields, unsaid),
        ):
            if names:
                out.append(text.format(names="·".join(names)))
    out += _outside(issue, numbers, cfg)
    studied = [i for i in issue.studies if i.id in numbers and i.study]
    if any(not periods.within(research.dated(i.study, i.published), issue.period) for i in studied):
        out.append(words.older_studies)
    abroad = {x.id for x in cfg.lanes if x.abroad}
    if any(items[i].lane in abroad or not _HANGUL.search(items[i].title) for i in numbers):
        out.append(words.abroad)
    marks: dict[
        str, bool
    ] = {}  # 분야마다 있는 같은 칸은 한 줄로 — 하나라도 확인 전이면 확인 전이다
    for slot, p in proposals_of(content):
        if isinstance(p, AiProposal) and p.sentences:
            own = slot.startswith("fields.") or not p.heading
            heading = words.meaning if own else p.heading
            marks[heading] = marks.get(heading, True) and p.checked
    for state, note in ((True, words.proposal_checked), (False, words.proposal_unchecked)):
        if names := [h for h, checked in marks.items() if checked is state]:
            made = note.format(heading="’·‘".join(names))
            out.append(made if _closed(names[-1]) else made.replace("’은 ", "’는 ", 1))
    return [*out, words.cover_note]


def field_state(issue: Issue, page: FieldPage, cfg: PeriodicalSettings) -> tuple[str, str]:
    """소식이 없는 분야에 적는 말과 찾아본 자료원. 찾지 않은 것, 찾았지만 없는 것, 연결하지
    못한 것을 나눈다."""
    if any(text for _, text, _ in _field(page)):
        return "", ""
    words, field = cfg.wording, page.field
    if fields.picked_in(issue, field):
        return words.field_unwritten, ""
    asked = list(dict.fromkeys(x for r in issue.lanes for x in r.asked))
    failed = {f.source for r in issue.lanes for f in r.failed}
    labels = {s.id: s.label for s in cfg.sources}

    def named(ids: list[str]) -> str:
        return "·".join(labels.get(x, x) for x in ids)

    reached = [x for x in asked if x not in failed]
    if any(i.field == field for i in issue.items):
        note = words.not_picked
    elif not asked:
        note = words.field_not_asked
    else:
        note = words.nothing_found if reached else words.not_reached
    lines = [words.field_searched.format(names=named(reached))] if reached else []
    if lost := [x for x in asked if x in failed]:
        lines.append(words.field_failed.format(names=named(lost)))
    return note.format(period=periods.THIS[issue.kind]), " ".join(lines)


def field_heads(issue: Issue, content: Content, cfg: PeriodicalSettings) -> list[SheetField]:
    out = []
    at = fields.pages(content)
    for n, p in enumerate(content.field_pages, 1):
        empty, searched = field_state(issue, p, cfg)
        head = SheetField(field=p.field, number=n, label=p.label or p.field, page=at[p.field])
        out.append(head.model_copy(update={"empty": empty, "searched": searched}))
    return out


def _collected(issue: Issue) -> set[date]:
    """확정한 주간호로 모은 주의 첫날."""
    made = {m.issue for m in issue.made_from}
    return {w.start for i, w in month.week_ids(issue.period).items() if i in made}


def range_of(issue: Issue) -> str:
    """기간. 끝나지 않은 달에 만들었으면 언제까지의 자료인지도."""
    said = periods.range_label(issue.period)
    return f"{said} ({periods.as_of_label(issue.as_of)})" if issue.as_of else said


def skipped_weeks(issue: Issue) -> list[periods.MonthWeek]:
    """확정한 주간호가 없어 빼기로 한 주."""
    gone = {w.start for w in issue.weeks if w.choice == "skip"}
    gone -= _collected(issue)
    return [w for w in periods.weeks_of(issue.period) if w.start in gone]


def searched_weeks(issue: Issue) -> list[periods.MonthWeek]:
    """주간호가 없어 자료를 새로 찾은 주 — 그 뒤에 주간호로 모았으면 아니다."""
    looked = {w.start for w in issue.weeks if w.choice == "find" and w.looked}
    looked -= _collected(issue)
    return [w for w in periods.weeks_of(issue.period) if w.start in looked]


def week_notes(issue: Issue, cfg: PeriodicalSettings) -> dict[str, str]:
    """흐름표에서 줄이 없는 까닭 — 모으지 않은 주와 싣지 않은 주를 "확인된 소식 없음" 이라 하지
    않는다. 뺀 주라도 달 전체에서 더 찾은 소식이 있으면 모으지 않은 것이 아니다."""
    skipped = {w.start for w in skipped_weeks(issue)}
    waiting = {w.start for w in month.waiting(issue)}
    out = {}
    for w in periods.weeks_of(issue.period):
        if w.start in waiting:
            out[w.start.isoformat()] = cfg.wording.waiting_week
        elif any(periods.within(i.published, w) for i in issue.items):
            out[w.start.isoformat()] = cfg.wording.unlisted_week
        elif w.start in skipped:
            out[w.start.isoformat()] = cfg.wording.skipped_week
    return out


def _reached(result: LaneResult) -> bool:
    return bool(set(result.asked) - {f.source for f in result.failed}) or result.found > 0


def _ideas_note(content: Content, cfg: PeriodicalSettings) -> str:
    """시사점 쪽의 맨 아래 문구."""
    if not isinstance(content, MonthlyContent):
        return ""
    if content.implications:
        return research.IMPLIED_NOTE
    return cfg.wording.proposal_note if content.proposals else ""


def sheet(issue: Issue, cfg: PeriodicalSettings) -> PeriodicalSheet:
    """찍을 한 부. 글을 아직 쓰지 않았으면 빈 쪽이다."""
    content = issue.content
    if content is None:
        content = WeeklyContent() if issue.kind == "weekly" else MonthlyContent()
    if issue.status != "fixed":  # 확정한 호는 그때의 차례와 이름 그대로
        content = fields.arranged(content, issue, cfg)
    items = issue.known
    numbers = numbering(content, items)
    by_field, studied = fields.by_field(issue.layout), issue.layout == fields.STUDIED
    most_named = cfg.field_pages.feet_named
    own = cfg.weekly if issue.kind == "weekly" else cfg.monthly
    ids = [h.id for h in content.highlights]
    monthly = isinstance(content, MonthlyContent)
    return PeriodicalSheet(
        kind=issue.kind,
        masthead=cfg.masthead,
        kind_label=periods.KIND_LABELS[issue.kind],
        issue_label=f"제{issue.number}호" if issue.number else NO_NUMBER,
        period_label=periods.label(issue.period),
        range_label=range_of(issue),
        department=cfg.department,
        cover_title=issue.cover.title,
        cover_subtitle=issue.cover.subtitle,
        palette=palette_of(cfg.palettes, issue.cover.palette, own.palette),
        strip=issue.cover.strip or own.strip,
        accent=content.accent if content.accent in ids else next(iter(ids), ""),
        content=content,
        numbers=numbers,
        lane_labels={x.id: x.label for x in cfg.lanes},
        field_labels={x.id: x.label for x in cfg.fields},
        pages=_pages(content, items),
        layout=issue.layout,
        fields=field_heads(issue, content, cfg) if by_field else [],
        see={"deep" if monthly else "lead": LEAD_PAGE[issue.kind]} if by_field else {},
        feet=research.feet(cited_on(content), items, numbers, most_named) if studied else {},
        studies={i.id: research.said_study(i) for i in issue.studies if i.id in numbers},
        related=fields.related(issue.items, cfg) if by_field else {},
        gaps=[] if monthly or by_field else gaps(issue, cfg),
        sources=[
            SheetSource(number=n, item=i, text=source_line(items[i]), url=items[i].url)
            for i, n in numbers.items()
        ],
        meaning_heading=cfg.wording.meaning,
        empty_week=cfg.wording.empty_week if monthly else "",
        week_notes=week_notes(issue, cfg) if monthly else {},
        proposal_note=_ideas_note(content, cfg),
        notes_heading=cfg.wording.notes_heading,
        notes=reading_notes(issue, numbers, cfg),
    )
