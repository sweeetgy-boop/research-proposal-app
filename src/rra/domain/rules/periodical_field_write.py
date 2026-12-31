"""분야 한 쪽을 AI 가 쓸 때의 규칙 (ADR 0152) — 무엇을 보이고, 답을 어떻게 옮기고, 다시 쓸 때 무엇을
남기는가. 순수 함수.

분야마다 따로 고르고 따로 묻는다: 한 분야의 자료가 많아도 다른 분야의 쪽이 줄지 않고, 한 분야의 답을
받지 못해도 다른 쪽은 남는다. 버리는 일은 `periodical_text` 한 곳이다.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

from rra.domain.models.periodical import NewsItem
from rra.domain.models.periodical_content import (
    BigFigure,
    Content,
    FieldPage,
    MonthlyContent,
    NewsRow,
    SeenElsewhere,
    Sentence,
    WeeklyContent,
)
from rra.domain.rules import periodical_answers as answers
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules.periodical_relations import tells

BODY_LEAST = 2  # 대표 소식의 글은 이보다 적게 덜지 않는다
SEEN_MOST = 2  # 다른 쪽에 실은 소식은 이만큼까지 한 줄씩
BOXES_GONE = "대표 소식이 바뀌어 연구 칸을 뺐습니다. 다시 골라 주십시오: {names}"


def shown(
    items: Sequence[NewsItem], field: str, elsewhere: Collection[str], most: int
) -> list[NewsItem]:
    """그 분야 쪽에 쓸 소식 — 핵심 기사나 심층 주제에 쓴 것은 빼고, 주간호에서 무거웠던 것부터."""
    own = [i for i in items if i.field == field and i.id not in elsewhere]
    return sorted(own, key=lambda i: -i.weight)[:most]


def page_from(row: Mapping[str, Any], field: str, items: Mapping[str, NewsItem]) -> FieldPage:
    """AI 의 답 → 한 쪽. 제목 후보는 부르는 쪽이 고른다."""
    return FieldPage(
        field=field,
        summary=answers.sentence(row.get("summary")),
        figure=answers.figure(row.get("figure"), items, ""),
        figure_note=answers.sentences(row.get("figure_note"), 2),
        body=answers.with_bold(row.get("body"), 6),
        others=list(answers.news(row.get("others"), items).values()),
    )


def explained(page: FieldPage) -> FieldPage:
    """큰 숫자는 그 수를 말하는 설명과 함께만 — 맞는 숫자가 없으면 칸을 넣지 않는다."""
    measure = page.figure.measure
    note = [s for s in page.figure_note if tells(s, measure)] if measure.value else []
    figure = page.figure.model_copy(update={"word": ""}) if note else BigFigure()
    return page.model_copy(update={"figure": figure, "figure_note": note})


def with_rows(page: FieldPage, main: NewsRow | None, others: Iterable[NewsRow]) -> FieldPage:
    """대표 소식과 그 밖의 소식을 넣는다. 대표 소식이 남지 않았으면 그 밖의 첫 소식이 대표다."""
    rows = [r for r in (main, *others) if r is not None]
    first = rows[0] if rows else NewsRow(id="none")
    named = [r.model_copy(update={"id": f"r{n}"}) for n, r in enumerate(rows[1:], 1)]
    return page.model_copy(update={"title": first.title, "body": first.body, "others": named})


def seen_elsewhere[C: (WeeklyContent, MonthlyContent)](
    content: C, items: Mapping[str, NewsItem], picks: Collection[str]
) -> C:
    """핵심 기사·심층 주제에 쓴 소식을 그 분야의 쪽에 한 줄로 — 실린 글을 그대로 가리킨다. 그 쪽에
    따로 실은 소식은 되풀이하지 않는다."""
    where = "deep" if isinstance(content, MonthlyContent) else "lead"
    lines = _main_lines(content)
    pages = []
    for p in content.field_pages:
        own = {i for _, title, _ in fields.news_of(p) for i in title.sources}
        found: list[SeenElsewhere] = []
        for i, said in lines.items():
            item = items.get(i)
            if item is None or item.field != p.field or i not in picks or i in own:
                continue
            if all(said.text != x.text.text for x in found):
                found.append(SeenElsewhere(text=said, where=where))
        pages.append(p.model_copy(update={"elsewhere": found[:SEEN_MOST]}))
    return content.model_copy(update={"field_pages": pages})


def _main_lines(content: Content) -> dict[str, Sentence]:
    """핵심 기사·심층 주제의 소식 → 그 소식을 말하는 첫 글(제목이 먼저)."""
    main = content.deep if isinstance(content, MonthlyContent) else content.lead
    said = [main.title, *main.body]
    if isinstance(content, MonthlyContent):
        said += [c.text for s in content.deep.stages for c in s.cases]
    out: dict[str, Sentence] = {}
    for s in said:
        line = s.model_copy(update={"text": " ".join(s.text.split()), "bold": []})
        for i in s.sources if s.text else ():
            out.setdefault(i, line)
    return out


def boxes_kept[C: (WeeklyContent, MonthlyContent)](
    new: C, old: Content | None
) -> tuple[C, list[str]]:
    """다시 써도 담당자가 고른 연구 칸·인포그래픽·시사점은 남긴다 — (글, 뺀 칸의 이름). 대표 소식이
    바뀐 쪽의 연구는 같은 기술이 아닐 수 있어 뺀다. 시사점은 다시 확인받는다."""
    if old is None or type(old) is not type(new) or not old.field_pages:
        return new, []
    before = {p.field: p for p in old.field_pages}
    gone: list[str] = []
    pages = []
    for p in new.field_pages:
        was = before.get(p.field)
        if was and (was.research or was.infographic):
            if _same_news(p.title, was.title):
                boxes = {"research": was.research, "infographic": was.infographic}
                p = p.model_copy(update=boxes)
            else:
                gone.append(p.label or was.label or p.field)
        pages.append(p)
    update: dict[str, object] = {"field_pages": pages}
    if isinstance(new, WeeklyContent) and isinstance(old, WeeklyContent) and old.lead.research:
        if _same_news(new.lead.title, old.lead.title):
            update["lead"] = new.lead.model_copy(update={"research": old.lead.research})
        else:
            gone.insert(0, "핵심 기사")
    if isinstance(old, MonthlyContent) and old.implications:
        rows = [r.model_copy(update={"checked": False}) for r in old.implications.rows]
        update["implications"] = old.implications.model_copy(update={"rows": rows})
    return new.model_copy(update=update), gone


def _same_news(a: Sentence, b: Sentence) -> bool:
    return bool(set(a.sources) & set(b.sources))
