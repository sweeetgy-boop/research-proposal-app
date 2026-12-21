"""특허 문서 3종 (ADR 0104) — 선행기술 조사서 → 직무발명 신고서 초안 → 특허 명세서·청구항 초안.

작업 문서 세 종류(`DocKind`)의 내용(`WorkDoc.content`) 모양과 설정. 규칙은 `domain/rules/patents.py`
(조사서·신고서·명세서 초안의 검증·저장 규칙·한글 파일 값), 도면 부호·용어 일치 점검은
`domain/rules/patent_terms.py`.

세 문서 모두 **변리사 검토용 초안**이다 — 화면·한글 파일 첫 줄에 `REVIEW_BANNER`. 출원번호·출원인
서명·제출 단추·전자출원 서식은 없다(출원 서류로 바로 쓰는 기능을 만들지 않는다).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from rra.domain.models.project import DOC_KIND_LABEL, DocKind

PRIOR_ART_KIND = DocKind.PRIOR_ART.value
DISCLOSURE_KIND = DocKind.INVENTION_DISCLOSURE.value
SPEC_KIND = DocKind.PATENT_SPEC.value
DOC_KINDS: tuple[str, ...] = (PRIOR_ART_KIND, DISCLOSURE_KIND, SPEC_KIND)
# 순서 — 앞 문서에서 다음 문서를 만든다
NEXT_KIND: dict[str, str | None] = {
    PRIOR_ART_KIND: DISCLOSURE_KIND,
    DISCLOSURE_KIND: SPEC_KIND,
    SPEC_KIND: None,
}
# 화면 이름은 공용 표(`project.DOC_KIND_LABEL`) 한 곳에서 — 과제 폴더·공유·사용 실적과 같은 이름
KIND_NAMES: dict[str, str] = {kind: DOC_KIND_LABEL[kind] for kind in DOC_KINDS}
STEP_NO: dict[str, int] = {PRIOR_ART_KIND: 1, DISCLOSURE_KIND: 2, SPEC_KIND: 3}

REVIEW_BANNER = "변리사 검토용 초안 — 출원 서류로 바로 쓰지 마십시오"
FORM_NOTE = (
    "사내 직무발명 신고서 양식 원본이 없어 일반적인 직무발명 신고 항목으로 정리했습니다. "
    "사내 양식과 항목이 다를 수 있습니다."
)
BLANK_NOTE = "발명자·기여도는 앱이 채우지 않습니다 — 직접 적어 주십시오."
DRAWINGS_NOTE = "도면은 직접 그려 주십시오 — 앱은 도면을 만들지 않습니다."

Origin = Literal["run", "plan"]
ClaimKind = Literal["independent", "dependent"]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PatentsSettings(_M):
    """`config/patents.yaml`."""

    enabled: bool = True
    max_patents: int = Field(default=10, ge=1, le=20)  # 선행 특허 표에 넣는 수(검색 순위대로)
    search_k: int = Field(
        default=20, ge=1, le=100
    )  # 저장 자료 검색 폭(× evidence_floor.search_multiplier)
    material_chars: int = Field(default=400, ge=50, le=2000)  # 특허 하나를 AI 에게 줄 때 글 길이
    gist_chars: int = Field(
        default=300, ge=50, le=1000
    )  # 표의 요지 칸 길이(검색 결과 글 그대로 자름)
    basis_chars: int = Field(default=800, ge=100, le=4000)  # 과제 글 항목 하나의 길이
    sentences_per_item: int = Field(default=6, ge=1, le=20)  # 항목마다 남기는 AI 문장 수
    max_independent: int = Field(default=3, ge=1, le=3)  # 독립항 상한 (1~3)
    max_claims: int = Field(default=20, ge=1, le=50)  # 청구항 전체 상한
    max_signs: int = Field(default=60, ge=1, le=200)  # 부호의 설명 줄 수 상한


# ── 공통 ────────────────────────────────────────────────
class PatentBasis(_M):
    """과제 글 한 항목 — 근거·허용 글. key 는 제안서(별지 제2호)·연구계획서(별지 제3호) 항목 key."""

    key: str
    title: str
    text: str


class PatentSource(_M):
    """어디서 만들었나. 화면에는 내부 번호 없이 이름·제목만."""

    origin: Origin = "run"
    run_id: str | None = None
    plan_doc_id: str | None = None
    prior_art_doc_id: str | None = None  # 신고서·명세서: 앞 문서
    disclosure_doc_id: str | None = None  # 명세서: 신고서
    title: str = ""  # 과제명


class AiOutcome(_M):
    ok: bool = True
    called: bool = True
    reason: str | None = None


class LiveCount(_M):
    label: str
    count: int = 0
    status: str = ""


class PriorArtSearch(_M):
    """조사 시각·검색식(쓴 검색어)·자료원별 실시간 검색 결과."""

    searched_at: str = ""
    queries: list[str] = Field(default_factory=list)
    live_status: str = "off"
    live: list[LiveCount] = Field(default_factory=list)
    found: int = 0


class PriorArtPatent(_M):
    """선행 특허 표의 한 줄 — 검색 결과 그대로(발명자 이름 없음). `ref` 는 자료원·제목·연도의 지문
    (내부 문서 번호 대신)."""

    ref: str
    marker: str = ""  # AI 프롬프트 표식(D1…) — 응답·화면에 내보내지 않는다
    number: str = ""  # 출원번호(공개 번호 — 알 수 있을 때만)
    title: str
    applicant: str = ""  # 출원인 기관(사람 이름 없음)
    gist: str = ""  # 요지 — 검색 결과 글(초록·발췌) 그대로
    year: int | None = None
    source_label: str = ""
    url: str | None = None
    internal: bool = False


class PriorArtComparison(_M):
    """대비 분석 한 줄 — AI 가 쓰고 출처(그 특허의 표 글)와 대조한 것. 사람이 고칠 수 있다."""

    ref: str
    common: str = ""
    difference: str = ""


class PriorArtContent(_M):
    banner: str = REVIEW_BANNER
    source: PatentSource = Field(default_factory=PatentSource)
    basis: list[PatentBasis] = Field(default_factory=list)
    summary: list[str] = Field(default_factory=list)  # 조사 대상 기술 요약
    search: PriorArtSearch = Field(default_factory=PriorArtSearch)
    patents: list[PriorArtPatent] = Field(default_factory=list)
    comparisons: list[PriorArtComparison] = Field(default_factory=list)
    dropped: dict[str, int] = Field(default_factory=dict)
    ai: AiOutcome = Field(default_factory=AiOutcome)


# ── 직무발명 신고서 ───────────────────────────────────────
class DisclosureContent(_M):
    """값(`values`)은 항목 key → 글(text) 또는 문장 목록(paragraphs). 항목 key 는
    `rules.patents.DISCLOSURE_FORM` — 사내 양식 원본이 들어오면 같은 key 로 서식 등록할 수 있다.
    발명자·기여도(`inventors`·`contribution`)는 늘 빈칸이다."""

    banner: str = REVIEW_BANNER
    source: PatentSource = Field(default_factory=PatentSource)
    basis: list[PatentBasis] = Field(default_factory=list)  # 조사서에서 이어받은 과제 글
    values: dict[str, Any] = Field(default_factory=dict)
    empty: list[str] = Field(default_factory=list)  # AI 근거가 없어 비운 항목 key
    dropped: dict[str, int] = Field(default_factory=dict)
    ai: AiOutcome = Field(default_factory=AiOutcome)
    # 칸마다 그 칸을 쓴 프롬프트(또는 규칙 문장)에 사내 전용(internal) 자료가 들었나 — 칸 key 목록.
    # 외부 전송 범위(llm.yaml external_llm.include_internal)가 false 면 명세서의 외부 프롬프트에서
    # 이 칸들과 INTERNAL_CARRIERS 를 함께 뺀다
    internal_sections: list[str] = Field(default_factory=list)


# ── 명세서·청구항 ─────────────────────────────────────────
class RefSign(_M):
    """부호의 설명 한 줄."""

    sign: str
    name: str


class Claim(_M):
    n: int = Field(ge=1, le=999)
    kind: ClaimKind = "independent"
    refers: int | None = None  # 종속항이 인용하는 앞 청구항 번호
    text: str


class TermIssue(_M):
    """도면 부호·용어 일치 점검 문제 한 줄 (`rules.patent_terms`)."""

    code: str
    message: str
    sign: str = ""
    name: str = ""
    values: list[str] = Field(default_factory=list)  # 겹친 이름들 또는 겹친 부호들
    where: list[str] = Field(default_factory=list)  # 나온 곳(항목 이름·"청구항 n")


class SpecContent(_M):
    banner: str = REVIEW_BANNER
    source: PatentSource = Field(default_factory=PatentSource)
    basis: list[str] = Field(default_factory=list)  # 허용 글(신고서 값·과제 글) — 앱 칸
    sections: dict[str, list[str]] = Field(default_factory=dict)
    reference_signs: list[RefSign] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    check: list[TermIssue] = Field(default_factory=list)  # 마지막 저장 내용의 점검 결과
    checked_at: str = ""
    empty: list[str] = Field(default_factory=list)
    dropped: dict[str, int] = Field(default_factory=dict)
    ai: AiOutcome = Field(default_factory=AiOutcome)
