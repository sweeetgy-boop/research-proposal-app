"""월간호의 AI 답 읽기 (ADR 0147) — 쪽 묶음마다의 JSON 을 내용의 모양으로 옮긴다. 순수 함수.

모양만 맞춘다. 문장·수·도해를 읽는 법은 주간과 같은 `periodical_answers` 의 것이고, 검사는
`periodical_text` 가 한다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from rra.domain.models.periodical import Suggestion
from rra.domain.models.periodical_content import (
    DayLine,
    Highlight,
    NoteBlock,
    ProjectProposal,
    Sentence,
    Stage,
    StageCase,
)
from rra.domain.rules import periodical_answers as answers
from rra.domain.rules.periodical_answers import Items


def _only(s: Sentence, own: Items) -> Sentence:
    """그 핵심의 바탕 소식이 아닌 출처를 뺀다 — 하나도 남지 않으면 검사가 그 글을 버린다."""
    return s.model_copy(update={"sources": [i for i in s.sources if i in own]})


def highlights(value: Any, chosen: Sequence[Suggestion], items: Items) -> dict[str, Highlight]:
    """고른 핵심의 id → 한 줄. 그 핵심의 바탕 소식만 가리킬 수 있다."""
    known = {s.id: {i: items[i] for i in s.items if i in items} for s in chosen}
    out: dict[str, Highlight] = {}
    for row in answers.rows(value):
        pick = answers.text(row.get("pick"), 10)
        if pick in known and pick not in out and (got := answers.highlights([row], known[pick])):
            row, own = got[0], known[pick]
            title, body = _only(row.title, own), [_only(s, own) for s in row.body]
            out[pick] = row.model_copy(update={"id": pick, "title": title, "body": body})
    return out


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(answers.text(value, 10))
    except ValueError:
        return None


def flow_lines(value: Any, weeks: Mapping[str, tuple[date, Items]]) -> dict[date, list[DayLine]]:
    """주의 월요일 → 줄들. `weeks` 는 주의 표식("w1") → (월요일, 그 주의 소식). 다른 주의 소식을
    적은 줄은 읽지 않는다."""
    out: dict[date, list[DayLine]] = {start: [] for start, _ in weeks.values()}
    for row in answers.rows(value):
        start, own = weeks.get(answers.text(row.get("week"), 10), (None, {}))
        if start is None:
            continue
        seen = {i for line in out[start] for i in line.text.sources}
        for line in answers.rows(row.get("lines")):
            item = next(iter(answers.ids(line.get("item"))), "")
            said = answers.text(line.get("text"))
            if item in own and item not in seen and said:
                seen.add(item)
                text = Sentence(text=said, sources=[item])
                day = _day(line.get("day"))
                out[start].append(
                    DayLine(text=text, strong=line.get("strong") is True, day=day,
                            happened=day is not None)
                )  # fmt: skip
    return out


def stages(value: Any) -> list[Stage]:
    out = []
    for row in answers.rows(value)[:8]:
        cases = [
            StageCase(name=answers.text(c.get("name"), 100), text=answers.sentence(c))
            for c in answers.rows(row.get("cases"))
        ]
        cases = [c for c in cases if c.text.text][:6]
        name = answers.text(row.get("name"), 100)
        if name and cases:
            note = answers.text(row.get("note"), 200)
            out.append(Stage(id=f"s{len(out) + 1}", name=name, note=note, cases=cases))
    return out


def note(value: Any, name: str) -> NoteBlock:
    row = value if isinstance(value, dict) else {}
    return NoteBlock(
        id=name,
        title=answers.sentence(row.get("title")),
        body=answers.sentences(row.get("body")),
        limit=row.get("limit") is True,
    )


def notes(value: Any) -> list[NoteBlock]:
    found = [note(row, f"b{n}") for n, row in enumerate(answers.rows(value)[:6], 1)]
    return [n for n in found if n.title.text and n.body]


def proposals(value: Any) -> list[ProjectProposal]:
    out = []
    for row in answers.rows(value)[:10]:
        p = ProjectProposal(
            id=f"p{len(out) + 1}",
            title=answers.text(row.get("title"), 200),
            basis=answers.sentences(row.get("basis"), 5),
            work=answers.text(row.get("work"), 600),
            use=answers.text(row.get("use"), 600),
        )
        if p.title and p.basis and p.work and p.use:
            out.append(p)
    return out


_TOLD_TWICE = re.compile(r"\s?(?:예정|계획)\s(?:발표|공개)$")
_TELLS = re.compile(r"(?:발표|공개|개최|고시|공고|시행|개통|착공|준공|출범|배포|실시)$")


def plainly_told(line: DayLine) -> DayLine:
    """ "성과 공개 예정 발표" 처럼 겹친 말은 "성과 공개 예고" 로."""
    text = line.text.text.rstrip(" .")
    m = _TOLD_TWICE.search(text)
    if m is None or not _TELLS.search(text[: m.start()]):
        return line
    return line.model_copy(
        update={"text": line.text.model_copy(update={"text": f"{text[: m.start()]} 예고"})}
    )
