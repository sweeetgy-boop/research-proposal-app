"""원문공개 확인 채우기의 값 객체 (ADR 0107) — 알리오 항목·근거 기록·맞춘 결과.

- `AlioItem`: 맞출 상대 한 건. 앱에 이미 들어온 알리오 자료 두 가지뿐이다 — 알리오 요약 inbox 로
  적재된 문서(`kind="summary"`)와 공시 목록(카탈로그 CSV) 한 행(`kind="catalog"`). 제목은 비신뢰
  글이고 저장하지 않는다(맞출 때와 미리보기에서만 쓴다).
- `AlioRef`: 근거로 남기는 값 — 종류·번호·연도뿐(제목 없음).
- `DisclosureEvidence`: 요약문 한 건의 근거 기록(`data/promo/disclosure_evidence.json` 의 값).
- `Match`: 요약문 한 건을 알리오 항목에 맞춘 결과.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AlioKind = Literal["summary", "catalog"]
OpenState = Literal["open", "closed"]
YearBasis = Literal["period", "published"]
EvidenceSource = Literal["alio", "admin"]
MatchResult = Literal["matched_open", "matched_closed", "ambiguous", "none"]
# 맞추지 않은 까닭 — 화면 문구는 `domain/rules/promo_disclosure.REASON_LABELS`
MatchReason = Literal[
    "matched",
    "no_title",  # 요약문 제목이 비었다
    "no_year",  # 요약문에 연구기간(끝 연도)이 없다
    "no_item",  # 제목·연도가 같은 알리오 항목이 없다
    "no_status",  # 맞는 알리오 항목은 하나인데 공개 여부가 적혀 있지 않다
    "many_summaries",  # 제목·연도가 같은 요약문이 둘 이상
    "many_items",  # 제목·연도가 같은 알리오 항목이 둘 이상
    "conflict",  # 같은 알리오 항목의 공개 여부가 자료마다 다르다
    "other_years",  # 제목이 같은 다른 연도(또는 연도가 확실하지 않은) 알리오 항목이 있다
]


class AlioItem(BaseModel):
    """맞출 상대 한 건. `key` 는 같은 공시를 가리키는 자료를 하나로 묶는 값(공시 번호, 없으면
    종류와 문서 번호)."""

    model_config = ConfigDict(frozen=True)

    kind: AlioKind
    id: str  # 요약 = 적재된 문서 번호, 목록 = 공시 번호
    number: str = ""  # 알리오 공시 번호(화면에 보이는 값) — 모르면 빈칸
    title: str = ""
    year: int | None = None
    year_basis: YearBasis | None = None
    status: OpenState | None = None  # 공개 여부를 읽지 못했으면 None
    # 공개 여부 글이 **있는데** 읽히지 않았다("비공개, 영업비밀"·"부분공개" …) — 정보가 없는 것과
    # 다르다. 같은 공시의 다른 자료와 묶일 때 그 자료의 값만 믿지 않게 한다(→ conflict)
    unread: bool = False
    orgs: tuple[str, ...] = ()
    conflict: bool = False  # 같은 공시의 자료끼리 공개 여부가 엇갈렸다

    @property
    def key(self) -> str:
        return self.number or f"{self.kind}:{self.id}"


class AlioRef(BaseModel):
    """근거로 남기는 알리오 항목 — 종류·번호·연도만(제목은 저장하지 않는다)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    kind: AlioKind
    id: str = Field(min_length=1, max_length=200)
    number: str = Field(default="", max_length=80)
    year: int | None = Field(default=None, ge=1900, le=2200)
    basis: YearBasis | None = None


class DisclosureEvidence(BaseModel):
    """요약문 한 건의 근거 기록.

    - source alio · status open: 알리오 자료로 공개를 확인해 켰다.
    - source alio · status closed: 알리오 자료로 비공개를 확인했다 — 잠금(관리자도 켤 수 없다).
    - source admin · status open: 관리자가 손으로 켰다.
    - source admin · status closed: 관리자가 손으로 껐다(자동 채우기가 다시 켜지 않는다). 알리오로
      켜진 것을 끈 경우에는 `alio` 에 그 알리오 항목이 남는다.
    """

    model_config = ConfigDict(extra="ignore", frozen=True)

    source: EvidenceSource
    status: OpenState
    alio: AlioRef | None = None
    at: str = Field(default="", max_length=40)  # 기록한 날짜(YYYY-MM-DD)


class Match(BaseModel):
    """요약문 한 건의 맞춘 결과. `candidates` = 제목·연도가 같은 알리오 항목 수(묶은 뒤)."""

    model_config = ConfigDict(frozen=True)

    result: MatchResult
    reason: MatchReason
    item: AlioItem | None = None
    candidates: int = 0
