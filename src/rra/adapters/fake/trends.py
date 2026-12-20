"""가짜 연구동향보고서 AI (ADR 0100, RRA_FAKE_LLM=1) — 외부 호출 없이 프롬프트의 자료 구획을 읽어
정해진 꼴의 JSON 을 돌려준다. `parts.ask("trends", fake_llm=FakeTrendsLLM())` 로만 쓴다(공용
`adapters/fake/__init__` 에 내보내지 않는다).

- 본문 구획: 자료마다 "「제목」 자료는 …을 다룬다." 한 문장(그 자료를 인용, 구획마다 3개까지).
- 검증이 버리는 문장 셋을 일부러 섞는다 — 지어낸 수치(첫 구획 자료 인용), 출처 없음, 모르는 표식.
  화면의 "근거를 확인하지 못해 뺀 문장 3개" 를 가짜 모드에서도 보이게.
- 요약·시사점: 본문에 인용한 자료를 인용.
- 주제에 "AI 실패 시험" 이 있으면 JSON 이 아닌 답 — AI 실패 화면(자료 목록만 + 사유)을 본다.
"""

from __future__ import annotations

import json
import re

_DOC = re.compile(r'<doc id="(D\d+)" section="([a-z]+)"[^>]*>\n제목: ([^\n]*)', re.S)
_TOPIC = re.compile(r"\[주제\]\n([^\n]*)")
FAIL_MARK = "AI 실패 시험"
ORDER = ("domestic", "foreign", "patents", "own")
PER_SECTION = 3


class FakeTrendsLLM:
    """LLMPort 꼴 — `complete(prompt, *, system, max_tokens, json_mode) -> str`."""

    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False) -> str:
        self.calls += 1
        topic = _TOPIC.search(prompt or "")
        if topic and FAIL_MARK in topic.group(1):
            return "응답을 만들지 못했습니다"
        docs: dict[str, list[tuple[str, str]]] = {k: [] for k in ORDER}
        for marker, section, title in _DOC.findall(prompt or ""):
            if section in docs:
                docs[section].append((marker, title.strip()))
        sections: list[dict] = []
        first: list[str] = []
        for key in ORDER:
            rows = docs[key][:PER_SECTION]
            if not rows:
                continue
            sentences = [
                {"text": f"「{title}」 자료는 이 주제와 관련된 내용을 다룬다.", "sources": [mk]}
                for mk, title in rows
            ]
            if not first:  # 검증이 버리는 문장 셋 — 수치·출처 없음·모르는 표식
                sentences += [
                    {"text": "관련 연구는 최근 5년 동안 37% 늘었다.", "sources": [rows[0][0]]},
                    {"text": "출처를 달지 않은 문장이다.", "sources": []},
                    {"text": "검색 집합 밖의 자료를 인용한 문장이다.", "sources": ["D99"]},
                ]
            first.append(rows[0][0])
            sections.append({"section": key, "sentences": sentences})
        if first:
            sections.append(
                {
                    "section": "summary",
                    "sentences": [
                        {"text": "이 주제의 자료는 여러 갈래에서 확인된다.", "sources": first},
                    ],
                }
            )
            sections.append(
                {
                    "section": "implications",
                    "sentences": [
                        {
                            "text": "찾은 자료를 서로 견주어 범위의 차이를 살펴볼 필요가 있다.",
                            "sources": first[:2],
                        },
                    ],
                }
            )
        return json.dumps({"sections": sections}, ensure_ascii=False)
