"""가짜 성과 홍보문 (ADR 0106, RRA_FAKE_LLM=1) — 외부 호출 없음. 조립 `rra.compose_ext.promo`
만 쓴다(공용 `adapters/fake/__init__` 에 내보내지 않는다).

- `FakePromoLLM`: 프롬프트의 공시 요약문 구획에서 "…다." 로 끝나는 문장을 골라 고른 갈래의 JSON 을
  돌려준다. 검증이 버리는 문장을 일부러 섞는다 — 지어낸 수치·인용(누구의 말)·요약문에 없는 기관·
  요약문에 없는 성과·사람 이름. 화면의 "요약문에서 확인되지 않아 뺀 문장·칸 n개" 를 가짜 모드에서도
  보이게. 요약문 제목에 "AI 실패 시험" 이 있으면 JSON 이 아닌 답.
- `FakePromoRepository`: 가짜 모드 저장소에 지어낸 공시 요약문 넷을 **이 기능에만** 겹쳐 보인다
  (공용 가짜 저장소에 넣지 않는다 — 다른 화면의 건수가 흔들리지 않게). 고를 수 있는 것 하나와
  고를 수 없는 것 셋(일반 요약문 internal·진행 중·만료).
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

from rra.domain.models import Chunk, Document

FAIL_MARK = "AI 실패 시험"
_BLOCK = re.compile(r'<doc basis="summary">\n(.*?)\n</doc>', re.S)
_KINDS = re.compile(r"\[만들 글\]\n([^\n]*)")
_SENTENCE = re.compile(r"[^.\n■]*?다\.")
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)


class FakePromoLLM:
    """LLMPort 꼴 — `complete(prompt, *, system, max_tokens, json_mode) -> str`."""

    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False) -> str:
        self.calls += 1
        block = _BLOCK.search(prompt or "")
        text = block.group(1) if block else ""
        title = next((line.strip() for line in text.splitlines() if line.strip()), "과제")
        if FAIL_MARK in title:
            return "응답을 만들지 못했습니다"
        kinds = _KINDS.search(prompt or "")
        wanted = kinds.group(1) if kinds else ""
        said = [s.strip() for s in _SENTENCE.findall(text) if len(s.strip()) > 8][:4]
        if not said:
            said = [f"{title} 연구를 소개한다."]
        out: dict[str, Any] = {}
        if "보도자료" in wanted:
            out["press"] = {
                "title": f"{title} 결과 소개",
                "subtitle": said[0],
                "body": [
                    *said,
                    "이 기술로 정확도가 99% 수준까지 높아졌다.",  # 지어낸 수치
                    '홍길동 연구책임자는 "현장 적용을 넓히겠다"고 말했다.',  # 인용·이름
                    "가상철도기술원과 함께 개발한 결과다.",  # 요약문에 없는 기관
                ],
            }
        if "사내 소식" in wanted:
            out["news"] = {
                "title": f"{title} 마무리",
                "body": [*said[:2], "이번 연구로 특허 출원을 마쳤다."],  # 요약문에 없는 성과
            }
        if "영상 대본" in wanted:
            scenes = [
                {"scene": "현장 전경", "caption": title, "narration": said[0]},
                *(
                    {"scene": "연구 장면", "caption": "연구 내용", "narration": s}
                    for s in said[1:3]
                ),
                {
                    "scene": "마무리",
                    "caption": "세 배 빨라진 점검",
                    "narration": "점검이 세 배 빨라졌다.",
                },
            ]
            out["video"] = {"scenes": scenes}
        return json.dumps(out, ensure_ascii=False)


# ── 지어낸 공시 요약문 (가짜 모드만) ───────────────────────
def _summary(
    doc_id: str,
    title: str,
    body: str,
    *,
    visibility: str = "public",
    disclosed: bool = True,
    period: tuple[date, date] | None = (date(2023, 1, 1), date(2024, 6, 30)),
    valid_until: date | None = None,
) -> Document:
    return Document(
        doc_id=doc_id,
        source="alio",
        doc_type="internal_report",
        title=title,
        body=body,
        orgs=["korail"],
        department="기술연구처",
        project_period=period,
        text_basis="summary",
        visibility=visibility,  # type: ignore[arg-type]
        valid_until=valid_until,
        raw={"origin": "own_docs", "disclosed": disclosed, "pi": "기술연구처"},
    )


FAKE_SUMMARIES: tuple[Document, ...] = (
    _summary(
        "alio:promo-fake-1",
        "선로 배수 상태 영상 판독 연구 (가짜)",
        "[공개 요약] 기본과제 · 연구책임자 홍길동 · 연구기간 2023.01~2024.06 · 부서 기술연구처\n"
        "■ 연구목표\n선로 배수로 막힘을 영상으로 자동 판독하는 방법을 개발하였다.\n"
        "■ 연구내용\n점검 차량에서 찍은 영상으로 배수로 상태를 세 단계로 나누었다. "
        "시험 구간 12곳에서 판독 결과를 사람의 점검 결과와 견주었다.\n"
        "■ 기대효과\n배수 불량 구간을 빨리 찾아 노반 침하를 줄이는 데 쓸 수 있다.",
    ),
    _summary(
        "alio:promo-fake-2",
        "선로 배수 일반 요약 (가짜)",
        "■ 연구목표\n선로 배수 일반 요약문이다.",
        visibility="internal",
        disclosed=False,
    ),
    _summary(
        "alio:promo-fake-3",
        "선로 배수 진행 중 과제 (가짜)",
        "■ 연구목표\n선로 배수를 살피는 진행 중 과제다.",
        period=(date(2026, 1, 1), date(2099, 12, 31)),
    ),
    _summary(
        "alio:promo-fake-4",
        "선로 배수 만료 자료 (가짜)",
        "■ 연구목표\n선로 배수 만료 자료다.",
        valid_until=date(2020, 1, 1),
    ),
)


def _chunk(doc: Document) -> Chunk:
    return Chunk(
        chunk_id=f"{doc.doc_id}#0",
        doc_id=doc.doc_id,
        ordinal=0,
        text=f"{doc.title}\n{doc.body or ''}",
        basis="summary",
        visibility=doc.visibility,
    )


class FakePromoRepository:
    """저장소 포트를 감싸 지어낸 공시 요약문을 겹쳐 보인다. `public_only` 면 internal 을 뺀다
    (감싼 저장소가 공용 계정 범위일 때). 검색은 낱말이 하나라도 겹치는 것만, 만료는 검색에서 뺀다
    (SQLite 저장소와 같은 규칙) — 문서 조회는 만료도 돌려준다."""

    def __init__(self, inner: Any, *, public_only: bool = False, today=date.today):
        self._inner = inner
        self._today = today
        self._docs = {
            d.doc_id: d for d in FAKE_SUMMARIES if not (public_only and d.visibility == "internal")
        }

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    async def hybrid_search(self, queries, *, k=20, orgs=None, sources=None):
        found = list(await self._inner.hybrid_search(queries, k=k, orgs=orgs, sources=sources))
        words = {w.lower() for q in queries if isinstance(q, str) for w in _TOKEN.findall(q)}
        if sources and "alio" not in sources:
            return found
        extra = [
            _chunk(d)
            for d in self._docs.values()
            if d.is_valid_on(self._today())
            and words & {w.lower() for w in _TOKEN.findall(f"{d.title} {d.body}")}
        ]
        return (extra + found)[: max(0, k)]

    async def get_document(self, doc_id):
        if doc_id in self._docs:
            return self._docs[doc_id]
        return await self._inner.get_document(doc_id)
