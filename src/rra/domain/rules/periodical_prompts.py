"""정기 보고서의 AI 에게 보이는 자료 구획 (ADR 0147) — 순수 함수.

자료의 글은 믿지 않는다: 한 건씩 `<doc id="n3">` 구획에 넣고 태그 꼴을 무력하게 한다. 수에는 번호
(`n3.f2`)를 붙인다 — AI 가 큰 숫자와 도해의 값을 번호로 가리키므로 옮겨 적다 틀리지 않는다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from rra.domain.models.periodical import FoundItem, NewsItem
from rra.domain.models.periodical_settings import (
    ConditionSpec,
    FieldSpec,
    Palette,
    PeriodicalSettings,
)
from rra.domain.rules.periodical_numbers import same_measure
from rra.domain.rules.periodical_spans import compare_order, periods_of
from rra.domain.rules.periodical_values import in_home_names, plain, showable
from rra.domain.rules.trust import escape_untrusted

_WEIGHT = ("", "한눈에 실린 소식", "그 주의 핵심 소식")


def _doc(code: str, rows: Sequence[tuple[str, str]]) -> str:
    said = "\n".join(f"{k}: {escape_untrusted(' '.join(v.split()))}" for k, v in rows if v.strip())
    return f'<doc id="{code}">\n{said}\n</doc>'


def found_list(items: Sequence[FoundItem], chars: int) -> str:
    """요약할 자료 — 번호는 s1 부터 받은 차례."""
    return "\n\n".join(
        _doc(f"s{n}", [("제목", i.title), ("매체", i.outlet), ("글", plain(i.text[:chars]))])
        for n, i in enumerate(items, 1)
    )


def main_news(code: str, title: str, body: str) -> str:
    """연구를 견줄 대표 소식 — 쪽에 실린 글."""
    return _doc(code, [("제목", title), ("글", body)])


def news_texts(items: Sequence[NewsItem], texts: Mapping[str, str], chars: int) -> str:
    return "\n\n".join(
        _doc(i.id, [("제목", i.title), ("글", plain((texts.get(i.id) or i.summary)[:chars]))])
        for i in items
    )


_KINDS = {"paper": "논문", "project": "국가 과제", "patent": "특허"}


def study_list(rows: Sequence[tuple[str, NewsItem, str]], chars: int) -> str:
    """(번호, 자료, 초록) — 종류와 과제의 연구기간을 함께 보인다."""
    out = []
    for code, item, text in rows:
        study = item.study
        kind = _KINDS.get(study.kind, "") if study else ""
        if study and study.kind == "patent":
            kind += "(등록)" if study.status == "registered" else "(공개, 등록 아님)"
        ends = [d.isoformat() for d in (study.started, study.ended) if d] if study else []
        said = [("종류", kind), ("제목", item.title), ("연구기간", " ~ ".join(ends))]
        out.append(_doc(code, [*said, ("초록", plain(text[:chars]))]))
    return "\n\n".join(out)


def said_list(rows: Mapping[str, tuple[str, Sequence[str]]], items: Mapping[str, NewsItem]) -> str:
    """이 호에 실린 문장 — 번호, 글, 그 출처의 매체."""

    def outlets(sources: Sequence[str]) -> str:
        return ", ".join(dict.fromkeys(items[i].outlet for i in sources if i in items))

    return "\n".join(
        escape_untrusted(f"{code} ({outlets(sources)}) {text}")
        for code, (text, sources) in rows.items()
    )


def fact_code(item: str, n: int) -> str:
    return f"{item}.f{n}"


def _facts(item: NewsItem, specs: Mapping[str, ConditionSpec], most: int, text: str) -> str:
    """번호는 크게 찍을 수 있는 값에만 붙인다 — 연도와 단위 없는 수는 글에만 쓴다."""
    out, periods = [], periods_of(text)
    # 긴 자료에서는 견줄 수가 뒤쪽에 있다 — 견줄 짝을 먼저 고르고, 자료의 차례로 싣는다
    rows, rank = list(enumerate(item.facts, 1)), compare_order(text)
    kept = sorted(sorted(rows, key=lambda r: rank(r[1].measure))[:most], key=lambda r: r[0])
    for n, f in kept:
        marks = [specs[c].label for c in f.conditions if c in specs]
        marks += [f"집계 기간 {p}" for m, p in periods if same_measure(m, f.measure)][:1]
        code = f"{fact_code(item.id, n)}=" if showable(f.measure) else ""
        out.append(f"{code}{f.text}" + (f"({'·'.join(marks)})" if marks else ""))
    if left := len(rows) - len(kept):
        out.append(f"(이 밖의 수 {left}개는 싣지 않음)")
    return " / ".join(out)


def codes_of(item: NewsItem, rows: Sequence[str]) -> list[str]:
    """견줄 수마다의 번호("n1.f32=44%"). 소식의 수에 없으면 빠진다 — 부르는 쪽이 개수로 안다."""
    seen = {f.measure.text.replace(" ", ""): n for n, f in reversed([*enumerate(item.facts, 1)])}
    return [f"{fact_code(item.id, seen[v])}={r}" for r in rows if (v := r.split()[-1]) in seen]


def item_list(
    items: Sequence[NewsItem],
    cfg: PeriodicalSettings,
    texts: Mapping[str, str] | None = None,
    *,
    full: Sequence[str] = (),
) -> str:
    """고른 소식 — `full` 의 것은 글을 길게 보인다. 전체 상한을 넘으면 뒤쪽 소식은 제목만 보인다."""
    texts, specs = texts or {}, {c.id: c for c in cfg.conditions}
    lanes = {x.id: x.label for x in cfg.lanes}
    fields = {x.id: x.label for x in cfg.fields}
    order = [i for i in items if i.id in full] + [i for i in items if i.id not in full]
    out, used = [], 0
    for item in order:
        day = item.published
        when = day.value.isoformat() if day.value and day.precision == "day" else day.raw
        head = [
            ("제목", in_home_names(item.title, cfg.home_names)),
            ("매체", item.outlet),
            ("발행일", when),
            ("갈래", lanes.get(item.lane, "")),
            ("분야", fields.get(item.field, "")),
            ("무게", _WEIGHT[item.weight]),
        ]
        chars = cfg.ai.lead_chars if item.id in full else cfg.ai.brief_chars
        rest = [
            ("요약", item.summary),
            ("수", _facts(item, specs, cfg.ai.facts, texts.get(item.id, ""))),
            ("글", plain(texts.get(item.id, "")[:chars])),
        ]
        block = _doc(item.id, [*head, *rest])
        if used + len(block) > cfg.ai.prompt_chars:
            block = _doc(item.id, head[:1])
        if used + len(block) > cfg.ai.prompt_chars:
            break
        used += len(block)
        out.append(block)
    return "\n\n".join(out)


def frames(cfg: PeriodicalSettings) -> str:
    """도해 틀마다의 크기 — 넘으면 검사에서 도해가 통째로 빠진다."""
    return "\n".join(
        f"- {kind}({d.label}): 칸 {d.min_parts}~{d.max_parts}개, 이름 {d.label_chars}자까지, "
        f"설명 {d.note_chars}자까지"
        for kind, d in cfg.diagrams.items()
    )


def field_list(fields: Sequence[FieldSpec]) -> str:
    return " / ".join(f"{f.id}={f.label}" for f in fields)


def condition_list(cfg: PeriodicalSettings) -> str:
    """수에 붙는 조건의 이름 — 빠지면 확정이 막힌다."""
    return " / ".join(c.label for c in cfg.conditions)


def palette_list(palettes: Sequence[Palette]) -> str:
    return " / ".join(f"{p.id}={p.label}" for p in palettes)
