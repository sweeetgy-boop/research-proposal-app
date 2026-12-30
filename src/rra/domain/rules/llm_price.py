"""AI 호출 한 번의 비용 — 사용량 × 단가 (ADR 0147). 모르면 적게가 아니라 넉넉히 어림한다."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from rra.domain.models.llm_price import Cost, ImagePrice, PriceTable

_MILLION = 1_000_000


def _count(usage: Mapping[str, Any], key: str) -> int | None:
    value = usage.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def text_cost(
    table: PriceTable, model: str, usage: Mapping[str, Any], *, chars: int, max_tokens: int
) -> Cost:
    """OpenAI 꼴의 usage. 받지 못했으면(응답이 끊김) 글자마다 한 토큰, 답은 상한까지로 친다."""
    price = table.models.get(model)
    asked, said = _count(usage, "prompt_tokens"), _count(usage, "completion_tokens")
    if asked is not None and said is not None:
        # 추론 토큰을 completion 에 넣지 않고 total 에만 넣는 응답이 있다
        said = max(said, (_count(usage, "total_tokens") or 0) - asked)
    known = price is not None and asked is not None and said is not None
    price = price or table.unknown
    asked = chars if asked is None else asked
    said = max_tokens if said is None else said
    return Cost((asked * price.input + said * price.output) / _MILLION, not known)


def image_cost(price: ImagePrice, usage: Mapping[str, Any]) -> Cost:
    """generateContent 의 usageMetadata. 답의 토큰은 모두 그림값으로 친다(글이 섞여도 적게 세지
    않게)."""
    asked, drawn = _count(usage, "promptTokenCount"), _count(usage, "candidatesTokenCount")
    if asked is None or not drawn:
        return Cost(price.estimate_usd, True)
    thought = _count(usage, "thoughtsTokenCount") or 0
    total = asked * price.input + drawn * price.image + thought * price.text
    return Cost(total / _MILLION)
