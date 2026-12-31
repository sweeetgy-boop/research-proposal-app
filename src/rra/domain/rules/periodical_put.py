"""서버 밖에서 준비한 호를 저장된 초안에 넣는다 (ADR 0151). 순수 함수.

파일에서 받는 것은 글과 모양, 소식의 꼬리(짧은 제목·분야·예정과 끝난 일의 낱말), 연구 자료, 표지의
제목뿐이다. 판·호수·확정·비용·그림·담당자의 확인은 저장된 호의 것이고, 이미 있는 소식의 제목과
수도 저장된 것을 쓴다. 번호는 저장된 호의 것으로 바꾼다 — 같은 번호가 다른 소식일 수 있다.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass

from rra.domain.models.periodical import Issue, NewsItem, Problem
from rra.domain.models.periodical_content import Content

OTHER_ISSUE = "이 호의 파일이 아닙니다."
NO_CONTENT = "파일에 보고서 글이 없습니다."
SAME_ITEM = "파일에 같은 자료가 두 번 있습니다."
UNKNOWN_ITEM = "파일의 글이 그 파일에 없는 자료를 가리킵니다."

# 사람이 화면에서 할 일 — 저장은 막지 않는다. 확정은 막힌 채다
LEFT_TO_PERSON = frozenset(
    "unchecked name item_title no_cover cover_suggested weeks"
    " compare_needed compare_different compare_unknown".split()
)
_FROM_FILE = ("short_title", "field", "field_reason", "tags", "related", "ahead", "done")
_ID = re.compile(r"n(\d+)")
_MARKS = frozenset(("id", "by", "checked", "hand_edited", "insights_checked", "about", "kind"))


class PutRejected(ValueError):
    """넣을 수 없는 파일. 글은 화면에 그대로 보인다."""


@dataclass(frozen=True)
class Changes:
    """무엇이 얼마나 바뀌는가 — 건수뿐이다."""

    added: int  # 더하는 글·값
    removed: int  # 빼는 글·값
    items: int  # 새로 담는 소식
    studies: int  # 연구 자료
    layout: bool  # 쪽의 모양이 바뀌는가


def blocking(problems: Collection[Problem]) -> list[Problem]:
    """저장하지 않을 까닭 — 담당자가 화면에서 할 일은 뺀다."""
    return [p for p in problems if p.code not in LEFT_TO_PERSON]


def merged(now: Issue, file: Issue) -> tuple[Issue, Content]:
    """(자료와 표지를 옮긴 호, 번호를 맞춘 새 글). 글은 아직 넣지 않았다 — 부르는 쪽이 검사한다."""
    if (file.id, file.period) != (now.id, now.period):
        raise PutRejected(OTHER_ISSUE)
    if file.content is None or file.content.kind != now.kind:
        raise PutRejected(NO_CONTENT)
    fresh = _fresh(now, file)
    taken = set(_all(now))
    items, names = _met(now.items, file.items, taken, fresh)
    studies, own = _met(now.studies, file.studies, taken, fresh)
    names |= own
    if len(names) != len(file.items) + len(file.studies):
        raise PutRejected(SAME_ITEM)
    content = _renamed(file.content, names)
    shelved = {i for c in now.shelves.values() for i in _ids(c.model_dump(mode="json"))}
    mine = set(own.values())
    title = {k: v for k in ("title", "subtitle", "palette") if (v := getattr(file.cover, k))}
    made = now.model_copy(
        update={
            "items": items,
            "studies": [s for s in studies if s.id in mine | shelved],
            "picks": [_name(i, names) for i in file.picks],
            "lead": _name(file.lead, names) if file.lead else "",
            "cover": now.cover.model_copy(update=title),
            "as_of": (now.kind == "monthly" and file.as_of) or now.as_of,  # 주간에는 없는 줄
            "next_item": 1 + max((_number(i) for i in (*names.values(), *_all(now))), default=0),
        }
    )
    return made, content


def changes(now: Issue, made: Issue) -> Changes:
    old, new = Counter(_leaves(now)), Counter(_leaves(made))
    had = {i.id for i in now.items}
    return Changes(
        added=(new - old).total(),
        removed=(old - new).total(),
        items=sum(i.id not in had for i in made.items),
        studies=len(made.studies),
        layout=now.layout != made.layout,
    )


# ── 번호 맞추기 ───────────────────────────────────────────
def _all(issue: Issue) -> list[str]:
    return [i.id for i in (*issue.items, *issue.studies)]


def _number(item_id: str) -> int:
    m = _ID.fullmatch(item_id)
    return int(m[1]) if m else 0


def _fresh(now: Issue, file: Issue) -> Iterator[str]:
    """두 쪽 어디에도 없는 번호."""
    n = max([now.next_item - 1, *map(_number, (*_all(now), *_all(file)))])
    while True:
        n += 1
        yield f"n{n}"


def _key(item: NewsItem) -> tuple[str, ...]:
    """같은 자료인가 — 주소로, 주소가 없으면 제목과 매체와 날짜로."""
    if item.url:
        return (item.url,)
    return (item.title, item.outlet, item.published.raw)


def _met(
    now: Sequence[NewsItem], file: Sequence[NewsItem], taken: set[str], fresh: Iterator[str]
) -> tuple[list[NewsItem], dict[str, str]]:
    """(합친 자료, 파일의 번호 → 저장된 호의 번호). 파일에 없는 자료도 남긴다."""
    at = {_key(i): n for n, i in enumerate(now)}
    out, names = list(now), {}
    for item in file:
        n = at.get(_key(item))
        if n is None:
            new = item.id if item.id not in taken else next(fresh)
            taken.add(new)
            out.append(item.model_copy(update={"id": new}))
        else:
            new = now[n].id
            if new in names.values():
                raise PutRejected(SAME_ITEM)
            out[n] = _kept(now[n], item)
        names[item.id] = new
    return out, names


def _kept(old: NewsItem, new: NewsItem) -> NewsItem:
    if old.study:  # 연구 자료는 파일의 것으로 통째로
        return new.model_copy(update={"id": old.id})
    update = {k: getattr(new, k) for k in _FROM_FILE}
    return old.model_copy(update={**update, "facts": old.facts or new.facts})


def _name(item_id: str, names: Mapping[str, str]) -> str:
    if item_id not in names:
        raise PutRejected(UNKNOWN_ITEM)
    return names[item_id]


def _renamed[C: Content](content: C, names: Mapping[str, str]) -> C:
    def walk(x: object) -> object:
        if isinstance(x, dict):
            return {
                k: [_name(i, names) for i in v]
                if k == "sources"
                else _name(v, names)
                if k == "item" and v
                else walk(v)
                for k, v in x.items()
            }
        return [walk(v) for v in x] if isinstance(x, list) else x

    return type(content).model_validate(walk(content.model_dump(mode="json")))


def _ids(x: object) -> Iterator[str]:
    if isinstance(x, dict):
        for k, v in x.items():
            if k == "sources":
                yield from v
            elif k == "item":
                yield v
            else:
                yield from _ids(v)
    elif isinstance(x, list):
        for v in x:
            yield from _ids(v)


# ── 무엇이 바뀌는가 ───────────────────────────────────────
def _leaves(issue: Issue) -> Iterator[tuple[str, str]]:
    """찍히는 글과 값마다 (칸의 이름, 글). 차례와 표시는 세지 않는다."""
    yield from (("cover." + k, getattr(issue.cover, k)) for k in ("title", "subtitle"))

    def walk(at: str, x: object) -> Iterator[tuple[str, str]]:
        if isinstance(x, dict):
            for k, v in x.items():
                if k not in _MARKS:
                    yield from walk(f"{at}.{k}", v)
        elif isinstance(x, list):
            for v in x:
                yield from walk(at, v)
        elif x not in (None, "", False):
            yield at, str(x)

    if issue.content:
        yield from walk("", issue.content.model_dump(mode="json"))
