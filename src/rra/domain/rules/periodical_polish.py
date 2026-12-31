"""막 쓴 월간호의 글을 홀로 서게 다듬는다 (ADR 0147) — 앞 문장을 잃은 글, 제목만 남은 칸. 순수 함수.

검사나 견주기가 문장을 빼면 "또한 …" 처럼 앞말을 받는 문장이 첫 문장이 된다. 덧붙이는 말은 떼고,
앞의 것을 가리키는 문장("이에 …")은 빼며, 남는 것이 없으면 저장된 요약으로 채운다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from difflib import SequenceMatcher

from rra.domain.models.periodical import NewsItem
from rra.domain.models.periodical_content import MonthlyContent, NoteBlock, Sentence
from rra.domain.models.periodical_diagram import BeforeAfter
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_text as texts

_ADDING = re.compile(
    r"(?:또한?|아울러|이와 함께|이와 더불어|더불어|그리고|한편|하지만|그러나|반면에?|다만|특히"
    r"|이어서?|게다가|나아가|이 밖에도?|그 밖에도?|이외에도?),?\s+"
)
_BACK = re.compile(
    r"(?:이는|이를|이에|이로|이로써|이에 따라|그 결과|그중|이 가운데|이 중|이들|그래서|따라서"
    r"|이 때문에|여기에|이렇게|그렇게)(?=[\s,])"
)

_SHORT = 15  # 이보다 짧은 문장은 우연히 같을 수 있다

Stored = Mapping[str, Sequence[Sentence]]


def _split(summary: str) -> list[str]:
    return [p.strip() for p in summary.replace(". ", ".\n").split("\n") if p.strip()]


def copied(content: MonthlyContent, items: Sequence[NewsItem], ratio: float) -> list[str]:
    """저장된 요약의 문장과 `ratio` 이상 같은 글이 있는 자리 — 띄어쓰기는 보지 않는다."""
    known = {
        i.id: [t for p in _split(i.summary) if len(t := "".join(p.split())) >= _SHORT]
        for i in items
    }
    out = []
    for slot, text, sources in layout.sentences_of(content):
        mine = "".join(text.split())
        if len(mine) >= _SHORT and any(
            _alike(mine, old, ratio) for i in sources for old in known.get(i, ())
        ):
            out.append(slot)
    return out


def _alike(a: str, b: str, ratio: float) -> bool:
    if 2 * min(len(a), len(b)) < ratio * (len(a) + len(b)):
        return False  # 길이만으로도 닿지 못한다
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= ratio


def stored(items: Sequence[NewsItem], base: texts.Ground, limit: int) -> Stored:
    """소식 id → 저장된 요약의 문장 가운데 검사를 지나는 것."""
    out = {}
    for i in items:
        rows = [Sentence(text=p, sources=[i.id]) for p in _split(i.summary)]
        out[i.id] = [
            s for s in rows if not texts.ai_reason(s.text, s.sources, base, limit)
            and not _BACK.match(s.text) and not _ADDING.match(s.text)
        ]  # fmt: skip
    return out


def opened(rows: Sequence[Sentence]) -> list[Sentence]:
    """첫 문장이 앞말을 받지 않게 — 사람이 쓴 문장은 그대로."""
    out = list(rows)
    while out and out[0].by == "ai":
        first = out[0]
        if m := _ADDING.match(first.text):
            out[0] = first.model_copy(update={"text": first.text[m.end() :]})
        elif _BACK.match(first.text):
            out.pop(0)
        else:
            break
    return out


def _or_same(rows: Sequence[Sentence]) -> list[Sentence]:
    return opened(rows) or list(rows)


def openings(content: MonthlyContent) -> MonthlyContent:
    """쪽마다 첫 문장만 — 비게 되면 그대로 둔다."""
    deep = content.deep

    def note(n: NoteBlock) -> NoteBlock:
        return n.model_copy(update={"body": _or_same(n.body)})

    return content.model_copy(
        update={
            "highlights": [
                h.model_copy(update={"body": _or_same(h.body)}) for h in content.highlights
            ],
            "flow": content.flow.model_copy(update={"lead": _or_same(content.flow.lead)}),
            "deep": deep.model_copy(
                update={
                    "body": _or_same(deep.body),
                    "dark": note(deep.dark),
                    "notes": [note(n) for n in deep.notes],
                }
            ),
            "news": [r.model_copy(update={"body": _or_same(r.body)}) for r in content.news],
            "field_pages": [
                p.model_copy(
                    update={
                        "body": _or_same(p.body),
                        "others": [
                            r.model_copy(update={"body": _or_same(r.body)}) for r in p.others
                        ],
                    }
                )
                for p in content.field_pages
            ],
            "insights": _or_same(content.insights),
            "proposals": [
                p.model_copy(update={"basis": _or_same(p.basis)}) for p in content.proposals
            ],
        }
    )


def standing(content: MonthlyContent, kept: Stored) -> tuple[MonthlyContent, int]:
    """(홀로 서는 글, 본문이 비어 뺀 칸의 수). 핵심과 소식은 저장된 요약의 한 문장으로 채우고, 짧은
    글은 제목만 남으면 뺀다."""

    def filled[T: Sentence](body: Sequence[T], title: Sentence) -> list[Sentence]:
        return opened(body) or next(([s] for i in title.sources for s in kept.get(i, ())), [])

    highlights = [
        h.model_copy(update={"body": filled(h.body, h.title)}) for h in content.highlights
    ]
    news = [r.model_copy(update={"body": filled(r.body, r.title)}) for r in content.news]
    whole = [r for r in news if r.body and r.title.text]
    pages, bare_rows = [], 0
    for p in content.field_pages:
        others = [r.model_copy(update={"body": filled(r.body, r.title)}) for r in p.others]
        stand = [r for r in others if r.body and r.title.text]
        bare_rows += len(others) - len(stand)
        body = filled(p.body, p.title) if p.title.text else []
        pages.append(p.model_copy(update={"body": body, "others": stand}))
    deep = content.deep
    notes = [n.model_copy(update={"body": opened(n.body)}) for n in deep.notes]
    left = [n for n in notes if n.body and n.title.text]
    dark = deep.dark.model_copy(update={"body": opened(deep.dark.body)})
    bare = bool(dark.title.text) and not dark.body
    if bare and not any(isinstance(d, BeforeAfter) for d in deep.diagrams):
        dark = NoteBlock(id=dark.id)
    else:
        bare = False
    done = content.model_copy(
        update={
            "highlights": highlights,
            "news": whole,
            "field_pages": pages,
            "deep": deep.model_copy(update={"notes": left, "dark": dark}),
        }
    )
    gone = len(news) - len(whole) + bare_rows + len(notes) - len(left) + bare
    return openings(done), gone
