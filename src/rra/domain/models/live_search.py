"""[4] 실시간 자료 검색 — 설정·키워드·자료원별 결과·세션 요약 (ADR 0031).

입력 확인(②) 때 아이디어에서 국문·영문 키워드를 만들고 ScienceON·NTIS·OpenAlex 를 동시에 검색해
DB 에 public 으로 저장한다. 요약(`LiveSearchSummary`)은 REST·run 상태·manifest 에 나간다 — 본문
없음,
키워드는 화면용(manifest 에는 개수만).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# kipris_kr 은 2026-11-09 KIPRIS 키 투입 뒤 추가
LIVE_SOURCES: tuple[str, ...] = ("scienceon", "ntis", "openalex", "kipris_kr")
LiveSourceName = Literal["scienceon", "ntis", "openalex", "kipris_kr"]
# ok=검색 완료(0건 포함), timeout=제한 시간 초과로 건너뜀, ip_blocked=호출 IP 거부(NTIS),
# error=그 밖의 실패(예외 클래스명만 로그), off=설정에서 끔
# rate_limited: 자료원 호출 한도(일일 상한 근접·429)로 이번 세션은 건너뜀 (2026-11-09)
LiveSourceState = Literal["ok", "timeout", "ip_blocked", "error", "off", "rate_limited"]
# done=모든 자료원 ok(또는 off), partial=끝났지만 일부 자료원 실패, pending=아직 도는 중, off=기능
# 꺼짐
LiveStatus = Literal["done", "partial", "pending", "off"]
# user = 제안자가 ② 에서 고친 검색어 (ADR 0082)
KeywordOrigin = Literal["argon", "local", "rule", "none", "user"]
MAX_KEYWORDS = 5
MIN_KEYWORDS = 3


class LiveSourceConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    enabled: bool = True
    top_n: int = Field(default=30, ge=1, le=100)
    max_requests: int = Field(default=8, ge=1, le=40)  # 세션 하나의 요청 상한 (토큰 요청 포함)
    # 하루 호출 상한(요청 수). 넘기 직전이면 그 자료원만 rate_limited 로 건너뛴다. None 이면 없음
    # (KIPRIS, 2026-11-09)
    daily_cap: int | None = Field(default=None, ge=1)
    # 넓힌 검색어(ADR 0080)를 이 자료원에 몇 개까지 보낼지 — None 이면 widen.max_queries.
    # ScienceON 은 초당 1회·질의당 3회(논문·보고서·특허)라 2
    widen_queries: int | None = Field(default=None, ge=0, le=6)


class LiveWidenConfig(BaseModel):
    """긴 구 검색어로 결과가 적을 때 핵심어 1~2개로 넓혀 다시 찾는다 (ADR 0080).

    ScienceON·NTIS 는 검색어의 낱말을 모두 포함한 자료만 돌려준다(AND). 3~4 낱말 구는 0건이 되기
    쉽다. 넓힌 결과는 재순위 점수로 걸러 관련 없는 자료를 뺀다 — 재순위 모델이 없으면 넓히지
    않는다."""

    model_config = ConfigDict(frozen=True)

    enabled: bool = False
    min_results: int = Field(default=10, ge=1, le=100)  # 이보다 적게 받았을 때만 넓힌다
    max_queries: int = Field(default=4, ge=1, le=6)  # 자료원 하나에 보낼 넓힌 검색어 수
    per_query: int = Field(default=10, ge=1, le=50)  # 넓힌 검색어 하나에서 받을 후보 수
    # 거르기: 재순위 점수가 그 자료원 1위의 weak_ratio 미만이거나 min_score 미만이면 뺀다
    weak_ratio: float = Field(default=0.1, ge=0, le=1)
    min_score: float = Field(default=0.02, ge=0, le=1)
    # 이 자료원이 여기까지 쓴 시간이 이 값을 넘었으면 넓히지 않는다(전체 제한 시간 보호)
    start_before_seconds: float = Field(default=12.0, gt=0, le=120)
    # 혼자서는 검색어가 되지 못하는 넓은 낱말 — 이 낱말(로 시작하는 낱말)은 핵심어로 고르지 않는다
    skip_terms: tuple[str, ...] = ()


class LiveKeywordConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    # 외부 모델 단계(llm.yaml stages). 저장소 설정은 keywords(이름표 fast) — 그 단계가 없는 옛 설정
    # 사본도 돌도록 기본값은 review 로 둔다
    stage: str = "review"
    local_stage: str = "clarify"  # 동시에 묻는 로컬 모델. 빈 문자열이면 로컬 생략
    # 2026-12-15 (ADR 0085): 외부 모델과 로컬 모델에 동시에 묻는다. timeout_seconds 안에 외부 모델이
    # 답하면 그 결과, 늦으면 로컬 결과. local_timeout_seconds 는 로컬을 기다리는 상한(시작부터),
    # hard_timeout_seconds 는 로컬을 쓸 수 없을 때 외부 모델을 더 기다리는 상한 — 그 뒤가 규칙.
    timeout_seconds: float = Field(default=8.0, gt=0, le=60)
    local_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    hard_timeout_seconds: float = Field(default=15.0, gt=0, le=60)


class LiveSearchConfig(BaseModel):
    """config/live_search.yaml. 꺼져 있으면(enabled=false) 종전 동작(DB 만)."""

    model_config = ConfigDict(frozen=True)

    enabled: bool = False
    per_source_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    overall_timeout_seconds: float = Field(default=15.0, gt=0, le=120)
    wait_seconds: float = Field(default=15.0, ge=0, le=120)  # 결과가 필요한 곳에서 기다리는 상한
    cache_hours: float = Field(default=24.0, ge=0, le=24 * 30)
    ip_block_recheck_minutes: float = Field(default=60.0, ge=0)  # NTIS IP 거부 기록 뒤 재시도 간격
    session_ttl_minutes: float = Field(default=180.0, gt=0)
    max_sessions: int = Field(default=200, ge=1, le=5000)
    # 가짜 모드(RRA_FAKE_LLM)에서도 가짜 자료원으로 켤지 — 기본 끔(가짜 모드 e2e 의 고정 결과를
    # 지킨다)
    fake_mode: bool = False
    # 자료원마다 보낼 질의(키워드) 수 상한 — 기본 3(종전). 새로움 확인(ADR 0057,
    # config/novelty.yaml)이 넓힌다
    max_queries: int = Field(default=3, ge=1, le=MAX_KEYWORDS)
    widen: LiveWidenConfig = Field(default_factory=LiveWidenConfig)
    keywords: LiveKeywordConfig = Field(default_factory=LiveKeywordConfig)
    sources: dict[str, LiveSourceConfig] = Field(
        # 기본값: 종전 세 자료원 켬, kipris_kr 은 설정 파일이 켤 때만(키 투입 뒤) — 옛 설정과 호환
        default_factory=lambda: {
            name: LiveSourceConfig(enabled=name != "kipris_kr") for name in LIVE_SOURCES
        }
    )

    def source(self, name: str) -> LiveSourceConfig:
        return self.sources.get(name) or LiveSourceConfig(enabled=False)

    def enabled_sources(self) -> list[str]:
        return [n for n in LIVE_SOURCES if self.source(n).enabled]


class LiveKeywords(BaseModel):
    """국문(ScienceON·NTIS)·영문(OpenAlex) 검색어. 정책명·고유명사는 원문 그대로."""

    ko: list[str] = Field(default_factory=list)
    en: list[str] = Field(default_factory=list)
    origin: KeywordOrigin = "none"


class LiveSourceResult(BaseModel):
    source: LiveSourceName
    status: LiveSourceState
    count: int = 0  # 이 자료원에서 받은 문서 수 (정규화 뒤)
    new: int = 0  # 그중 DB 에 새로 저장한 수 (중복·기존 문서 제외)
    seconds: float = 0.0
    notice: str | None = None  # IP 거부 안내 등 사람에게 보일 짧은 문구 (비밀 없음)
    cached: bool = False  # 24 시간 캐시에서 왔다
    # 넓힌 검색어(ADR 0080): 긴 구로는 결과가 적어 핵심어 1~2개로 다시 찾았다.
    # widened = count 가운데 넓힌 검색어로 찾아 남긴 건수, widened_dropped = 관련도가 낮아 뺀
    # 건수(캐시에서 오면 모른다 = None)
    widened: int = 0
    widened_dropped: int | None = None
    widened_queries: list[str] = Field(default_factory=list)


class LiveSearchSummary(BaseModel):
    status: LiveStatus
    keywords: LiveKeywords = Field(default_factory=LiveKeywords)
    sources: list[LiveSourceResult] = Field(default_factory=list)
    doc_ids: list[str] = Field(default_factory=list)  # 이 세션의 실시간 결과(중복 정리 뒤 doc_id)
    session: str | None = None  # 세션 해시 12자 (제안자 이름·입력 원문 없음)

    def payload(self) -> dict[str, Any]:
        """REST 응답 모양 (web 이 이 모양을 본다)."""
        return {
            "status": self.status,
            "keywords": {"ko": list(self.keywords.ko), "en": list(self.keywords.en)},
            "sources": [
                {
                    "source": s.source,
                    "status": s.status,
                    "count": s.count,
                    "new": s.new,
                    "seconds": round(s.seconds, 2),
                    "notice": s.notice,
                    "cached": s.cached,
                    "widened": s.widened,
                    "widened_dropped": s.widened_dropped,
                    "widened_queries": list(s.widened_queries),
                }
                for s in self.sources
            ],
        }

    def manifest(self) -> dict[str, Any]:
        """manifest 용 — 상태·건수만 (키워드·본문 없음)."""
        return {
            "status": self.status,
            "session": self.session,
            "keyword_origin": self.keywords.origin,
            "keywords": {"ko": len(self.keywords.ko), "en": len(self.keywords.en)},
            "sources": [
                {
                    "source": s.source,
                    "status": s.status,
                    "count": s.count,
                    "new": s.new,
                    "seconds": round(s.seconds, 2),
                    "cached": s.cached,
                    "widened": s.widened,  # 건수만 (검색어는 싣지 않는다)
                }
                for s in self.sources
            ],
            "documents": len(self.doc_ids),
        }


def off_summary() -> LiveSearchSummary:
    return LiveSearchSummary(status="off")
