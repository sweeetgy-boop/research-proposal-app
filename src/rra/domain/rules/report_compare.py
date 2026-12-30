"""쓴 문장을 원문과 견주는 AI 의 물음과 답 (ADR 0137) — 순수 함수.

규칙(`report_checks`)은 수·부정·견줌처럼 글자로 견줄 수 있는 것만 본다. 뜻을 읽어야 아는 것(일부를
전체로, 말의 방향을 뒤집기, 원문에 없는 대상)은 AI 에 한 번 묻는다. 이 답은 **표시를 더하기만
한다** — 규칙이 붙인 표시나 버린 문장을 되돌리지 못한다. 원문에서 그대로 따온 구절이 그 문장의
근거 글에 없으면 그 답은 버린다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rra.domain.models.final_report_settings import CompareSettings
from rra.domain.rules import trust
from rra.domain.rules.invented_claims import squash
from rra.domain.rules.report_checks import Doubt

# 갈래 → 화면 문구. 지시문(`final_report_compare.md`)의 갈래와 같다
KINDS: dict[str, str] = {
    "part": "일부의 일인지 전체의 일인지 원문과 다를 수 있습니다.",
    "pair": "수와 그 대상의 짝이 원문과 다를 수 있습니다.",
    "converse": "말의 방향이 원문과 거꾸로일 수 있습니다.",
    "new": "원문에 없는 대상이나 내용일 수 있습니다.",
    "bound": "수에 붙은 조건(이상·이하 등)이 원문과 다를 수 있습니다.",
    "negation": "부정하는 말이 원문과 다를 수 있습니다.",
    "unit": "단위가 원문과 다를 수 있습니다.",
    "refer": "“이러한”·“이는” 같은 말이 원문과 다른 것을 가리킬 수 있습니다.",
    "force": "해야 하는 것·권하는 것·해도 되는 것의 세기가 원문과 다를 수 있습니다.",
}
MIN_QUOTE = 4  # 따온 구절의 글자 수(빈칸 빼고) — "점검" 같은 낱말 하나로는 견줄 수 없다


@dataclass(frozen=True)
class Item:
    """견줄 문장 하나와 그 근거 — (조각의 key, 글)."""

    sentence: str
    evidence: tuple[tuple[str, str], ...]
    before: str = ""  # 앞 문장을 받는 말로 시작하면 그 앞 문장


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


def prompt(items: Sequence[Item]) -> str:
    codes: dict[str, str] = {}
    sources, sentences = [], []
    for n, item in enumerate(items, 1):
        for key, text in item.evidence:
            if key not in codes:
                codes[key] = f"e{len(codes) + 1}"
                sources.append(f'<e id="{codes[key]}">{_safe(text)}</e>')
        refs = " ".join(codes[k] for k, _ in item.evidence)
        before = f"<b>{_safe(item.before)}</b> " if item.before else ""
        sentences.append(f'<s id="s{n}" refs="{refs}">{before}{_safe(item.sentence)}</s>')
    return "[원문]\n" + "\n".join(sources) + "\n\n[견줄 문장]\n" + "\n".join(sentences)


def read(data: Any, items: Sequence[Item]) -> dict[int, list[Doubt]] | None:
    """문장의 차례 → 더할 표시. 답의 꼴이 아니면 None."""
    if not isinstance(data, Mapping) or not isinstance(data.get("found"), list):
        return None
    out: dict[int, list[Doubt]] = {}
    index = {f"s{n}": n - 1 for n in range(1, len(items) + 1)}
    for row in data["found"]:
        if not isinstance(row, Mapping):
            continue
        sid, kind, quote = row.get("s"), row.get("kind"), row.get("quote")
        if not all(isinstance(x, str) for x in (sid, kind, quote)):
            continue
        if sid not in index or kind not in KINDS:
            continue
        item, want = items[index[sid]], squash(quote)
        if len(want) < MIN_QUOTE or not any(want in squash(_safe(t)) for _, t in item.evidence):
            continue
        found = out.setdefault(index[sid], [])
        if all(d.code != f"ai_{kind}" for d in found):
            found.append(Doubt(f"ai_{kind}", "", quote, KINDS[kind]))
    return out
