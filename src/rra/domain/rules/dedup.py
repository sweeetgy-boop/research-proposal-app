"""8. 교차 소스 중복 제거. 순수 함수.

사내 공시 요약문 보호(ADR 0111): 공시완료 폴더에서 적재한 공시 요약문(`is_own_summary`)은 사내 공시
요약문이 아닌 문서로 덮이지 않는다 — 덮이면 `raw.origin` 이 사라져 사내 티어·홍보문 종료 단계 목록·
원문공개 확인에서 빠진다. 기준은 **문서 번호**다(저장소는 번호 하나에 문서 하나).
- 저장된 것 덮기(`should_replace`·`overwrites_own_summary`): 저장된 사내 요약문은 같은 번호의 다른
  문서가 근거 수준과 무관하게 덮지 못한다.
- 같은 묶음 안(`dedup`·`dedup_guarded`): 사내 요약문과 번호가 같은 다른 문서는 거절한다. 번호가 다른
  문서는 동일성 키(제목)가 같아도 사내 요약문과 합치지 않는다 — 원문이어도 둘 다 남는다(따로 적재한
  결과와 같다). 사내 요약문끼리, 다른 문서끼리는 종전 규칙(근거 수준 → 본문 길이).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from rra.domain.models import Document

# 같은 문서면 원문 > 공개 요약 > 초록 순으로 남긴다
BASIS_RANK = {"full_text": 2, "summary": 1, "abstract": 0}
# 사내 공시 요약문 — 공시완료 폴더 어댑터(adapters/sources/own/docs.py)가 단다
# (rules/overlap.OWN_DOC_ORIGINS·rules/promo.OWN_DOCS_ORIGIN 과 같은 값 — 시험이 맞춘다)
OWN_SUMMARY_SOURCE = "alio"
OWN_SUMMARY_ORIGIN = "own_docs"


def is_own_summary(d: Document) -> bool:
    """사내 공시 요약문인가 (공시완료 폴더에서 적재한 요약문)."""
    return d.source == OWN_SUMMARY_SOURCE and d.raw.get("origin") == OWN_SUMMARY_ORIGIN


def overwrites_own_summary(existing: Document | None, new: Document) -> bool:
    """저장된 사내 공시 요약문을 사내 공시 요약문이 아닌 문서가 덮게 되는가 (근거 수준과 무관).

    사내 요약문 다시 적재(둘 다 사내)와 저장된 다른 문서를 사내 요약문이 덮는 것은 해당 없다."""
    return existing is not None and is_own_summary(existing) and not is_own_summary(new)


def _better(new: Document, old: Document) -> bool:
    rn, ro = BASIS_RANK[new.text_basis], BASIS_RANK[old.text_basis]
    if rn != ro:
        return rn > ro
    if len(new.body or "") != len(old.body or ""):
        return len(new.body or "") > len(old.body or "")  # 같은 근거면 본문이 긴 쪽
    return len(new.abstract or "") > len(old.abstract or "")  # 본문도 같으면 초록이 긴 쪽


def should_replace(existing: Document | None, new: Document) -> bool:
    """저장된 문서를 new 로 덮어써도 되는가. 근거 수준이 내려가면(원문 → 요약) 안 되고, 저장된 사내
    공시 요약문은 사내 공시 요약문으로만 덮는다 (ADR 0111)."""
    if existing is None:
        return True
    if overwrites_own_summary(existing, new):
        return False
    return BASIS_RANK[new.text_basis] >= BASIS_RANK[existing.text_basis]


def _norm_title(t: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]+", "", t.lower())


REPORT_TYPES = frozenset({"report", "internal_report"})


def report_identity(d: Document) -> str | None:
    """보고서의 교차 자료원 동일성 키 — 과제번호 + 제목(정규화).

    같은 과제의 연차 보고서는 제목이 달라 합치지 않고, 같은 보고서가 NTIS(doc_type report)와
    ScienceON(internal_report, raw.project_no=Pjn)에 모두 있으면 하나로 본다.
    과제번호가 없으면 None (제목 키로 넘어간다)."""
    if d.doc_type not in REPORT_TYPES:
        return None
    project_no = d.raw.get("project_no")
    if not isinstance(project_no, str) or not project_no.strip():
        return None
    return f"report:{re.sub(r'[^0-9A-Za-z]', '', project_no).lower()}:{_norm_title(d.title)}"


def same_report(a: Document, b: Document) -> bool:
    """두 보고서가 같은 것인가 (과제번호·제목 일치, 발행연도가 둘 다 있으면 그것도 같아야 한다)."""
    ka, kb = report_identity(a), report_identity(b)
    if ka is None or ka != kb:
        return False
    ya, yb = (a.pub_date.year if a.pub_date else None), (b.pub_date.year if b.pub_date else None)
    return ya is None or yb is None or ya == yb


def identity_key(d: Document) -> str:
    if d.doc_type == "rnd_project":
        # 과제는 고유번호(doc_id)로 식별 — 같은 제목의 보고서·논문과 합쳐지지 않게
        return f"project:{d.doc_id}"
    report = report_identity(d)
    if report:
        year = d.pub_date.year if d.pub_date else ""
        return f"{report}:{year}"
    if d.doi:
        return f"doi:{d.doi.lower()}"
    if d.application_no:
        return f"app:{re.sub(r'[^0-9A-Za-z]', '', d.application_no)}"
    return f"title:{_norm_title(d.title)}"


@dataclass(frozen=True)
class Deduped:
    """dedup 결과. `refused` = 같은 묶음의 사내 공시 요약문과 문서 번호가 같아 빠진 다른 문서 —
    그냥 겹쳐서 빠진 문서(더 나은 판본이 남았다)와 구분한다."""

    kept: list[Document] = field(default_factory=list)
    refused: list[Document] = field(default_factory=list)


def dedup_guarded(docs: list[Document]) -> Deduped:
    """같은 문서를 하나로 줄이고, 사내 공시 요약문을 덮게 될 문서를 따로 돌려준다.

    1. 사내 요약문과 **번호가 같은** 다른 문서는 먼저 뺀다(`refused`) — 근거 수준·제목과 무관하다.
       먼저 빼므로 그 문서가 다른 문서를 밀어낸 뒤 자신도 빠지는 일이 없다.
    2. 동일성 키가 같은 문서는 하나만 남긴다. 사내 요약문과 다른 문서는 서로 합치지 않는다(번호가
       달라 나란히 저장된다 — 원문이어도).
    3. 그래도 번호가 같은 문서가 남으면(제목이 달라 키가 다른 같은 번호) 하나만 남긴다 — 저장소는
       번호 하나에 문서 하나다.
    2·3 에서 남는 쪽은 근거 수준 → 본문 길이 → 초록 길이(모두 같으면 먼저 온 것)."""
    own_ids = {d.doc_id for d in docs if is_own_summary(d)}
    refused = [d for d in docs if d.doc_id in own_ids and not is_own_summary(d)]
    turned_away = {id(d) for d in refused}
    by_identity: dict[tuple[str, bool], Document] = {}
    for d in docs:
        if id(d) in turned_away:
            continue
        k = (identity_key(d), is_own_summary(d))
        if k not in by_identity or _better(d, by_identity[k]):
            by_identity[k] = d
    by_number: dict[str, Document] = {}
    for d in by_identity.values():
        if d.doc_id not in by_number or _better(d, by_number[d.doc_id]):
            by_number[d.doc_id] = d
    kept = [d for d in by_identity.values() if by_number[d.doc_id] is d]
    return Deduped(kept=kept, refused=refused)


def dedup(docs: list[Document]) -> list[Document]:
    return dedup_guarded(docs).kept
