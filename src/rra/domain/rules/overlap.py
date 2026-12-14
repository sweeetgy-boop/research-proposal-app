"""2. 기관별 중복 판정.

own 티어 = 우리 기관(코레일) 문서이면서 부서가 설정의 own 부서 목록(철도연구원 소속)에 있는 것.
부서명 부분 문자열로 판정하지 않는다 — 목록(config/sources.yaml `own_unit`)이 기준이다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import get_args

from pydantic import BaseModel, ConfigDict

from rra.domain.models import Document, OverlapAlert, SourceType, Tier
from rra.domain.models.gap import OwnDetail, RelatedResearch
from rra.domain.rules.idf import IdfWeightingRule, IdfWeights, enough_weighted, weighted_overlap
from rra.domain.rules.keywords import (
    KeywordRule,
    core_keyword_overlap,
    core_terms,
    enough,
    keyword_overlap,
    tokens,
)

# national_rnd(NTIS 과제검색)·procurement(발주 용역 공고, P2-6)는 own 과 같은 0.80 으로 시작 —
# 표본이 쌓이면 config/overlap.yaml 설명대로 조정 (2026-10-27, ADR 0020·0021)
DEFAULT_THRESHOLDS: dict[Tier, float] = {
    "own": 0.80,
    "national_rnd": 0.80,
    "domestic_rail": 0.85,
    "external": 0.90,
    "procurement": 0.80,
}
# 발주 용역 공고 문서의 raw.status 값 — 알림에는 "용역으로 진행 중/예정" 으로 보인다
PROCURING_STATUS = "procuring"
STATUS_LABELS: dict[str, str] = {
    "completed": "완료",
    "ongoing": "진행중",
    "stopped": "중단",
    "rejected": "미채택 — 보완 재제안 검토",
    "proposed": "제안·검토 중",
    PROCURING_STATUS: "용역으로 진행 중/예정",
}
# 국가R&D 과제 티어 = NTIS 과제검색 문서(source ntis, doc_type rnd_project). 수행기관이 코레일이어도
# 부서가 없어 own 이 될 수 없으므로 own 다음 순서로 본다
NATIONAL_RND_SOURCES: frozenset[str] = frozenset({"ntis"})
# 사내 과제 기록(엑셀 4개) 출처 — 부서와 관계없이 own 티어. 알림은 철도연구원/공사 부서를 구분한다
OWN_RECORD_SOURCES: frozenset[str] = frozenset({"own"})
# 공시완료 폴더에서 적재한 공시 요약문(`raw.origin`, adapters/sources/own/docs.py) — 철도연구원이
# 수행한 과제의 공시본이다. 요약문에 부서 줄이 없거나 과제를 요청한 부서가 적혀 있어도 own 티어·
# 철도연구원으로 본다 (ADR 0072)
OWN_DOC_ORIGINS: frozenset[str] = frozenset({"own_docs"})
DOMESTIC_RAIL_ORGS = ("korail", "kr")
_TOKEN_SEP = re.compile(r"[\s,/·()（）]+")


class OwnUnit(BaseModel):
    """own 티어 기준: 기관 태그 + 그 기관 안의 own 부서 목록."""

    model_config = ConfigDict(frozen=True)

    org: str = "korail"
    departments: frozenset[str] = frozenset()


def _squash(text: str) -> str:
    return "".join(text.split())


def department_listed(department: str | None, own: OwnUnit) -> bool:
    """부서명 전체 또는 그 안의 토큰 하나가 목록과 정확히 같으면 True.

    "경영연구처"·"철도연구원 경영연구처"·"경영연구처(자산개발)" → 목록에 경영연구처가 있으면 True.
    "경영연구처분실" 처럼 목록 이름을 포함만 하는 경우는 False.
    """
    if not department:
        return False
    listed = {_squash(d) for d in own.departments}
    if _squash(department) in listed:
        return True
    return any(tok in listed for tok in _TOKEN_SEP.split(department) if tok)


def is_own_disclosure(doc: Document) -> bool:
    """공시완료 폴더에서 적재한 공시 요약문인가 (source 는 alio, 출처 표시는 raw.origin)."""
    return doc.raw.get("origin") in OWN_DOC_ORIGINS


def unlisted_department(doc: Document, own: OwnUnit) -> str | None:
    """own 기관 문서인데 부서가 목록에 없으면 그 부서명 (목록 보완이 필요한지 경고용).

    사내 과제 기록(source own)은 공사 전 부서의 제안·수행 기록이라 경고하지 않는다. 공시완료 폴더의
    공시 요약문도 부서 칸과 관계없이 own 이라 경고하지 않는다."""
    if doc.source in OWN_RECORD_SOURCES or is_own_disclosure(doc):
        return None
    if own.org in doc.orgs and doc.department and not department_listed(doc.department, own):
        return doc.department
    return None


def tier_of(doc: Document, own: OwnUnit | None = None) -> Tier:
    """사내 과제 기록(source own)과 공시완료 폴더의 공시 요약문은 부서와 관계없이 own. 발주 용역
    공고(doc_type procurement)는 기관과 관계없이 procurement. 그 밖은 기관 태그 + own 부서
    목록으로."""
    if doc.doc_type == "procurement":
        return "procurement"
    if doc.source in OWN_RECORD_SOURCES or is_own_disclosure(doc):
        return "own"
    if own is not None and own.org in doc.orgs and department_listed(doc.department, own):
        return "own"
    if is_national_rnd(doc):
        return "national_rnd"
    if any(o in DOMESTIC_RAIL_ORGS for o in doc.orgs):
        return "domestic_rail"
    return "external"


def is_national_rnd(doc: Document) -> bool:
    """NTIS 과제검색으로 수집한 국가R&D 과제 (보고서·성과는 아님)."""
    return doc.source in NATIONAL_RND_SOURCES and doc.doc_type == "rnd_project"


def own_detail_of(doc: Document, own: OwnUnit | None) -> OwnDetail | None:
    """own 티어의 세부 구분: 철도연구원 부서면 institute, 그 외(공사 부서·부서 없음)면 company."""
    if tier_of(doc, own) != "own":
        return None
    if own is not None and department_listed(doc.department, own):
        return "institute"
    return "company" if doc.source in OWN_RECORD_SOURCES else "institute"


def document_text(doc: Document) -> str:
    """키워드 대조에 쓰는 문서 텍스트 (비신뢰 — 토큰 비교에만 쓴다)."""
    return " ".join(p for p in (doc.title, doc.abstract, doc.body) if p)


class RerankRule(BaseModel):
    """reranker 점수 중심 판정 (2026-10-28 레인 A). multilingual-e5 코사인은 철도 문서끼리
    0.85~0.86 에
    몰려 같은 과제와 무관한 과제를 가르지 못한다. reranker(cross-encoder, 0~1) 점수가 있으면 그
    점수가 임계치 이상이어야 차단 후보가 된다 — e5 는 후보 검색에만 쓴다. 값은 골든셋 측정으로
    정한다 (config/overlap.yaml rerank, docs/eval-2026-10-28-precheck-v2.md)."""

    model_config = ConfigDict(frozen=True)

    threshold: float = 0.5
    near_ratio: float = 0.6  # 근접(참고) 표시 하한 = threshold × near_ratio
    # ② 표시 범위 (ADR 0081) — 차단 기준이 아니다. 점수가 show_min_score 미만이고 겹친 핵심어가
    # show_min_keywords 개 미만인 행은 기본 목록에서 접는다("관련 낮은 자료 n건 더 보기")
    show_min_score: float = 0.1
    show_min_keywords: int = 2


THIN_TEXT_CHARS = 200  # 제목을 뺀 글(요약·본문)이 이보다 짧으면 "제목과 몇 줄뿐인 기록"
MATCH_CHARS = 110
_SENTENCE_END = re.compile(r"(?<=[.!?。])\s+|\n+")


def match_sentence(doc: Document, terms: Sequence[str]) -> str:
    """문서의 요약·본문에서 겹친 핵심어가 가장 많이 든 문장 (없으면 빈 문자열). 화면의 "왜 나왔는지"
    한 줄에 쓴다 — 비신뢰 글이라 그대로 보이기만 한다. 길면 MATCH_CHARS 에서 자른다."""
    if not terms:
        return ""
    body = "\n".join(p for p in (doc.abstract, doc.body) if p)
    best, best_hits = "", 0
    for sentence in _SENTENCE_END.split(body):
        sentence = " ".join(sentence.split())
        if len(sentence) < 8:
            continue
        found = tokens(sentence)
        hits = sum(1 for t in terms if any(f.startswith(t) for f in found))
        if hits > best_hits:
            best, best_hits = sentence, hits
    if len(best) > MATCH_CHARS:
        best = best[: MATCH_CHARS - 1].rstrip() + "…"
    return best


def is_thin(doc: Document) -> bool:
    """제목을 뺀 글(요약·본문)이 THIN_TEXT_CHARS 보다 짧은 기록인가."""
    return len((doc.abstract or "") + (doc.body or "")) < THIN_TEXT_CHARS


def is_weak(score: float | None, shared: int, thin: bool, rerank: RerankRule | None) -> bool:
    """표시 범위(ADR 0081) — 재순위 점수도 낮고 겹친 핵심어도 적은 행인가. 차단 판정과는 별개다.
    점수나 규칙이 없으면(재순위 모델 없음) 접지 않는다. 유사과제 표와 관련 연구가 같이 쓴다."""
    return (
        score is not None
        and rerank is not None
        and score < rerank.show_min_score
        and shared < (1 if thin else rerank.show_min_keywords)
    )


def mark_research(
    rows: Sequence[RelatedResearch],
    docs: Mapping[str, Document],
    *,
    query: str,
    keywords: KeywordRule | None = None,
    core_keywords: Sequence[str] | None = None,
    scores: Mapping[str, float] | None = None,
    rerank: RerankRule | None = None,
) -> list[RelatedResearch]:
    """② 관련 연구 행에 유사과제 표와 같은 표시 범위·행별 이유를 붙인다 (ADR 0083). 순서·건수는
    그대로다 — 겹친 핵심어(핵심어가 있으면 그것, 없으면 질의 키워드), 재순위 점수, 접을 행(`weak`),
    겹친 문장, 넓힌 검색어 표시만 더한다. 문서를 못 찾은 행은 그대로 둔다."""
    out: list[RelatedResearch] = []
    for row in rows:
        doc = docs.get(row.doc_id)
        if doc is None:
            out.append(row)
            continue
        text = document_text(doc)
        if keywords is None:
            shared: list[str] = []
        elif core_keywords:
            shared = core_keyword_overlap(query, list(core_keywords), text, keywords)
        else:
            shared = keyword_overlap(query, text, keywords)
        score = scores.get(row.doc_id) if scores is not None else None
        thin = is_thin(doc)
        out.append(
            row.model_copy(
                update={
                    "rerank_score": round(score, 4) if score is not None else None,
                    "keywords": shared,
                    "weak": is_weak(score, len(shared), thin, rerank),
                    "match": match_sentence(doc, shared),
                    "thin": thin,
                    "widened": bool(doc.raw.get("live_widened")),
                }
            )
        )
    return out


def judge(
    hits: list[tuple[Document, float]],
    thresholds: dict[Tier, float] | None = None,
    *,
    own: OwnUnit | None = None,
    query: str | None = None,
    keywords: KeywordRule | None = None,
    scores: Mapping[str, float] | None = None,
    rerank: RerankRule | None = None,
    core_keywords: Sequence[str] | None = None,
    idf: IdfWeights | None = None,
    idf_rule: IdfWeightingRule | None = None,
) -> list[OverlapAlert]:
    """임계치 초과 문서를 경보로. `keywords` 가 있으면 차단에는 질의 키워드가 문서에도
    `min_hits` 개 이상 등장해야 한다 (e5 유사도만으로는 무관한 한국어 문서도 임계치를 넘는다).
    `keywords` 가 없으면 종전처럼 유사도만 본다. 결과는 차단 먼저, 그 안에서는 입력 순서.

    `scores`(doc_id → reranker 점수)와 `rerank` 가 있으면 점수가 있는 문서는 reranker 점수 ≥
    rerank.threshold 로 본다(e5 티어 임계치 대신). `core_keywords`(아이디어 핵심어)가 있으면 공유
    키워드는 핵심어 중 문서에 있는 것만 센다.

    `idf`(말뭉치 IDF 표, ADR 0059 — 스위치 idf_weighting 일 때만 넘어온다)가 있고 핵심어로 셀 때는
    핵심어 조건을 가중 합(`idf.enough_weighted`)으로 본다. 겹친 키워드 목록 자체는 같다."""
    th = thresholds or DEFAULT_THRESHOLDS
    alerts = []
    for doc, sim in hits:
        t = tier_of(doc, own)
        text = document_text(doc)
        if keywords is None:
            shared: list[str] = []
        elif core_keywords:
            shared = core_keyword_overlap(query or "", list(core_keywords), text, keywords)
        else:
            shared = keyword_overlap(query or "", text, keywords)
        score = scores.get(doc.doc_id) if scores is not None else None
        if score is not None and rerank is not None:
            over = score >= rerank.threshold
        else:
            over = sim >= th[t]
        if keywords is None:
            has_terms = True
        elif idf is not None and core_keywords and core_terms(list(core_keywords), keywords):
            terms = core_terms(list(core_keywords), keywords)
            has_terms = enough_weighted(
                weighted_overlap(terms, tokens(text), idf),
                terms,
                idf,
                min_hits=keywords.core_min_hits,
                ratio=(idf_rule or IdfWeightingRule()).min_weight_ratio,
            )
        else:
            has_terms = enough(shared, keywords, core=bool(core_keywords))
        blocking = over and has_terms
        status = doc.raw.get("status")
        # 표시 범위(ADR 0081): 점수도 낮고 겹친 핵심어도 적은 행 — 차단 판정과는 별개다.
        # 제목과 몇 줄뿐인 기록(사내 과제 목록)은 글이 짧아 점수가 낮게 나온다 — 핵심어 하나만
        # 겹쳐도 남긴다
        thin = is_thin(doc)
        weak = is_weak(score, len(shared), thin, rerank)
        alerts.append(
            OverlapAlert(
                doc_id=doc.doc_id,
                title=doc.title,
                tier=t,
                similarity=sim,
                blocking=blocking,
                basis=doc.text_basis,
                keywords=shared,
                status=status if isinstance(status, str) and status else None,
                own_detail=own_detail_of(doc, own),
                rerank_score=round(score, 4) if score is not None else None,
                rule_blocking=blocking,
                weak=weak,
                match=match_sentence(doc, shared),
                widened=bool(doc.raw.get("live_widened")),
                thin=thin,
            )
        )
    # 차단 먼저, 그 안에서는 입력 순서(저장소 유사도 순 또는 reranker 순) 유지 — reranker 가 고른
    # 순서를 유사도 재정렬로 버리지 않는다 (2026-10-28, ADR 0028). 입력이 유사도 순이면 종전과 같다.
    return sorted(alerts, key=lambda a: -int(a.blocking))


_TIER_LABEL: dict[Tier, str] = {
    "own": "사내",
    "national_rnd": "국가R&D 과제",
    "domestic_rail": "국내 철도기관",
    "external": "외부",
    "procurement": "발주 용역",
}
OWN_DETAIL_LABEL: dict[str, str] = {"institute": "사내(철도연구원)", "company": "사내(공사)"}


def tier_label(tier: Tier, own_detail: str | None = None) -> str:
    """알림 표시용 — own 은 철도연구원/공사 부서를 구분한다."""
    if tier == "own":
        return OWN_DETAIL_LABEL.get(own_detail or "institute", "사내")
    return _TIER_LABEL[tier]


# 자료원 → 검토 범위 문장에 쓰는 이름. 순서 = 문장에 나열하는 순서
SOURCE_LABELS: dict[str, str] = {
    "own": "사내 과제 현황",
    "alio": "알리오 공시 연구보고서",
    "ntis": "NTIS 국가R&D 과제",
    "scienceon": "ScienceON 국내 논문·보고서",
    "openalex": "OpenAlex 해외 논문",
    "kipris_kr": "KIPRIS 국내 특허",
    "kipris_intl": "KIPRIS 해외 특허",
    "korail_web": "공사 홈페이지 정책·보도자료",
    "molit": "국토교통부 철도 계획·정책",
    "rnd_notice": "국토교통 R&D 사업공고(KAIA·IRIS)",
    "g2b": "나라장터 발주 용역 공고",
    "bai": "감사원 감사결과",
    "mofe": "기획재정부 공공기관 경영평가",
    "datago": "공공데이터포털 철도 통계",
}
ALL_SOURCES: tuple[str, ...] = tuple(get_args(SourceType))
# 유사과제 판정에 쓰지 않는 자료원 — 검토 범위·미수집 문장에 넣지 않는다
# (정책·보도자료·공고·감사·통계는 근거 전용). g2b(발주 용역 공고)는 판정에 들어간다
# (procurement 티어).
NON_OVERLAP_SOURCES: frozenset[str] = frozenset(
    {"korail_web", "molit", "rnd_notice", "bai", "mofe", "datago"}
)
OVERLAP_SOURCES: tuple[str, ...] = tuple(s for s in ALL_SOURCES if s not in NON_OVERLAP_SOURCES)


def uncollected_sources(counts: dict[str, int]) -> list[str]:
    """유사과제 판정 자료원 중 적재 문서가 한 건도 없는 것 (SourceType 순서)."""
    return [s for s in OVERLAP_SOURCES if not counts.get(s)]


def _label(source: str) -> str:
    return SOURCE_LABELS.get(source, source)


def _ordered(sources) -> list[str]:
    order = list(SOURCE_LABELS)
    return sorted(sources, key=lambda s: (order.index(s) if s in order else len(order), s))


def no_overlap_statement(
    scope: dict[str, int],
    uncollected: list[str] | None,
    thresholds: dict[Tier, float] | None = None,
) -> list[str]:
    """5. 특이사항 — 중복 기준을 넘는 유사과제가 없을 때 앱이 쓰는 확정 문장 (LLM 미사용).

    실제로 본 범위(자료원별 문서 수)와 아직 수집되지 않은 자료원을 함께 적는다.
    사내 과제·국가R&D 를 모두 찾아본 것처럼 읽히지 않게 하기 위함이다.
    """
    if not scope:
        return ["비교할 수집 자료가 없어 기수행 유사과제 검토를 수행하지 못함."]
    th = thresholds or DEFAULT_THRESHOLDS
    tiers: tuple[Tier, ...] = ("own", "national_rnd", "domestic_rail", "external", "procurement")
    criteria = ", ".join(f"{_TIER_LABEL[t]} {th[t]:.2f}" for t in tiers if t in th)
    searched = ", ".join(f"{_label(s)} {scope[s]}건" for s in _ordered(scope))
    out = [f"유사과제 검토 범위는 수집 자료 중 본 제안과 관련도가 높은 {searched}임."]
    if uncollected:
        missing = ", ".join(_label(s) for s in _ordered(uncollected))
        out.append(f"미수집 자료원({missing})은 검토 범위에서 제외됨.")
    out.append(f"위 범위에서 중복 판정 기준(유사도 {criteria}) 이상의 유사과제는 확인되지 않음.")
    return out
