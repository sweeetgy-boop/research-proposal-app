"""가짜 모드(RRA_FAKE_LLM)의 고른 문단 고치기 — 결정적 답 (ADR 0134).

끝맺음만 계획 꼴로 바꾸고, 첫 문단에는 원래 글에 없는 수를 넣은 문장을 하나 붙인다 — 앱이 그 문장을
버리는 것을 화면·e2e 에서 보이려는 것이다.
"""

from __future__ import annotations

import json
import re

_PASSAGE = re.compile(r'<doc id="(p\d+)">\n(.*?)\n</doc>', re.S)
_ASKED = re.compile(r'<s id="(s\d+)"[^>]*>(.*?)</s>', re.S)
INVENTED = "점검 시간이 50% 줄어든다."


class FakeEditorLLM:
    """LLMPort — `complete(prompt, system=…, max_tokens=…, json_mode=…)`."""

    def __init__(self) -> None:
        self.calls = 0

    async def complete(
        self,
        prompt: str,
        *,
        system: str = "",  # noqa: ARG002
        max_tokens: int | None = None,  # noqa: ARG002
        json_mode: bool = False,  # noqa: ARG002
    ) -> str:
        self.calls += 1
        if _ASKED.search(prompt):
            return json.dumps(compared(prompt), ensure_ascii=False)
        return json.dumps(answer(prompt), ensure_ascii=False)


def compared(prompt: str) -> dict:
    """견주기의 답 — 원래 글에 없던 "정리함" 은 새 내용, "할 계획임" 은 결만 다른 말이라고 한다."""
    rows = []
    for sid, text in _ASKED.findall(prompt):
        found = [{"kind": "new", "mine": "정리함", "quote": ""}] if "정리함" in text else []
        if "할 계획임" in text:
            found.append({"kind": "nuance", "mine": "할 계획임", "quote": "한다"})
        rows.append({"s": sid, "found": found})
    return {"answers": rows}


def answer(prompt: str) -> dict:
    rows = []
    for n, (ref, text) in enumerate(_PASSAGE.findall(prompt)):
        new = re.sub(r"한다\.?$", "할 계획임.", text.strip())
        if new == text.strip():
            new = f"{text.strip().rstrip('.')}(으)로 정리함."
        rows.append({"ref": ref, "texts": [f"{new} {INVENTED}" if n == 0 else new]})
    return {"paragraphs": rows}
