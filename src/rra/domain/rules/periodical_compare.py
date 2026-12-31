"""정기 보고서의 글을 자료와 견주기 (ADR 0147) — 무엇을 묻고 답을 어떻게 쓰는가. 순수 함수.

수·조건·이름은 `periodical_text` 가 글자로 견준다. 뜻을 읽어야 아는 것(셈의 방향, 짝, 일부와 전체,
검토와 결정)은 AI 에 묻는다. 묻는 글의 모양과 답 읽기는 연구보고서·편집 화면과 같은
`report_compare` 의 것이다.

- 글을 쓴 직후에는 막 읽은 자료의 글과, 그 뒤에는 저장된 제목·요약·수와 견준다.
- 글과 저장된 자료의 지문(`Question.key`)이 같으면 다시 묻지 않는다.
- AI 도 틀릴 수 있다. 사람이 고친 글은 까닭을 보이고 "확인함" 을 누르면 확정할 수 있다.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from rra.domain.models.periodical import (
    Compared,
    CompareFound,
    Cover,
    Issue,
    NewsItem,
    Problem,
    SourceDate,
)
from rra.domain.models.periodical_content import BigFigure, Content, Sentence
from rra.domain.models.periodical_diagram import (
    BeforeAfter,
    Diagram,
    Flow,
    Measure,
    Principle,
)
from rra.domain.models.periodical_settings import ConditionSpec, PeriodicalSettings
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_text as texts
from rra.domain.rules import report_compare, trust
from rra.domain.rules.report_checks import Doubt

# 갈래 → 화면 문구. 지시문(`periodical_compare.md`)의 갈래와 같다
KINDS: dict[str, str] = {
    "converse": "늘고 줄어듦이나 견줌의 방향이 자료와 거꾸로일 수 있습니다.",
    "pair": "수와 그 대상, 또는 두 대상의 짝이 자료와 다를 수 있습니다.",
    "part": "일부의 일인지 전체의 일인지 자료와 다를 수 있습니다.",
    "negation": "자료와 반대로 적었을 수 있습니다.",
    "force": "검토·계획·결정·시행 가운데 어디까지 되었는지 자료와 다를 수 있습니다.",
    "known": "조사하거나 추정하는 일을 밝혀진 일로 적었을 수 있습니다.",
    "actor": "그 일을 한 곳이나 받은 곳이 자료와 다를 수 있습니다.",
    "when": "날짜나 기간이 가리키는 일이 자료와 다를 수 있습니다.",
    "bound": "수에 붙은 조건(최대·이상·목표 등)이 자료와 다를 수 있습니다.",
    "unit": "단위나 기준이 자료와 다를 수 있습니다.",
    "cause": "자료에 없는 까닭이나 효과를 이었을 수 있습니다.",
    "mixed": "서로 다른 자료의 일을 하나로 이었을 수 있습니다.",
    "refer": "“이는”·“이러한” 이 자료와 다른 것을 가리킬 수 있습니다.",
    "new": "자료에 없는 내용일 수 있습니다.",
}
# 물음에 붙이는 말. `proposal` 은 갈래가 아니라 "제안하는 글" 이라는 표시다
PROPOSAL = "proposal"
LOOK_FOR: dict[str, str] = {PROPOSAL: PROPOSAL}

REWRITES = 20  # 한 번에 다시 쓰게 하는 글
_QUOTE = 300


@dataclass(frozen=True)
class Question:
    """견줄 글 하나."""

    key: str
    slot: str
    text: str
    sources: tuple[str, ...]
    before: str = ""  # 같은 문단의 앞 글 모두나, 도해에서 그 칸의 이름
    look: tuple[str, ...] = ()
    fixable: bool = True  # False: 여러 칸을 이어 물은 것이라 글을 바꿔 넣을 수 없다
    by: str = "ai"


@dataclass(frozen=True)
class Fault:
    """다시 쓸 글 하나와 그 까닭."""

    text: str
    evidence: tuple[tuple[str, str], ...]
    before: str
    found: tuple[CompareFound, ...]


# ── 자료의 글 ────────────────────────────────────────────
def _about(title: str, outlets: Iterable[str], published: SourceDate) -> list[str]:
    where = ", ".join(dict.fromkeys(o for o in outlets if o))
    rows = (("제목", title), ("낸 곳", where), ("발표한 날", periods.date_label(published)))
    return [f"{name}: {said}" for name, said in rows if said]


def stored_text(item: NewsItem, conditions: Sequence[ConditionSpec]) -> str:
    """저장된 것으로 만든 자료의 글 — 제목·낸 곳·발표한 날·요약·수와 그 조건."""
    labels = {c.id: c.label for c in conditions}
    facts = []
    for f in item.facts:
        said = ", ".join(labels.get(c, c) for c in f.conditions)
        facts.append(f"{f.text}({said})" if said else f.text)
    rows = _about(item.title, [item.outlet, *(a.outlet for a in item.also)], item.published)
    rows += [f"요약: {item.summary}"] if item.summary else []
    rows += [f"자료에 나온 수: {' · '.join(dict.fromkeys(facts))}"] if facts else []
    return "\n".join(rows)


def source_text(base: texts.Ground, i: str, cut: Callable[[int], str], limit: int) -> str:
    """자료의 글 — 막 읽은 글이 있으면 거기서 고른 것(`cut(글자 수)`), 없으면 저장된 요약."""
    item = base.items[i]
    if not base.texts.get(i, "").strip():
        return stored_text(item, base.conditions)[:limit]
    rows = _about(item.title, [item.outlet, *(a.outlet for a in item.also)], item.published)
    head = "\n".join([*rows, "본문: "])
    return head + cut(max(0, limit - len(head)))


def _digest(*said: object) -> str:
    raw = json.dumps(said, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def summary_key(summary: str) -> str:
    return _digest("summary", summary)


# ── 견줄 글 모으기와 바꿔 넣기 ────────────────────────────
class _Asker:
    """자리마다 물음을 만들어 `answer` 에 준다. 돌려받은 글로 바꾸고, 빈 글이면 뺀다."""

    def __init__(self, base: texts.Ground, answer: Callable[[Question], str]):
        self._base, self._answer = base, answer
        self._stored: dict[str, str] = {}

    def _stored_of(self, i: str) -> str:
        if i not in self._stored:
            self._stored[i] = stored_text(self._base.items[i], self._base.conditions)
        return self._stored[i]

    def question(
        self,
        slot: str,
        text: str,
        sources: Sequence[str],
        *,
        before: str = "",
        look: tuple[str, ...] = (),
        fixable: bool = True,
        by: str = "ai",
    ) -> Question | None:
        """앞 글도 지문에 든다 — "이는"·"두 곳 모두"·"반면" 처럼 뒤 글의 뜻이 앞 글에 달려 있다."""
        sources = tuple(dict.fromkeys(sources))
        if not text or not sources or any(i not in self._base.items for i in sources):
            return None  # 출처가 없는 글은 다른 검사가 막는다
        key = _digest(text, before, look, [(i, self._stored_of(i)) for i in sources])
        return Question(key, slot, text, sources, before, look, fixable, by)

    def say(self, slot: str, text: str, sources: Sequence[str], **more: Any) -> str:
        q = self.question(slot, text, sources, **more)
        return text if q is None else self._answer(q)

    # `periodical_text.Pass` 의 다섯 갈래
    def lines(self, slot: str, found: list[Sentence]) -> list[Sentence]:
        look = (PROPOSAL,) if slot == "insights" or slot.endswith(".meaning") else ()
        out, before = [], ""
        for s in found:
            said = self.say(slot, s.text, s.sources, before=before, look=look, by=s.by)
            before = f"{before} {s.text}".strip()
            if said == s.text:
                out.append(s)
            elif said:
                out.append(s.model_copy(update={"text": said, "bold": []}))
        return out

    def free(self, slot: str, text: str, sources: list[str]) -> str:
        idea = slot.startswith("proposals.") or slot.endswith(".meaning")
        look = (PROPOSAL,) if idea else ()
        return self.say(slot, text, sources, look=look)

    def figure(self, slot: str, fig: BigFigure, near: str) -> BigFigure:
        said = fig.measure.text or fig.word
        if not said or not fig.item:
            return fig
        about = near.split("\n")[0]
        text = f"{about} — {said}" if about else said
        return fig if self.say(slot, text, [fig.item], fixable=False) else BigFigure()

    def diagram(self, slot: str, d: Diagram | None) -> Diagram | None:
        if d is None:
            return None
        gone = False

        def text(said: str, place: str = "") -> str:
            nonlocal gone
            done = self.say(slot, said, d.sources, before=place)
            gone |= bool(said) and not done
            return done

        def whole(said: str) -> None:
            nonlocal gone
            gone |= not self.say(slot, said, d.sources, fixable=False)

        def value(label: str, m: Measure, about: str = "") -> None:
            if m.value:
                whole(" — ".join(t for t in (d.title, label, f"{about} {m.text}".strip()) if t))

        def at(label: str) -> str:
            return " — ".join(t for t in (d.title, label) if t)

        update: dict[str, Any] = {k: text(getattr(d, k)) for k in ("caption", "condition")}
        update["title"] = text(d.title)
        if isinstance(d, BeforeAfter):
            for name in ("before", "after"):
                side = getattr(d, name)
                label = side.label or ("이전" if name == "before" else "이후")
                value(label, side.measure, side.about)
                rows = [text(t, at(side.label)) for t in side.lines]
                update[name] = side.model_copy(update={"lines": rows})
            labels = [d.before.label, d.after.label]
        elif isinstance(d, Flow):
            for step in d.steps:
                value(step.label, step.measure)
            update["steps"] = [
                x.model_copy(update={"note": text(x.note, at(x.label))}) for x in d.steps
            ]
            labels = [x.label for x in d.steps]
        elif isinstance(d, Principle):
            update["rows"] = [
                r.model_copy(update={k: text(getattr(r, k), at(r.name)) for k in ("note", "state")})
                for r in d.rows
            ]
            labels = [r.name for r in d.rows]
        else:
            for bar in d.bars:
                value(bar.label, bar.measure)
            update["bars"] = [
                b.model_copy(update={"note": text(b.note, at(b.label))}) for b in d.bars
            ]
            labels = [b.label for b in d.bars]
        if any(labels):  # 칸의 이름과 차례
            whole(f"{at('')}: {' → '.join(x for x in labels if x)}".removeprefix(": "))
        return None if gone else d.model_copy(update=update)  # 한 칸을 비우면 틀이 깨진다


def _through(content: Content, asker: _Asker) -> Content:
    return texts.through(
        content,
        texts.Pass(
            lines=asker.lines,
            figure=asker.figure,
            diagram=asker.diagram,
            free=asker.free,
            proposal=lambda _slot, p: p,
        ),
    )


def questions(content: Content, base: texts.Ground) -> list[Question]:
    """견줄 글 모두 — 문장, 큰 숫자, 도해의 칸. 같은 글은 자리마다 나온다."""
    out: list[Question] = []

    def keep(q: Question) -> str:
        out.append(q)
        return q.text

    _through(content, _Asker(base, keep))
    return out


def replaced(content: Content, base: texts.Ground, said: Mapping[str, str]) -> Content:
    """지문 → 새 글. 빈 글이면 그 글(도해면 도해)을 뺀다."""
    return _through(content, _Asker(base, lambda q: said.get(q.key, q.text)))


def cover_question(cover: Cover, base: texts.Ground) -> Question | None:
    """표지 제목과 부제 — 함께 읽히므로 한 번에 묻는다. 바탕은 고른 주제의 소식."""
    topic = next((t for t in cover.topics if t.id == cover.topic), None)
    sources = [i for i in topic.items if i in base.items] if topic else []
    text = " — ".join(t for t in (cover.title, cover.subtitle) if t)
    own = topic and (cover.title, cover.subtitle) == (topic.title, topic.subtitle)
    asker = _Asker(base, lambda q: q.text)
    by = "ai" if own else "person"
    return asker.question("cover.title", text, sources or list(base.items), fixable=False, by=by)


def of_issue(issue: Issue, base: texts.Ground) -> list[Question]:
    """확정하기 전에 견준 것이 있어야 하는 글 모두."""
    if issue.content is None:
        return []
    cover = cover_question(issue.cover, base)
    return [*questions(issue.content, base), *([cover] if cover else [])]


def summary_questions(items: Iterable[NewsItem]) -> list[Question]:
    """소식의 요약 — 막 읽은 본문과 견준다."""
    return [
        Question(summary_key(i.summary), f"items.{i.id}", i.summary, (i.id,))
        for i in items
        if i.summary
    ]


def read(data: Any, items: Sequence[report_compare.Item]) -> dict[int, list[Doubt]] | None:
    """AI 의 답 → 물음마다 다르다고 한 것. 갈래는 정기 보고서의 것이다."""
    return report_compare.read(data, items, KINDS, own=True)


def result(key: str, doubts: Sequence[Doubt] | None) -> Compared:
    """답을 받지 못했으면(None) '견주지 못함'."""
    if doubts is None:
        return Compared(key=key, state="unknown")
    found = [
        CompareFound(
            kind=d.code.removeprefix("ai_"),
            text=KINDS[d.code.removeprefix("ai_")],
            mine=d.mine[:_QUOTE],
            theirs=d.theirs[:_QUOTE],
        )
        for d in doubts
    ]
    return Compared(key=key, state="different" if found else "same", found=found[:20])


# ── 확정하기 전 ──────────────────────────────────────────
@dataclass(frozen=True)
class Row:
    """화면에 보일 한 줄 — 다르거나 견주지 못한 글."""

    key: str
    slot: str
    label: str
    text: str
    by: str
    result: Compared
    sources: tuple[str, ...] = ()  # 견준 자료 — 화면의 원문 링크


NEEDED = "아직 자료와 견주지 않은 글이 {n}곳 있습니다. [자료와 견주기]를 눌러 주십시오."
UNKNOWN = "자료와 견주지 못했습니다. 자료를 보고 맞으면 [확인함]을 눌러 주십시오."
UNREAD = (
    "이 소식은 본문을 다시 읽지 못해 요약과만 견주었습니다. 자료를 보고 맞으면 [확인함]을 눌러 "
    "주십시오."
)
DIFFERENT = "고치거나, 자료를 보고 맞으면 [확인함]을 눌러 주십시오."


def review(issue: Issue, base: texts.Ground) -> tuple[list[Row], list[Question]]:
    """(사람이 볼 글, 아직 견주지 않은 글). 지금 글과 자료의 것이 아닌 옛 결과는 보지 않는다."""
    have = {c.key: c for c in issue.compared}
    names = layout.slots(issue.content) if issue.content else {}
    rows: list[Row] = []
    left: list[Question] = []
    seen: set[tuple[str, str]] = set()
    for q in of_issue(issue, base):
        if (q.key, q.slot) in seen:
            continue
        seen.add((q.key, q.slot))
        if (done := have.get(q.key)) is None:
            left.append(q)
        elif done.state != "same":
            rows.append(Row(q.key, q.slot, names.get(q.slot, "글"), q.text, q.by, done, q.sources))
    cited = (
        {i for _, _, sources in layout.sentences_of(issue.content) for i in sources}
        if (issue.content)
        else set()
    )
    for c in issue.compared:  # 소식의 요약 — 저장한 본문이 없어 다시 물을 수 없다
        item = base.items.get(c.item)
        if item is None or c.state == "same" or c.key != summary_key(item.summary):
            continue
        entered = item.origin == "entered"
        if entered or c.item in cited:
            label = "넣은 기사의 요약" if entered else "소식의 요약"
            rows.append(Row(c.key, f"items.{c.item}", label, item.summary, "ai", c, (c.item,)))
    return rows, left


def problems(issue: Issue, base: texts.Ground, cfg: PeriodicalSettings) -> list[Problem]:
    """확정을 막는 것 — 견주지 않은 글과, 담당자가 확인하지 않은 글."""
    if not cfg.compare.enabled or issue.content is None:
        return []
    rows, left = review(issue, base)
    out = []
    if left:
        out.append(Problem(code="compare_needed", text=NEEDED.format(n=len(left))))
    for r in rows:
        if r.result.confirmed:
            continue
        different = r.result.state == "different"
        why = " ".join(f.text for f in r.result.found) + f" {DIFFERENT}"
        if not different:
            why = UNREAD if r.result.state == "unread" else UNKNOWN
        out.append(
            Problem(
                code="compare_different" if different else "compare_unknown",
                slot=r.slot,
                label=r.label,
                text=f"{r.label}: {why}",
                quote=r.text[:200],
                key=r.key,
            )
        )
    return out


def to_ask(issue: Issue, base: texts.Ground) -> list[Question]:
    """이번에 물을 것 — 견준 적이 없거나, 답을 받지 못했고 사람이 확인하지도 않은 글."""
    done = {c.key for c in issue.compared if c.state != "unknown" or c.confirmed}
    return list({q.key: q for q in of_issue(issue, base) if q.key not in done}.values())


def kept(issue: Issue, base: texts.Ground, new: Mapping[str, Compared]) -> list[Compared]:
    """저장할 결과 — 지금 글의 것과, 이 호에 있는 넣은 기사의 요약."""
    have = {c.key: c for c in issue.compared} | dict(new)
    out = {q.key: have[q.key] for q in of_issue(issue, base) if q.key in have}
    items = {i.id for i in issue.items}
    return [*out.values(), *(c for c in issue.compared if c.item in items)]


def confirmed(
    issue: Issue, base: texts.Ground, keys: Iterable[str], checked: bool
) -> list[Compared] | None:
    """ "확인함" 표시를 바꾼 결과. 지금 보이는 줄에 없는 것이 있으면 None."""
    wanted = set(keys)
    if not wanted or not wanted <= {r.key for r in review(issue, base)[0]}:
        return None
    return [
        c.model_copy(update={"confirmed": checked}) if c.key in wanted else c
        for c in issue.compared
    ]


def item_mark(item: NewsItem, state: Literal["same", "unknown", "unread"]) -> Compared:
    return Compared(key=summary_key(item.summary), state=state, item=item.id)


def trusted(issue: Issue) -> set[tuple[str, str]]:
    """본문과 견주어 맞았거나 담당자가 보고 확인한 요약 — (소식의 주소, 요약의 지문)."""
    done = {(c.item, c.key) for c in issue.compared if c.state == "same" or c.confirmed}
    keys = ((i, summary_key(i.summary)) for i in issue.items if i.summary)
    return {(i.url, key) for i, key in keys if (i.id, key) in done}


def carried(issue: Issue, weeklies: Iterable[Issue]) -> list[Compared]:
    """월간의 표시 — 주간호에서 견주어 맞은 요약은 월간에서도 맞은 것으로 적는다."""
    good = {pair for week in weeklies for pair in trusted(week)}
    new = [
        item_mark(i, "same")
        for i in issue.items
        if i.summary and (i.url, summary_key(i.summary)) in good
    ]
    again = {(m.item, m.key) for m in new}
    return [*(c for c in issue.compared if (c.item, c.key) not in again), *new]


def with_summary(issue: Issue, item: NewsItem, state: str) -> list[Compared]:
    """직접 넣은 기사의 요약을 본문과 견준 결과를 적어 둔다 — 견주지 않았으면(빈칸) 적지 않는다.
    같은 기사의 옛 표시는 지운다."""
    rest = [c for c in issue.compared if c.item != item.id]
    if state in ("same", "unknown") and item.summary:
        rest.append(item_mark(item, state))
    return rest


# ── 다시 쓰기 ────────────────────────────────────────────
def _safe(text: str) -> str:
    return trust.escape_untrusted(text).replace("<", "‹")


def rewrite_prompt(faults: Sequence[Fault], limit: int) -> str:
    """다르다고 한 까닭을 붙여 한 번 다시 쓰게 한다. 자료는 견줄 때와 같은 모양으로 보낸다."""
    asked = report_compare.prompt(
        [report_compare.Item(f.text, f.evidence, f.before) for f in faults], LOOK_FOR
    )
    whys = []
    for n, f in enumerate(faults, 1):
        said = " / ".join(
            x.text + (f" 자료의 구절: “{_safe(x.theirs)}”" if x.theirs else "") for x in f.found
        )
        whys.append(f'<why s="s{n}">{said}</why>')
    return f"[길이] 한 문장 {limit}자까지\n\n{asked}\n\n[다르다고 한 까닭]\n" + "\n".join(whys)


def read_rewrites(data: Any, n: int) -> list[str] | None:
    """글마다 새 글 — 답하지 않은 것은 빈칸. 답의 꼴이 아니면 None."""
    if not isinstance(data, Mapping) or not isinstance(data.get("answers"), list):
        return None
    index = {f"s{k}": k - 1 for k in range(1, n + 1)}
    out = [""] * n
    for row in data["answers"]:
        if not isinstance(row, Mapping):
            continue
        at, text = row.get("s"), row.get("text")
        if isinstance(at, str) and at in index and isinstance(text, str):
            out[index[at]] = " ".join(text.split())
    return out
