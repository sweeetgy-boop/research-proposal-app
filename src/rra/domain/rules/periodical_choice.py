"""무엇을 요약하고 무엇을 먼저 실을까 (ADR 0147) — AI 를 부르기 전의 규칙 점수. 순수 함수.

갈래의 몫(`LaneSpec.share`)을 먼저 채우고, 나머지는 점수가 높은 것부터 고른다. 이미 고른 것과
갈래·분야·자료원이 겹칠수록 점수를 깎아 한쪽으로 몰리지 않게 한다. 행정 공고(`find.behind`)는
다른 것이 없을 때만 고른다. 사람은 무엇이든 고를 수 있다 — 여기서는 처음의 선택만 정한다.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from rra.domain.models.periodical import NewsItem
from rra.domain.models.periodical_content import Highlight
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules.periodical_items import Chosen

_HANGUL = re.compile("[가-힣]")
HOME = 2.0  # 우리말 자료
SUBSTANCE = 1.0  # 글이나 수가 있어 쓸거리가 되는 자료
KEYWORD = 0.5  # 분야 검색어 하나마다 (둘까지)
AHEAD = 1.0  # 사고조사·종합대책처럼 무게 있는 소식 (`find.ahead`)
SAME_LANE, SAME_FIELD, SAME_SOURCE = 1.0, 0.5, 0.5  # 이미 고른 것과 겹칠 때마다 깎는다


@dataclass(frozen=True)
class Row:
    lane: str
    source: str
    field: str
    title: str
    text: str
    full: bool  # 쓸거리가 있는가


def _hits(title: str, text: str, words: Sequence[str]) -> int:
    said = f"{title}\n{text}".casefold()
    found = 0
    for w in (w.casefold() for w in words):
        found += bool(re.search(rf"\b{re.escape(w)}", said)) if w.isascii() else w in said
    return found


def guess_field(title: str, text: str, cfg: PeriodicalSettings, among: Collection[str] = ()) -> str:
    """요약하지 않은 자료의 분야 — 검색어가 가장 많이 나온 분야. 없으면 빈 글. `among` 이 있으면
    그 분야들 가운데서만."""
    rows = [f for f in cfg.fields if not among or f.id in among]
    best = max(rows, key=lambda f: _hits(title, text, f.keywords), default=None)
    return best.id if best and _hits(title, text, best.keywords) else ""


def _says(title: str, words: Sequence[str]) -> bool:
    said = title.casefold()
    return any(w.casefold() in said for w in words)


def chosen(rows: Sequence[Row], n: int, cfg: PeriodicalSettings, *, capped: bool) -> list[int]:
    """고른 차례대로의 자리. `capped` 면 갈래마다의 상한(`max_picks`)을 지킨다."""
    words = [w for f in cfg.fields for w in f.keywords]
    behind = [_says(r.title, cfg.find.behind) for r in rows]
    base = [
        HOME * bool(_HANGUL.search(r.title))
        + SUBSTANCE * r.full
        + AHEAD * _says(r.title, cfg.find.ahead)
        + KEYWORD * min(2, _hits(r.title, r.text, words))
        for r in rows
    ]
    most = {x.id: x.max_picks for x in cfg.lanes if x.max_picks} if capped else {}
    share = {x.id: math.ceil(n * x.share) for x in cfg.lanes if x.share}
    lanes: Counter[str] = Counter()
    fields: Counter[str] = Counter()
    sources: Counter[str] = Counter()
    out: list[int] = []
    left = list(range(len(rows)))
    while left and len(out) < n:
        open_ = [i for i in left if lanes[rows[i].lane] < most.get(rows[i].lane, n)]
        open_ = [i for i in open_ if not behind[i]] or open_
        owed = [i for i in open_ if lanes[rows[i].lane] < share.get(rows[i].lane, 0)]
        if not (owed or open_):
            break

        def score(i: int) -> float:
            r = rows[i]
            field = fields[r.field] if r.field else 0
            again = SAME_LANE * lanes[r.lane] + SAME_FIELD * field
            return base[i] - again - SAME_SOURCE * sources[r.source]

        best = max(owed or open_, key=lambda i: (score(i), -i))
        out.append(best)
        left.remove(best)
        lanes[rows[best].lane] += 1
        fields[rows[best].field] += 1
        sources[rows[best].source] += 1
    return out


def by_field(
    rows: Sequence[Row],
    n: int,
    cfg: PeriodicalSettings,
    fields: Sequence[str],
    each: int,
    *,
    capped: bool,
) -> list[int]:
    """분야마다 `each` 건을 먼저 따로 고르고, `n` 건까지는 나머지에서 고른다 — 자료가 많은 분야가
    적은 분야를 밀어내지 않게. `fields` 가 비면 `chosen` 그대로."""
    out: list[int] = []
    for f in fields:
        own = [i for i, r in enumerate(rows) if r.field == f]
        out += [own[i] for i in chosen([rows[i] for i in own], each, cfg, capped=False)]
    rest = [i for i in range(len(rows)) if i not in out]
    left = chosen([rows[i] for i in rest], n - len(out), cfg, capped=capped)
    return [*out, *(rest[i] for i in left)]


def to_summarize(
    found: Sequence[Chosen],
    fresh: Sequence[int],
    cfg: PeriodicalSettings,
    most: int = 0,
    fields: Sequence[str] = (),
) -> list[int]:
    """`fresh` 가운데 요약할 것 `most` 건(0 이면 find.summarize) — 나머지는 제목과 링크만
    보이고, 고르면 글을 쓸 때 요약한다. `fields` 가 있으면 절반쯤을 분야마다 고르게 채운다."""
    rows = [
        Row(
            lane=c.item.lane,
            source=c.item.source,
            field=(c.item.field if not fields or c.item.field in fields else "")
            or guess_field(c.item.title, c.item.text, cfg, fields),
            title=c.item.title,
            text=c.item.text,
            full=bool(c.item.text.strip()),
        )
        for c in (found[i] for i in fresh)
        if c.item.text.strip()
    ]
    have = [i for i in fresh if found[i].item.text.strip()]
    n = most or cfg.find.summarize
    each = max(1, n // (2 * len(fields))) if fields else 0
    return sorted(have[i] for i in by_field(rows, n, cfg, fields, each, capped=False))


def default_picks(
    items: Sequence[NewsItem], cfg: PeriodicalSettings, fields: Sequence[str] = (), each: int = 0
) -> list[str]:
    """사람이 고르기 전의 기본 선택 — 요약이 있는 소식에서. `fields` 가 있으면 분야마다 `each` 건을
    먼저 채운다."""
    have = [i for i in items if i.summary]
    rows = [Row(i.lane, i.source, i.field, i.title, i.summary, bool(i.facts)) for i in have]
    got = by_field(rows, cfg.find.default_picks, cfg, fields, each, capped=True)
    return [have[i].id for i in got]


def into_fields(
    items: Sequence[NewsItem], cfg: PeriodicalSettings, fields: Collection[str]
) -> list[NewsItem]:
    """쪽이 없는 분야(AI·데이터)로 온 소식을 쪽이 있는 분야로 — 앞의 분야는 꼬리표로 남는다.
    검색어로 짐작할 수 없으면 비워 담당자가 정하게 한다."""
    out = []
    for i in items:
        if i.field and i.field not in fields:
            tags = [i.field] if i.field in cfg.field_pages.tags else []
            field = guess_field(i.title, i.summary, cfg, fields)
            i = i.model_copy(
                update={"field": field, "tags": list(dict.fromkeys([*i.tags, *tags]))[:5]}
            )
        out.append(i)
    return out


def spread(
    found: Sequence[Highlight], items: Mapping[str, NewsItem], first: str = ""
) -> list[Highlight]:
    """'한눈에' 의 후보 — 앞의 것과 갈래·분야가 덜 겹치는 것부터. 같으면 받은 차례.
    핵심 기사의 소식(`first`)은 맨 앞에 한 줄만."""
    left, out = list(found), []
    lead = next((h for h in left if first in h.title.sources), None)
    lanes: Counter[str] = Counter()
    fields: Counter[str] = Counter()
    while left:

        def again(h: Highlight) -> int:
            item = items[h.title.sources[0]]
            return 2 * fields[item.field] + lanes[item.lane]

        best = lead if lead and not out else min(left, key=again)
        left = [h for h in left if h is not best and not (lead and first in h.title.sources)]
        out.append(best)
        item = items[best.title.sources[0]]
        lanes[item.lane] += 1
        fields[item.field] += 1
    return out
