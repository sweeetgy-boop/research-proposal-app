"""분야 쪽을 쪽에 맞추기 (ADR 0152) — 글자를 줄이지 않고 AI 의 뒤 문장부터 내린다. 순수 함수.

연구 칸·인포그래픽은 담당자가 고른 것이라 내리지 않는다. 덜 것이 없으면 그대로 두어 확정 전 점검이
칸을 알린다.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Sequence

from rra.domain.models.periodical import Overflow
from rra.domain.models.periodical_content import Content, FieldPage, NewsRow, Sentence
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules.periodical_field_write import BODY_LEAST


def over(content: Content, overflows: Iterable[Overflow]) -> set[str]:
    """넘친 분야 쪽. 도해와 연구 칸 안의 글만 넘친 것은 다른 글을 덜어도 그대로다."""
    slots = {o.slot for o in overflows}
    out = set()
    for field, page in fields.pages(content).items():
        own = [s for s in slots if s.startswith(f"fields.{field}.")]
        fixed = (f"fields.{field}.{x}" for x in ("diagram", "research", "infographic"))
        if f"page.{page}" in slots or any(not s.startswith(tuple(fixed)) for s in own):
            out.add(field)
    return out


def _chars(rows: Sequence[Sentence]) -> int:
    return sum(len(s.text) for s in rows)


def _cut(rows: Sequence[Sentence], least: int = 1) -> list[Sentence] | None:
    """마지막 AI 문장을 뺀 것 — 사람이 쓴 글은 덜지 않는다."""
    at = next((n for n in reversed(range(len(rows))) if rows[n].by == "ai"), None)
    return None if at is None or len(rows) <= least else [s for n, s in enumerate(rows) if n != at]


def _less(page: FieldPage) -> FieldPage | None:
    """그 밖의 소식의 뒤 문장, 대표 소식의 뒤 문장, 그 밖의 소식 하나의 차례."""
    long = [r for r in page.others if _cut(r.body)]
    if long:
        most = max(long, key=lambda r: _chars(r.body))
        less = most.model_copy(update={"body": _cut(most.body)})
        return page.model_copy(update={"others": [less if r is most else r for r in page.others]})
    if body := _cut(page.body, BODY_LEAST):
        return page.model_copy(update={"body": body})
    free = [r for r in page.others if all(s.by == "ai" for s in (r.title, *r.body))]
    if len(page.others) > 1 and free:
        left = [r for r in page.others if r is not free[-1]]
        return page.model_copy(update={"others": left})
    body = _cut(page.body)
    return page.model_copy(update={"body": body}) if body else None


def lighter(content: Content, overflows: Iterable[Overflow]) -> list[FieldPage] | None:
    """넘친 쪽마다 한 걸음 덜어 낸 쪽들. 덜 것이 없으면 None."""
    slots = over(content, overflows)
    done = [(_less(p) if p.field in slots else None) or p for p in content.field_pages]
    changed = any(a is not b for a, b in zip(done, content.field_pages, strict=True))
    return done if changed else None


def restored(before: Content, after: Content, left: Iterable[Overflow]) -> list[FieldPage]:
    """덜어도 넘침이 남은 쪽은 덜기 전으로 — 담당자가 온전한 글을 보고 고친다."""
    still = over(after, left)
    was = {p.field: p for p in before.field_pages}
    return [was.get(p.field, p) if p.field in still else p for p in after.field_pages]


def same(a: NewsRow, b: NewsRow) -> bool:
    return a.title == b.title


def with_next[T](before: Sequence[T], after: Sequence[T]) -> list[T]:
    """`before` 에서 빠진 첫째 것을 제자리에 넣은 `after`."""
    out, at, added = [], 0, False
    for x in before:
        if at < len(after) and after[at] == x:
            at += 1
        elif added:
            continue
        else:
            added = True
        out.append(x)
    return out


Told = Callable[[str, int, str], None]


def lowered(before: Content, after: Content, told: Told) -> None:
    """쪽마다 몇 개를 내렸는가 — `told(이름, 수, 단위)`."""
    for a, b in zip(before.field_pages, after.field_pages, strict=True):
        name = b.label or b.field
        told(f"{name} 그 밖의 소식", len(a.others) - len(b.others), "건")
        kept = [r for r in a.others if any(same(r, x) for x in b.others)]
        cut = sum(len(r.body) for r in kept) - sum(len(r.body) for r in b.others)
        told(f"{name} 글", cut + len(a.body) - len(b.body), "문장")


def offers(
    before: Sequence[FieldPage], after: Sequence[FieldPage]
) -> Iterator[tuple[str, str, FieldPage]]:
    """(분야, 이름, 내린 것 하나를 다시 넣은 쪽) — 자리가 남은 쪽에 넣어 본다."""
    for a, b in zip(before, after, strict=True):
        for n, r in enumerate(a.others):
            now = next((x for x in b.others if same(r, x)), None)
            if now is None:
                one = r.model_copy(update={"body": r.body[:1]})
                have = [*b.others, one]
                found = (next((x for x in have if same(o, x)), None) for o in a.others)
                yield b.field, f"o{n}", b.model_copy(update={"others": [x for x in found if x]})
            elif len(now.body) < len(r.body):
                longer = now.model_copy(update={"body": with_next(r.body, now.body)})
                others = [longer if x is now else x for x in b.others]
                yield b.field, f"o{n}.{len(now.body)}", b.model_copy(update={"others": others})
        if (k := len(b.body)) < len(a.body):
            yield b.field, f"body{k}", b.model_copy(update={"body": with_next(a.body, b.body)})
