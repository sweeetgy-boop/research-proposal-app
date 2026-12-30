"""정기 보고서의 AI 답 읽기 (ADR 0147) — JSON 을 내용의 모양으로 옮긴다. 순수 함수.

모양만 맞춘다. 출처·수·이름의 검사는 `periodical_text` 한 곳이다 — 여기서 고치거나 버리지 않는다.
모양이 어긋난 칸은 그 칸만 비운다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from pydantic import TypeAdapter, ValidationError

from rra.domain.models.periodical import CoverTopic, NewsItem, Suggestion
from rra.domain.models.periodical_content import (
    AiProposal,
    BigFigure,
    Highlight,
    LeadArticle,
    NewsRow,
    Sentence,
)
from rra.domain.models.periodical_diagram import Bars, Diagram, Measure
from rra.domain.rules.periodical_values import one_sign, showable

_FACT = re.compile(r"(n[1-9]\d*)\.f([1-9]\d*)")
_PARTS = re.compile(r"\s/\s|,\s(?=[^,:/]+:)")  # 조건을 칸마다 적은 줄의 이음
_ITEM = re.compile(r"n[1-9]\d{0,4}")
_DIAGRAM: TypeAdapter[Diagram] = TypeAdapter(Diagram)
Items = Mapping[str, NewsItem]


_BROKEN = re.compile(r"[\ud800-\udfff\ufffd\x00-\x08\x0b\x0c\x0e-\x1f]")


def broken(value: Any) -> bool:
    """깨진 글자(짝 없는 유니코드, 제어 문자)가 든 답인가 — 저장도 인쇄도 할 수 없다."""
    if isinstance(value, str):
        return _BROKEN.search(value) is not None
    if isinstance(value, dict):
        return any(broken(k) or broken(v) for k, v in value.items())
    return isinstance(value, list) and any(map(broken, value))


def unbroken(value: Any) -> Any:
    """깨진 글자가 든 줄을 뺀 답 — 목록의 줄만 뺀다. 다른 곳이 깨졌으면 그대로다."""
    if isinstance(value, dict):
        return {k: unbroken(v) for k, v in value.items()}
    return [x for x in value if not broken(x)] if isinstance(value, list) else value


def text(value: Any, most: int = 1000) -> str:
    return " ".join(value.split())[:most] if isinstance(value, str) else ""


def rows(value: Any) -> list[dict[str, Any]]:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def lines(value: Any, most: int, chars: int) -> list[str]:
    said = value if isinstance(value, list) else []
    return [s for x in said[:most] if (s := text(x, chars))]


def ids(value: Any, most: int = 20) -> list[str]:
    said = [value] if isinstance(value, str) else value if isinstance(value, list) else []
    good = [x for x in said if isinstance(x, str) and _ITEM.fullmatch(x)]
    return list(dict.fromkeys(good))[:most]


def sentence(value: Any) -> Sentence:
    row = value if isinstance(value, dict) else {}
    return Sentence(text=text(row.get("text")), sources=ids(row.get("sources")))


def sentences(value: Any, most: int = 10) -> list[Sentence]:
    return [s for s in map(sentence, rows(value)) if s.text][:most]


def with_bold(value: Any, most: int) -> list[Sentence]:
    """핵심 기사의 글 — 굵은 구절은 글 전체에서 처음 한 곳만. 글에 있는 구절인지는 검사가 본다."""
    out: list[Sentence] = []
    marked = False
    for row in rows(value):
        said = sentence(row)
        phrase = text(row.get("bold"), 100)
        if phrase and phrase in said.text and not marked:
            said.bold, marked = [phrase], True
        if said.text:
            out.append(said)
    return out[:most]


def _fact(code: Any, items: Items) -> tuple[str, Measure]:
    """수의 번호 → (소식, 값). 모르는 번호면 둘 다 비고, 연도처럼 값이 될 수 없는 수면 값만
    빈다."""
    m = _FACT.fullmatch(code.strip()) if isinstance(code, str) else None
    item = items.get(m[1]) if m else None
    if m is None or item is None or int(m[2]) > len(item.facts):
        return "", Measure()
    value = item.facts[int(m[2]) - 1].measure
    value = value.model_copy(update={"unit": one_sign(value.unit)})
    return item.id, value if showable(value) else Measure()


def figure(value: Any, items: Items, item: str) -> BigFigure:
    """큰 숫자 — 번호가 틀리면 낱말로 물러선다."""
    row = value if isinstance(value, dict) else {}
    found, measure = _fact(row.get("fact"), items)
    return BigFigure(item=found or item, measure=measure, word=text(row.get("word"), 40))


def highlights(value: Any, items: Items) -> list[Highlight]:
    out = []
    for row in rows(value):
        title, body = sentence(row.get("title")), sentences(row.get("body"))
        cited = [i for i in (*title.sources, *(x for s in body for x in s.sources)) if i in items]
        if title.text and cited:
            fig = figure(row.get("figure"), items, cited[0])
            out.append(Highlight(id=f"h{len(out) + 1}", figure=fig, title=title, body=body))
    return out[:10]


def news(value: Any, items: Items) -> dict[str, NewsRow]:
    """소식 id → 한 칸."""
    out: dict[str, NewsRow] = {}
    for row in rows(value):
        item = items.get(next(iter(ids(row.get("item"))), ""))
        if item is None or item.id in out:
            continue
        out[item.id] = NewsRow(
            id="r1",
            lane=item.lane,
            field=item.field,
            title=Sentence(text=text(row.get("title")), sources=[item.id]),
            body=[
                Sentence(text=text(x), sources=[item.id])
                for x in _texts(row.get("body"))
                if text(x)
            ][:10],
        )
    return out


def _texts(value: Any) -> list[str]:
    said = value if isinstance(value, list) else [value]
    return [x if isinstance(x, str) else x.get("text", "") for x in said
            if isinstance(x, (str, dict))]  # fmt: skip


def two_lines(title: str) -> str:
    """큰 제목은 견본처럼 첫 쉼표에서 두 줄로 나눈다."""
    a, comma, b = title.partition(", ")
    return f"{a},\n{b}" if comma and len(a) >= 4 and len(b) >= 4 else title


def lead_titles(row: Mapping[str, Any], part: int = 15) -> list[Sentence]:
    """제목 후보 — 두 줄에 들어가는 것(토막마다 `part` 자까지)을 앞으로."""
    given = row.get("titles")
    found = [sentence(t) for t in (given if isinstance(given, list) else [])[:5]]
    found = [t for t in (*found, sentence(row.get("title"))) if t.text]
    return sorted(found, key=lambda t: max(map(len, two_lines(t.text).split("\n"))) > part)


def lead(row: Mapping[str, Any], item: NewsItem, items: Items) -> LeadArticle:
    title = next(iter(lead_titles(row)), Sentence())
    meaning = row.get("meaning") if isinstance(row.get("meaning"), dict) else {}
    return LeadArticle(
        field=item.field,
        title=title.model_copy(update={"text": two_lines(title.text)}),
        body=with_bold(row.get("body"), 20),
        figure=figure(row.get("figure"), items, item.id),
        figure_note=sentences(row.get("figure_note"), 5),
        meaning=AiProposal(
            id="meaning",
            heading=text(meaning.get("heading"), 100),
            sentences=sentences(meaning.get("sentences")),
        ),
    )


def diagrams(value: Any, items: Items) -> list[Diagram]:
    """도해 후보 — `fact` 번호를 값으로 바꾼다. 모르는 번호가 든 후보와, 견줄 값이 둘보다 적은
    막대는 후보가 아니다."""
    out = []
    for row in rows(value):
        lost: list[Any] = []
        filled = _filled(row, items, lost)
        if lost:
            continue
        try:
            found = _DIAGRAM.validate_python(filled)
        except ValidationError:
            continue
        if found.kind == "bars" and sum(bool(b.measure.value) for b in found.bars) < 2:
            continue
        found = found.model_copy(update={"condition": _condition(found, items)})
        out.append(_one_note(found) if isinstance(found, Bars) else found)
    return out


def _one_note(d: Bars) -> Bars:
    """막대마다 같은 작은 글은 설명 줄에 한 번만."""
    notes = {b.note for b in d.bars}
    if len(d.bars) < 2 or len(notes) != 1 or not (note := notes.pop()):
        return d
    caption = d.caption if note in d.caption else " · ".join(x for x in (d.caption, note) if x)
    bars = [b.model_copy(update={"note": ""}) for b in d.bars]
    return d.model_copy(update={"bars": bars, "caption": caption})


def plainness(d: Diagram) -> int:
    """눈으로 견줄 것이 많은 도해가 먼저 — 값이 있는 막대·전후, 흐름·원리, 글만 있는 전후."""
    if d.kind == "bars":
        return 0
    if d.kind == "before_after":
        return 0 if d.before.measure.value and d.after.measure.value else 2
    return 1


def _names(d: Diagram) -> list[str]:
    if d.kind == "before_after":
        return [d.before.label, d.after.label]
    if d.kind == "principle":
        return [r.name for r in d.rows]
    return [p.label for p in (d.steps if d.kind == "flow" else d.bars)]


def _once(d: Diagram) -> str:
    """칸마다 같은 조건을 되풀이하지 않는다 — "가: 계획 / 나: 계획" → "모두 계획"."""
    parts = [p.partition(":") for p in _PARTS.split(d.condition)]
    said = {c.strip() for _, _, c in parts}
    if len(parts) < 2 or len(said) != 1 or not all(p[1] for p in parts):
        return d.condition
    names, word = [n.strip() for n, _, _ in parts], said.pop()
    if set(_names(d)) <= set(names):
        return f"모두 {word}"
    return f"{'·'.join(names)}: {word}"


def _condition(d: Diagram, items: Items) -> str:
    """조건 말만 덜렁 있으면 어느 값의 조건인지 이름을 붙인다 — "보강: 계획"."""
    said = _once(d)
    if not said or " " in said or ":" in said:
        return said
    if d.kind == "before_after":
        parts = [d.before, d.after]
    else:
        parts = d.steps if d.kind == "flow" else d.bars if d.kind == "bars" else []
    shown = [p for p in parts if p.measure.value]
    marked = {
        f.measure.text for i in d.sources if i in items for f in items[i].facts if f.conditions
    }
    named = [p.label for p in shown if p.measure.text in marked and p.label]
    if not named and len(shown) == 1:
        named = [shown[0].label]
    return f"{'·'.join(named) or '표시한 내용'}: {said}"


def _filled(value: Any, items: Items, lost: list[Any]) -> Any:
    if isinstance(value, list):
        return [_filled(x, items, lost) for x in value]
    if isinstance(value, str):
        return " ".join(value.split())
    if not isinstance(value, dict):
        return value
    out = {k: _filled(v, items, lost) for k, v in value.items() if k != "fact"}
    if code := value.get("fact"):
        found, measure = _fact(code, items)
        if not found:
            lost.append(code)
        out["measure"] = measure
    return out


def cover_topics(value: Any) -> list[CoverTopic]:
    return [
        CoverTopic(
            id=f"t{n}",
            title=text(row.get("title"), 60),
            subtitle=text(row.get("subtitle"), 120),
            reason=text(row.get("reason"), 400),
            items=ids(row.get("items")),
            scenes=lines(row.get("scenes"), 3, 300),
            palette=text(row.get("palette"), 40),
        )
        for n, row in enumerate(rows(value)[:20], 1)
    ]


def suggestions(value: Any, mark: str) -> list[Suggestion]:
    return [
        Suggestion(
            id=f"{mark}{n}",
            title=text(row.get("title"), 100),
            reason=text(row.get("reason"), 400),
            items=ids(row.get("items"), 40),
        )
        for n, row in enumerate(rows(value)[:20], 1)
    ]


def summaries(value: Any, count: int) -> list[tuple[str, str, bool] | None]:
    """(요약, 분야, 관련 있음) — 받은 차례대로, 답이 없는 것은 None."""
    said = {row.get("id"): row for row in rows(value) if isinstance(row.get("id"), str)}
    out: list[tuple[str, str, bool] | None] = []
    for n in range(1, count + 1):
        row = said.get(f"s{n}")
        if row is None:
            out.append(None)
            continue
        related = row.get("related") is not False
        out.append((text(row.get("summary")), text(row.get("field"), 40), related))
    return out
