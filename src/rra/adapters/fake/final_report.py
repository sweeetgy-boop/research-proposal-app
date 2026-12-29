"""가짜 연구보고서 AI 와 한글 파일 (ADR 0137, RRA_FAKE_LLM=1) — 외부 호출 없이.

- 목차: 받은 단위를 제목의 첫 자리(장)끼리 모은다.
- 쓰기: 조각마다 첫 두 문장을 문단으로. 검사가 버리는 문단도 하나 섞는다 — 화면의 "들어가지 못한
  것"을 가짜 모드에서도 보이게.
- 자료 글에 "AI 실패 시험" 이 있으면 JSON 이 아닌 답.
- `FakeReportRenderer` 는 HWPX 가 아니라 번호를 붙인 글을 담은 작은 zip 이다.
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import zipfile

from rra.application.ports.final_report_renderer import RenderedReport

FAIL_MARK = "AI 실패 시험"
INVENTED = "점검 정확도가 987% 향상되었다."
_UNIT = re.compile(r"^(u\d+) \| (부록 · )?(.+?) \| \d+자", re.MULTILINE)
_PASSAGE = re.compile(r'<p id="(p\d+)"(?: point="([^"]+)")?>(.*?)</p>', re.DOTALL)
_SENTENCE = re.compile(r"(?<=[^\d\s][.!?])\s+")


class FakeReportLLM:
    """LLMPort 꼴 — `complete(prompt, *, system, max_tokens, json_mode) -> str`."""

    def __init__(self, delay: float = 0) -> None:
        self.calls, self.delay = 0, delay

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False) -> str:
        self.calls += 1
        await asyncio.sleep(self.delay)
        if FAIL_MARK in prompt:
            return "응답을 만들지 못했습니다"
        if "[자료 목록]" in prompt:
            return json.dumps(self._outline(prompt), ensure_ascii=False)
        return json.dumps({"paragraphs": self._paragraphs(prompt)}, ensure_ascii=False)

    @staticmethod
    def _outline(prompt: str) -> dict:
        names = re.search(r"\[서론의 절\] (.+)", prompt)
        intro = [
            {"title": t, "level": 1, "units": []} for t in (names[1] if names else "").split(" / ")
        ]
        body: dict[str, dict] = {}
        ending: list[str] = []
        appendices = []
        for code, appendix, where in _UNIT.findall(prompt):
            path = where.split(" > ")
            if appendix:
                appendices.append({"title": path[-1], "units": [code]})
            elif path[0] == "서론":
                spot = next((s for s in intro if s["title"][:4] == path[-1][:4]), intro[0])
                spot["units"].append(code)
            elif path[0] == "결론":
                ending.append(code)
            else:
                sections = body.setdefault(path[0], {})
                sections.setdefault(path[-1], []).append(code)
        return {
            "chapters": [
                {"title": "서론", "role": "intro", "sections": intro},
                *(
                    {
                        "title": top,
                        "role": "body",
                        "sections": [
                            {"title": t, "level": 1, "units": u} for t, u in sections.items()
                        ],
                    }
                    for top, sections in body.items()
                ),
                {
                    "title": "결론",
                    "role": "conclusion",
                    "sections": [{"title": "요약 및 결론", "level": 1, "units": ending}],
                },
            ],
            "appendices": appendices,
            "practical": [],
        }

    @staticmethod
    def _paragraphs(prompt: str) -> list[dict]:
        body, _, again = prompt.partition("[다시 쓸 문단")
        found = _PASSAGE.findall(body)
        texts = [(code, point, text) for code, point, text in found]
        if again:  # 다시 써도 지어낸 글 그대로 — "들어가지 못한 것"에 남는다
            count = len(re.findall(r"^\d+\. \"", again, re.MULTILINE))
            return [{"text": INVENTED, "refs": [texts[0][0]]}] * count
        out = []
        for code, point, text in texts:
            if point:
                name = text.strip().splitlines()[0]
                out.append({"text": f"{name}은 {point}과 같다.", "refs": [code]})
            else:
                out.append({"text": " ".join(_SENTENCE.split(text)[:2]), "refs": [code]})
        if texts:  # 검사가 버린다
            out.append({"text": INVENTED, "refs": [texts[0][0]]})
        return out[:12]


class FakeReportRenderer:
    def render(self, report, layout, numbered, images) -> RenderedReport:
        lines = [report.front.title]
        for chapter in report.chapters:
            lines.append(f"{numbered.headings.get(chapter.id, '')} {chapter.title}")
            for section in chapter.sections:
                lines.append(f"{numbered.headings.get(section.id, '')} {section.title}")
                for b in section.blocks:
                    if b.kind == "paragraph":
                        lines.append(numbered.text(b.text))
                    else:
                        lines.append(f"{numbered.captions.get(b.id, '')} {b.title}")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("mimetype", "application/hwp+zip")
            z.writestr("Preview/PrvText.txt", "\n".join(lines))
            for sha in images:
                z.writestr(f"BinData/{sha}", b"")
        return RenderedReport(out.getvalue())
