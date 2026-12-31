"""정기 보고서의 글 검사 (ADR 0147) — 출처 없는 문장과 출처에 없는 수를 남기지 않는다. 순수 함수.

AI 글은 걸린 문장을 **버리고**(`checked`), 사람이 고친 글은 저장을 **거절하며 까닭을 말한다**
(`edited`). 사람 글은 바뀐 것만 본다. 확정하기 전에는 누가 썼든 모든 글의 수와 조건을 소식의
`facts` 와 다시 견준다(`recheck`). 수는 늘 `facts` 로만 재므로 쓸 때 지난 글이 여기서 걸리지
않는다.

기관 이름은 AI 가 자료를 읽고 쓴 때만 본다: 자료의 글을 저장하지 않으므로 나중에는 알 수 없다.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from rra.domain.models.periodical import (
    Cover,
    CoverTopic,
    Fact,
    MonthPlan,
    NewsItem,
    Problem,
    SeenName,
    SourceDate,
    Suggestion,
)
from rra.domain.models.periodical_content import (
    AiProposal,
    BigFigure,
    Content,
    DayLine,
    Implication,
    MonthlyContent,
    NoteBlock,
    ProjectProposal,
    Sentence,
    Stage,
    WeeklyContent,
)
from rra.domain.models.periodical_diagram import (
    Bar,
    Bars,
    BeforeAfter,
    Diagram,
    Flow,
    Measure,
    Principle,
    Side,
)
from rra.domain.models.periodical_settings import ConditionSpec, DiagramSpec, PeriodicalSettings
from rra.domain.rules import edit_measures
from rra.domain.rules import invented_claims as claims
from rra.domain.rules import periodical_field_text as field_text
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_originals as originals
from rra.domain.rules import periodical_research as research
from rra.domain.rules.foreign_script import has_foreign_script
from rra.domain.rules.llm_output import clean_sentence
from rra.domain.rules.periodical_ahead import slips
from rra.domain.rules.periodical_drawing import drawable
from rra.domain.rules.periodical_names import boasts, people, sure
from rra.domain.rules.periodical_numbers import (
    lost_conditions,
    same_measure,
    unknown_numbers,
    without_numbers,
)
from rra.domain.rules.periodical_proper import in_full, proper
from rra.domain.rules.periodical_values import tight_units

# 화면에 보이는 까닭. 여기 없는 갈래는 invented_claims 의 것 — 모두 "자료에 없는 말"
WHY = {
    "no_source": "출처가 없습니다. 바탕이 된 소식을 골라 주십시오.",
    "unknown_source": "고른 소식에 없는 출처입니다.",
    "number": "원문에서 확인되지 않는 숫자: {found}",
    "person": "사람 이름은 쓰지 않습니다: {found}",
    "name": "사람 이름으로 보이는 말이 있습니다: {found}. 이름이면 빼고, 아니면 확인해 주십시오.",
    "figure": "원문에서 확인되지 않는 숫자: {found}",
    "word": "큰 숫자 자리의 낱말은 {limit}자까지, 수 없이 적습니다.",
    "diagram_value": "원문에서 확인되지 않는 숫자(도해): {found}",
    "diagram_shape": "도해의 칸 수나 글자 수가 틀에 맞지 않습니다.",
    "ahead": "자료에는 앞으로의 일로 적혀 있는데 끝난 일처럼 썼습니다: {found}."
    " ‘예정’·‘계획’처럼 고치거나, 이미 했다고 적은 자료를 출처로 골라 주십시오.",
    "condition": "자료의 ‘{label}’ 조건이 빠졌습니다: {found}",
    "event_day": "적은 날이 이 소식의 자료에서 확인되지 않습니다. 자료에 적힌 날로 고치거나"
    " 비워 두면 발행일을 적습니다.",
    "week": "흐름표의 이 주에 나온 소식이 아닙니다. 그 소식이 나온 주로 옮겨 주십시오.",
    "item_title": "출처 제목에 사람 이름으로 보이는 말이 있습니다: {found}."
    " 이름이면 제목에서 빼고, 아니면 확인해 주십시오.",
    "twice": "같은 자리가 두 번 들어 있습니다.",
    "kind": "주간과 월간의 내용이 섞였습니다.",
}


MAX_BOLD = 2  # 한 문장에서 굵게 찍는 곳


class TextRejected(ValueError):
    """저장할 수 없는 글 — `problems` 를 자리와 함께 화면에 보인다."""

    def __init__(self, problems: Sequence[Problem]):
        super().__init__(problems[0].text if problems else "")
        self.problems = list(problems)


@dataclass(frozen=True)
class Ground:
    """문장을 견줄 바탕 — 고른 소식과 (AI 가 막 읽은 때만) 그 글."""

    items: Mapping[str, NewsItem]
    texts: Mapping[str, str] = field(default_factory=dict, repr=False)
    names: tuple[str, ...] = ()  # 늘 써도 되는 이름 (우리 부서)
    conditions: tuple[ConditionSpec, ...] = ()
    pages: Mapping[str, Collection[int]] = field(default_factory=dict)  # 소식 → 핵심 글의 쪽
    proper: Mapping[str, Sequence[str]] = field(default_factory=dict)  # 정식 이름 → 줄임말
    apart: bool = False  # 이름은 따로 본다 — 확정 전에는 `seen_names` 가 묻는다

    def people(self, text: str) -> list[str]:
        """글을 받을 때 돌려보낼 확실한 이름. 나머지는 확정 전에 담당자에게 묻는다."""
        return [] if self.apart else sure(text)

    def facts(self, sources: Iterable[str]) -> list[Fact]:
        return [f for i in sources if i in self.items for f in self.items[i].facts]

    def numbers(self, sources: Iterable[str]) -> list[str]:
        """수를 견줄 글 — 소식의 `facts` 뿐이다. 요약은 AI 가 쓴 것이라 넣지 않는다. 발행일은
        `dates` 로 따로 준다: "2027년 발표했다" 는 되고 "2027년부터 운행한다" 는 안 된다."""
        studies = (self.items[i].study for i in sources if i in self.items)
        ends = (d for s in studies if s for d in (s.started, s.ended) if d)
        spans = [f"{d.year}년 {d.month}월" for d in ends]  # 과제의 연구기간은 서지의 사실이다
        return [*(f.text for f in self.facts(sources)), *spans]

    def dates(self, sources: Iterable[str]) -> list[SourceDate]:
        found = (self.items[i].published for i in sources if i in self.items)
        return [d for d in found if d.value and d.precision in ("day", "month")]

    def unknown(self, text: str, sources: Sequence[str]) -> list[str]:
        """글의 수 가운데 이 소식들에 없는 것."""
        shown = {n for i in sources for n in self.pages.get(i, ())}
        text = _ON_PAGE.sub(lambda m: "" if int(m[1]) in shown else m[0], text)
        return unknown_numbers(text, self.numbers(sources), self.dates(sources))

    def allowed(self, sources: Sequence[str]) -> list[str]:
        out: list[str] = []
        for i in sources:
            if (item := self.items.get(i)) is None:
                continue
            out += [item.title, item.outlet, item.summary, *(f.text for f in item.facts)]
            out += [a.outlet for a in item.also]
            out.append(self.texts.get(i, ""))
        return [proper(t, self.proper) for t in [*out, *self.numbers(sources)] if t]


_ON_PAGE = re.compile(r"(?<!\d)(\d{1,2})쪽(?=에서|에)")  # "3쪽에서 다뤘다"


def ground(
    items: Iterable[NewsItem],
    cfg: PeriodicalSettings,
    texts: Mapping[str, str] | None = None,
    content: Content | None = None,
) -> Ground:
    pages = fields.main_pages(content) if content and content.field_pages else {}
    names = tuple(dict.fromkeys(w for w in (cfg.department, *cfg.department.split()) if w))
    # AI 글은 정식 이름으로 바꾸어 견주므로 바탕의 줄임말도 같이 바꾼다
    read = {k: proper(t, cfg.proper_names) for k, t in (texts or {}).items()}
    return Ground(
        {i.id: i for i in items}, read, names, cfg.conditions, pages, proper=cfg.proper_names
    )


def problem(code: str, slot: str, quote: str = "", **said: object) -> Problem:
    return Problem(code=code, slot=slot, quote=quote[:200], text=WHY[code].format(**said))


def seen_names(slot: str, text: str) -> list[SeenName]:
    """그 자리의 글에서 사람 이름으로 보이는 말 — 나온 곳마다 앞뒤 글과 함께."""
    out = []
    for word in people(text):
        for m in re.finditer(re.escape(word), text):
            near = " ".join(text[max(0, m.start() - 20) : m.end() + 20].split())
            key = hashlib.sha256(f"{slot}\n{word}\n{near}".encode()).hexdigest()[:16]
            out.append(SeenName(key=key, word=word, near=near))
    return list({n.key: n for n in out}.values())


# ── 문장 하나 ────────────────────────────────────────────
def person_problem(text: str, sources: Sequence[str], base: Ground, slot: str) -> Problem | None:
    """누가 썼든 남길 수 없는 글 — 출처 없음, 출처에 없는 수, 사람 이름."""
    if not sources:
        return problem("no_source", slot, text)
    if any(s not in base.items for s in sources):
        return problem("unknown_source", slot, text)
    if wrong := base.unknown(text, sources):
        return problem("number", slot, text, found=", ".join(wrong))
    if names := base.people(text):
        return problem("person", slot, text, found=", ".join(names))
    return None


def condition_problems(
    text: str, sources: Sequence[str], base: Ground, slot: str, near: str = ""
) -> list[Problem]:
    lost = lost_conditions(text, base.facts(sources), base.conditions, near)
    return [problem("condition", slot, text, found=n, label=label) for n, label in lost]


def ai_reason(text: str, sources: Sequence[str], base: Ground, limit: int) -> str | None:
    """AI 문장을 버릴 까닭. 없으면 None."""
    if not sources:
        return "no_source"
    if any(s not in base.items for s in sources):
        return "unknown_source"
    if base.unknown(text, sources):
        return "number"
    return claim_reason(text, base.allowed(sources), base.names, limit, base.dates(sources))


def claim_reason(
    text: str,
    allowed: Sequence[str],
    names: Sequence[str],
    limit: int,
    dates: Sequence[SourceDate] = (),
) -> str | None:
    if len(text) > limit:
        return "long"
    if has_foreign_script(text):
        return "foreign"
    if sure(text):  # 자료에 있는 이름이어도 쓰지 않는다
        return "person"
    if unknown_numbers(text, allowed, dates):
        return "number"
    if why := originals.invented(text, allowed):
        return why
    text = originals.joined(text)
    text = without_numbers(text)  # 수는 위에서 보았다
    if any(w in t for t in allowed for w in _LIMITS):
        text = _BOUND.sub("", text)
    # "줄일 계획이다" 의 계획은 이름이 아니다
    text = _WILL.sub(lambda m: m[1] if (ord(m[1]) - 0xAC00) % 28 == 8 else m[0], text)
    return claims.invented(text, allowed, terms=names)


_WILL = re.compile(r"([가-힣])\s계획")
_LIMITS = (
    *("최대", "최고", "많게는", "이내", "이하", "까지", "넘지 않"),
    *("up to", "maximum", "as long as", "as much as", "as many as"),
)
_BOUND = re.compile(r"(?:최대|최고)(?=\s{2})")  # 수에 붙은 "최대" — 빠졌는지는 조건 검사가 본다


MAX_SUMMARY = 1000  # NewsItem.summary


def copied(said: str, text: str, title: str, chars: int) -> bool:
    """본문을 길게 그대로 옮겼는가 — 띄어쓰기는 보지 않는다. 제목과 겹치는 것은 괜찮다."""
    said, text, title = (re.sub(r"\s", "", t) for t in (said, text, title))
    runs = (said[i : i + chars] for i in range(len(said) - chars + 1))
    return any(run in text and run not in title for run in runs)


def summary_or_blank(
    summary: str, title: str, outlet: str, text: str, limit: int, chars: int = 30
) -> str:
    """요약 한 편 — 문장마다 보고 걸린 문장이 있으면 통째로 비운다(앞뒤가 어긋나지 않게). 너무
    길거나 본문을 베낀 것도 비운다."""
    summary = clean_sentence(summary)
    if len(summary) > MAX_SUMMARY or copied(
        originals.BRACKET.sub(r"\1", summary), text, title, chars
    ):  # 원어로 적은 긴 이름은 베낀 글이 아니다
        return ""
    allowed = [t for t in (title, outlet, text) if t]
    for part in (p.strip() for p in summary.replace(". ", ".\n").split("\n")):
        if part and claim_reason(part, allowed, (), limit) is not None:
            return ""
    return summary


# ── 큰 숫자 ──────────────────────────────────────────────
def figure_problem(fig: BigFigure, base: Ground, slot: str, limit: int) -> Problem | None:
    if not (fig.measure.value or fig.word):
        return None
    if not fig.item:
        return problem("no_source", slot)
    if (item := base.items.get(fig.item)) is None:
        return problem("unknown_source", slot)
    if fig.measure.value:
        value, noun = _without_noun(fig.measure)
        there = "".join(base.allowed([fig.item]))
        if noun in there and any(same_measure(value, f.measure) for f in item.facts):
            return None
        return problem("figure", slot, fig.measure.text, found=fig.measure.text)
    has_number = edit_measures.measures(fig.word) or claims.korean_numbers(fig.word)
    if len(fig.word) > limit or has_number or any(c.isdigit() for c in fig.word):
        return problem("word", slot, limit=limit)
    if names := base.people(fig.word):
        return problem("person", slot, found=", ".join(names))
    return None


def _without_noun(m: Measure) -> tuple[Measure, str]:
    """ "7 · 개 과제" → (7 · 개, 과제) — 세는 말 뒤의 이름은 자료의 글에 있는지 따로 본다."""
    unit, _, noun = m.unit.partition(" ")
    if unit not in _COUNTERS or not noun:
        return m, ""
    return m.model_copy(update={"unit": unit}), noun


_COUNTERS = ("개", "건", "명", "곳", "대", "가지")


def _figure_or_word(fig: BigFigure, base: Ground, limit: int) -> BigFigure:
    """AI 의 큰 숫자 — 출처에 없는 값이면 낱말로 물러서고, 낱말도 안 되면 비운다."""
    if fig.measure.value and figure_problem(fig, base, "", limit) is None:
        return fig.model_copy(update={"word": ""})
    bare = fig.model_copy(update={"measure": Measure()})
    ok = figure_problem(bare, base, "", limit) is None
    if ok and fig.word and claims.invented(fig.word, base.allowed([fig.item]), terms=base.names):
        ok = False
    return bare if ok else BigFigure()


# ── 도해 ─────────────────────────────────────────────────
def _parts(d: Diagram) -> tuple[int, list[str], list[str], list[Measure]]:
    """(칸 수, 이름들, 설명들, 값들)."""
    if isinstance(d, BeforeAfter):
        sides = (d.before, d.after)
        return (
            max(len(s.lines) for s in sides),
            [s.label for s in sides],
            [t for s in sides for t in s.lines],
            [s.measure for s in sides],
        )
    if isinstance(d, Flow):
        steps = d.steps
        return (
            len(steps),
            [s.label for s in steps],
            [s.note for s in steps],
            [s.measure for s in steps],
        )
    if isinstance(d, Principle):
        rows = d.rows
        return len(rows), [r.name for r in rows], [t for r in rows for t in (r.note, r.state)], []
    bars = d.bars
    return len(bars), [b.label for b in bars], [b.note for b in bars], [b.measure for b in bars]


def diagram_texts(d: Diagram) -> list[str]:
    _, labels, notes, _ = _parts(d)
    about = [f"{s.about} {s.measure.text}".strip() for s in _with_about(d) if s.about]
    return [d.title, d.caption, d.condition, *labels, *notes, *about]


def _with_about(d: Diagram) -> Sequence[Side | Bar]:
    if isinstance(d, BeforeAfter):
        return (d.before, d.after)
    return d.bars if isinstance(d, Bars) else ()


def _abouts(d: Diagram) -> list[str]:
    """값 앞의 말 — "약"."""
    return [s.about for s in _with_about(d)]


def diagram_values(d: Diagram) -> list[Measure]:
    return [v for v in _parts(d)[3] if v.value]


def diagram_problem(d: Diagram, base: Ground, cfg: PeriodicalSettings, slot: str) -> Problem | None:
    """사람·AI 의 도해에 함께 보는 것 — 출처, 값, 틀의 크기, 글에 든 수."""
    if not d.sources:
        return problem("no_source", slot)
    if any(s not in base.items for s in d.sources):
        return problem("unknown_source", slot)
    count, labels, notes, values = _parts(d)
    spec = cfg.diagrams.get(d.kind)
    if spec is None or not _fits(d, spec, count, labels, notes, values):
        return problem("diagram_shape", slot)
    facts = [f.measure for s in d.sources for f in base.items[s].facts]
    for v in values:
        if v.value and not any(same_measure(v, f) for f in facts):
            return problem("diagram_value", slot, d.title, found=v.text)
    for text in (d.title, d.caption, d.condition, *labels, *notes, *_abouts(d)):
        if text and (p := person_problem(text, d.sources, base, slot)):
            return p
    return None


def _fits(
    d: Diagram,
    spec: DiagramSpec,
    count: int,
    labels: Sequence[str],
    notes: Sequence[str],
    values: Sequence[Measure],
) -> bool:
    if any(len(t) > spec.label_chars for t in labels) or any(
        len(t) > spec.note_chars for t in notes
    ):
        return False
    if isinstance(d, BeforeAfter):  # 양쪽에 값이나 글이 있어야 견줄 수 있다
        return count <= spec.max_parts and all(
            s.measure.value or s.lines for s in (d.before, d.after)
        )
    if not spec.min_parts <= count <= spec.max_parts or not all(labels):
        return False
    # 막대는 바탕 단위가 같고 수여야 길이를 견줄 수 있다
    return (
        not isinstance(d, Bars)
        or drawable(d)
        or (len({v.unit for v in values}) == 1 and all(bar_size(v) is not None for v in values))
    )


def bar_size(m: Measure) -> float | None:
    """막대의 길이로 쓰는 수 — 0 이상의 수가 아니면 None."""
    found = edit_measures.measures(m.value)
    if len(found) != 1 or found[0].raw < 0 or found[0].start != 0 or found[0].end != len(m.value):
        return None
    return float(found[0].raw)


def ai_diagram(d: Diagram | None, base: Ground, cfg: PeriodicalSettings) -> Diagram | None:
    """AI 의 도해 — 지어낸 말까지 보고 걸리면 None. 없어도 되는 작은 설명은 그것만 비운다."""
    if d is None:
        return None
    allowed, dates = base.allowed(d.sources), base.dates(d.sources)

    def bad(text: str) -> bool:
        return bool(
            text and claim_reason(text, allowed, base.names, cfg.text.sentence_chars, dates)
        )

    if bad(d.caption):
        d = d.model_copy(update={"caption": ""})
    for key in ("steps", "bars"):
        if parts := getattr(d, key, None):
            kept = [p.model_copy(update={"note": ""}) if bad(p.note) else p for p in parts]
            d = d.model_copy(update={key: kept})
    if diagram_problem(d, base, cfg, "") is not None:
        return None
    if isinstance(d, Bars) and not drawable(d):  # 틀만 남는 도해
        return None
    read = d.model_copy(update={"condition": _named(d.condition, base)})
    return None if any(bad(t) for t in diagram_texts(read)) else d


def _named(condition: str, base: Ground) -> str:
    """ "보강 공사: 계획 / 시험: 예정" 의 조건 말은 이름이 아니다 — 빼고 이름만 남긴다."""
    known = {w for c in base.conditions for w in (c.label, *c.words)}
    alone = condition.removeprefix("모두 ").removeprefix("해당 기관 ").removesuffix(" 기준")
    if alone in known:
        return ""
    out = []
    for part in re.split(r"\s/\s|,\s(?=[^,:/]+:)", condition):
        where, colon, said = part.partition(":")
        plain_word = colon and all(w.strip() in known for w in re.split(r"[,·]", said))
        out.append(where if plain_word else part)
    return " / ".join(out)


# ── 내용 전체를 한 번에 훑기 ──────────────────────────────
@dataclass
class _Pass:
    """자리마다 할 일. 세 갈래(버리기·거절하기·다시 견주기)가 같은 길로 훑는다."""

    lines: Callable[[str, list[Sentence]], list[Sentence]]
    figure: Callable[[str, BigFigure, str], BigFigure]  # 셋째는 그 숫자 곁의 글
    diagram: Callable[[str, Diagram | None], Diagram | None]
    free: Callable[[str, str, list[str]], str]  # 출처 번호를 찍지 않는 글과 그 바탕
    proposal: Callable[[str, layout.Proposal], layout.Proposal]

    def one(self, slot: str, s: Sentence) -> Sentence:
        return next(iter(self.lines(slot, [s])), Sentence())


def _texts(*groups: Sentence | Sequence[Sentence]) -> str:
    each = [[g] if isinstance(g, Sentence) else g for g in groups]
    return "\n".join(s.text for g in each for s in g if s.text)


def _cited(sentences: Iterable[Sentence]) -> list[str]:
    return list(dict.fromkeys(i for s in sentences for i in s.sources))


def _walk(content: Content, do: _Pass) -> Content:
    common = {
        "highlights": [
            h.model_copy(
                update={
                    "figure": do.figure(slot, h.figure, _texts(h.title, h.body)),
                    "title": do.one(slot, h.title),
                    "body": do.lines(slot, h.body),
                }
            )
            for h in content.highlights
            for slot in (f"highlights.{h.id}",)
        ],
        "news": [
            r.model_copy(
                update={
                    "title": do.one(f"news.{r.id}", r.title),
                    "body": do.lines(f"news.{r.id}", r.body),
                }
            )
            for r in content.news
        ],
        "field_pages": [field_text.through(do, p) for p in content.field_pages],
    }
    if isinstance(content, WeeklyContent):
        lead = content.lead
        slot = "lead.meaning"
        meaning = lead.meaning.model_copy(
            update={
                "heading": do.free(slot, lead.meaning.heading, _cited(lead.meaning.sentences)),
                "sentences": do.lines(slot, lead.meaning.sentences),
            }
        )
        return content.model_copy(
            update={
                **common,
                "lead": lead.model_copy(
                    update={
                        "title": do.one("lead.title", lead.title),
                        "body": do.lines("lead.body", lead.body),
                        "diagram": do.diagram("lead.diagram", lead.diagram),
                        "figure": do.figure("lead.figure", lead.figure, _texts(lead.figure_note)),
                        "figure_note": do.lines("lead.figure", lead.figure_note),
                        "meaning": do.proposal(slot, meaning),
                        "research": field_text.through_studies(do, "lead.research", lead.research),
                    }
                ),
            }
        )
    deep = content.deep
    diagrams = [do.diagram(f"deep.diagram{n}", d) for n, d in enumerate(deep.diagrams, 1)]
    return content.model_copy(
        update={
            **common,
            "flow": content.flow.model_copy(
                update={
                    "lead": do.lines("flow", content.flow.lead),
                    "weeks": [
                        w.model_copy(
                            update={"lines": _days(do, f"flow.{w.start.isoformat()}", w.lines)}
                        )
                        for w in content.flow.weeks
                    ],
                }
            ),
            "deep": deep.model_copy(
                update={
                    "title": do.one("deep.title", deep.title),
                    "body": do.lines("deep.body", deep.body),
                    "stages": [_stage(do, s) for s in deep.stages],
                    "diagrams": [d for d in diagrams if d is not None],
                    "dark": _note(do, "deep.dark", deep.dark),
                    "notes": [_note(do, f"deep.notes.{n.id}", n) for n in deep.notes],
                }
            ),
            "insights": do.lines("insights", content.insights),
            "proposals": [_project(do, p) for p in content.proposals],
            "implications": content.implications
            and field_text.through_implications(do, content.implications),
        }
    )


Pass, through = _Pass, _walk  # 뜻을 견주는 `periodical_compare` 도 같은 길로 훑는다


def _days(do: _Pass, slot: str, lines: Sequence[DayLine]) -> list[DayLine]:
    done = [x.model_copy(update={"text": do.one(slot, x.text)}) for x in lines]
    return [x for x in done if x.text.text]


def _stage(do: _Pass, stage: Stage) -> Stage:
    slot = f"deep.stages.{stage.id}"
    cases = [
        c.model_copy(
            update={"name": do.free(slot, c.name, c.text.sources), "text": do.one(slot, c.text)}
        )
        for c in stage.cases
    ]
    sources = _cited(c.text for c in stage.cases)
    return stage.model_copy(
        update={
            "name": do.free(slot, stage.name, sources),
            "note": do.free(slot, stage.note, sources),
            "cases": [c for c in cases if c.text.text],
        }
    )


def _note(do: _Pass, slot: str, note: NoteBlock) -> NoteBlock:
    title, body = do.one(slot, note.title), do.lines(slot, note.body)
    return note.model_copy(update={"title": title, "body": body})


def _project(do: _Pass, p: ProjectProposal) -> ProjectProposal:
    slot, sources = f"proposals.{p.id}", _cited(p.basis)
    texts = {k: do.free(slot, getattr(p, k), sources) for k in ("title", "work", "use")}
    basis = do.lines(slot, p.basis)
    return do.proposal(slot, p.model_copy(update={**texts, "basis": basis}))


def bold_in(text: str, phrases: Iterable[str]) -> list[str]:
    """굵게 찍을 구절 — 글에 그대로 있고 서로 겹치지 않는 앞의 두 곳. 글의 반을 넘는 구절은 굵게
    하지 않는다."""
    out: list[str] = []
    for phrase in (p.strip() for p in phrases):
        if len(phrase) < 2 or 2 * len(phrase) > len(text) or phrase not in text:
            continue
        if not any(phrase in o or o in phrase for o in out):
            out.append(phrase)
    return out[:MAX_BOLD]


def _clean(s: Sentence) -> Sentence:
    text = tight_units(clean_sentence(s.text))
    return s.model_copy(
        update={
            "text": text,
            "sources": list(dict.fromkeys(s.sources)),
            "bold": bold_in(text, map(tight_units, s.bold)),
        }
    )


def checked(
    content: Content, base: Ground, cfg: PeriodicalSettings
) -> tuple[Content, list[tuple[str, str]]]:
    """AI 가 쓴 내용에서 남길 수 있는 것만. 둘째 값은 버린 문장의 (자리, 까닭)."""
    content = in_full(content, cfg.proper_names)
    dropped: list[tuple[str, str]] = []

    def lines(slot: str, found: list[Sentence]) -> list[Sentence]:
        out = []
        for s in map(_clean, found):
            if not s.text:
                continue
            if why := ai_reason(s.text, s.sources, base, cfg.text.sentence_chars):
                dropped.append((slot, why))
            else:
                out.append(s.model_copy(update={"by": "ai"}))
        return out

    def free(slot: str, text: str, sources: list[str]) -> str:
        text = tight_units(clean_sentence(text))
        if text and (why := ai_reason(text, sources, base, 2 * cfg.text.sentence_chars)):
            dropped.append((slot, why))
            return ""
        return text

    def figure(slot: str, fig: BigFigure, _near: str) -> BigFigure:
        kept = _figure_or_word(fig, base, cfg.text.word_chars)
        if fig.measure.value and not kept.measure.value:
            dropped.append((slot, "figure"))
        return kept

    def diagram(slot: str, d: Diagram | None) -> Diagram | None:
        kept = ai_diagram(d, base, cfg)
        if d is not None and kept is None:
            dropped.append((slot, "diagram"))
        return kept

    done = _walk(
        content,
        _Pass(
            lines=lines,
            figure=figure,
            diagram=diagram,
            free=free,
            proposal=lambda _slot, p: p.model_copy(update={"checked": False}),
        ),
    )
    # 제목도 글도 남지 않은 칸은 없앤다
    update: dict[str, object] = {
        "highlights": [h for h in done.highlights if h.title.text or h.body],
        "news": [r for r in done.news if r.title.text or r.body],
        "field_pages": [
            p.model_copy(
                update={
                    "others": [r for r in p.others if r.title.text or r.body],
                    "past": [],
                    "ahead": [],
                }
            )
            for p in done.field_pages
        ],
    }
    if not isinstance(done, WeeklyContent):
        deep = done.deep
        update["proposals"] = [p for p in done.proposals if p.title and p.basis]
        update["deep"] = deep.model_copy(
            update={
                "stages": [x for x in deep.stages if x.cases],
                "notes": [n for n in deep.notes if n.title.text or n.body],
            }
        )
        update["insights_checked"] = False
    return done.model_copy(update={**update, "hand_edited": False}), dropped


def _told(slot: str, text: str) -> str:
    """시사점의 앞글이 아래 사실을 묶어 부르는 말("한곳")은 수가 아니다."""
    return research.without_grouping(text) if slot.startswith("implications") else text


def edited(
    current: Content | None, submitted: Content, base: Ground, cfg: PeriodicalSettings
) -> Content:
    """사람이 고친 내용. 바뀐 글만 보고, 걸리면 `TextRejected`. 글이 바뀐 AI 제안은 확인이 풀린다 —
    `checked` 를 직접 보내는 것은 듣지 않는다."""
    if current is not None and current.kind != submitted.kind:
        raise TextRejected([problem("kind", "")])
    problems: list[Problem] = []
    if twice := _repeated(submitted):
        problems.append(problem("twice", twice))
    before: dict[tuple[str, tuple[str, ...]], str] = {}
    figures: list[BigFigure] = []
    diagrams: list[Diagram] = []
    free_before: set[tuple[str, tuple[str, ...]]] = set()
    if current is not None:
        _walk(current, _collect(before, figures, diagrams, free_before))
    proposals = {slot: p for slot, p in layout.proposals_of(current)}

    def lines(slot: str, found: list[Sentence]) -> list[Sentence]:
        out = []
        for s in map(_clean, found):
            if not s.text:
                continue
            by = before.get((s.text, tuple(s.sources)))
            if by is None and (p := person_problem(s.text, s.sources, base, slot)):
                problems.append(p)
            out.append(s.model_copy(update={"by": by or "person"}))
        return out

    def free(slot: str, text: str, sources: list[str]) -> str:
        text = clean_sentence(text)
        if text and (text, tuple(sources)) not in free_before:
            if p := person_problem(_told(slot, text), sources, base, slot):
                problems.append(p)
        return text

    def figure(slot: str, fig: BigFigure, _near: str) -> BigFigure:
        if fig not in figures:
            if p := figure_problem(fig, base, slot, cfg.text.word_chars):
                problems.append(p)
        return fig

    def diagram(slot: str, d: Diagram | None) -> Diagram | None:
        if d is not None and d not in diagrams and (p := diagram_problem(d, base, cfg, slot)):
            problems.append(p)
        return d

    def proposal(slot: str, p: layout.Proposal) -> layout.Proposal:
        old = proposals.get(slot)
        same = old is not None and _signature(old) == _signature(p)
        return p.model_copy(update={"checked": bool(same and old.checked)})

    done = _walk(
        submitted,
        _Pass(lines=lines, figure=figure, diagram=diagram, free=free, proposal=proposal),
    )
    if problems:
        raise TextRejected(problems)
    if isinstance(done, MonthlyContent):
        done = _month_marks(done, current)
    before_it = _bare(current) if current is not None else _bare(type(done)())
    touched = _bare(done) != before_it or bool(current and current.hand_edited)
    return done.model_copy(update={"hand_edited": touched})


_MARKS = ("by", "checked", "hand_edited", "insights_checked", "about")


def _month_marks(done: MonthlyContent, current: Content | None) -> MonthlyContent:
    """월간에서 서버가 적는 표시 — 시사점은 글이 바뀌면 확인이 풀리고, 심층 글을 쓴 주제는 고칠 수
    없다."""
    old = current if isinstance(current, MonthlyContent) else MonthlyContent()

    def said(c: MonthlyContent) -> list[tuple[str, tuple[str, ...]]]:
        return [(s.text, tuple(s.sources)) for s in c.insights]

    checked = bool(done.insights) and old.insights_checked and said(done) == said(old)
    deep = done.deep.model_copy(update={"about": old.deep.about})
    return done.model_copy(update={"insights_checked": checked, "deep": deep})


def _bare(content: Content) -> object:
    """사람이 고칠 수 있는 것 모두 — 서버가 적는 표시만 뺀다."""

    def strip(x: object) -> object:
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items() if k not in _MARKS}
        return [strip(v) for v in x] if isinstance(x, list) else x

    return strip(content.model_dump(mode="json"))


def _signature(p: layout.Proposal) -> tuple:
    if isinstance(p, Implication):
        return layout.proposal_text(p), tuple(tuple(f.text.sources) for f in p.facts)
    said = p.sentences if isinstance(p, AiProposal) else p.basis
    return layout.proposal_text(p), tuple(tuple(s.sources) for s in said)


def _collect(
    before: dict[tuple[str, tuple[str, ...]], str],
    figures: list[BigFigure],
    diagrams: list[Diagram],
    frees: set[tuple[str, tuple[str, ...]]],
) -> _Pass:
    def lines(_slot: str, found: list[Sentence]) -> list[Sentence]:
        before.update({(s.text, tuple(s.sources)): s.by for s in found})
        return found

    def figure(_slot: str, fig: BigFigure, _near: str) -> BigFigure:
        figures.append(fig)
        return fig

    def diagram(_slot: str, d: Diagram | None) -> Diagram | None:
        if d is not None:
            diagrams.append(d)
        return d

    def free(_slot: str, text: str, sources: list[str]) -> str:
        frees.add((text, tuple(sources)))
        return text

    return _Pass(lines, figure, diagram, free, lambda _slot, p: p)


def said_by_slot(content: Content) -> dict[str, str]:
    """자리마다 찍히는 글 모두 — 도해의 글과 출처 번호가 없는 글까지."""
    said: dict[str, list[str]] = {}

    def keep(slot: str, *found: str) -> None:
        said.setdefault(slot, []).extend(found)

    def lines(slot: str, found: list[Sentence]) -> list[Sentence]:
        keep(slot, *(s.text for s in found))
        return found

    def figure(slot: str, fig: BigFigure, _near: str) -> BigFigure:
        keep(slot, fig.measure.text, fig.word)
        return fig

    def diagram(slot: str, d: Diagram | None) -> Diagram | None:
        if d is not None:
            keep(slot, *diagram_texts(d), *(m.text for m in _parts(d)[3]))
        return d

    def free(slot: str, text: str, _sources: list[str]) -> str:
        keep(slot, text)
        return text

    _walk(content, _Pass(lines, figure, diagram, free, lambda _slot, p: p))
    return {slot: "\n".join(found) for slot, found in said.items()}


def _repeated(content: Content) -> str:
    """같은 id 가 두 번 든 자리 — 넘침과 확인 표시가 어느 것인지 알 수 없게 된다."""
    groups = [("highlights", content.highlights), ("news", content.news)]
    groups += [(f"fields.{p.field}.others", p.others) for p in content.field_pages]
    pages = [p.field for p in content.field_pages]
    if twice := next((f for f in pages if pages.count(f) > 1), ""):
        return f"fields.{twice}.main"
    if not isinstance(content, WeeklyContent):
        groups += [
            ("proposals", content.proposals),
            ("deep.stages", content.deep.stages),
            ("deep.notes", content.deep.notes),
        ]
    for name, rows in groups:
        seen: set[str] = set()
        for row in rows:
            if row.id in seen:
                return f"{name}.{row.id}"
            seen.add(row.id)
    return ""


def person_wrote(content: Content | None) -> bool:
    """사람이 고친 것이 있는가 — 글이든 도해든 줄의 차례든, AI 로 다시 쓰면 사라진다."""
    return content is not None and content.hand_edited


# ── 자료에 없던 말 (막지 않고 알린다) ─────────────────────
def unsupported(content: Content | None, cover: Cover, base: Ground) -> list[tuple[str, str]]:
    """내세우는 말("세계 최초")과 기관 이름 가운데 자료에서 찾지 못한 것 — [(자리, 말)]. AI 문장은
    쓸 때 자료의 글과 견주었으므로 사람이 고친 글만 본다."""
    out: list[tuple[str, str]] = []

    def look(slot: str, text: str, sources: Iterable[str]) -> None:
        items = [base.items[i] for i in sources if i in base.items]
        hay = claims.squash(
            proper(
                " ".join(
                    [
                        *base.names,
                        *(
                            t
                            for i in items
                            for t in (*i.terms, i.title_before or i.title, i.outlet, i.summary)
                        ),
                    ]
                    + [a.outlet for i in items for a in i.also]
                ),
                base.proper,
            )
        )
        alone = originals.BRACKET.sub(r"\1 ", text)  # 괄호가 붙은 이름도 본다
        for word in (*boasts(text), *claims.org_names(alone)):
            known = claims.squash(word) in hay or claims.stem(word) in hay
            if not known and (slot, word) not in out:
                out.append((slot, word))

    def lines(slot: str, found: list[Sentence]) -> list[Sentence]:
        for s in found:
            if s.by == "person":
                look(slot, s.text, s.sources)
        return found

    def figure(slot: str, fig: BigFigure, _near: str) -> BigFigure:
        look(slot, fig.word, [fig.item])
        return fig

    def diagram(slot: str, d: Diagram | None) -> Diagram | None:
        for text in diagram_texts(d) if d else ():
            look(slot, text, d.sources)
        return d

    def free(slot: str, text: str, sources: list[str]) -> str:
        look(slot, text, sources)
        return text

    if content is not None and content.hand_edited:
        _walk(content, _Pass(lines, figure, diagram, free, lambda _slot, p: p))
    topic = next((t for t in cover.topics if t.id == cover.topic), None)
    for slot, text in (("cover.title", cover.title), ("cover.subtitle", cover.subtitle)):
        if topic is None or text not in (topic.title, topic.subtitle):
            look(slot, text, topic.items if topic else list(base.items))
    return out


# ── 모든 글 ──────────────────────────────────────────────
def maybe_ahead(content: Content | None, base: Ground) -> list[tuple[str, str]]:
    """옛 소식의 요약으로 보면 앞으로의 일인 것 — [(자리, 낱말)]. `recheck` 가 막는 것은 뺀다."""
    out: list[tuple[str, str]] = []

    def look(slot: str, text: str, sources: Iterable[str]) -> None:
        items = [base.items[i] for i in sources if i in base.items]
        if not slips(text, items):
            out.extend((slot, word) for word in slips(text, items, maybe=True))

    def lines(slot: str, found: list[Sentence]) -> list[Sentence]:
        for s in found:
            look(slot, s.text, s.sources)
        return found

    def free(slot: str, text: str, sources: list[str]) -> str:
        look(slot, text, sources)
        return text

    def diagram(slot: str, d: Diagram | None) -> Diagram | None:
        for text in diagram_texts(d) if d else ():
            look(slot, text, d.sources)
        return d

    if content is not None:
        _walk(content, _Pass(lines, lambda _s, f, _n: f, diagram, free, lambda _slot, p: p))
    return list(dict.fromkeys(out))


def every_text(content: Content | None, cover: Cover) -> list[tuple[str, str]]:
    """종이에 찍히는 글 모두 — (자리, 글). 출처의 줄은 `periodical_flow` 가 더한다."""
    out = [("cover.title", cover.title), ("cover.subtitle", cover.subtitle)]

    def keep(slot: str, *found: str) -> None:
        out.extend((slot, t) for t in found if t)

    def lines(slot: str, found: list[Sentence]) -> list[Sentence]:
        keep(slot, *(s.text for s in found))
        return found

    def figure(slot: str, fig: BigFigure, _near: str) -> BigFigure:
        keep(slot, fig.word)
        return fig

    def diagram(slot: str, d: Diagram | None) -> Diagram | None:
        if d is not None:
            keep(slot, *diagram_texts(d))
        return d

    def free(slot: str, text: str, _sources: list[str]) -> str:
        keep(slot, text)
        return text

    if content is not None:
        _walk(content, _Pass(lines, figure, diagram, free, lambda _slot, p: p))
    return [(slot, text) for slot, text in dict.fromkeys(out) if text]


# ── 표지 글 ──────────────────────────────────────────────
def cover_problems(cover: Cover, base: Ground, *, conditions: bool = False) -> list[Problem]:
    """표지 제목·부제 — 바탕 소식(고른 주제의 것, 없으면 고른 소식 모두)에 없는 수와 사람 이름, 빠진
    조건. 제목과 부제는 함께 읽히므로 조건은 어느 한쪽에 있으면 된다."""
    topic = next((t for t in cover.topics if t.id == cover.topic), None)
    sources = [i for i in topic.items if i in base.items] if topic else []
    sources = sources or list(base.items)
    out: list[Problem] = []
    both = f"{cover.title}\n{cover.subtitle}"
    for slot, text in (("cover.title", cover.title), ("cover.subtitle", cover.subtitle)):
        if wrong := base.unknown(text, sources):
            out.append(problem("number", slot, text, found=", ".join(wrong)))
        if names := base.people(text):
            out.append(problem("person", slot, text, found=", ".join(names)))
        if conditions:
            out += condition_problems(text, sources, base, slot, both)
            if topic and (found := slips(text, [base.items[i] for i in sources])):
                out.append(problem("ahead", slot, text, found=", ".join(found)))
    return out


# ── 확정 전에 모두 다시 견주기 ────────────────────────────
def recheck(
    content: Content | None, cover: Cover, base: Ground, cfg: PeriodicalSettings
) -> list[Problem]:
    """누가 언제 썼든 모든 글의 수와 조건을 소식의 `facts` 와 견준다. 하나라도 남으면 확정할 수
    없다. 출처가 없는 글은 `periodical_flow.text_problems` 가 따로 말한다."""
    base = replace(base, apart=True)
    out: list[Problem] = []

    def said(slot: str, text: str, sources: list[str]) -> None:
        if text and sources:
            if p := person_problem(text, sources, base, slot):
                out.append(p)
            out.extend(condition_problems(text, sources, base, slot))
            tense(slot, text, sources)

    def tense(slot: str, text: str, sources: Iterable[str]) -> None:
        if found := slips(text, [base.items[i] for i in sources if i in base.items]):
            out.append(problem("ahead", slot, text, found=", ".join(found)))

    def lines(slot: str, found: list[Sentence]) -> list[Sentence]:
        for s in found:
            said(slot, s.text, s.sources)
        return found

    def figure(slot: str, fig: BigFigure, near: str) -> BigFigure:
        if p := figure_problem(fig, base, slot, cfg.text.word_chars):
            out.append(p)
        if fig.measure.value and fig.item:
            out.extend(condition_problems(fig.measure.text, [fig.item], base, slot, near))
        return fig

    def diagram(slot: str, d: Diagram | None) -> Diagram | None:
        if d is not None:
            if p := diagram_problem(d, base, cfg, slot):
                out.append(p)
            texts = diagram_texts(d)
            near = "\n".join(texts)
            for text in (*texts, *(v.text for v in _parts(d)[3])):
                out.extend(condition_problems(text, d.sources, base, slot, near))
            for text in texts:
                tense(slot, text, d.sources)
        return d

    def free(slot: str, text: str, sources: list[str]) -> str:
        said(slot, _told(slot, text), sources)
        return text

    if content is not None:
        _walk(content, _Pass(lines, figure, diagram, free, lambda _slot, p: p))
    out += cover_problems(cover, base, conditions=True)
    names = layout.slots(content) if content is not None else {}
    seen: list[Problem] = []
    for p in out:
        p = p.model_copy(update={"label": names.get(p.slot, "")})
        if p not in seen:
            seen.append(p)
    return seen


def usable_topics(
    topics: Iterable[CoverTopic], base: Ground, cfg: PeriodicalSettings, kind: str = ""
) -> list[CoverTopic]:
    """바탕 소식이 확인된 주제 후보만. 이유는 화면에만 보이는 글이라 지어낸 주장만 지운다."""
    out = []
    for t in topics:
        title, subtitle = clean_sentence(t.title), clean_sentence(t.subtitle)
        if not title or len(title) > cfg.cover_title_chars(kind):
            continue
        if any(ai_reason(x, t.items, base, 200) for x in (title, subtitle) if x):
            continue
        known = {p.id for p in cfg.palettes}
        palette = t.palette if t.palette in known else ""
        reason = clean_sentence(t.reason)
        if ai_reason(reason, t.items, base, 400):
            reason = ""
        out.append(
            t.model_copy(
                update={"title": title, "subtitle": subtitle, "reason": reason, "palette": palette}
            )
        )
    return out[: cfg.cover.topics]


def usable_plan(plan: MonthPlan, base: Ground, cfg: PeriodicalSettings) -> MonthPlan:
    """바탕 소식이 확인된 핵심·심층 주제 후보만, 번호를 다시 매겨. 고르는 것은 담당자가 한다."""

    def usable(rows: Sequence[Suggestion], mark: str) -> list[Suggestion]:
        out: list[Suggestion] = []
        for row in rows:
            title, reason = clean_sentence(row.title), clean_sentence(row.reason)
            if not title or ai_reason(title, row.items, base, 100):
                continue
            if ai_reason(reason, row.items, base, 400):
                reason = ""
            items = list(dict.fromkeys(row.items))
            out.append(
                Suggestion(id=f"{mark}{len(out) + 1}", title=title, reason=reason, items=items)
            )
        return out

    highlights = usable(plan.highlights, "h")
    return MonthPlan(
        highlights=highlights,
        topics=usable(plan.topics, "d")[: cfg.monthly.topics],
        picks=[h.id for h in highlights[: cfg.monthly.highlights]],
    )


def trimmed(content: Content, cfg: PeriodicalSettings) -> Content:
    """AI 가 쓴 내용의 칸 수를 설정에 맞추고 번호를 다시 매긴다 — 같은 번호가 둘이면 넘침과 확인
    표시가 어느 것인지 알 수 없다."""

    def named(rows: Sequence, mark: str, most: int = 1000) -> list:
        return [r.model_copy(update={"id": f"{mark}{n}"}) for n, r in enumerate(rows[:most], 1)]

    own = cfg.weekly if isinstance(content, WeeklyContent) else cfg.monthly
    ids = [h.id for h in content.highlights[: own.highlights]]
    update: dict[str, object] = {
        "highlights": named(content.highlights, "h", own.highlights),
        "accent": f"h{ids.index(content.accent) + 1}" if content.accent in ids else "",
        "news": named(content.news, "r"),
        "field_pages": [
            p.model_copy(update={"others": named(p.others, "r", cfg.field_pages.others)})
            for p in content.field_pages
        ],
    }
    if isinstance(content, WeeklyContent):
        body = content.lead.body[: cfg.weekly.lead_sentences.max]
        update["lead"] = content.lead.model_copy(update={"body": body})
    else:
        deep = content.deep
        stages = [s.model_copy(update={"cases": s.cases[: cfg.monthly.cases]}) for s in deep.stages]
        update["proposals"] = named(content.proposals, "p", cfg.monthly.proposals)
        update["deep"] = deep.model_copy(
            update={
                "stages": named(stages, "s", cfg.monthly.stages),
                "notes": named(deep.notes, "b", cfg.monthly.notes),
                "diagrams": deep.diagrams[: cfg.monthly.diagrams],
            }
        )
    return content.model_copy(update=update)


def cited_items(content: Content | None) -> set[str]:
    """글이 가리키는 소식."""
    if content is None:
        return set()
    return {i for _, text, sources in layout.sentences_of(content) if text for i in sources}
