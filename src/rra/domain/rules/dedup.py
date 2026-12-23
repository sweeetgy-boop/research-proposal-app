"""8. 교차 소스 중복 제거. 순수 함수.

사내 공시 요약문 보호(ADR 0111): 공시완료 폴더에서 적재한 공시 요약문(`is_own_summary`)은 사내 공시
요약문이 아닌 문서로 덮이지 않는다 — 덮이면 `raw.origin` 이 사라져 사내 티어·홍보문 종료 단계 목록·
원문공개 확인에서 빠진다. 같은 규칙을 두 자리에서 쓴다.
- 저장된 것 덮기(`should_replace`·`overwrites_own_summary`): 저장된 사내 요약문은 같은 번호의 다른
  문서가 근거 수준과 무관하게 덮지 못한다.
- 같은 묶음 안(`dedup`·`dedup_guarded`): 같은 동일성 키로 만나면 근거 수준이 같거나 낮은 다른 문서는
  본문 길이와 무관하게 밀려난다. 근거 수준이 더 높은 문서(원문)가 남는 종전 규칙은 그대로다.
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


def _displaces(new: Document, old: Document) -> bool:
    """같은 동일성 키로 만난 두 문서에서 new 가 old 를 밀어내는가.

    한쪽만 사내 공시 요약문이고 다른 쪽의 근거 수준이 그보다 높지 않으면 사내 요약문이 남는다(본문
    길이를 보지 않는다). 그 밖에는 종전 규칙(`_better`)."""
    own_new, own_old = is_own_summary(new), is_own_summary(old)
    if own_new != own_old:
        own, other = (new, old) if own_new else (old, new)
        if BASIS_RANK[other.text_basis] <= BASIS_RANK[own.text_basis]:
            return own_new
    return _better(new, old)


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
    """dedup 결과. `refused` = 같은 동일성 키의 사내 공시 요약문이 남아서 빠진 다른 문서
    [(빠진 문서, 남은 사내 요약문)] — 그냥 겹쳐서 빠진 문서(더 나은 판본이 남았다)와 구분한다."""

    kept: list[Document] = field(default_factory=list)
    refused: list[tuple[Document, Document]] = field(default_factory=list)


def dedup_guarded(docs: list[Document]) -> Deduped:
    """같은 동일성 키의 문서를 하나로 줄이고, 사내 공시 요약문에 밀려난 문서를 따로 돌려준다.

    남는 쪽은 사내 요약문 보호 → 근거 수준 → 본문 길이 순으로 정한다(모두 같으면 먼저 온 것)."""
    seen: dict[str, Document] = {}
    for d in docs:
        k = identity_key(d)
        if k not in seen or _displaces(d, seen[k]):
            seen[k] = d
    kept = list(seen.values())
    winners = {id(d) for d in kept}
    refused = [
        (d, seen[identity_key(d)])
        for d in docs
        if id(d) not in winners and not is_own_summary(d) and is_own_summary(seen[identity_key(d)])
    ]
    return Deduped(kept=kept, refused=refused)


def dedup(docs: list[Document]) -> list[Document]:
    return dedup_guarded(docs).kept
