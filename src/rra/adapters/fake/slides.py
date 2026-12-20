"""가짜 발표자료 AI (ADR 0105, RRA_FAKE_LLM=1) — 외부 호출 없이 프롬프트의 슬라이드·근거 구획을 읽어
정해진 꼴의 JSON 을 돌려준다. `parts.ask("slides", fake_llm=FakeSlidesLLM())` 로만 쓴다(공용
`adapters/fake/__init__` 에 내보내지 않는다).

- 슬라이드마다 첫 근거 글의 앞 여덟 낱말을 글머리 하나로(근거 글 그대로라 검증을 지난다).
- 검증이 버리는 글머리를 일부러 섞는다 — 근거에 없는 수치("37% 향상"), 그 슬라이드 밖 근거 표식.
  화면의 "AI 글머리 n개를 뺐습니다" 를 가짜 모드에서도 보이게.
- 근거 글에 "AI 실패 시험" 이 있으면 JSON 이 아닌 답 — 문서 글 그대로 채우는 길을 본다.
"""

from __future__ import annotations

import json
import re

_SLIDE = re.compile(r'<slide key="([^"]+)" title="[^"]*">\n(.*?)\n</slide>', re.DOTALL)
_ITEM = re.compile(r'<item ref="([^"]+)"[^>]*>\n([^\n]*)')
FAIL_MARK = "AI 실패 시험"


class FakeSlidesLLM:
    """LLMPort 꼴 — `complete(prompt, *, system, max_tokens, json_mode) -> str`."""

    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False) -> str:
        self.calls += 1
        text = prompt or ""
        if FAIL_MARK in text:
            return "응답을 만들지 못했습니다"
        slides = []
        for key, body in _SLIDE.findall(text):
            items = _ITEM.findall(body)
            if not items:
                continue
            ref, first = items[0]
            words = first.split()[:8]
            slides.append(
                {
                    "key": key,
                    "bullets": [
                        {"text": " ".join(words), "basis": [ref]},
                        # 검증이 버린다 — 근거에 없는 수치
                        {"text": f"{' '.join(words[:2])} 정확도 37% 향상", "basis": [ref]},
                        # 검증이 버린다 — 그 슬라이드 밖 근거 표식
                        {"text": " ".join(words[:3]), "basis": ["elsewhere-9"]},
                    ],
                }
            )
        return json.dumps({"slides": slides}, ensure_ascii=False)
