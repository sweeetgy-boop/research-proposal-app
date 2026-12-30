"""쪽에 들어가는 만큼만 (ADR 0147) — 글자를 줄이지 않고 뒤의 소식부터 내린다. 순수 함수.

재는 일은 인쇄 어댑터가, 되풀이는 `application/services/periodical_fit` 가 한다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Iterable, Sequence

from rra.domain.models.periodical import Issue, NewsItem, Overflow
from rra.domain.models.periodical_content import (
    Content,
    Highlight,
    MonthlyContent,
    NewsRow,
    Sentence,
    WeeklyContent,
)
from rra.domain.rules.periodical_flow import picked
from rra.domain.rules.periodical_text import cited_items


def short_body(body: Sequence[Sentence], most: int) -> list[Sentence]:
    """앞 문장부터 `most` 자까지. 첫 문장은 늘 남긴다."""
    out: list[Sentence] = []
    used = 0
    for s in body:
        used += len(s.text)
        if out and used > most:
            break
        out.append(s)
    return out


def without_last(rows: Sequence[NewsRow], first: Collection[str] = ()) -> list[NewsRow]:
    """소식 하나를 내린다 — 뒤에서부터. 되도록 갈래가 통째로 사라지지 않고, 먼저 싣는 갈래(`first` —
    뉴스)가 절반 아래로 줄지 않게."""
    lanes = Counter(r.lane for r in rows)
    kept = sum(lanes[x] for x in first)

    def last(test: Callable[[NewsRow], bool]) -> int | None:
        return next((i for i in reversed(range(len(rows))) if test(rows[i])), None)

    at = last(lambda r: r.lane not in first and lanes[r.lane] > 1)
    if at is None and kept > 1 and 2 * kept > len(rows):
        at = last(lambda r: r.lane in first)
    if at is None:
        at = last(lambda r: r.lane not in first)
    if at is None:
        at = len(rows) - 1
    return [r for i, r in enumerate(rows) if i != at]


def fewest(rows: Sequence[NewsRow], most: int, first: Collection[str] = ()) -> list[NewsRow]:
    out = list(rows)
    while len(out) > most:
        out = without_last(out, first)
    return out


def shorter_highlights(rows: Sequence[Highlight]) -> list[Highlight] | None:
    """'한눈에' 의 문장 하나를 덜어 낸다 — 어느 칸이 넘쳤든 한 쪽을 나눠 쓰므로 가장 긴 것부터."""
    long = [h for h in rows if len(h.body) > 1]
    if not long:
        return None
    most = max(long, key=lambda h: sum(len(s.text) for s in h.body))
    return [h.model_copy(update={"body": h.body[:-1]}) if h is most else h for h in rows]


def lighter(
    content: Content, overflows: Iterable[Overflow], first: Collection[str] = ()
) -> Content | None:
    """넘친 쪽을 한 걸음 덜어 낸 내용. 덜 것이 없으면 None. 월간은
    `periodical_month_fit` 가 한다."""
    if not isinstance(content, WeeklyContent):
        return None
    slots = {o.slot for o in overflows}
    update: dict[str, object] = {}
    if content.news and any(
        s.startswith("news.") or s in ("sources", "notes", "page.4") for s in slots
    ):
        rows = without_last(content.news, first)
        update["news"] = [r.model_copy(update={"id": f"r{n}"}) for n, r in enumerate(rows, 1)]
    if "page.2" in slots or any(s.startswith("highlights.") for s in slots):
        if less_text := shorter_highlights(content.highlights):
            update["highlights"] = less_text
    # 도해 안의 글만 넘친 것은 본문을 덜어도 그대로다
    if "page.3" in slots or any(s.startswith("lead.") and s != "lead.diagram" for s in slots):
        lead = content.lead
        if len(lead.body) > 2:
            less: dict[str, object] = {"body": lead.body[:-1]}
        elif len(lead.meaning.sentences) > 1:
            said = lead.meaning.sentences[:-1]
            less = {"meaning": lead.meaning.model_copy(update={"sentences": said})}
        elif len(lead.figure_note) > 1:
            less = {"figure_note": lead.figure_note[:-1]}
        else:
            less = {}
        if less:
            update["lead"] = lead.model_copy(update=less)
    return content.model_copy(update=update) if update else None


def printed_picks(issue: Issue, content: Content) -> list[str]:
    """실린 소식만 고른 것으로 남긴다 — 실리지 못한 것은 후보로 돌아간다. 월간은 그대로."""
    if not isinstance(content, WeeklyContent):
        return list(issue.picks)
    used = cited_items(content)
    return [i for i in issue.picks if i in used]


def cover_items(issue: Issue) -> list[NewsItem]:
    """표지 주제의 바탕 — 핵심 기사(월간은 심층 주제)의 소식이 먼저, 다음이 한눈에 실린 소식.
    글이 없으면 고른 차례."""
    items = picked(issue)
    content = issue.content
    if content is None:
        return sorted(items, key=lambda i: i.id != issue.lead)
    title = content.deep.title if isinstance(content, MonthlyContent) else content.lead.title
    named = [*title.sources[:1]]
    named += [i for h in content.highlights for i in h.title.sources]
    by_id = {i.id: i for i in items}
    out = [by_id[i] for i in dict.fromkeys(named) if i in by_id]
    return out or items
