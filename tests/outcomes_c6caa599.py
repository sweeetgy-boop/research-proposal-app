"""직전 운영 버전(c6caa599)이 예상 성과(안) 문서를 읽는 코드 — 옮겨 온 그대로 (ADR 0122).

새 코드가 쓴 문서를 옛 코드가 그대로 읽는지(특허·논문 후보·고른 것·출원 전 주의)를 시험이 이것으로
고정한다. 운영 모듈을 import 하지 않는다 — 그 모듈이 바뀌어도 이 파서는 그때의 것 그대로여야 한다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Branch = Literal["patent", "paper"]
Origin = Literal["run", "plan", "idea"]


class BasisItem(BaseModel):
    """근거 항목 하나 — 서식 항목 key(또는 ② 입력 칸 이름)·화면 이름·글."""

    model_config = ConfigDict(frozen=True)

    key: str
    title: str
    text: str


class SimilarRef(BaseModel):
    """후보와 비슷한 기존 건의 표시 정보 — 내부 문서 번호 없이(DocRef 꼴: 제목·기관·연도·자료원·
    링크) + 지문(자료원·제목·연도의 해시)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    ref: str
    title: str
    by: str = ""
    year: int | None = None
    source_label: str = ""
    url: str | None = None
    branch: Branch = "paper"


class Candidate(BaseModel):
    """추천 하나 — 검증을 지난 것만 저장된다."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    id: str  # "patent-1" · "paper-2" (문서 안에서만 쓰는 번호 — 고르기에 쓴다)
    branch: Branch
    title: str
    basis: list[str] = Field(default_factory=list)  # 근거 항목 key
    basis_titles: list[str] = Field(default_factory=list)  # 그 화면 이름
    similar: list[SimilarRef] = Field(default_factory=list)  # 0~3건
    difference: str = ""  # 비슷한 기존 건이 없으면 NO_SIMILAR


class SourceCount(BaseModel):
    model_config = ConfigDict(frozen=True)

    label: str
    count: int = 0
    status: str = "ok"


class SearchSummary(BaseModel):
    """언제·무엇으로 찾았나 — 갈래별 찾은 수, 실시간 검색 상태."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    searched_at: str = ""
    queries: list[str] = Field(default_factory=list)
    live_status: str = "off"
    live: list[SourceCount] = Field(default_factory=list)
    found: dict[str, int] = Field(default_factory=dict)  # {갈래: 찾은 기존 건 수}


class AiOutcome(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    called: bool = True
    ok: bool = True
    reason: str | None = None


class AppliedRecord(BaseModel):
    """[기대효과·활용방안에 넣기] 기록 — 어느 연구계획서 몇 버전에 어느 후보를 넣었나."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    plan_doc_id: str
    plan_version: int
    ids: list[str] = Field(default_factory=list)
    at: str = ""


class OutcomeSource(BaseModel):
    """추천의 출처 — 어떤 글에서 나왔나(화면 안내용). 내부 번호는 화면에 내보내지 않는다."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    origin: Origin = "idea"
    run_id: str | None = None
    plan_doc_id: str | None = None
    title: str = ""


class OutcomesContent(BaseModel):
    """작업 문서 `expected_outcomes` 의 content."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    source: OutcomeSource = Field(default_factory=OutcomeSource)
    basis: list[BasisItem] = Field(default_factory=list)
    candidates: list[Candidate] = Field(default_factory=list)
    chosen: list[str] = Field(default_factory=list)
    search: SearchSummary = Field(default_factory=SearchSummary)
    dropped: dict[str, int] = Field(default_factory=dict)  # {버린 이유: 수}
    ai: AiOutcome = Field(default_factory=AiOutcome)
    applied: list[AppliedRecord] = Field(default_factory=list)


def read_content(content: Mapping[str, Any] | None) -> OutcomesContent:
    try:
        return OutcomesContent.model_validate(dict(content or {}))
    except ValueError:
        return OutcomesContent()


def chose_patent(contents: Iterable[Mapping[str, Any] | None], *, unreadable: int = 0) -> bool:
    """예상 성과 문서들(한 과제의 것) 가운데 하나라도 **고른** 후보에 특허 갈래가 있는가 — 홍보문의
    "출원 전 주의" 조건(E 단계). 고르지 않은 후보·논문 갈래는 세지 않는다. `unreadable` = 과제에
    연결돼 있는데 읽지 못한 예상 성과 문서 수 — 하나라도 있으면 True(읽지 못하면 주의 쪽으로)."""
    if unreadable > 0:
        return True
    for raw in contents:
        content = read_content(raw)
        picked = set(content.chosen)
        if any(c.branch == "patent" and c.id in picked for c in content.candidates):
            return True
    return False
