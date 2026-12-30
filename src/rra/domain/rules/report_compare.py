"""쓴 문장을 원문과 견주는 AI 의 물음과 답 (ADR 0137) — 순수 함수.

규칙(`report_checks`)은 수·부정·견줌처럼 글자로 견줄 수 있는 것만 본다. 뜻을 읽어야 아는 것(일부를
전체로, 말의 방향을 뒤집기, 두 자료를 하나로 잇기)은 AI 에 한 번 묻는다. 문장마다 답을 받는다 —
틀린 문장이 드물면 목록만 달라고 했을 때 훑고 지나간다. 이 답은 규칙이 **확실하다고 한 표시**와 버린
문장을 되돌리지 못한다. 의심일 뿐인 것은 AI 가 같다고 하면 보이지 않는다.
원문에서 따왔다는 구절이 그 문장의 근거 글에 없으면 그 구절은 보이지 않는다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rra.domain.models.final_report_settings import CompareSettings
from rra.domain.rules import trust
from rra.domain.rules.invented_claims import squash
from rra.domain.rules.report_checks import Doubt
from rra.domain.rules.source_refs import book_names, sources_of, split_key

# 갈래 → 화면 문구. 지시문(`final_report_compare.md`)의 갈래와 같다
KINDS: dict[str, str] = {
    "part": "일부의 일인지 전체의 일인지 원문과 다를 수 있습니다.",
    "pair": "수와 그 대상의 짝이 원문과 다를 수 있습니다.",
    "converse": "말의 방향이 원문과 거꾸로일 수 있습니다.",
    "mixed": "서로 다른 자료의 대상·조사·방법·값을 하나로 이었을 수 있습니다.",
    "new": "원문에 없는 대상이나 내용일 수 있습니다.",
    "bound": "수에 붙은 조건(이상·이하 등)이 원문과 다를 수 있습니다.",
    "negation": "부정하는 말이 원문과 다를 수 있습니다.",
    "unit": "단위가 원문과 다를 수 있습니다.",
    "cause": "원문은 함께 나타났다고만 했는데 원인이라고 적었을 수 있습니다.",
    "refer": "“이러한”·“이는” 같은 말이 원문과 다른 것을 가리킬 수 있습니다.",
    "force": "해야 하는 것·권하는 것·계획한 것·실제로 한 것이 원문과 다를 수 있습니다.",
    "advice": "원문에는 없는 제안입니다.",
}
# 규칙이 의심한 갈래(`report_checks.UNSURE`) → 꼭 따져 볼 갈래
LOOK_FOR: dict[str, str] = {
    "pair": "pair", "reversed": "converse", "compare": "converse", "result": "new", "far": "new",
    "scope": "part", "rule": "force", "tense": "force", "plan": "force",
    "mixed": "mixed", "orphan": "refer",
    "negation": "negation", "bound": "bound", "cause": "cause",
    "cycle": "unit", "count": "new",
}  # fmt: skip
MIN_QUOTE = 4  # 따온 구절의 글자 수(빈칸 빼고) — "점검" 같은 낱말 하나로는 견줄 수 없다


@dataclass(frozen=True)
class Item:
    """견줄 문장 하나와 그 근거 — (조각의 key, 글)."""

    sentence: str
    evidence: tuple[tuple[str, str], ...]
    before: str = ""  # 바로 앞에 놓인 문장
    look: tuple[str, ...] = ()  # 규칙이 의심한 갈래 (`report_checks` 의 code)


def batches(items: Sequence[Item], cfg: CompareSettings) -> list[list[int]]:
    """한 번에 물을 문장의 차례들. 같은 근거는 한 번만 보내므로 한 번만 센다."""
    out: list[list[int]] = []
    seen: set[str] = set()
    size = 0
    for n, item in enumerate(items):
        fresh = {k: len(t) for k, t in item.evidence if k not in seen}
        said = len(item.before) + len(item.sentence)
        more = said + sum(fresh.values())
        if not out or size + more > cfg.batch_chars or len(out[-1]) >= cfg.batch_sentences:
            out.append([])
            seen, size = set(), 0
            more = said + sum(len(t) for _, t in item.evidence)
        out[-1].append(n)
        seen |= {k for k, _ in item.evidence}
        size += more
    return out


def _safe(text: str) -> str:
    return trust.escape_untrusted(text).replace("<", "‹")


def prompt(items: Sequence[Item], look_for: Mapping[str, str] = LOOK_FOR) -> str:
    """look_for 는 규칙의 갈래 → 따져 볼 갈래. 편집 화면은 제 표를 준다(`edit_compare`)."""
    codes: dict[str, str] = {}
    books = book_names(split_key(k)[0] for i in items for k, _ in i.evidence)
    sources, sentences = [], []
    for n, item in enumerate(items, 1):
        for key, text in item.evidence:
            if key not in codes:
                codes[key] = f"e{len(codes) + 1}"
                book = books[split_key(key)[0]]
                sources.append(f'<e id="{codes[key]}" from="{book}">{_safe(text)}</e>')
        refs = " ".join(codes[k] for k, _ in item.evidence)
        several = len({s for k, _ in item.evidence for s in sources_of(split_key(k)[0])}) > 1
        look = [look_for[c] for c in item.look if c in look_for] + (["mixed"] if several else [])
        hint = f' look="{" ".join(dict.fromkeys(look))}"' if look else ""
        before = f"<b>{_safe(item.before)}</b> " if item.before else ""
        sentences.append(f'<s id="s{n}" refs="{refs}"{hint}>{before}{_safe(item.sentence)}</s>')
    return "[원문]\n" + "\n".join(sources) + "\n\n[견줄 문장]\n" + "\n".join(sentences)


def read(
    data: Any, items: Sequence[Item], kinds: Mapping[str, str] = KINDS, own: bool = False
) -> dict[int, list[Doubt]] | None:
    """문장의 차례 → 더할 표시(뜻이 같다고 했으면 빈 목록). 답하지 않았거나 알아볼 수 없게 답한
    문장은 넣지 않는다 — 견주지 못한 것이다. 답의 꼴이 아니면 None.
    own: 답의 `mine`(고친 문장에서 따온 구절)도 읽는다 — 그 문장에 있는 글일 때만."""
    if not isinstance(data, Mapping) or not isinstance(data.get("answers"), list):
        return None
    out: dict[int, list[Doubt]] = {}
    index = {f"s{n}": n - 1 for n in range(1, len(items) + 1)}
    for row in data["answers"]:
        if not isinstance(row, Mapping) or not isinstance(row.get("found"), list):
            continue
        sid = row.get("s")
        if not isinstance(sid, str) or sid not in index:
            continue
        found = [
            d
            for x in row["found"]
            if (d := _difference(x, items[index[sid]], kinds, own)) is not None
        ]
        if found or not row["found"]:
            have = out.setdefault(index[sid], [])
            have += [d for d in found if d.code not in {h.code for h in have}]
    return out if out or not items else None


def _difference(row: Any, item: Item, kinds: Mapping[str, str], own: bool) -> Doubt | None:
    if not isinstance(row, Mapping):
        return None
    kind, quote = row.get("kind"), row.get("quote")
    if not isinstance(kind, str) or not isinstance(quote, str) or kind not in kinds:
        return None
    want = squash(quote)
    if not want:
        return None
    real = len(want) >= MIN_QUOTE and any(want in squash(_safe(t)) for _, t in item.evidence)
    mine = row.get("mine") if own else None
    here = isinstance(mine, str) and mine.strip() and squash(mine) in squash(_safe(item.sentence))
    return Doubt(f"ai_{kind}", mine if here else "", quote if real else "", kinds[kind])
