"""분야마다 한 쪽 (ADR 0149) — 분야의 이름과 차례, 쪽 번호, 글 자리, 초안의 모양 바꾸기. 순수 함수.

이 호의 분야가 무엇인지는 늘 `specs` 로 묻는다. 저장된 호에는 그때의 이름이 남아 있어
(`FieldPage.label`) 설정이 바뀌어도 이미 확정한 호는 그대로 찍힌다.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence

from rra.domain.models.periodical import Issue, IssueLayout, NewsItem
from rra.domain.models.periodical_content import (
    AiProposal,
    Content,
    FieldPage,
    MonthlyContent,
    NewsRow,
    Research,
    SeenElsewhere,
    Sentence,
    WeeklyContent,
)
from rra.domain.models.periodical_settings import FieldSpec, PeriodicalSettings
from rra.domain.rules import periodical_infographic as infographic
from rra.domain.rules import periodical_research as research

BY_FIELD: IssueLayout = "fields6"
STUDIED: IssueLayout = "research6"  # 분야마다 한 쪽 + 연구 칸·쪽 아래 출처·시사점 (ADR 0150)
FIRST_PAGE = {"weekly": 4, "monthly": 6}  # 첫 분야의 쪽
MEANING = "우리 연구원에 주는 의미"
PARTS = {
    "summary": "한 문장 요약",
    "figure": "큰 숫자",
    "main": "대표 소식",
    "diagram": "도해",
    "others": "그 밖의 소식",
    "elsewhere": "다른 쪽에 실은 소식",
    "meaning": MEANING,
}


def by_field(layout: str) -> bool:
    """분야마다 한 쪽인 모양인가."""
    return layout in (BY_FIELD, STUDIED)


def new_layout(cfg: PeriodicalSettings) -> IssueLayout:
    """지금 새로 만드는 호의 모양 — 연구 칸이 있는 모양을 켜면 처음부터 그 모양이다."""
    own = cfg.field_pages
    if own.enabled and own.research:
        return STUDIED
    return BY_FIELD if own.enabled and own.for_new else ""


def by_ai(issue: Issue) -> bool:
    """분야 쪽을 AI 가 쓰는 모양인가 — 연구 칸이 있는 모양만."""
    return issue.layout == STUDIED


def written_fields(cfg: PeriodicalSettings, issue: Issue) -> tuple[FieldSpec, ...]:
    """AI 가 쪽을 쓰는 분야. 그런 모양이 아니면 비어 있다."""
    return tuple(specs(cfg, issue)) if by_ai(issue) else ()


def specs(cfg: PeriodicalSettings, issue: Issue) -> Sequence[FieldSpec]:
    """이 호의 분야 — 이름·차례·찾는 말을 쓰는 곳은 모두 여기로 묻는다."""
    if not by_field(issue.layout):
        return cfg.fields
    known = {f.id: f for f in cfg.fields}
    return tuple(known[i] for i in cfg.field_pages.fields)


def arranged[C: (WeeklyContent, MonthlyContent)](
    content: C, issue: Issue, cfg: PeriodicalSettings
) -> C:
    """분야 쪽을 설정의 차례로 놓고, 빠진 분야는 빈 쪽으로 채우고, 이름을 적는다. 설정에 없는
    분야의 쪽은 버리지 않고 뒤에 둔다. 옛 모양의 호는 그대로다."""
    if not by_field(issue.layout):
        return content
    have = {p.field: p for p in content.field_pages}
    rows = [
        have.pop(f.id, FieldPage(field=f.id)).model_copy(update={"label": f.label})
        for f in specs(cfg, issue)
    ]
    return content.model_copy(update={"field_pages": [*rows, *have.values()]})


# ── 쪽 번호 ──────────────────────────────────────────────
def pages(content: Content) -> dict[str, int]:
    """분야 → 쪽 번호."""
    return {p.field: n for n, p in enumerate(content.field_pages, FIRST_PAGE[content.kind])}


def ideas_page(content: Content) -> int:
    """월간의 시사점과 과제 제안 — 7쪽, 분야마다 한 쪽이면 12쪽."""
    return FIRST_PAGE["monthly"] + (len(content.field_pages) or 1)


def last_page(content: Content) -> int:
    """출처의 쪽 — 4·8쪽, 분야마다 한 쪽이면 10·13쪽. 출처가 넘치면 한 쪽이 더 붙는다."""
    if isinstance(content, MonthlyContent):
        return ideas_page(content) + 1
    return FIRST_PAGE["weekly"] + len(content.field_pages)


# ── 글 자리 ──────────────────────────────────────────────
def slot(page: FieldPage, part: str, block: str = "") -> str:
    return f"fields.{page.field}.{part}" + (f".{block}" if block else "")


def names(content: Content) -> dict[str, str]:
    """자리 → 화면에 보이는 이름 "전기·신호 대표 소식"."""
    out: dict[str, str] = {}
    for p in content.field_pages:
        label = p.label or p.field
        for part, name in PARTS.items():
            if part == "others":
                for n, r in enumerate(p.others, 1):
                    out[slot(p, part, r.id)] = f"{label} {name} {n}번째"
            else:
                out[slot(p, part)] = f"{label} {name}"
        out |= study_names(slot(p, "research"), f"{label} 연구", p.research)
        if own := p.infographic:
            at, name = slot(p, "infographic"), f"{label} 인포그래픽"
            out[at] = name
            out |= {
                f"{at}.{x.id}": f"{name} {n}번째 칸"
                for n, x in enumerate((*own.cards, *own.sides), 1)
            }
    return out


def study_names(at: str, name: str, box: Research | None) -> dict[str, str]:
    if box is None:
        return {}
    rows = box.entries
    return {at: f"{name} 칸"} | {f"{at}.{e.id}": f"{name} {n}번째" for n, e in enumerate(rows, 1)}


def news_of(page: FieldPage) -> Iterator[tuple[str, Sentence, Sequence[Sentence]]]:
    """(자리, 제목, 본문) — 대표 소식이 먼저."""
    yield slot(page, "main"), page.title, page.body
    yield from ((slot(page, "others", r.id), r.title, r.body) for r in page.others)


def sentences(page: FieldPage) -> Iterator[tuple[str, Sentence]]:
    """(자리, 글) — 문장만, 찍는 차례대로."""
    yield slot(page, "summary"), page.summary
    yield from ((slot(page, "figure"), s) for s in page.figure_note)
    for name, title, body in news_of(page):
        yield from ((name, s) for s in (title, *body))
    yield from ((slot(page, "elsewhere"), e.text) for e in page.elsewhere)
    if page.meaning:
        yield from ((slot(page, "meaning"), s) for s in page.meaning.sentences)
    yield from studies_in(slot(page, "research"), page.research)
    yield from infographic.sentences(slot(page, "infographic"), page.infographic)


def studies_in(at: str, box: Research | None) -> Iterator[tuple[str, Sentence]]:
    """찍는 연구만 — 두 건보다 적어 빼는 칸의 출처는 번호를 받지 않는다."""
    for e in research.shown(box):
        yield from ((f"{at}.{e.id}", s) for s in (e.title, *e.body))


# ── 소식 ─────────────────────────────────────────────────
def picked_in(issue: Issue, field: str) -> list[NewsItem]:
    """그 분야로 고른 소식 — 핵심 기사나 심층 주제에 쓴 것도 센다."""
    picks = set(issue.picks)
    return [i for i in issue.items if i.id in picks and i.field == field]


def related(items: Iterable[NewsItem], cfg: PeriodicalSettings) -> dict[str, str]:
    """소식 → "전기·신호, 차량" — "관련:" 뒤에 찍는 분야 이름."""
    labels = {f.id: f.label for f in cfg.fields}
    out = {}
    for i in items:
        if said := [labels[x] for x in i.related if x in labels and x != i.field]:
            out[i.id] = ", ".join(said)
    return out


# ── 초안의 모양 바꾸기 ────────────────────────────────────
def main_items(content: Content) -> dict[str, str]:
    """핵심 기사나 심층 주제의 소식 → 그 자리."""
    if isinstance(content, MonthlyContent):
        deep = content.deep
        said = [deep.title, *deep.body, *(c.text for s in deep.stages for c in s.cases)]
        return {i: "deep" for s in said for i in s.sources}
    return {i: "lead" for s in (content.lead.title, *content.lead.body) for i in s.sources}


def main_pages(content: Content) -> dict[str, set[int]]:
    """핵심 기사·심층 주제의 소식 → 실린 쪽. 분야 쪽의 "3쪽에서 다뤘다" 를 여기에 견준다."""
    if isinstance(content, WeeklyContent):
        return {i: {3} for i in main_items(content)}
    out: dict[str, set[int]] = {i: {4} for i in main_items(content)}
    deep = content.deep
    notes = [s for n in (deep.dark, *deep.notes) for s in (n.title, *n.body)]
    for part in (*deep.diagrams, *notes):
        for i in part.sources:
            out.setdefault(i, set()).add(5)
    return out


def turned(issue: Issue, to: IssueLayout, cfg: PeriodicalSettings) -> tuple[Issue, list[str]]:
    """초안을 다른 모양으로 — (바꾼 호, 알릴 말). 지금 글은 `shelves` 에 그대로 두고, 전에 그
    모양으로 쓴 글이 있으면 꺼낸다. 없으면 지금 글에서 그 모양에 있는 칸만 옮긴다."""
    if issue.layout == to:
        return issue, []
    now, before = issue.content, issue.shelves.get(to)
    shelves = {k: v for k, v in issue.shelves.items() if k != to}
    if now is not None:
        shelves[issue.layout] = now
    done = issue.model_copy(update={"layout": to, "shelves": shelves, "content": before})
    told: list[str] = []
    if before is not None:
        told = [
            "전에 이 모양으로 쓴 글을 다시 꺼냈습니다. 방금까지의 글은 다른 모양에 남아 있습니다."
        ]
    elif now is not None:
        content = now
        if by_field(to) and not by_field(issue.layout):
            content, told = _by_field(now, done, cfg)
        elif not to:
            content = _as_rows(now)
        if STUDIED in (to, issue.layout):
            content = _own_boxes(content, to == STUDIED)
        if to == STUDIED:
            told = [*told, NEW_BOXES]
        done = done.model_copy(update={"content": content})
    return done, told


NEW_BOXES = (
    "‘우리 연구원에 주는 의미’와 과제 제안은 이 모양에 없어 옮기지 않았습니다."
    " 앞의 글은 다른 모양에 남아 있습니다."
)


def _own_boxes[C: (WeeklyContent, MonthlyContent)](content: C, studied: bool) -> C:
    """그 모양에 없는 칸을 비운다 — 연구 칸과 시사점은 새 모양에만, 의미와 과제 제안은
    앞의 모양에만 있다."""
    gone = {"meaning": None} if studied else {"research": None, "infographic": None}
    update: dict[str, object] = {
        "field_pages": [p.model_copy(update=gone) for p in content.field_pages]
    }
    if isinstance(content, WeeklyContent):
        lead = {"meaning": AiProposal(id="meaning")} if studied else {"research": None}
        update["lead"] = content.lead.model_copy(update=lead)
    elif studied:
        update |= {"insights": [], "insights_checked": False, "proposals": []}
    else:
        update["implications"] = None
    return content.model_copy(update=update)


def _by_field[C: (WeeklyContent, MonthlyContent)](
    content: C, issue: Issue, cfg: PeriodicalSettings
) -> tuple[C, list[str]]:
    fields = [f.id for f in specs(cfg, issue)]
    rows: dict[str, list[NewsRow]] = defaultdict(list)
    for r in content.news:
        rows[r.field].append(r)
    most = 1 + cfg.field_pages.others
    seen = _seen(content, issue)
    made = []
    for f in fields:
        own = rows[f][:most] or [NewsRow(id="none")]
        made.append(
            FieldPage(
                field=f,
                title=own[0].title,
                body=own[0].body,
                others=own[1:],
                elsewhere=seen.get(f, []),
            )
        )
    left = len(content.news) - sum(len(rows[f][:most]) for f in fields)
    done = content.model_copy(update={"news": [], "field_pages": made})
    told = f"분야 쪽에 옮기지 못한 소식이 {left}건 있습니다. 넣을 분야를 정해 주십시오."
    return arranged(done, issue, cfg), [told] if left else []


def _seen(content: Content, issue: Issue) -> dict[str, list[SeenElsewhere]]:
    """핵심 기사·심층 주제의 제목을 그 소식의 분야 쪽에 한 줄로."""
    main = content.deep if isinstance(content, MonthlyContent) else content.lead
    where = "deep" if isinstance(content, MonthlyContent) else "lead"
    items = issue.known
    field = next((items[i].field for i in main.title.sources if i in items), "")
    if not main.title.text:
        return {}
    text = main.title.model_copy(update={"text": " ".join(main.title.text.split()), "bold": []})
    return {field: [SeenElsewhere(text=text, where=where)]}


def _as_rows[C: (WeeklyContent, MonthlyContent)](content: C) -> C:
    news: list[NewsRow] = []
    for p in content.field_pages:
        for _, title, body in news_of(p):
            if title.text or body:
                row = NewsRow(id=f"r{len(news) + 1}", field=p.field, title=title, body=list(body))
                news.append(row)
    return content.model_copy(update={"news": news, "field_pages": []})
