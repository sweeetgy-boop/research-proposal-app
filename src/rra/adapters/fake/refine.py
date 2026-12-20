"""가짜 모드(RRA_FAKE_LLM)의 문서 다듬기 AI — 결정적 답 (ADR 0099).

프롬프트의 `<item key="…">` 구획 안 `<s n="…">문장</s>` 을 읽어 끝맺음만 개조식으로 바꾼 문장을
돌려준다. 첫 항목에는 원문에 없는 수치를 넣은 문장을 하나 더 붙인다 — 앱의 검증이 그 문장을 버리는
것을 화면·e2e 에서 보이려는 것이다. `adapters/fake/__init__` 에 내보내지 않는다 — 조립 확장
(`compose_ext/refine.py`)이 직접 import 한다.
"""

from __future__ import annotations

import json
import re

from rra.domain.rules.style import unify_ending

_ITEM = re.compile(r'<item key="([a-z_]+)" name="[^"]*">(.*?)</item>', re.S)
_SENTENCE = re.compile(r'<s n="\d+">(.*?)</s>', re.S)
INVENTED = "도입하면 점검 시간이 50% 줄어들 것으로 기대됨."


class FakeRefineLLM:
    """LLMPort — `complete(prompt, system=…, max_tokens=…, json_mode=…)`."""

    def __init__(self) -> None:
        self.calls = 0

    async def complete(
        self,
        prompt: str,
        *,
        system: str = "",
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> str:
        self.calls += 1
        return json.dumps(answer(prompt), ensure_ascii=False)


def answer(prompt: str) -> dict:
    items = []
    for n, (key, body) in enumerate(_ITEM.findall(prompt)):
        sentences = [unify_ending(s.strip()) for s in _SENTENCE.findall(body) if s.strip()]
        if n == 0:
            sentences.append(INVENTED)  # 원문에 없는 수치 — 앱이 버려야 한다
        items.append({"key": key, "sentences": sentences})
    return {"items": items}
