"""가짜 연구과제 홍보문 (ADR 0106, 덧붙임 — 단계, RRA_FAKE_LLM=1) — 외부 호출 없음. 조립
`rra.compose_ext.promo` 만 쓴다(공용 `adapters/fake/__init__` 에 내보내지 않는다).

- `FakePromoLLM`: 프롬프트의 자료 구획에서 글을 골라 고른 갈래의 JSON 을 돌려준다. 검증이 버리는
문장을
  일부러 섞는다 — 지어낸 수치·인용(누구의 말)·자료에 없는 기관·자료에 없는 성과·사람 이름, 시작
  단계면
  결과 표현("완료했다"), 중간 단계면 "최종 성과" 표현. 화면의 "뺀 문장·칸 n개" 를 가짜 모드에서도
  보이게. 자료 첫 줄에 "AI 실패 시험" 이 있으면 JSON 이 아닌 답.
- `FakePromoRepository`: 가짜 모드 저장소에 지어낸 공시 요약문 다섯을 **이 기능에만** 겹쳐 보인다
  (공용 가짜 저장소에 넣지 않는다 — 다른 화면의 건수가 흔들리지 않게). 고를 수 있는 것 하나와
  고를 수 없는 것 넷(일반 요약문 internal·진행 중·만료·원문공개 칸 없음).
  관리자 목록(`documents_of`)에는 지어낸 **알리오 요약 항목** 하나도 겹쳐 보인다(ADR 0107 — 원문공개
  칸 없는 요약문과 제목·연도가 같고 "공개"로 적힌 것. 검색·문서 조회에는 나오지 않는다) — 가짜
  모드에서 [알리오 자료로 채우기]의 미리보기 → 채움을 보이게.
- `MemoryDisclosureOk`·`MemoryDisclosureEvidence`: 공개 확인 목록·근거 기록의 메모리 구현.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

from rra.domain.models import Chunk, Document

FAIL_MARK = "AI 실패 시험"
_BLOCK = re.compile(r'<doc basis="[a-z]+">\n(.*?)\n</doc>', re.S)
_STAGE = re.compile(r"\[홍보 단계\]\n(시작|중간|종료)")
_ITEM = re.compile(r"^\[[^\]]*\]\s*(.+)$")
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
        stage = _STAGE.search(prompt or "")
        if stage and stage.group(1) in ("시작", "중간"):
            return self._project(text, wanted, stage.group(1))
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

    def _project(self, text: str, wanted: str, stage: str) -> str:
        """과제 문서 자료("[종류 · 칸] 글" 줄) → 시작은 계획 꼴, 중간은 자료 글 그대로."""
        items: list[str] = []
        for line in text.splitlines():
            m = _ITEM.match(line.strip())
            if m:
                items.append(m.group(1).strip().rstrip("."))
        items = [t for t in items if len(t) > 4][:4] or ["연구 내용"]
        if stage == "시작":
            good = [f"{t[:60].rstrip()} 내용으로 연구를 추진할 계획이다." for t in items]
            bad = ["판독 시스템 개발을 완료했다.", "정확도를 99%까지 높일 계획이다."]
            title, caption = "연구과제 착수 소개", "연구 착수"
        else:
            good = [f"{t[:80].rstrip()}." for t in items]
            bad = ["최종 성과를 모두 정리했다.", "가상철도기술원과 함께 진행했다."]
            title, caption = "연구과제 중간 소개", "중간 진행 상황"
        out: dict[str, Any] = {}
        if "보도자료" in wanted:
            out["press"] = {"title": title, "subtitle": caption, "body": [*good, *bad]}
        if "사내 소식" in wanted:
            out["news"] = {"title": title, "body": [*good[:2], bad[0]]}
        if "영상 대본" in wanted:
            out["video"] = {
                "scenes": [
                    *({"scene": "연구 장면", "caption": caption, "narration": g} for g in good[:3]),
                    {"scene": "마무리", "caption": "개발 완료", "narration": bad[0]},
                ]
            }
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
    disclosure: str | None = "공개",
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
        raw={
            "origin": "own_docs",
            "disclosed": disclosed,
            "pi": "기술연구처",
            "disclosure": {"status": disclosure, "reason": None},
        },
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
    _summary(
        "alio:promo-fake-5",
        "선로 배수 원문공개 칸 없는 요약 (가짜)",
        "■ 연구목표\n선로 배수 원문공개 여부가 적히지 않은 요약문이다.",
        disclosure=None,
    ),
)


# 지어낸 알리오 요약 항목(알리오 요약 inbox 로 적재된 꼴 — 사내 공시완료 폴더의 것이 아니다).
# 원문공개 칸 없는 요약문(promo-fake-5)과 제목(띄어쓰기·괄호만 다름)·연구기간 끝 연도가 같다.
FAKE_ALIO_ITEMS: tuple[Document, ...] = (
    Document(
        doc_id="alio:promo-fake-alio-1",
        source="alio",
        doc_type="internal_report",
        title="선로배수 원문공개 칸 없는 요약(가짜)",
        body="[공개 요약] 연구기간 2023.01~2024.06\n\n■ 연구목표\n지어낸 알리오 요약 항목이다.",
        orgs=["korail"],
        project_period=(date(2023, 1, 1), date(2024, 6, 30)),
        text_basis="summary",
        raw={
            "catalog_id": "FAKE-2024-001",
            "catalog_matched": True,
            "disclosure": {"status": "공개", "reason": None, "open_date": None},
        },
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

    async def documents_of(self, source, *, limit=None):
        inner = getattr(self._inner, "documents_of", None)
        found = list(await inner(source, limit=limit)) if inner is not None else []
        extra = [d for d in (*self._docs.values(), *FAKE_ALIO_ITEMS) if d.source == source]
        mine = {d.doc_id for d in extra}
        out = extra + [d for d in found if d.doc_id not in mine]
        return out if limit is None else out[: max(0, int(limit))]


class MemoryDisclosureOk:
    """DisclosureOkPort 가짜 — 메모리(가짜 모드는 데이터 폴더에 쓰지 않는다)."""

    def __init__(self) -> None:
        self.items: dict[str, str] = {}
        self.broken = False

    def load(self) -> dict[str, str]:
        return dict(self.items)

    def check(self) -> None:
        return None

    def set(self, doc_id: str, on: bool, day: str) -> dict[str, str]:
        return self.set_many({doc_id: on}, day)

    def set_many(self, changes, day: str) -> dict[str, str]:
        for doc_id, on in changes.items():
            if on:
                self.items.setdefault(doc_id, day)
            else:
                self.items.pop(doc_id, None)
        return dict(self.items)


class MemoryDisclosureEvidence:
    """DisclosureEvidencePort 가짜 — 메모리."""

    def __init__(self) -> None:
        self.items: dict[str, Any] = {}
        self.broken = False

    def load(self) -> dict[str, Any]:
        return dict(self.items)

    def check(self) -> None:
        return None

    def put(self, changes) -> dict[str, Any]:
        for doc_id, evidence in changes.items():
            if evidence is None:
                self.items.pop(doc_id, None)
            else:
                self.items[doc_id] = evidence
        return dict(self.items)


class MemoryDisclosureReset:
    """DisclosureResetPort 가짜 — 메모리(처음 상태로 되돌린 기록, ADR 0112)."""

    def __init__(self) -> None:
        self.items: dict[str, str] = {}
        self.broken = False

    def load(self) -> dict[str, str]:
        return dict(self.items)

    def check(self) -> None:
        return None

    def put(self, changes) -> dict[str, str]:
        for doc_id, day in changes.items():
            if day is None:
                self.items.pop(doc_id, None)
            else:
                self.items[doc_id] = day
        return dict(self.items)
