"""가짜 예상 성과 AI (ADR 0097, RRA_FAKE_LLM=1) — 외부 호출 없이 프롬프트의 과제 글·기존 건
구획을 읽어 정해진 꼴의 JSON 을 돌려준다. `parts.ask("outcomes", fake_llm=FakeOutcomesLLM())`
로만 쓴다(공용
`adapters/fake/__init__` 에 내보내지 않는다).

- 과제명 앞 세 낱말(핵심어)로 특허 후보 2개("… 장치"·"… 방법")와 논문 후보 2개("… 적용 연구"·
  "… 성능 분석"). 첫 후보는 그 갈래의 첫 기존 건을 비슷한 건으로 가리키고 차이점을 적는다.
- 검증이 버리는 후보를 일부러 섞는다 — 지어낸 수치가 든 제목, 기존 건과 같은 제목(같은 내용),
  검색 집합 밖 표식. 화면의 "뺀 후보 n개" 를 가짜 모드에서도 보이게.
- 과제 글에 "AI 실패 시험" 이 있으면 JSON 이 아닌 답 — AI 실패 화면(후보 없음 + 사유)을 본다.
"""

from __future__ import annotations

import json
import re

_ITEM = re.compile(r'<item key="([^"]+)" title="[^"]*">\n([^\n]*)')
_DOC = re.compile(r'<doc id="(D\d+)" branch="(patent|paper)"[^>]*>\n제목: ([^\n]*)')
FAIL_MARK = "AI 실패 시험"
TITLE_KEYS = ("title", "project_title", "title_hint")
_TAIL = re.compile(r"\s*(?:연구|개발|기술)$")


def _core(items: list[tuple[str, str]]) -> tuple[str, str]:
    """(핵심어, 그 글이 나온 항목 key) — 과제명 칸, 없으면 첫 항목."""
    key, text = next(((k, t) for k, t in items if k in TITLE_KEYS), items[0])
    words = re.findall(r"[0-9A-Za-z가-힣]+", text)
    core = _TAIL.sub("", " ".join(words[:3])).strip() or text[:20]
    return core, key


class FakeOutcomesLLM:
    """LLMPort 꼴 — `complete(prompt, *, system, max_tokens, json_mode) -> str`."""

    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False) -> str:
        self.calls += 1
        text = prompt or ""
        if FAIL_MARK in text:
            return "응답을 만들지 못했습니다"
        items = _ITEM.findall(text)
        if not items:
            return json.dumps({"patent": [], "paper": []})
        core, key = _core(items)
        keys = [key, *[k for k, _ in items if k != key][:1]]
        docs: dict[str, list[tuple[str, str]]] = {"patent": [], "paper": []}
        for marker, branch, title in _DOC.findall(text):
            docs[branch].append((marker, title.strip()))

        def first(branch: str) -> list[str]:
            return [docs[branch][0][0]] if docs[branch] else []

        def diff(branch: str) -> str:
            return f"기존 건과 달리 이 안은 {core}에 맞춘 구성을 다룬다." if docs[branch] else ""

        patent = [
            {
                "title": f"{core} 장치",
                "basis": keys,
                "similar": first("patent"),
                "difference": diff("patent"),
            },
            {"title": f"{core} 방법", "basis": keys[:1], "similar": [], "difference": ""},
            # 검증이 버린다 — 과제 글에 없는 수치
            {"title": f"{core} 37% 개선 시스템", "basis": keys[:1], "similar": []},
        ]
        paper = [
            {
                "title": f"{core} 적용 연구",
                "basis": keys,
                "similar": first("paper"),
                "difference": diff("paper"),
            },
            {"title": f"{core} 성능 분석", "basis": keys[:1], "similar": [], "difference": ""},
            # 검증이 버린다 — 검색 집합 밖 표식
            {
                "title": f"{core} 사례 연구",
                "basis": keys[:1],
                "similar": ["D99"],
                "difference": "검색하지 않은 자료와 견준다.",
            },
        ]
        if docs["paper"]:  # 검증이 버린다 — 기존 건과 같은 제목(같은 내용)
            paper.append(
                {"title": docs["paper"][0][1], "basis": keys[:1], "similar": [], "difference": ""}
            )
        return json.dumps({"patent": patent, "paper": paper}, ensure_ascii=False)
