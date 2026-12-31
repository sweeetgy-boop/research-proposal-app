"""AI 가 마지막으로 쓴 글을 자리마다 남기고, 지금 글과 견준다 (ADR 0153). 순수 함수.

AI 의 일이 끝날 때마다 그 일이 **바꾼 자리만** 적는다. 그래서 사람이 고친 자리는 AI 가 다른 자리를
쓴 뒤에도 AI 의 원래 글이 남는다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from rra.domain.models.periodical import Cover
from rra.domain.models.periodical_content import BigFigure, Content, Sentence
from rra.domain.models.periodical_diagram import Diagram
from rra.domain.models.periodical_records import AiText, StepRun, Trail
from rra.domain.rules.periodical_text import Pass, diagram_texts, through

MOST_STEPS = 500
Lines = dict[str, list[str]]


def lines_of(content: Content | None, cover: Cover) -> Lines:
    """자리마다 찍히는 글과 큰 수, 차례대로."""
    out: Lines = {}

    def keep(slot: str, *found: str) -> None:
        if texts := [t for t in found if t]:
            out.setdefault(slot, []).extend(texts)

    def sentences(slot: str, found: list[Sentence]) -> list[Sentence]:
        keep(slot, *(s.text for s in found))
        return found

    def figure(slot: str, fig: BigFigure, _near: str) -> BigFigure:
        keep(slot, fig.measure.text or fig.word)
        return fig

    def diagram(slot: str, d: Diagram | None) -> Diagram | None:
        if d is not None:
            keep(slot, *diagram_texts(d))
        return d

    def free(slot: str, text: str, _sources: list[str]) -> str:
        keep(slot, text)
        return text

    keep("cover.title", cover.title)
    keep("cover.subtitle", cover.subtitle)
    if content is not None:
        through(content, Pass(sentences, figure, diagram, free, lambda _slot, p: p))
    return out


def after_step(trail: Trail, before: Lines, now: Lines, step: str, at: str) -> Trail:
    """AI 의 일 하나가 바꾼 자리를 적는다. 없어진 자리는 그 일이 없앤 것이다."""
    texts = {s: t for s, t in trail.texts.items() if s not in before or s in now}
    for slot, lines in now.items():
        if before.get(slot) != lines:
            texts[slot] = AiText(lines=lines[:200], step=step, at=at)
    return trail.model_copy(update={"texts": texts})


def with_run(trail: Trail, run: StepRun) -> Trail:
    return trail.model_copy(update={"steps": [*trail.steps, run][-MOST_STEPS:]})


def seconds_between(start: str, end: str) -> float:
    try:
        gone = datetime.fromisoformat(end) - datetime.fromisoformat(start)
    except (ValueError, TypeError):
        return 0
    return max(0.0, gone.total_seconds())


@dataclass(frozen=True)
class HandEdit:
    slot: str
    how: Literal["changed", "added", "removed"]
    ai: tuple[str, ...]
    written: tuple[str, ...]  # 지금 글


def hand_edits(trail: Trail, now: Lines, chosen: Sequence[str] = ()) -> list[HandEdit]:
    """AI 의 마지막 글과 지금 글이 다른 자리. `chosen` 은 AI 의 후보에서 고르기만 한 글(표지 제목) —
    고친 것이 아니다. AI 의 글이 하나도 남아 있지 않은 호(기록 전에 만든 것)는 견줄 수 없다."""
    out = []
    for slot in dict.fromkeys((*trail.texts, *now)):
        ai = tuple(trail.texts[slot].lines) if slot in trail.texts else ()
        have = tuple(now.get(slot, ()))
        if ai == have or (have and set(have) <= set(chosen)):
            continue
        how = "changed" if ai and have else "added" if have else "removed"
        out.append(HandEdit(slot, how, ai, have))
    return out
