"""고친 문장의 판정을 한 글로 (ADR 0145) — 버릴 까닭, 아니면 견주는 AI 가 지울 수 없는 표시.

의심은 여기에 나오지 않는다: AI 가 뜻이 같다고 하면 사라지므로 규칙이 붙잡았다고 말할 수 없다.
"""

from __future__ import annotations

from rra.domain.rules import edit_marks as marks


def verdict(before: str, sentence: str, cell_texts=(), instruction: str = "", **kw) -> str | None:
    source = marks.Source(id="x", text=marks.calm(before), **kw)
    args = (sentence, source, cell_texts, instruction)
    if reason := marks.judge(*args):
        return reason
    return next((m.code for m in marks.marks(*args) if m.sure), None)


def doubts(before: str, sentence: str, cell_texts=(), instruction: str = "") -> set[str]:
    source = marks.Source(id="x", text=marks.calm(before))
    each = marks.marks(sentence, source, cell_texts, instruction)
    words, by_sentence = marks.word_marks([sentence], source, cell_texts, instruction)
    whole = marks.whole_marks(sentence, source, cell_texts, instruction)
    return {m.code for m in [*each, *words, *by_sentence[0], *whole] if not m.sure}
