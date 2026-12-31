"""분야 한 쪽의 글 자리를 도는 길과 확정 전 검사 (ADR 0149). 순수 함수.

`through` 가 분야 쪽의 글 자리 모두다 — 버리기·거절하기·다시 견주기·이름·자료와 견주기가 모두
`periodical_text` 의 한 길을 지나므로, `FieldPage` 에 칸을 더하면 여기에 더한다.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import TYPE_CHECKING

from rra.domain.models.periodical import Issue
from rra.domain.models.periodical_content import Content, FieldPage, Sentence
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules import periodical_fields as fields

if TYPE_CHECKING:
    from rra.domain.rules.periodical_text import _Pass

Found = tuple[str, str]  # (자리, 까닭)

OTHER_LAYOUT = "이 호의 모양에 없는 칸입니다. 화면을 새로 고쳐 주십시오."
UNKNOWN_FIELD = "설정에 없는 분야입니다."
NOT_YET = "지난 소식과 앞으로 볼 일정은 아직 넣을 수 없습니다."
BLANK = "고른 소식이 있는데 비어 있습니다. 글을 넣거나 그 소식을 빼 주십시오."
HALF = "제목과 글이 모두 있어야 합니다."
NOT_THERE = "그 쪽에 실린 소식이 아닙니다. 핵심 기사나 심층 주제에 쓴 소식만 가리킬 수 있습니다."
NO_NEWS = "소식이 없는 분야에는 쓰지 않습니다."


def _all(*groups: Sentence | Sequence[Sentence]) -> list[Sentence]:
    return [s for g in groups for s in ([g] if isinstance(g, Sentence) else g)]


def through(do: _Pass, page: FieldPage) -> FieldPage:
    """쪽의 글 자리마다 `do` 를 한 번씩."""

    def at(part: str, block: str = "") -> str:
        return fields.slot(page, part, block)

    said = "\n".join(s.text for s in _all(page.figure_note) if s.text)
    seen = [e.model_copy(update={"text": do.one(at("elsewhere"), e.text)}) for e in page.elsewhere]
    update: dict[str, object] = {
        "summary": do.one(at("summary"), page.summary),
        "figure": do.figure(at("figure"), page.figure, said),
        "figure_note": do.lines(at("figure"), page.figure_note),
        "title": do.one(at("main"), page.title),
        "body": do.lines(at("main"), page.body),
        "diagram": do.diagram(at("diagram"), page.diagram),
        "others": [
            r.model_copy(
                update={
                    "title": do.one(at("others", r.id), r.title),
                    "body": do.lines(at("others", r.id), r.body),
                }
            )
            for r in page.others
        ],
        "elsewhere": [e for e in seen if e.text.text],
    }
    if page.meaning:
        slot, own = at("meaning"), page.meaning
        sources = list(dict.fromkeys(i for s in own.sentences for i in s.sources))
        meaning = own.model_copy(
            update={
                "heading": do.free(slot, own.heading, sources),
                "sentences": do.lines(slot, own.sentences),
            }
        )
        update["meaning"] = do.proposal(slot, meaning) if meaning.sentences else None
    return page.model_copy(update=update)


def misfits(content: Content, issue: Issue, cfg: PeriodicalSettings) -> Iterator[Found]:
    """저장할 수 없는 것 — 다른 모양의 칸, 모르는 분야, 아직 견줄 수 없는 칸."""
    by_field = issue.layout == fields.BY_FIELD
    if content.news if by_field else content.field_pages:
        yield "", OTHER_LAYOUT
        return
    known = {f.id for f in fields.specs(cfg, issue)}
    old = {p.field for p in issue.content.field_pages} if issue.content else set()
    for p in content.field_pages:
        if p.field not in known | old:
            yield fields.slot(p, "main"), UNKNOWN_FIELD
        if p.past or p.ahead:
            yield fields.slot(p, "main"), NOT_YET


def has_news(page: FieldPage) -> bool:
    return any(t.text or b for _, t, b in fields.news_of(page)) or bool(page.elsewhere)


def problems(issue: Issue) -> Iterator[Found]:
    """확정을 막는 것. 출처와 확인하지 않은 제안은 `periodical_flow.text_problems` 가 함께 본다."""
    if issue.content is None:
        return
    main = fields.main_items(issue.content)
    for p in issue.content.field_pages:
        for name, title, body in fields.news_of(p):
            if bool(title.text) != bool(body) or (
                not title.text and name != fields.slot(p, "main")
            ):
                yield name, HALF
        for e in p.elsewhere:
            if not any(main.get(i) == e.where for i in e.text.sources):
                yield fields.slot(p, "elsewhere"), NOT_THERE
        if has_news(p):
            continue
        if fields.picked_in(issue, p.field):
            yield fields.slot(p, "main"), BLANK
        elif p.meaning or p.summary.text or p.figure.item or p.diagram:
            yield fields.slot(p, "main"), NO_NEWS


def advice(issue: Issue, cfg: PeriodicalSettings) -> list[str]:
    """막지 않고 알리는 것 — 모자란 칸, 다른 분야의 소식, 분야를 정하지 않은 소식."""
    if issue.content is None or issue.layout != fields.BY_FIELD:
        return []
    out = []
    items = {i.id: i for i in issue.items}
    names = fields.names(issue.content)
    for p in issue.content.field_pages:
        label = p.label or p.field
        if not has_news(p):
            if not fields.picked_in(issue, p.field):
                out.append(f"{label}: 고른 소식이 없습니다. 알맞은 기사가 있으면 넣어 주십시오.")
            continue
        empty = [
            fields.PARTS[part]
            for part, have in (("summary", p.summary.text), ("meaning", p.meaning))
            if not have
        ]
        if empty:
            out.append(f"{label}: 비어 있는 칸 — {', '.join(empty)}")
        if len(p.others) > cfg.field_pages.others:
            most = cfg.field_pages.others
            out.append(f"{label}: 그 밖의 소식이 {most}건보다 많습니다. 줄여 주십시오.")
        for name, title, _ in fields.news_of(p):
            cited = [items[i] for i in title.sources if i in items]
            if cited and not any(p.field in (i.field, *i.related) for i in cited):
                out.append(
                    f"{names[name]}: 다른 분야로 둔 소식입니다. 소식의 분야나 관련 분야를 맞춰"
                    " 주십시오."
                )
    known = {f.id for f in fields.specs(cfg, issue)}
    if left := sum(i.id in set(issue.picks) and i.field not in known for i in issue.items):
        out.append(f"고른 소식 가운데 분야를 정하지 않은 것이 {left}건 있습니다.")
    return out
