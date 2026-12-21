"""가짜 모드(RRA_FAKE_LLM=1) 특허 문서 대역 (ADR 0104) — 네트워크·실제 AI 없음. `__init__` 에
내보내지
않고 `compose_ext/patents.py` 가 가짜 모드에서만 직접 import 한다.

- `FakePatentsLLM`: 프롬프트 첫 줄([선행기술 조사서]·[직무발명 신고서]·[명세서])로 갈라 정해진 꼴의
  JSON 을 낸다. 과제 글(`<item key=…>`)·특허 표식(`<doc id="D1">`)에서 글을 옮겨 쓰고, 검증이 버려야
  하는 문장(지어낸 수치·실험 결과·검색 집합 밖 표식·인용이 틀린 종속항)을 일부러 섞는다. 명세서에는
  부호·용어 점검에 걸리는 곳(같은 부호 다른 이름·설명 없는 부호·쓰이지 않는 부호·청구항 용어)을
  둔다.
- `FakePatentRepository`: 가짜 모드의 저장소에는 특허가 없고 실시간 검색도 꺼져 있다 — 화면에서
  선행 특허 표를 볼 수 있게, 검색 질의의 낱말로 지은 가짜 특허 2건을 검색 결과 앞에 붙인다
  (제목 끝 "(가짜 특허)"). 그 밖의 호출은 원래 저장소에 맡긴다.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

from rra.domain.models import Chunk, Document

_ITEM = re.compile(r'<item key="([a-z_]+)"[^>]*>\n(.*?)\n</item>', re.DOTALL)
_DOC = re.compile(r'<doc id="(D\d+)"[^>]*>\n명칭: ([^\n]*)')
_HANGUL_WORD = re.compile(r"[가-힣]{2,}")


def _items(prompt: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, text in _ITEM.findall(prompt):
        out.setdefault(key, " ".join(text.split()))
    return out


def _first(text: str) -> str:
    """글의 첫 문장(마침표까지) — 없으면 글 전체 앞부분."""
    head = re.split(r"(?<=[.다])\s", text.strip(), maxsplit=1)[0]
    return head[:200].strip()


def _title(items: dict[str, str]) -> str:
    return (
        items.get("title") or items.get("project_title") or items.get("invention_title") or "과제"
    )


class FakePatentsLLM:
    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False) -> str:
        head = prompt.lstrip().split("\n", 1)[0]
        if head.startswith("[선행기술 조사서]"):
            return self._prior_art(prompt)
        if head.startswith("[직무발명 신고서]"):
            return self._disclosure(prompt)
        if head.startswith("[명세서]"):
            return self._spec(prompt)
        return "{}"

    def _prior_art(self, prompt: str) -> str:
        items = _items(prompt)
        title = _title(items)
        summary = [f"조사 대상 기술은 {title}이다."]
        if items.get("method"):
            summary.append(_first(items["method"]))
        summary.append("이 기술은 기존 방식보다 정확도를 37% 높인다.")  # 지어낸 수치 — 버려진다
        comparisons: list[dict[str, Any]] = []
        for marker, name in _DOC.findall(prompt):
            comparisons.append(
                {
                    "patent": marker,
                    "common": f"두 기술 모두 「{name.strip()}」과 같은 대상을 다룬다.",
                    "difference": f"과제는 {title}을(를) 목표로 하는 점이 다르다.",
                }
            )
        comparisons.append(
            {"patent": "D99", "difference": "찾지 않은 특허와의 차이."}
        )  # 검색 집합 밖
        return json.dumps({"summary": summary, "comparisons": comparisons}, ensure_ascii=False)

    def _disclosure(self, prompt: str) -> str:
        items = _items(prompt)
        title = _title(items)
        patents = [n.strip() for _, n in _DOC.findall(prompt)]
        objective = items.get("objective") or items.get("final_goal") or ""
        method = items.get("method") or items.get("differentiation") or ""
        effect = items.get("expected_technology") or items.get("effect_technical") or objective
        out = {
            "invention_title": title,
            "tech_field": [f"본 발명은 {title}에 관한 것이다."],
            "background": [f"「{patents[0]}」 등의 선행 특허가 있다."] if patents else [],
            "problem": [_first(objective)] if objective else [],
            "solution": [_first(method)] if method else [],
            "effects": [
                _first(effect),
                "현장 실험 결과 고장이 절반으로 줄었다.",  # 실험 결과·한글 수사 — 버려진다
            ]
            if effect
            else [],
            "embodiment": [
                *([_first(method)] if method else []),
                "감시 장치는 감지부·제어부·표시부로 이루어진다.",  # 명세서 부호의 설명 이름의 근거
            ],
            "inventors": "가상 발명자",  # 앱이 받지 않는 칸 — 무시된다
        }
        return json.dumps({"items": out}, ensure_ascii=False)

    def _spec(self, prompt: str) -> str:
        items = _items(prompt)
        title = items.get("invention_title") or _title(items)
        effect = items.get("effects") or ""
        sections = {
            "tech_field": [f"본 발명은 {title}에 관한 것이다."],
            "background": [_first(items["background"])] if items.get("background") else [],
            "problem": [_first(items["problem"])] if items.get("problem") else [],
            "solution": [
                "본 발명의 감시 장치(100)는 감지부(110)와 제어부(120)를 포함한다.",
            ],
            "effects": [_first(effect)] if effect else [],
            "drawings": ["도 1은 감시 장치(100)의 구성을 보인 블록도이다."],
            "embodiment": [
                "감지부(110)는 대상의 상태를 감지해 신호를 낸다.",
                # 이름이 부호의 설명과 달라 괄호 숫자가 수치로 남는다 — 버려진다
                "판단부(120)는 감지부(110)의 신호를 받아 이상을 판단한다.",
                # 부호처럼 적은 지어낸 수치 — 부호표 줄도 이 문장도 버려진다
                "제어부(120)는 레일 온도가 임계값(60) 이상이면 경보한다.",
                "시험 결과 오경보가 크게 줄었음을 확인하였다.",  # 실험 결과 — 버려진다
            ],
        }
        signs = [
            {"sign": "100", "name": "감시 장치"},
            {"sign": "110", "name": "감지부"},
            {"sign": "120", "name": "제어부"},
            {"sign": "130", "name": "표시부"},  # 본문에 쓰이지 않는 부호
            {"sign": "60", "name": "임계값"},  # 신고서·과제 글에 없는 이름 — 버려진다
        ]
        claims = [
            {
                "n": 1,
                "kind": "independent",
                "refers": None,
                "text": "대상의 상태를 감지하는 감지부(110); 및 상기 감지부의 신호로 이상을 "
                "판단하는 "
                "제어부(120)를 포함하는 감시 장치.",
            },
            {
                "n": 2,
                "kind": "dependent",
                "refers": 1,
                # 설명·신고서에 없는 구성요소 — 점검의 용어 불일치·근거 경고
                "text": "상기 알림부는 상기 제어부(120)의 판단 결과를 알리는 감시 장치.",
            },
            {"n": 3, "kind": "dependent", "refers": 7, "text": "없는 청구항을 인용한 종속항."},
        ]
        return json.dumps(
            {"sections": sections, "reference_signs": signs, "claims": claims}, ensure_ascii=False
        )


class FakePatentRepository:
    """저장소 대역 — 검색 결과 앞에 가짜 특허 2건(검색 질의 낱말로 지은 제목)을 붙인다."""

    PREFIX = "kipris_kr:10299900000"

    def __init__(self, base: Any):
        self.base = base
        self._docs: dict[str, Document] = {}

    def __getattr__(self, name: str) -> Any:
        return getattr(self.base, name)

    def _fakes(self, query: str) -> list[tuple[Document, Chunk]]:
        words = _HANGUL_WORD.findall(query or "")[:3] or ["궤도", "상태"]
        topic = " ".join(words)
        specs = [
            (
                f"{topic} 감지 장치 (가짜 특허)",
                f"{topic}을(를) 센서로 감지해 이상을 알리는 장치에 관한 것이다.",
            ),
            (
                f"{topic} 판단 방법 (가짜 특허)",
                f"{topic}의 측정 신호로 상태를 판단하는 방법에 관한 것이다.",
            ),
        ]
        out: list[tuple[Document, Chunk]] = []
        for i, (title, abstract) in enumerate(specs, start=1):
            native = f"10299900000{i:02d}"
            doc = Document(
                doc_id=f"kipris_kr:{native}",
                source="kipris_kr",
                doc_type="patent",
                title=title,
                abstract=abstract,
                orgs=["external"],
                pub_date=date(2025, 3, i),
                application_no=native,
                text_basis="abstract",
                raw={"applicants": ["가상기술 주식회사"], "applicant_kind": "organization"},
            )
            chunk = Chunk(
                chunk_id=f"{doc.doc_id}#0",
                doc_id=doc.doc_id,
                ordinal=0,
                text=f"{title} {abstract}",
                basis="abstract",
                similarity=0.9,
            )
            out.append((doc, chunk))
        return out

    async def hybrid_search(self, queries, *, k=20, orgs=None, sources=None):
        found = list(await self.base.hybrid_search(queries, k=k, orgs=orgs, sources=sources))
        if sources and "kipris_kr" not in set(sources):
            return found
        query = next((q for q in queries if isinstance(q, str) and q.strip()), "")
        if not query:
            return found
        fakes = self._fakes(query)
        for doc, _ in fakes:
            self._docs[doc.doc_id] = doc
        return [c for _, c in fakes] + found

    async def get_document(self, doc_id):
        if doc_id in self._docs:
            return self._docs[doc_id]
        return await self.base.get_document(doc_id)

    async def count_by_source(self):
        counts = dict(await self.base.count_by_source())
        counts["kipris_kr"] = counts.get("kipris_kr", 0) + 2
        return counts


class MemoryPatentFilingStore:
    """가짜 모드·시험의 [특허 출원 완료] 표시 저장소(PatentFilingStorePort) — 메모리. 가짜 모드는
    데이터 폴더에 쓰지 않는다(API 를 다시 띄우면 사라진다)."""

    def __init__(self) -> None:
        self._marks: dict[tuple[str, str], Any] = {}

    def get(self, owner: str, project_id: str):
        return self._marks.get((owner, project_id))

    def put(self, owner: str, mark) -> None:
        self._marks[(owner, mark.project_id)] = mark

    def delete(self, owner: str, project_id: str) -> bool:
        return self._marks.pop((owner, project_id), None) is not None
