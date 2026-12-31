"""REST API — 보안 G. 프론트엔드(web/, React)가 쓰는 유일한 서버 API.

- 127.0.0.1:8000 기본 바인딩. 설정으로 바꿀 수 있으나 외부 공개는 HTTPS 역프록시 뒤에서만
  (deploy/README.md).
- 인증: 헤더 토큰(X-RRA-Token / Bearer) 또는 세션 쿠키(POST /v1/session). 쿠키 인증의 상태 변경
  요청은 X-RRA-CSRF 필수 (adapters/security). /healthz 와 정적 파일만 열려 있다.
- 오류는 전부 application/problem+json 에 한국어 detail. 본문 상한·보안 헤더·CORS 없음·업로드 없음.
- 정적 서빙: settings.static_dir(web/dist) 가 있으면 "/" 에서 SPA(index.html fallback). 같은 출처라
  CORS 가 필요 없고 CSP 는 인라인 스크립트 없이 동작하는 값이다.
- SSE(GET /v1/runs/{id}/events): 상태 조회와 같은 서비스(RunManager.status)를 주기적으로 읽어
  변화만 보낸다. 끊겨도 GET /v1/runs/{id} 로 복구할 수 있다.
- 모든 호출은 RunManager·PrecheckOverlap·DocumentRepository 로만 — CLI·MCP·UI 와 같은 application.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import secrets
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import ValidationError

from rra.application.ports import RunBusy, RunNotFound, TableFactRepository
from rra.application.ports.auth import BudgetExhausted
from rra.application.ports.renderer import RenderRejected
from rra.application.services import (
    ConfirmRejected,
    DailyLimitReached,
    QueueFull,
    RenderUnavailable,
    ReviewBudgetExhausted,
    RunNotResumable,
)
from rra.application.services.run_manager import (
    EditRejected,
    FeatureDisabled,
    FeedbackRejected,
    FinalizeRejected,
    RewriteRejected,
    WorkingConflict,
    WorkingRejected,
)
from rra.application.usecases.login import LoginFailed
from rra.application.usecases.similar_rows import default_choice_list, similar_count
from rra.domain.models import PrecheckResult, Principal, ProposalRequest, ProposerInfo
from rra.domain.models.live_search import LiveKeywords
from rra.domain.models.proposer import Person
from rra.domain.models.recommendation import MAX_TOTAL_RECOMMENDATIONS, ProjectRecommendation
from rra.domain.models.request import MAX_SEARCH_TERMS, validation_message
from rra.domain.models.review import EditRequest, EvidenceDecisionRequest
from rra.domain.models.run import ACTIVE, is_valid_run_id
from rra.domain.rules import agent_policy as policy
from rra.domain.rules import auth_policy
from rra.domain.rules.live_search import terms_signature, user_keywords
from rra.domain.rules.overlap import ALL_SOURCES, SOURCE_LABELS
from rra.domain.rules.photo_intake import PhotoSettings
from rra.domain.rules.precheck_view import GATE_BLOCKING, PENDING_JUDGMENT, RELEASED_NOTE
from rra.domain.rules.recommendation import (
    MAX_GATE_TITLES,
    apply_recommendation,
    card_request,
    recommendation_hint,
)
from rra.domain.rules.review_flow import InvalidTransition
from rra.domain.rules.run_title import ascii_filename, hwpx_filename
from rra.domain.rules.search_terms import (
    EMPTY_TERMS,
    chosen_user_rows,
    known_doc_ids,
    merge_display,
    terms_view,
)
from rra.domain.rules.similar_choice import (
    EVENT_APPLY,
    EVENT_GENERATE,
    apply_choices,
    choice_records,
    choice_signature,
    effective_blocking,
    idea_hash,
    session_key,
)
from rra.domain.rules.trust import UNTRUSTED_NOTICE
from rra.domain.rules.working_copy import CONFLICT_CODE, mark
from rra.entrypoints.api.cancellable import CANCELLED_STATUS, ClientCancelled, cancel_on_disconnect
from rra.entrypoints.api.choice_dedupe import ChoiceDedupe
from rra.entrypoints.api.context import ApiContext, ApiProblem
from rra.entrypoints.api.edit_ai_routes import register as register_edit_ai_routes
from rra.entrypoints.api.ext import block_prefixes, register_all
from rra.entrypoints.api.health_view import with_ops
from rra.entrypoints.api.local_review_routes import register as register_local_review_routes
from rra.entrypoints.api.photo_routes import register as register_photo_routes
from rra.entrypoints.api.problem_card_routes import register as register_problem_card_routes
from rra.entrypoints.api.problem_text import (
    OverlapUnconfirmed,
    overlap_unconfirmed_response,
    plain_detail,
)
from rra.entrypoints.api.progress_routes import register as register_progress_routes
from rra.entrypoints.api.progress_routes import register_recommend_stream
from rra.entrypoints.api.project_routes import PREFIXES as PROJECT_PREFIXES
from rra.entrypoints.api.project_routes import register as register_project_routes
from rra.entrypoints.api.recommend_switch import (
    ModeChanged,
    check_mode_unchanged,
    mode_changed_response,
)
from rra.entrypoints.api.routes_format import register_format_routes
from rra.entrypoints.api.schemas import (
    ConfirmIn,
    FeedbackIn,
    FigureActionIn,
    FigureAddIn,
    FigureTechniquesIn,
    FinalizeIn,
    PolishIn,
    RecommendationApplyIn,
    RecommendMoreIn,
    RevertIn,
    RewriteApplyIn,
    RunIn,
    SearchIn,
    SectionAnswersIn,
    SessionIn,
    StructureIn,
    StructureMergeIn,
    WorkingIn,
)
from rra.entrypoints.api.schemas_editai import PolicySuggestionsIn
from rra.entrypoints.api.search_routes import register as register_search_routes
from rra.entrypoints.views import (
    alerts_payload,
    brief_payload,
    chunks_payload,
    comparison_payload,
    content_disposition,
    diff_payload,
    differentiation_payload,
    draft_payload,
    evidence_items_payload,
    facts_payload,
    figures_payload,
    judgment_payload,
    live_search_payload,
    notice_matches_payload,
    ntis_insights_payload,
    policy_suggestions_payload,
    polish_payload,
    recommendation_preview_payload,
    recommendations_payload,
    register_techniques,
    related_research_payload,
    render_check_payload,
    review_payload,
    rewrite_payload,
    run_state_payload,
    structure_payload,
    submit_check_payload,
    technique_outcome_payload,
    usage_payload,
    version_payload,
    versions_payload,
)
from rra.entrypoints.views_editai import clarify_off_payload, clarify_payload
from rra.entrypoints.views_projects import PROJECT_FIELDS

API_VERSION = "v1"
DEFAULT_K = 5
MAX_K = 20
MAX_ORGS = 10
USER_ROWS_MAX = 200  # 고친 검색어로 본 표시용 행 메모 수 (ADR 0082)
HWPX_MEDIA_TYPE = "application/hwp+zip"
PROBLEM_JSON = "application/problem+json"
SSE_MAX_SEC = 30 * 60
# 창이 아는 임시 저장의 표식 (ADR 0143) — 없으면 견주지 않는다
Seen = Annotated[str | None, Query(max_length=40)]
_TITLES = {
    400: "잘못된 요청",
    401: "인증 필요",
    403: "권한 없음",
    404: "없음",
    409: "상태 충돌",
    413: "본문 너무 큼",
    422: "입력 오류",
    429: "요청 과다",
    499: "요청 취소",
    503: "사용 불가",
}

auth_log = logging.getLogger("rra.api.auth")
logger = logging.getLogger("rra.api")


def _clean(text: str) -> str:
    """제어문자 제거 — JSON 소비자가 터미널·로그에 그대로 찍어도 안전하게."""
    return "".join(ch for ch in text if ch >= " " or ch in "\n\t")


def problem_response(
    status: int, detail: str, headers: dict[str, str] | None = None, code: str | None = None
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": "about:blank",
        "title": _TITLES.get(status, "오류"),
        "status": status,
        "detail": plain_detail(detail),  # 상태 이름·설정 파일 이름 같은 내부 문구를 걸러 낸다
    }
    if code:
        body["code"] = code  # 화면이 갈래를 나누는 값 (문구가 아니다)
    return JSONResponse(
        body,
        status_code=status,
        headers=headers,
        media_type=PROBLEM_JSON,
    )


def _origin_host(origin: str) -> str:
    """`https://host[:port]` → `host[:port]` 소문자. 비어 있으면 ""."""
    from urllib.parse import urlsplit

    value = (origin or "").strip()
    return urlsplit(value).netloc.lower() if value else ""


class SessionAuth:
    """POST/DELETE /v1/session 이 쓰는 토큰 검사·세션 저장소. 조립이 넘긴다 (adapters/security)."""

    def __init__(self, token: str, sessions: Any):
        self.token = token
        self.sessions = sessions

    def token_ok(self, presented: str) -> bool:
        import secrets

        return bool(self.token) and secrets.compare_digest(presented.strip(), self.token)


def _named_events(prev: Any, current: Any) -> list[tuple[str, dict[str, Any]]]:
    """SSE 이름 있는 이벤트 — 화면이 팝업·단계 표시를 여는 신호 (state 이벤트와 함께 보낸다).

    pipeline_step(단계 상태 변화), draft_written(v1), draft_ready(③ 끝 — 편집 팝업), version_saved,
    final_review_ready(⑤ 끝 — 최종 검토 팝업).
    """
    out: list[tuple[str, dict[str, Any]]] = []
    done, total = current.progress
    before = {s.name: s.status for s in prev.steps} if prev is not None else {}
    for step in current.steps:
        if before.get(step.name) != step.status and step.status != "pending":
            out.append(
                (
                    "pipeline_step",
                    {
                        "run_id": current.run_id,
                        "step": step.name,
                        "status": step.status,
                        "progress": [done, total],
                    },
                )
            )
    prev_version = prev.draft_version if prev is not None else 0
    if prev_version < 1 <= current.draft_version:
        out.append(("draft_written", {"run_id": current.run_id, "version": 1}))
    if prev is not None and prev.status != current.status:
        if current.status == "drafted":
            out.append(
                ("draft_ready", {"run_id": current.run_id, "version": current.draft_version})
            )
        if current.status == "final_reviewed":
            out.append(
                (
                    "final_review_ready",
                    {"run_id": current.run_id, "final_reviews": current.final_reviews},
                )
            )
    if prev is not None and current.draft_version > max(prev.draft_version, 1):
        generating = prev.status in ("running", "draft_reviewing") and current.draft_version <= 2
        if not generating:
            out.append(
                ("version_saved", {"run_id": current.run_id, "version": current.draft_version})
            )
    return out


MORE_NONE = "이미 보인 안과 다른 새 안을 만들지 못했습니다 — 다시 시도하십시오."
MORE_FAILED = "과제안을 더 만들지 못했습니다 — 다시 시도하십시오."
# 새 과제안 갈래(ADR 0057)는 [더 만들기]·미리보기 적용이 없다
# — 화면은 [과제안 다시 만들기]·[이 과제명으로 진행]
NOVEL_NO_MORE = "새 과제안은 [과제안 다시 만들기]로 새로 받습니다."
NOVEL_NO_APPLY = "새 과제안은 [이 과제명으로 진행]으로 가제 칸에 넣습니다."
_NOVELTY_ROWS = "_novelty_rows"  # _recommend → 부른 쪽 내부 칸 (응답에 나가지 않는다)


class RecommendationSessions:
    """precheck 세션 단위의 추천 결과 보관 — id(무작위) → (입력, 결과). 메모리에만, 최근 MAX 건.

    초안 생성 때 POST /v1/runs 의 recommendation_id 로 run 에 복사한다 (recommendations.json).
    """

    MAX = 200

    def __init__(self) -> None:
        self._items: dict[str, tuple[ProposalRequest, Any]] = {}

    def put(self, req: ProposalRequest, result: Any) -> str:
        rec_id = secrets.token_hex(12)
        self._items[rec_id] = (req, result)
        while len(self._items) > self.MAX:
            self._items.pop(next(iter(self._items)))
        return rec_id

    def get(self, rec_id: str) -> tuple[ProposalRequest, Any] | None:
        return self._items.get(rec_id)

    def replace(self, rec_id: str, req: ProposalRequest, result: Any) -> None:
        """[차별화 과제안 더 만들기] — 같은 id 에 보탠 결과를 둔다(번호가 이어진다)."""
        self._items[rec_id] = (req, result)


def create_app(
    *,
    manager: Any,
    precheck: Any,
    repo: Any,
    user: str,
    middlewares: list[tuple[type, dict[str, Any]]],
    query_max_chars: int = 500,
    differentiate: Any | None = None,
    recommend: Any | None = None,
    recommend_auto: bool = True,
    clarify: Any | None = None,
    structure: Any | None = None,
    compare: Any | None = None,
    brief: Any | None = None,
    on_shutdown: Callable[[], Any] | None = None,
    session_auth: SessionAuth | None = None,
    public_origin: str = "",
    static_dir: Path | None = None,
    sse_poll_sec: float = 1.0,
    fake_mode: bool = False,
    snapshot_status: Callable[[], dict[str, Any]] | None = None,
    policy_suggest: Any | None = None,
    policy_cards: Any | None = None,
    notice_match: Any | None = None,
    notice_snapshot_status: Callable[[], dict[str, Any]] | None = None,
    ntis_insights: Any | None = None,
    login: Any | None = None,
    auth_limits: dict[str, int] | None = None,
    trust_cf: bool = False,
    trust_forwarded: bool = False,
    guest_services: dict[str, Any] | None = None,
    client_ip: Callable[..., str] | None = None,
    version: dict[str, Any] | None = None,
    llm_health: Callable[[], dict[str, Any]] | None = None,
    ops_status: Any | None = None,  # OpsStatusPort (build_ops_status) — tunnel·llm.local
    guest_ai_budget: Any
    | None = None,  # 공용 계정 하루 AI 호출 카운터 (ADR 0069) — /healthz 표시용
    usage: Callable[[], dict[str, int]] | None = None,  # 오늘 사용량(숫자만, ADR 0070)
    availability_notices: Callable[[], dict[str, str]] | None = None,
    live_search: Any | None = None,
    polish: Any | None = None,
    choice_log: Any | None = None,
    problem_diagnosis: Any | None = None,  # ADR 0065 문제 정의 카드 진단
    card_editor: Any | None = None,
    card_pin: Any | None = None,  # 확인한 문제 정의 카드 고정(계약 problem-card.md 4.4절)
    photo_staging: Any | None = None,  # 현황 사진 보관함 올리기 (ADR 0086, usecases.photos)
    # ── 과제 폴더·확장 지점 (ADR 0092) ──
    projects: Any | None = None,  # ProjectManager — None 이거나 꺼져 있으면 /v1/projects… 는 404
    forms: dict[str, Any] | None = None,  # {서식 id: FormSpec}
    form_renderer: Any | None = None,  # FormRendererPort
    list_forms: Any | None = None,  # ListForms (서식 목록의 양식 원본 상태)
    notifier: Any | None = None,
    daily_jobs: Any | None = None,  # 하루 한 번 할 일(알림용, ADR 0093) — ctx.add_daily_job
    backup_watch: Any | None = None,  # 빠진 정기 백업 따라잡기 (ADR 0129)
    photo_audit: Any | None = None,  # 주간 사진 점검 (ADR 0144)
    photo_sweep: Any | None = None,  # 하루 한 번 사진 정리 — async fn(today) (ADR 0154)
    extensions: dict[str, Any] | None = None,  # {기능 이름: 서비스 또는 None(꺼짐)}
    route_ext_package: str | None = None,  # REST 확장 패키지 (기본 rra.entrypoints.api.ext)
    today: Callable[[], Any] | None = None,  # 오늘 날짜 (시험용 시계)
) -> FastAPI:
    """조립된 서비스로 앱을 만든다. 기본 조립은 composition.build_api().

    로그인(레인 A): `login`(usecases.login.Login) 이 있으면 POST /v1/session 이 직원(사번)·공용
    계정(아이디·비밀번호)도 받는다. `user` 는 관리 토큰(admin) 의 run 저장소 키(기존 run 이 있는
    곳). 직원·공용 계정은 가명 ID 의 키(auth_policy.run_user) 로 격리되고 남의 run 은 404.
    `guest_services` 는 공용 계정용 서비스 묶음(internal 제외 저장소) — 키는 이 함수의 인자 이름.
    """
    services: dict[str, Any] = {
        "repo": repo,
        "precheck": precheck,
        "differentiate": differentiate,
        "recommend": recommend,
        "compare": compare,
        "brief": brief,
        "policy_suggest": policy_suggest,
        "policy_cards": policy_cards,
        "notice_match": notice_match,
        "ntis_insights": ntis_insights,
    }
    limits = dict(auth_limits or {})
    daily = auth_policy.DailyLimits(
        guest_runs_per_day=int(limits.get("guest_runs_per_day", 10)),
        staff_runs_per_day=int(limits.get("staff_runs_per_day", 20)),
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if daily_jobs is not None:
            daily_jobs.start()  # 주기 확인 — 조립이 켰을 때만(가짜 모드·시험은 켜지 않는다)
        if backup_watch is not None:
            backup_watch.start()  # 뒤에서 돈다 — 앱이 뜨는 것을 늦추지 않는다
        if photo_audit is not None:
            photo_audit.start()
        yield
        if photo_audit is not None:
            await photo_audit.stop()
        if backup_watch is not None:
            await backup_watch.stop()
        if daily_jobs is not None:
            daily_jobs.stop()
        close_notifier = getattr(notifier, "close", None)
        if callable(close_notifier):
            # 뒤에서 보내는 메일 — 보내는 중인 것은 잠깐 기다리고 남은 것은 취소·기록 (ADR 0093)
            await close_notifier()
        if on_shutdown is not None:
            result = on_shutdown()
            if hasattr(result, "__await__"):
                await result

    if hasattr(manager, "technique_catalog"):
        register_techniques(manager.technique_catalog())  # [11] 기법 이름·종류 (화면 표시)
    app = FastAPI(
        title="rra",
        version=API_VERSION,
        docs_url=None,  # 문서 UI 없음 (CSP default-src 'none' 과도 맞지 않는다)
        redoc_url=None,
        openapi_url=None,  # 스키마는 `rra api schema` 로 파일로 내보낸다
        lifespan=lifespan,
    )
    app.state.fake_mode = fake_mode
    for cls, kwargs in middlewares:  # 바깥쪽부터: 헤더 → 본문 상한 → 인증 순서가 되도록 역순 등록
        app.add_middleware(cls, **kwargs)

    # ── 오류 = problem+json ─────────────────────────────
    @app.exception_handler(HTTPException)
    async def _http(_req: Request, exc: HTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else "요청을 처리할 수 없습니다."
        return problem_response(exc.status_code, detail, headers=dict(exc.headers or {}))

    @app.exception_handler(ValidationError)
    async def _validation(_req: Request, exc: ValidationError) -> JSONResponse:
        return problem_response(422, validation_message(exc))

    @app.exception_handler(FeatureDisabled)
    async def _disabled(_req: Request, exc: FeatureDisabled) -> JSONResponse:
        return problem_response(503, str(exc))

    @app.exception_handler(ReviewBudgetExhausted)
    async def _review_budget(_req: Request, exc: ReviewBudgetExhausted) -> JSONResponse:
        return problem_response(409, str(exc))

    @app.exception_handler(BudgetExhausted)
    async def _budget(_req: Request, exc: BudgetExhausted) -> JSONResponse:
        return problem_response(
            503, "외부 LLM 의 오늘 호출 상한에 이르렀습니다 — 내일 다시 시도하십시오."
        )

    @app.exception_handler(ModeChanged)
    async def _mode_changed(_req: Request, exc: ModeChanged) -> JSONResponse:
        # ② 선택이 바뀌어 과제안 갈래가 달라짐 (레인 B, ADR 0061) — 409 + code=mode_changed
        return mode_changed_response(exc)

    @app.exception_handler(OverlapUnconfirmed)
    async def _overlap_unconfirmed(_req: Request, exc: OverlapUnconfirmed) -> JSONResponse:
        return overlap_unconfirmed_response(exc)

    @app.exception_handler(ClientCancelled)
    async def _cancelled(_req: Request, _exc: ClientCancelled) -> JSONResponse:
        # 브라우저는 이미 떠났다 — 받을 사람은 없지만 접근 로그에 499 로 남는다
        return problem_response(CANCELLED_STATUS, "요청을 취소했습니다.")

    @app.exception_handler(WorkingConflict)
    async def _working_conflict(_req: Request, exc: WorkingConflict) -> JSONResponse:
        return problem_response(409, str(exc), code=CONFLICT_CODE)

    @app.exception_handler(ApiProblem)
    async def _api_problem(_req: Request, exc: ApiProblem) -> JSONResponse:
        return problem_response(exc.status, exc.detail, code=exc.code)

    @app.exception_handler(RequestValidationError)
    async def _request_validation(_req: Request, exc: RequestValidationError) -> JSONResponse:
        # 도메인 모델(ProposalRequest 등)의 검증 메시지를 CLI·UI·MCP 와 같은 문구로 돌려준다
        return problem_response(422, validation_message(exc.errors()))

    def _run_id(value: str) -> str:
        if not is_valid_run_id(value):
            raise HTTPException(404, "제안서를 찾을 수 없습니다.")
        return value

    def _titles() -> dict[str, str]:
        return getattr(getattr(manager.generate, "rules", None), "titles", None) or {}

    async def _citations(owner: str, rid: str) -> list[Any]:
        """검토 의견 글의 내부 번호를 제목으로 바꿀 인용 문서 (ADR 0040). 실패하면 빈 목록 — 번호는
        지운다."""
        try:
            return list((await manager.get_draft(owner, rid)).citations)
        except Exception:  # noqa: BLE001 — 표시용 보조 정보
            return []

    async def _review_out(owner: str, rid: str, review: Any) -> dict[str, Any]:
        return {
            "notice": UNTRUSTED_NOTICE,
            **review_payload(
                review,
                clean=_clean,
                citations=await _citations(owner, rid),
                section_titles=_titles(),
            ),
        }

    def _title(state: Any) -> str | None:
        """항목 2 — 화면 머리·목록의 연구과제명 (LLM 문장이므로 비신뢰 정리)."""
        if not hasattr(manager, "run_title"):
            return None
        return _clean(manager.run_title(state)) or None

    def _task_type(state: Any) -> str | None:
        """목록·홈 표의 과제유형 이름 (앱 목록 값이라 비신뢰 아님). 없으면 None."""
        if not hasattr(manager, "run_task_type"):
            return None
        return manager.run_task_type(state) or None

    # ── 로그인 주체·소유자 (레인 A) ───────────────────────
    def _who(request: Request) -> Principal:
        found = getattr(request.state, "rra_principal", None)
        return found if isinstance(found, Principal) else auth_policy.admin_principal()

    def _owner_key(request: Request) -> str:
        who = _who(request)
        return user if who.is_admin else auth_policy.run_user(who)

    async def _own(request: Request, run_id: str) -> tuple[str, str]:
        """(소유자 키, run_id). 관리자는 모든 run(소유자를 찾는다), 그 외는 자기 run 만 — 남의
        run·없는 run 은 같은 404."""
        rid = _run_id(run_id)
        who = _who(request)
        if who.is_admin:
            owner = manager.find_owner(rid) if hasattr(manager, "find_owner") else user
            if owner is None:
                raise HTTPException(404, "제안서를 찾을 수 없습니다.")
            return owner, rid
        return auth_policy.run_user(who), rid

    def _svc(request: Request, name: str) -> Any:
        """공용 계정이면 internal 을 뺀 서비스, 아니면 기본 서비스."""
        if guest_services is not None and _who(request).kind == "guest":
            return guest_services.get(name, services[name])
        return services[name]

    def _test_kwargs(request: Request) -> dict[str, Any]:
        """시험 계정 세션이면 과제안 유스케이스에 `test=True` — 측정 줄에만 `test: true` 가 붙는다
        (ADR 0056 2026-11-04 덧붙임). 아니면 빈 인자라 기존 호출과 같다."""
        return {"test": True} if _who(request).test else {}

    def _ip(request: Request) -> str:
        found = getattr(request.state, "rra_client_ip", None)  # 미들웨어가 채운 값 (레인 W)
        if found:
            return str(found)
        if client_ip is not None:
            return client_ip(request, trust_cf=trust_cf, trust_forwarded=trust_forwarded)
        return (request.client.host if request.client else "") or "unknown"

    # ── 기능 확장이 받는 문맥 (ADR 0092) ───────────────────
    projects_on = projects is not None and bool(getattr(projects, "enabled", True))
    built = dict(extensions or {})
    ctx = ApiContext(
        api_version=API_VERSION,
        who=_who,
        owner_key=_owner_key,
        clean=_clean,
        problem=lambda status, detail, code=None: problem_response(status, detail, code=code),
        own_run=_own,
        runs=manager,
        projects=projects if projects_on else None,
        forms=dict(forms or {}),
        form_renderer=form_renderer,
        notifier=notifier,
        daily_jobs=daily_jobs,
        services={name: svc for name, svc in built.items() if svc is not None},
        features={"projects": projects_on, **{n: svc is not None for n, svc in built.items()}},
        fake=fake_mode,
        reserved_fields=PROJECT_FIELDS,
        **({"today": today} if today is not None else {}),
    )
    app.state.api_context = ctx
    if photo_sweep is not None:
        ctx.add_daily_job("photo_sweep", photo_sweep, label="사진 보관함 정리")

    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        """인증 없이. `version` 은 배포된 커밋·시각(공개 저장소 해시, 비밀 없음) — 화면 하단
        표시용. `llm` 은 Argon 연결 상태 {gemini: ok|key_invalid|quota|unavailable|unknown, since}
        — 열거값·시각만(주소·모델명·오류 문구·건수 없음, ADR 0055). 화면 위 알림 띠가 읽는다.
        `login` 은 공용 계정 잠금 여부 {guest: ok|locked} — 열거값만(아이디·횟수·남은 시간 없음,
        ADR 0068). `guest_ai` 는 공용 계정의 하루 AI 호출 상한 도달 여부 ok|capped (ADR 0069,
        상한을 0 으로 두면 늘 ok). `usage` 는 오늘 센 호출 수 {guest_ai_calls, gemini_calls,
        figure_images, kipris_calls} — 숫자만(아이디·접속 주소·내용 없음, ADR 0070)."""
        out: dict[str, Any] = {"status": "ok"}
        if version is not None:
            out["version"] = version
        if llm_health is not None:
            out["llm"] = llm_health()
        with_ops(out, ops_status)  # tunnel·llm.local (계약 healthz-status.md, 상태 파일만 읽는다)
        if login is not None and hasattr(login, "lock_state"):
            out["login"] = login.lock_state()
        if guest_ai_budget is not None:
            out["guest_ai"] = "capped" if guest_ai_budget.exhausted() else "ok"
        if usage is not None:
            try:
                out["usage"] = {str(k): int(v) for k, v in usage().items()}
            except (OSError, ValueError, TypeError):  # 사용량 칸 때문에 상태 확인이 죽지 않게
                pass
        # 기능 스위치 {기능 이름: 켜짐} — 이름과 참/거짓만 (ADR 0092). 화면이 꺼진 기능을 숨긴다
        out["features"] = {name: bool(on) for name, on in sorted(ctx.features.items())}
        # 알림 메일을 보낼 수 있는가 — 참/거짓만(설정 이름·값 없음, ADR 0093)
        mail_ready = getattr(notifier, "mail_ready", None)
        if isinstance(mail_ready, bool):
            out["notify"] = {"mail": mail_ready}
        return out

    # ── 세션 ────────────────────────────────────────────
    public_host = _origin_host(public_origin)

    @app.post(f"/{API_VERSION}/session")
    async def session_login(body: SessionIn, request: Request) -> JSONResponse:
        """로그인 → httpOnly·SameSite=Strict 세션 쿠키 + CSRF 토큰. 본문 kind:
        token(관리 토큰) | staff(사번) | guest(아이디·비밀번호). 값은 본문으로만(URL·로그 금지).
        실패 메시지는 종류를 가리지 않고 하나. 잠금·지연(관리 토큰은 IP·전체만)은 usecases.login."""
        if session_auth is None:
            raise HTTPException(
                401, "인증 토큰이 맞지 않습니다.", headers={"www-authenticate": "Bearer"}
            )
        principal: Principal
        mark: str | None = auth_policy.ADMIN_MARK
        token_fail = HTTPException(
            401, "인증 토큰이 맞지 않습니다.", headers={"www-authenticate": "Bearer"}
        )
        if body.kind == "token" and login is None:  # 로그인 유스케이스 없는 조립 — 토큰 비교만
            if not session_auth.token_ok(body.token or ""):
                raise token_fail
            principal = auth_policy.admin_principal()
        elif login is None:
            raise HTTPException(401, auth_policy.LOGIN_FAILED_MESSAGE)
        else:
            try:
                if body.kind == "token":  # 계정 키 없이 접속자 IP·전체 지연만 (usecases.login)
                    ok = session_auth.token_ok(body.token or "")
                    result = login.token(ok, ip=_ip(request))
                elif body.kind == "staff":
                    result = login.staff(body.staff_no or "", ip=_ip(request))
                else:
                    result = login.guest(body.id or "", body.password or "", ip=_ip(request))
            except LoginFailed as exc:
                # 사번·아이디·토큰 값은 남기지 않는다 — 종류·접속자 IP 만 (접속 장애 진단용)
                auth_log.info("api.login.fail kind=%s ip=%s", body.kind, _ip(request) or "-")
                for line in exc.log_lines:  # 잠금 시작·잠긴 뒤 시도·전체 지연 (값 없음)
                    auth_log.warning("%s", line)
                if exc.delay_sec > 0:
                    await asyncio.sleep(exc.delay_sec)
                if body.kind == "token":
                    raise token_fail from exc
                raise HTTPException(401, auth_policy.LOGIN_FAILED_MESSAGE) from exc
            if result.delay_sec > 0:
                await asyncio.sleep(result.delay_sec)
            principal, mark = result.principal, result.mark
        session = session_auth.sessions.create(principal)
        response = JSONResponse(
            {
                "csrf": session.csrf,
                "expires_in": session_auth.sessions.ttl,
                "kind": principal.kind,
                "label": auth_policy.kind_label(principal.kind),
                "account": mark,
            }
        )
        host = (request.headers.get("host") or "").strip().lower()  # Secure: https 또는 공개 주소
        response.set_cookie(
            "rra_session",
            session.id,
            httponly=True,
            samesite="strict",
            secure=request.url.scheme == "https" or (bool(public_host) and host == public_host),
            path="/",
            max_age=session_auth.sessions.ttl,
        )
        return response

    @app.get(f"/{API_VERSION}/session")
    async def session_get(request: Request) -> dict[str, Any]:
        """현재 로그인 종류만 (가명 ID·사번 없음) + 열려 있는 로그인 방식."""
        who = _who(request)
        options = login.status() if login is not None else {}
        # 화면이 쥔 csrf 가 이 쿠키의 세션 것인가 — 창이 아직 자기 로그인의 것인지 (ADR 0142)
        mine = (
            session_auth.sessions.get(request.cookies.get("rra_session")) if session_auth else None
        )
        current = mine is not None and mine.csrf == request.headers.get("x-rra-csrf")
        label = auth_policy.kind_label(who.kind)
        return {"kind": who.kind, "label": label, "current": current, **options}

    @app.delete(f"/{API_VERSION}/session", status_code=204)
    async def session_logout(request: Request) -> Response:
        if session_auth is not None:
            session_auth.sessions.drop(request.cookies.get("rra_session"))
        response = Response(status_code=204)
        response.delete_cookie("rra_session", path="/")
        return response

    # ── 자료원·검색·사전 점검 ───────────────────────────
    @app.get(f"/{API_VERSION}/sources/status")
    async def sources_status() -> dict[str, Any]:
        status = await repo.source_status()
        # 자료원별 차단 안내 (IP 거부 등, 레인 I) — 적재·사전 점검·sources check 가 기록한 문구
        notices = availability_notices() if availability_notices is not None else {}
        rows = [
            {
                "source": s,
                "label": SOURCE_LABELS.get(s, s),
                "count": int(status.get(s, {}).get("count", 0)),
                "last_ingested": status.get(s, {}).get("last_ingested"),
                "notice": _clean(notices[s]) if notices.get(s) else None,
            }
            for s in ALL_SOURCES
        ]
        if snapshot_status is not None:  # 공사 홈페이지 자료: <수집일> 기준 스냅샷
            snap = snapshot_status()
            for row in rows:
                if row["source"] == "korail_web":
                    row["snapshot"] = snap.get("snapshot")
                    row["snapshot_items"] = int(snap.get("items") or 0)
                    row["snapshot_label"] = (
                        f"공사 홈페이지 자료: {snap['snapshot']} 기준 스냅샷"
                        if snap.get("snapshot")
                        else "공사 홈페이지 자료: 스냅샷 없음"
                    )
        if notice_snapshot_status is not None:  # 정부 R&D 공고: <수집일> 기준 스냅샷 (P2-7)
            snap = notice_snapshot_status()
            for row in rows:
                if row["source"] == "rnd_notice":
                    row["snapshot"] = snap.get("snapshot")
                    row["snapshot_items"] = int(snap.get("items") or 0)
                    row["snapshot_label"] = (
                        f"정부 R&D 공고: {snap['snapshot']} 기준 스냅샷"
                        if snap.get("snapshot")
                        else "정부 R&D 공고: 스냅샷 없음"
                    )
        return {"sources": rows}

    recommendation_sessions = RecommendationSessions()
    # 선택 기록 중복 한 줄 — 세션(주체 + 아이디어)마다 마지막 서명, 메모리에만 (ADR 0056 후속)
    choice_dedupe = ChoiceDedupe()

    async def _recommend(
        request: Request,
        req: ProposalRequest,
        alerts: list[Any],
        *,
        similar_only: bool = False,
        core_keywords: list[str] | None = None,
        progress: Any | None = None,
    ) -> dict[str, Any]:
        svc = _svc(request, "recommend")
        mark = _test_kwargs(request)
        if progress is not None:  # SSE 진행 콜백 (레인 A, ADR 0060) — 없으면 종전 호출 그대로
            mark = {**mark, "progress": progress}
        if similar_only:
            extra = {"core_keywords": core_keywords} if core_keywords else {}
            result = await svc(req, alerts, similar_only=True, **extra, **mark)
        else:
            result = await svc(req, alerts, **mark)
        result = await _with_gate_titles(request, req, result)
        rec_id = recommendation_sessions.put(req, result)
        out = {
            "id": rec_id,
            **recommendations_payload(result, clean=_clean, card=req.problem_card),
        }
        # ADR 0057 — 새로움 확인에서 새로 걸린 유사 과제(differentiate 로 되돌림)는 ② 표에 더한다.
        # 응답 최상위 alerts 에 합치는 것은 부른 쪽(_with_novelty_rows) — 여기는 행만 넘긴다
        out[_NOVELTY_ROWS] = list(getattr(result, "novelty_alerts", []) or [])
        return out

    async def _gate_rows(request: Request, req: ProposalRequest) -> list[Any]:
        """생성 게이트 — 이 입력으로 생성하면 확인(acknowledged)이 필요한 과제. 판정 기록이 있으면
        그 결과, 없으면 규칙 판정(LLM 없음). [관련 없음] 으로 고른 행은 뺀다."""
        alerts = list(await _svc(request, "precheck")(req))
        shown, _ = apply_choices(alerts, req.choice_map())
        return [a for a in shown if a.blocking]

    async def _with_gate_titles(request: Request, req: ProposalRequest, result: Any) -> Any:
        """추천 과제안마다 "이 안을 고르면 생성 때 확인이 필요한 과제" 를 미리 본다 (ADR 0076).
        제안자가 고른 뒤의 입력(`card_request`)으로 생성 게이트와 같은 판정 — 걸리면 그 과제 제목을
        카드에 싣는다(빼지는 않는다 — AI 가 '같다' 로 본 안은 유스케이스가 이미 뺐다). novel 갈래는
        과제명만 바꾸므로 여기서 보지 않는다(② [다음] 이 본다)."""
        recs = list(getattr(result, "recommendations", None) or [])
        if not recs or getattr(result, "mode", "differentiate") == "novel":
            return result
        out = []
        for rec in recs:
            if not isinstance(rec, ProjectRecommendation):
                return result
            try:
                rows = await _gate_rows(request, card_request(req, rec))
            except Exception:  # noqa: BLE001 — 미리 보기 실패는 추천을 막지 않는다 (② [다음] 이 다시 본다)
                logger.warning("api.recommend.gate_check_failed")
                rows = []
            titles = [a.title for a in rows[:MAX_GATE_TITLES]]
            out.append(rec.model_copy(update={"gate_titles": titles}))
        return result.model_copy(update={"recommendations": out})

    def _with_novelty_rows(
        rec: dict[str, Any] | None, alerts: list[Any]
    ) -> tuple[dict[str, Any] | None, list[Any]]:
        """과제안 응답에서 새로 걸린 행을 꺼내 알림 목록 뒤에 더한다(같은 doc_id 는 한 번)."""
        if rec is None:
            return None, alerts
        rows = rec.pop(_NOVELTY_ROWS, [])
        seen = {a.doc_id for a in alerts}
        return rec, [*alerts, *(a for a in rows if a.doc_id not in seen)]

    async def _live(request: Request, req: ProposalRequest) -> Any | None:
        """[4] 실시간 검색 세션 시작(또는 이어 쓰기) + 최대 wait_seconds 기다림. 꺼져 있으면
        None."""
        if live_search is None:
            return None
        return await live_search.prepare(_owner_key(request), req)

    # ② 검색어 고치기 (ADR 0082): (제안 내용 + 고친 검색어) → 그 검색어로 본 표시용 행. 차단 판정의
    # 행(제안 내용만)과 `merge_display` 로 합쳐 보인다 — 프로세스 안 메모, 없으면 내용 판정의 행만
    user_rows: OrderedDict[str, list[Any]] = OrderedDict()

    def _terms_key(request: Request, req: ProposalRequest) -> str:
        # 공용 계정이 internal 을 뺀 저장소를 쓰는 설정이면 메모도 따로 둔다 — 사번 계정이 본 행이
        # 같은 글·같은 검색어의 공용 계정 화면에 섞이지 않게
        scope = "guest" if guest_services is not None and _who(request).kind == "guest" else ""
        body = f"{scope}\n{req.search_text()}\n{terms_signature(req)}"
        return hashlib.sha256(body.encode("utf-8")).hexdigest()

    def _remember_user_rows(request: Request, req: ProposalRequest, rows: list[Any]) -> None:
        key = _terms_key(request, req)
        user_rows[key] = rows
        user_rows.move_to_end(key)
        while len(user_rows) > USER_ROWS_MAX:
            user_rows.popitem(last=False)

    def _display_rows(request: Request, req: ProposalRequest, alerts: list[Any]) -> list[Any]:
        """고친 검색어가 있으면 그 검색어로 본 행을 합친다. 차단 여부는 alerts(제안 내용만)의 것."""
        if req.search_terms is None or user_keywords(req) is None:
            return alerts
        rows = user_rows.get(_terms_key(request, req))
        return alerts if rows is None else merge_display(alerts, rows)

    async def _user_term_rows(request: Request, req: ProposalRequest) -> list[Any] | None:
        """고친 검색어로 본 표시용 행 — 메모에 없으면(프로세스 재시작·밀려남) 같은 검색어로 다시
        만든다(모델 호출 없음). 고친 검색어가 없으면 None."""
        mine = user_keywords(req) if req.search_terms is not None else None
        if mine is None:
            return None
        rows = user_rows.get(_terms_key(request, req))
        if rows is not None:
            return rows
        svc = _svc(request, "precheck")
        if not hasattr(svc, "rule_stage"):
            return None
        shown = await svc.rule_stage(
            req,
            core_keywords=list(mine.ko) or None,
            keyword_origin="user",
            research=False,
            display=True,
        )
        _remember_user_rows(request, req, list(shown.alerts))
        return list(shown.alerts)

    async def _with_chosen_user_rows(
        request: Request, req: ProposalRequest, alerts: list[Any]
    ) -> list[Any]:
        """제안자가 [유사함] 으로 고른 "고친 검색어로만 나온 행" 을 근거 행 뒤에 더한다 (ADR 0083) —
        비교표·과제안·활용 제안이 [유사함] 행으로 쓴다. **차단으로는 치지 않는다**: 차단·생성
        게이트는 제안 내용만으로 본 행(alerts)으로 정하고, 더한 행은 blocking 을 끈 채 붙는다.
        지금 검색어의 목록에 실제로 나온 행만 더한다(남아 있는 옛 선택은 무시)."""
        wanted = {d for d, c in req.choice_map().items() if c == "similar"}
        wanted -= known_doc_ids(alerts)
        if not wanted:
            return alerts
        rows = await _user_term_rows(request, req)
        if not rows:
            return alerts
        return [*alerts, *chosen_user_rows(alerts, rows, req.choice_map())]

    def _choice_view(request: Request, req: ProposalRequest, alerts: list[Any]) -> dict[str, Any]:
        """② 제안자 선택을 반영한 행·차단 여부·차단 해제·다음 버튼이 막힌 이유 (레인 A)."""
        alerts = _display_rows(request, req, alerts)
        choices = req.choice_map()
        shown, released = apply_choices(alerts, choices)
        blocking = effective_blocking(alerts, choices)
        return {
            "shown": shown,
            "blocking": blocking,
            "released": released,
            "released_note": RELEASED_NOTE if released else None,
            "gate_reason": GATE_BLOCKING if blocking else None,
            # 제안자 선택, 없으면 AI 기본 선택 — 모든 진입점이 같은 규칙 (ADR 0054)
            "similar_count": similar_count(alerts, choices),
        }

    def _record_choices(
        request: Request,
        req: ProposalRequest,
        alerts: list[Any],
        choices: dict[str, str],
        *,
        event: str,
    ) -> None:
        """임계치 조정용 선택 기록 — doc_id·선택·출처·시점(event)·점수·아이디어 해시만 (개인정보·
        본문 없음). 같은 세션(주체 + 아이디어)이 같은 서명(event + 선택·출처)을 잇따라 보내면 쓰지
        않는다 (ADR 0056 후속). 기록 실패는 막지 않는다."""
        from datetime import UTC, datetime

        _, released = apply_choices(alerts, choices)
        idea = idea_hash(req.search_text())
        records = choice_records(
            alerts,
            choices,
            idea=idea,
            at=datetime.now(UTC).isoformat(timespec="seconds"),
            released=released,
            sources=req.choice_sources(),  # 출처는 기록에만 (ADR 0056)
            event=event,
            test=_who(request).test,  # 시험 계정 세션은 test: true (집계 제외, 줄은 남긴다)
        )
        signature = choice_signature(records)
        key = session_key(_owner_key(request), idea)
        if signature is None or choice_dedupe.is_repeat(key, signature):
            return
        try:
            choice_log.append(records)
        except OSError as exc:
            logger.warning("similar_choices.append_failed err=%s", type(exc).__name__)
            return
        choice_dedupe.remember(key, signature)

    def _precheck_body(
        request: Request,
        req: ProposalRequest,
        result: Any,
        live_ids: list[str],
        live: Any | None,
        *,
        pending: bool = False,
    ) -> dict[str, Any]:
        view = _choice_view(request, req, list(result.alerts))
        judgment = judgment_payload(result.judgment)
        if pending:  # 표 먼저 — AI 같음 판정은 POST /v1/precheck/judgment 가 이어서 (ADR 0039)
            judgment = {**judgment, "status": "pending", "message": PENDING_JUDGMENT}
        return {
            "notice": UNTRUSTED_NOTICE,
            **alerts_payload(view["shown"], clean=_clean, live_ids=live_ids),
            "blocking": view["blocking"],
            "released": view["released"],
            "released_note": view["released_note"],
            "gate_reason": view["gate_reason"],
            "similar_count": view["similar_count"],
            "judgment": judgment,
            # AI 기본 선택 — 같다·일부 겹침 [유사함], 다르다 [관련 없음]. 화면은 선택이 없는 행에만
            # 미리 고른다 (ADR 0054)
            "default_choices": default_choice_list(result.alerts),
            "core_keywords": [_clean(k) for k in result.core_keywords],
            "keyword_origin": result.keyword_origin,
            # 관련 연구(논문·보고서·특허)는 판정이 아니다 — 화면은 "참고" 로 따로 보인다 (ADR 0028)
            "related_research": related_research_payload(
                result.related_research,
                clean=_clean,
                live_ids=live_ids,
                picked=req.reference_ids,
            ),
            "live_search": live_search_payload(live),
        }

    def _terms_payload(
        live: Any | None, auto: Any | None, result: Any = None, *, mine: Any | None = None
    ) -> dict[str, Any]:
        """화면의 검색어 칩 (ADR 0082) — 지금 쓰인 검색어·출처·자동으로 넓힌 검색어. 실시간 검색이
        꺼져 있으면 판정에 쓴 핵심어(result.core_keywords)를 보인다."""
        used = getattr(live, "keywords", None) if live is not None else None
        if mine is not None:  # 제안자가 고친 검색어 — 실시간 검색이 꺼져 있어도 그대로 보인다
            used = mine
        if (used is None or not (used.ko or used.en)) and result is not None:
            origin = getattr(result, "keyword_origin", None) or "rule"
            used = LiveKeywords(
                ko=list(getattr(result, "core_keywords", None) or [])[:MAX_SEARCH_TERMS],
                origin=origin if origin in ("argon", "local", "rule", "user") else "rule",
            )
        widened = [
            q for s in (getattr(live, "sources", None) or []) for q in (s.widened_queries or [])
        ]
        sent = getattr(getattr(live_search, "config", None), "max_queries", 3)
        view = terms_view(used, auto, widened=widened, sent=sent)
        for lang in ("ko", "en"):
            view[lang] = [{**c, "text": _clean(c["text"])} for c in view[lang]]
        view["widened"] = [_clean(q) for q in view["widened"]]
        return view

    async def _auto_keywords(request: Request, base: ProposalRequest) -> Any | None:
        """ "처음 검색어" — 제안자가 ② 에서 처음 본 자동 검색어. 같은 입력의 실시간 검색 세션이
        있으면 그 세션이 실제로 쓴 검색어다(모델이 늦어 규칙 검색어로 내려간 경우에도 화면에 보인
        것과 같아야 한다). 세션이 없을 때만 다시 만든다."""
        if live_search is None:
            return None
        session = live_search.find(_owner_key(request), base)
        found = getattr(session, "keywords", None)
        if found is not None and (found.ko or found.en):
            return found
        return await live_search.keywords_for(base)

    async def _precheck_with_terms(
        request: Request, req: ProposalRequest, svc: Any, live: Any | None, live_ids: list[str]
    ) -> dict[str, Any]:
        """제안자가 고친 검색어로 다시 본 ② (ADR 0082). 차단·AI 판정은 제안 내용만으로 본 결과
        (메모, 없으면 새로)를 그대로 쓰고, 고친 검색어로는 표시용 행과 실시간 검색만 바꾼다."""
        base = req.without_search_terms()
        auto = await _auto_keywords(request, base)
        content = svc.memo(base)
        if content is None:
            core = list(auto.ko) if auto is not None and auto.ko else None
            content = await svc.rule_stage(
                base,
                core_keywords=core,
                keyword_origin=str(auto.origin) if core else None,
                remember=True,
            )
        judged = await cancel_on_disconnect(request, svc.current(base)) or content
        if auto is None or not (auto.ko or auto.en):
            # 실시간 검색이 없으면 제안 내용 판정에 쓴 핵심어가 "처음 검색어" 다
            auto = LiveKeywords(ko=list(judged.core_keywords)[:MAX_SEARCH_TERMS], origin="rule")
        mine = user_keywords(req)
        shown = await svc.rule_stage(
            req, core_keywords=list(mine.ko) or None, keyword_origin="user", display=True
        )
        _remember_user_rows(request, req, list(shown.alerts))
        result = judged.model_copy(
            update={
                "related_research": shown.related_research,
                "core_keywords": list(shown.core_keywords),
                "keyword_origin": "user",
            }
        )
        out = _precheck_body(request, req, result, live_ids, live)
        out["search_terms"] = _terms_payload(live, auto, result, mine=mine)
        return out

    @app.post(f"/{API_VERSION}/precheck")
    async def precheck_route(
        request: Request,
        req: ProposalRequest,
        stage: Literal["full", "rule"] = Query(default="full"),
    ) -> dict[str, Any]:
        """유사과제 알림. stage=rule(웹 ②, ADR 0039)이면 표 먼저 — 실시간 검색 + 규칙 판정까지만
        돌려주고(judgment.status = pending) AI 같음 판정은 POST /v1/precheck/judgment, 과제안은
        POST /v1/precheck/recommendations 가 이어서 한다. stage=full(기본 — MCP·run 화면)은
        종전대로: [4] 실시간 검색(ScienceON·NTIS·OpenAlex)을 먼저 돌려 DB 에 넣고(최대 15초)
        판정한다. reranker 점수·핵심 키워드(실시간 검색의 Argon 키워드) 규칙 판정 → 상위
        10건 AI 같음 판정(Argon → 로컬 → 규칙). 과제 추천 LLM 이 있고 recommend.auto 면
        차별화 과제안을 AI 판정과 동시에 1회 붙인다. 활용·차별화 제안은 [유사함] 을 고른 뒤에만."""
        if req.search_terms is not None and user_keywords(req) is None:
            # 검색어를 모두 지웠다(또는 정리하고 남는 것이 없다) — 다시 검색하지 않는다 (ADR 0082)
            raise HTTPException(422, EMPTY_TERMS)
        live = await _live(request, req)
        live_ids = list(live.doc_ids) if live is not None else []
        core = None
        origin = None
        keywords = getattr(live, "keywords", None) if live is not None else None
        if keywords is not None and getattr(keywords, "ko", None):
            core, origin = list(keywords.ko), str(keywords.origin)
        svc = _svc(request, "precheck")
        rec_out: dict[str, Any] | None = None
        budget_hit = False
        if req.search_terms is not None and hasattr(svc, "rule_stage") and hasattr(svc, "memo"):
            return await _precheck_with_terms(request, req, svc, live, live_ids)
        if stage == "rule" and hasattr(svc, "rule_stage"):
            rule = await svc.rule_stage(
                req, core_keywords=core, keyword_origin=origin, remember=True
            )
            pending = getattr(svc, "same_judge", None) is not None and bool(rule.alerts)
            out = _precheck_body(request, req, rule, live_ids, live, pending=pending)
            out["search_terms"] = _terms_payload(live, None, rule)
            return out
        if hasattr(svc, "rule_stage"):
            rule = await svc.rule_stage(
                req, core_keywords=core, keyword_origin=origin, remember=True
            )

            async def _rec() -> dict[str, Any] | None:
                if recommend is None or not recommend_auto:
                    return None
                return await _recommend(request, req, list(rule.alerts), similar_only=True)

            judged, rec_res = await asyncio.gather(
                svc.judge_stage(req, rule), _rec(), return_exceptions=True
            )
            if isinstance(judged, BaseException):
                raise judged
            result = judged
            if isinstance(rec_res, BudgetExhausted):
                budget_hit = True
            elif isinstance(rec_res, BaseException):
                raise rec_res
            else:
                rec_out = rec_res
        else:  # 옛 precheck(테스트 대역) — 알림 목록만
            result = PrecheckResult(alerts=await svc(req))
            if recommend is not None and recommend_auto:
                try:
                    rec_out = await _recommend(request, req, list(result.alerts), similar_only=True)
                except BudgetExhausted:
                    budget_hit = True
        rec_out, merged = _with_novelty_rows(rec_out, list(result.alerts))
        if len(merged) != len(result.alerts):  # 새로움 확인에서 새로 걸린 행 (ADR 0057)
            result = result.model_copy(update={"alerts": merged})
        out = _precheck_body(request, req, result, live_ids, live)
        if rec_out is not None:
            out["recommendations"] = rec_out
        try:
            # 활용·차별화 제안은 [유사함] 과제(제안자 선택, 없으면 AI 기본 선택 — ADR 0054)가
            # 있을 때만 (시범: 무관한 차단 과제로 엉뚱한 제안). 고른 참고 논문이 있으면 [유사함]
            # 0건이어도 (ADR 0053)
            if differentiate is not None and (out["similar_count"] or req.reference_ids):
                proposal = await _svc(request, "differentiate")(
                    req, list(result.alerts), similar_only=True
                )
                out["differentiation"] = differentiation_payload(proposal, clean=_clean)
        except BudgetExhausted:
            budget_hit = True
        if budget_hit:  # 외부 LLM 일일 상한 — 알림만 남기고 유사과제 결과는 돌려준다
            out["llm_budget_exhausted"] = True
        return out

    @app.post(f"/{API_VERSION}/precheck/judgment")
    async def judgment_retry_route(
        request: Request, req: ProposalRequest, retry: bool = Query(default=False)
    ) -> dict[str, Any]:
        """AI 같음 판정 — 표 먼저(stage=rule) 뒤 화면이 부른다. 규칙 판정은 같은 입력의 메모를 쓰고,
        같은 입력의 판정이 돌고 있으면 그 작업을 기다린다. retry=true 는 [다시 시도](메모 무시).
        앱 제한 시간 없음 — 화면 [취소] 는 요청을 끊어 이 작업만 멈춘다 (ADR 0039)."""
        svc = _svc(request, "precheck")
        if not hasattr(svc, "rejudge"):
            raise HTTPException(503, "AI 판정을 쓸 수 없습니다.")
        try:
            if hasattr(svc, "judgment"):
                result = await cancel_on_disconnect(request, svc.judgment(req, retry=retry))
            else:
                result = await cancel_on_disconnect(request, svc.rejudge(req))
        except BudgetExhausted as exc:
            raise HTTPException(
                409, "오늘 외부 AI 호출 한도에 이르렀습니다 — 규칙 기준으로 진행하십시오."
            ) from exc
        return _precheck_body(request, req, result, [], None)

    @app.post(f"/{API_VERSION}/precheck/choices")
    async def choices_route(
        request: Request,
        req: ProposalRequest,
        apply: bool = Query(
            default=False,
            description="② [선택 적용] — 이 선택을 선택 기록에 event=apply 로 남긴다(같은 세션의 "
            "잇따른 같은 선택은 한 번만). 응답은 같다.",
        ),
    ) -> dict[str, Any]:
        """② [유사함]/[관련 없음] 선택을 반영한 차단 여부·해제·다음 버튼 사유 (LLM 없음, 레인 A).
        apply=true 는 웹 [선택 적용] 한 번 — 선택 기록 event=apply (ADR 0056 후속)."""
        alerts = await _svc(request, "precheck")(req)
        choices = req.choice_map()
        if apply and choices and choice_log is not None:
            _record_choices(request, req, list(alerts), choices, event=EVENT_APPLY)
        view = _choice_view(request, req, list(alerts))
        return {
            "notice": UNTRUSTED_NOTICE,
            **alerts_payload(view["shown"], clean=_clean),
            "blocking": view["blocking"],
            "released": view["released"],
            "released_note": view["released_note"],
            "gate_reason": view["gate_reason"],
            "similar_count": view["similar_count"],
        }

    @app.post(f"/{API_VERSION}/precheck/plan/polish")
    async def polish_route(request: Request, body: PolishIn) -> dict[str, Any]:
        """② 차별화 과제안 [AI로 다듬기] — 그 칸만 (Argon → 로컬). 실패면 원래 글 + 사유 (레인
        A)."""
        if polish is None:
            raise HTTPException(503, "AI 다듬기를 쓸 수 없습니다 (AI 모델 없음).")
        try:
            result = await cancel_on_disconnect(
                request, polish(body.request, body.field, body.text)
            )
        except BudgetExhausted as exc:
            raise HTTPException(409, "오늘 외부 AI 호출 한도에 이르렀습니다.") from exc
        return {"notice": UNTRUSTED_NOTICE, **polish_payload(result, clean=_clean)}

    @app.post(f"/{API_VERSION}/precheck/ntis-outcomes")
    async def ntis_outcomes_route(request: Request, req: ProposalRequest) -> dict[str, Any]:
        """② NTIS 부가 조회 — 유사과제 알림의 NTIS 과제(상위 3건) 주요 성과(참고용) + 연관 과제
        추천(우리 검색에
        없던 것만 `ntis_recommended`). 캐시(과제번호)·호출 간격은 어댑터. 키가 없으면 503."""
        insights_svc = _svc(request, "ntis_insights")
        if insights_svc is None or not getattr(insights_svc, "enabled", True):
            raise HTTPException(503, "NTIS 부가 조회가 꺼져 있습니다 (RRA_NTIS_KEY 없음).")
        alerts = await _svc(request, "precheck")(req)
        insights = await insights_svc(alerts)
        return {"notice": UNTRUSTED_NOTICE, **ntis_insights_payload(insights, clean=_clean)}

    @app.post(f"/{API_VERSION}/ideas/policy-suggestions")
    async def policy_suggestions_route(
        request: Request, body: PolicySuggestionsIn
    ) -> dict[str, Any]:
        """① 입력 → 정책(policy) 문서 문구 3~5개, 관련도 순(rank). exclude_doc_ids 는 팝업
        [다시 받기] 때 이미 본 문서. 제안자가 [적용] 한 것만 policy_basis 에 넣는다 (자동 삽입 없음,
        ADR 0052)."""
        svc = _svc(request, "policy_suggest")
        if svc is None:
            raise HTTPException(503, "정책 근거 추천이 꺼져 있습니다.")
        suggestions = await cancel_on_disconnect(
            request, svc(body.request(), exclude_docs=body.exclude_doc_ids)
        )
        return {
            "notice": UNTRUSTED_NOTICE,
            "suggestions": policy_suggestions_payload(suggestions, clean=_clean),
            "count": len(suggestions),
        }

    @app.post(f"/{API_VERSION}/ideas/notices")
    async def notice_matches_route(request: Request, req: ProposalRequest) -> dict[str, Any]:
        """공고문 대조(#13 선행, P2-7) — 접수 중인 정부 R&D 공고 상위 3건.

        LLM 없음, 자동 삽입 없음."""
        svc = _svc(request, "notice_match")
        if svc is None:
            raise HTTPException(503, "공고문 대조가 꺼져 있습니다.")
        matches = await svc(req)
        return {
            "notice": UNTRUSTED_NOTICE,
            "items": notice_matches_payload(matches, clean=_clean),
            "count": len(matches),
        }

    @app.post(f"/{API_VERSION}/precheck/clarify")
    async def clarify_route(req: ProposalRequest) -> dict[str, Any]:
        """③ 시작 전 입력 보강 질문(Q1) — Argon 먼저(로컬 대체), 2~4개. 질문이 없으면 status 로
        사유를
        가른다: off(꺼짐) | failed(생성 실패 — 다시 시도) | enough(입력 충분). 정책 근거가 없으면
        topic policy 질문 + policy_needed (화면은 정책적 중요도 작성안을 보인다)."""
        if clarify is None:
            return {**clarify_off_payload(), "skip_allowed": True}
        result = await clarify.inspect(req)
        return {
            "notice": UNTRUSTED_NOTICE,
            **clarify_payload(result, clean=_clean),
            "skip_allowed": True,
        }

    @app.post(f"/{API_VERSION}/precheck/recommendations")
    async def recommend_route(request: Request, req: ProposalRequest) -> dict[str, Any]:
        """차별화 과제 추천(ADR 0012) — 다시 받기. 결과는 세션 id 로 보관되어 POST /v1/runs 의
        recommendation_id 로 run 에 복사된다 (외부 LLM 출력, 비신뢰)."""
        if recommend is None:
            raise HTTPException(503, "과제 추천을 쓸 수 없습니다 (LLM 없음).")
        try:
            return await cancel_on_disconnect(request, _recommend_full(request, req, None))
        except BudgetExhausted as exc:
            raise HTTPException(409, "오늘 외부 AI 호출 한도에 이르렀습니다.") from exc

    async def _recommend_full(
        request: Request, req: ProposalRequest, progress: Any | None
    ) -> dict[str, Any]:
        """과제안 경로 한 벌 — 지금 AI 판정 → 추천(progress 콜백) → 되돌림 행 합치기 → 응답 본문.
        POST /recommendations 와 SSE /recommendations/stream(레인 A, ADR 0060)이 같이 쓴다."""
        _pin_card(request, req)
        alerts, core = await _current_alerts(request, req)
        rec = await _recommend(
            request, req, alerts, similar_only=True, core_keywords=core, progress=progress
        )
        rec, alerts = _with_novelty_rows(rec, list(alerts))
        return {
            "notice": UNTRUSTED_NOTICE,
            **alerts_payload(_choice_view(request, req, list(alerts))["shown"], clean=_clean),
            # [과제안 다시 만들기] — [유사함] 으로 고른 과제와 겹치지 않는 안 (레인 A)
            "recommendations": rec,
        }

    def _pin_card(request: Request, req: ProposalRequest) -> None:
        """카드를 실은 채 다음 단계로 온 것 = 사용자가 확인한 카드 → 그 사용자 몫으로 고정한다
        (공용 계정·스위치 꺼짐이면 유스케이스가 아무것도 하지 않는다)."""
        if card_pin is not None and req.problem_card is not None:
            card_pin(req, req.problem_card, _who(request))

    async def _current_alerts(
        request: Request, req: ProposalRequest
    ) -> tuple[list[Any], list[str] | None]:
        """과제안 근거 — 지금 AI 판정(진행 중이면 기다림, ADR 0039)과 아이디어 핵심어. 메모가
        없으면 규칙 판정. 제안자가 [유사함] 으로 고른 "고친 검색어로만 나온 행" 도 근거에 든다
        (차단 아님, ADR 0083)."""
        svc = _svc(request, "precheck")
        current = None
        if hasattr(svc, "current"):
            current = await cancel_on_disconnect(request, svc.current(req))
        if current is None:
            return await _with_chosen_user_rows(request, req, list(await svc(req))), None
        alerts = await _with_chosen_user_rows(request, req, list(current.alerts))
        return alerts, list(current.core_keywords) or None

    @app.post(f"/{API_VERSION}/precheck/recommendations/more")
    async def recommend_more_route(request: Request, body: RecommendMoreIn) -> dict[str, Any]:
        """[차별화 과제안 더 만들기] — 이미 보인 안(세션 id 의 카드)과 다른 안만 더 받는다.
        검증·겹침 재판정 규칙은 같고 거의 같은 안은 뺀다. 보탠 안은 같은 세션 id 에 이어
        붙는다(번호 유지)."""
        if recommend is None:
            raise HTTPException(503, "과제 추천을 쓸 수 없습니다 (LLM 없음).")
        session = recommendation_sessions.get(body.rec_id)
        if session is None:
            raise HTTPException(404, "추천 세션을 찾을 수 없습니다 (만료 또는 모르는 id).")
        _, before = session
        req = body.request
        alerts, core = await _current_alerts(request, req)
        check_mode_unchanged(before, alerts, req)  # 갈래가 바뀌었으면 409 mode_changed (ADR 0061)
        if getattr(before, "mode", "differentiate") == "novel":
            raise HTTPException(409, NOVEL_NO_MORE)
        shown = list(before.recommendations)
        room = MAX_TOTAL_RECOMMENDATIONS - len(shown)
        if room <= 0:
            raise HTTPException(
                409, "과제안은 15건까지입니다 — [과제안 다시 만들기] 로 새로 받으십시오."
            )
        kwargs: dict[str, Any] = {"similar_only": True, "shown": shown, **_test_kwargs(request)}
        if core:
            kwargs["core_keywords"] = core
        try:
            more = await cancel_on_disconnect(
                request, _svc(request, "recommend")(req, alerts, **kwargs)
            )
        except BudgetExhausted as exc:
            raise HTTPException(409, "오늘 외부 AI 호출 한도에 이르렀습니다.") from exc
        more = await _with_gate_titles(request, req, more)
        added = [r.model_copy(update={"added": True}) for r in more.recommendations[:room]]
        cards = [*shown, *added]
        merged = before.model_copy(
            update={
                "recommendations": cards,
                "discarded": [*before.discarded, *more.discarded],
                "calls": before.calls + more.calls,
                # 참고 논문·안내는 지금 입력 기준 (ADR 0053)
                "reference_doc_ids": list(
                    dict.fromkeys([*before.reference_doc_ids, *more.reference_doc_ids])
                ),
                "hint": recommendation_hint(len(cards), req.reference_ids),
            }
        )
        recommendation_sessions.replace(body.rec_id, req, merged)
        out = {"id": body.rec_id, **recommendations_payload(merged, clean=_clean)}
        out["added"] = len(added)
        if added:
            out["added_reason"] = None
        elif more.no_recommendation_reason:
            out["added_reason"] = _clean(more.no_recommendation_reason)
        elif more.skipped_reason:
            out["added_reason"] = out.get("skipped_label") or MORE_FAILED
        else:
            out["added_reason"] = MORE_NONE
        return {"notice": UNTRUSTED_NOTICE, "recommendations": out}

    @app.post(f"/{API_VERSION}/precheck/recommendations/{{rec_id}}/apply")
    async def recommend_apply_route(
        request: Request, rec_id: str, body: RecommendationApplyIn
    ) -> dict[str, Any]:
        """고른 추천을 제안자 입력에 채운 '수정 전 미리보기'. 저장하지 않는다 — 사용자가 고쳐 확정한
        입력을 POST /v1/runs 로 보낸다."""
        session = recommendation_sessions.get(rec_id)
        if session is None:
            raise HTTPException(404, "추천 세션을 찾을 수 없습니다 (만료 또는 모르는 id).")
        req, result = session
        if body.request is not None:  # 지금 선택으로 갈래 대조 (ADR 0061)
            alerts, _ = await _current_alerts(request, body.request)
            check_mode_unchanged(result, alerts, body.request)
        if getattr(result, "mode", "differentiate") == "novel":
            raise HTTPException(409, NOVEL_NO_APPLY)
        if body.index >= len(result.recommendations):
            raise HTTPException(422, "그 번호의 추천이 없습니다.")
        after, preview = apply_recommendation(req, result.recommendations[body.index], body.index)
        return {
            "notice": UNTRUSTED_NOTICE,
            **recommendation_preview_payload(req, after, preview, clean=_clean),
        }

    @app.post(f"/{API_VERSION}/precheck/differentiate")
    async def differentiate_route(request: Request, req: ProposalRequest) -> dict[str, Any]:
        """기능 2 — precheck 뒤 차단·근접 유사과제별 활용·차별화 방향 (외부 LLM 출력, 비신뢰)."""
        if differentiate is None:
            raise HTTPException(503, "차별화 제안을 쓸 수 없습니다 (LLM 없음).")
        # 지금 AI 판정(진행 중이면 기다림) — 기본 선택이 판정을 따르므로 과제안·비교표와 같은 근거
        alerts, _ = await _current_alerts(request, req)
        # [유사함] 과제만 (제안자 선택, 없으면 AI 기본 선택 — ADR 0054) — 없으면 건너뜀
        try:
            proposal = await cancel_on_disconnect(
                request, _svc(request, "differentiate")(req, alerts, similar_only=True)
            )
        except BudgetExhausted as exc:
            raise HTTPException(409, "오늘 외부 AI 호출 한도에 이르렀습니다.") from exc
        return {
            "notice": UNTRUSTED_NOTICE,
            **alerts_payload(_choice_view(request, req, list(alerts))["shown"], clean=_clean),
            "differentiation": differentiation_payload(proposal, clean=_clean),
        }

    @app.post(f"/{API_VERSION}/precheck/comparison")
    async def comparison_route(request: Request, req: ProposalRequest) -> dict[str, Any]:
        """U4 차별성 비교표 — precheck 상위 5건 × (연구목표·연구방법·적용범위·기대성과·차별화 방향).
        기존 과제 칸은 요약·초록의 제목 기반 추출만, 제목뿐이면 "정보 없음(제목 기준)". 양식 밖."""
        svc = _svc(request, "compare")
        if svc is None:
            raise HTTPException(503, "차별성 비교표가 꺼져 있습니다 (usability.yaml comparison).")
        alerts, _ = await _current_alerts(request, req)
        # [유사함] 과제만 (제안자 선택, 없으면 AI 기본 선택 — ADR 0054) — 없으면 "유사한 과제를
        # 고르면 비교표가 만들어집니다"
        table = await cancel_on_disconnect(request, svc(req, alerts, similar_only=True))
        return {
            "notice": UNTRUSTED_NOTICE,
            **alerts_payload(_choice_view(request, req, list(alerts))["shown"], clean=_clean),
            "comparison": comparison_payload(table, clean=_clean),
        }

    @app.get(f"/{API_VERSION}/runs/{{run_id}}/comparison")
    async def run_comparison_route(request: Request, run_id: str) -> dict[str, Any]:
        """초안이 있는 run 의 차별성 비교표 — 제안 행을 초안 섹션으로 다시 채운다(레인 A). 기존 과제
        행은 run 입력의 [유사함] 선택에서."""
        svc = _svc(request, "compare")
        if svc is None:
            raise HTTPException(503, "차별성 비교표가 꺼져 있습니다 (usability.yaml comparison).")
        owner, rid = await _own(request, run_id)
        try:
            req = await manager.load_request(owner, rid)
            view = await manager.get_draft(owner, rid)
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        alerts = await _with_chosen_user_rows(
            request, req, list(await _svc(request, "precheck")(req))
        )
        table = await svc(req, alerts, similar_only=True, draft=view.sections)
        return {
            "notice": UNTRUSTED_NOTICE,
            "run_id": rid,
            "comparison": comparison_payload(table, clean=_clean),
        }

    @app.post(f"/{API_VERSION}/precheck/brief")
    async def brief_route(request: Request, req: ProposalRequest) -> dict[str, Any]:
        """U5 선행연구 브리핑 — 검색 상위 논문·보고서 10건의 한 줄 요약·연도별 건수·키워드·연구 공백
        후보(근거 안에서만, 후보일 뿐). LLM 1회 (stage brief: Gemini, 키 없으면 로컬)."""
        svc = _svc(request, "brief")
        if svc is None:
            raise HTTPException(503, "선행연구 브리핑을 쓸 수 없습니다 (꺼짐 또는 LLM 없음).")
        await _live(request, req)  # [4] 같은 입력의 실시간 결과가 DB 에 들어올 때까지(최대 15초)
        # 화면 [취소] — 브라우저가 끊으면 그 호출만 멈춘다(시간 제한 없음, ADR 0038)
        result = await cancel_on_disconnect(request, svc(req))
        return {"notice": UNTRUSTED_NOTICE, **brief_payload(result, clean=_clean)}

    @app.post(f"/{API_VERSION}/ideas/structure")
    async def structure_route(body: StructureIn) -> dict[str, Any]:
        """U2 간편 입력 — 자유 문장을 필수 4칸(현황·원인·한계·목표)으로 나누고, 빈 칸마다 보완 질문.
        서버는 본문을 저장하지 않는다."""
        if structure is None:
            raise HTTPException(503, "간편 입력을 쓸 수 없습니다 (꺼짐 또는 LLM 없음).")
        result = await structure(body.text, title=body.title)
        return {"notice": UNTRUSTED_NOTICE, **structure_payload(result, clean=_clean)}

    @app.post(f"/{API_VERSION}/ideas/structure/merge")
    async def structure_merge_route(body: StructureMergeIn) -> dict[str, Any]:
        """U2 보완 답 합치기 (순수, LLM 없음) → 4칸 미리보기 + 남은 질문. 확정은 POST /v1/runs."""
        from rra.domain.rules.structure import merge_answers, structured

        fields = merge_answers(body.fields, body.answers)
        return {"notice": UNTRUSTED_NOTICE, **structure_payload(structured(fields), clean=_clean)}

    async def _search(
        request: Request, query: str, k: int, orgs: list[str] | None
    ) -> dict[str, Any]:
        query = query.strip()
        if not query:
            raise HTTPException(422, "검색어가 비어 있습니다.")
        if len(query) > query_max_chars:
            raise HTTPException(422, f"검색어 길이 {len(query)} > 상한 {query_max_chars}")
        org_list = [o.strip() for o in (orgs or []) if o and o.strip()][:MAX_ORGS] or None
        chunks = await _svc(request, "repo").hybrid_search([query], k=k, orgs=org_list)
        return {"notice": UNTRUSTED_NOTICE, "chunks": chunks_payload(list(chunks), clean=_clean)}

    @app.post(f"/{API_VERSION}/search")
    async def search_post(request: Request, body: SearchIn) -> dict[str, Any]:
        return await _search(request, body.query, body.k, body.orgs)

    @app.get(f"/{API_VERSION}/search")
    async def search_get(
        request: Request,
        q: str = Query(min_length=1),
        k: int = Query(default=DEFAULT_K, ge=1, le=MAX_K),
        orgs: str | None = Query(default=None, max_length=400),
    ) -> dict[str, Any]:
        return await _search(request, q, k, (orgs or "").split(",") if orgs else None)

    @app.get(f"/{API_VERSION}/facts")
    async def facts_get(
        q: str = Query(min_length=1, max_length=200),
        k: int = Query(default=DEFAULT_K, ge=1, le=MAX_K),
    ) -> dict[str, Any]:
        """표 사실(P2-8) 항목 검색. 전부 비신뢰 — 표에서 파싱·판독한 값이다."""
        if not isinstance(repo, TableFactRepository):
            raise HTTPException(503, "표 사실 저장소가 없습니다.")
        query = q.strip()
        if not query:
            raise HTTPException(422, "검색어가 비어 있습니다.")
        facts = await repo.search_facts(query, k=k)
        return {"notice": UNTRUSTED_NOTICE, "facts": facts_payload(list(facts), clean=_clean)}

    # ── run ─────────────────────────────────────────────
    @app.post(f"/{API_VERSION}/runs", status_code=202)
    async def submit_route(request: Request, body: RunIn) -> dict[str, Any]:
        req = body.request()
        _pin_card(request, req)
        if req.photos and hasattr(manager, "check_request_photos"):
            # 현황 사진 — 설명·파일이 빠졌으면 판정(AI) 전에 바로 422 (ADR 0086)
            req = manager.check_request_photos(_owner_key(request), req)
        choices = req.choice_map()
        alerts = None
        if not body.acknowledged or choices:
            alerts = list(await _svc(request, "precheck")(req))
        if not body.acknowledged:  # 차단 경보는 담당자가 확인해야 생성한다 (may_generate)
            # [관련 없음] 으로 고른 차단 행은 빠진다 — 차단 행을 모두 고르면 차단 해제 (레인 A)
            # (같은 판정: _gate_rows — ② [다음] 의 확인과 추천 과제안 미리 보기가 쓴다)
            shown, _ = apply_choices(alerts or [], choices)
            if not policy.may_generate(shown, acknowledged=False):
                # 화면은 code=overlap_unconfirmed 로 "유사과제 확인 단계로" 버튼을 보인다
                raise OverlapUnconfirmed()
        if choices and choice_log is not None and alerts is not None:
            _record_choices(request, req, alerts, choices, event=EVENT_GENERATE)
        recommendations = None
        if body.recommendation_id is not None:
            session = recommendation_sessions.get(body.recommendation_id)
            if session is None:
                raise HTTPException(404, "추천 세션을 찾을 수 없습니다 (만료 또는 모르는 id).")
            recommendations = session[1]
            if body.recommendation_index is not None and body.recommendation_index >= len(
                recommendations.recommendations
            ):
                raise HTTPException(422, "그 번호의 추천이 없습니다.")
        who = _who(request)
        try:
            state = await manager.submit(
                _owner_key(request),
                req,
                differentiation=body.transfer_record(),
                recommendations=recommendations,
                chosen_recommendation=body.recommendation_index,
                priority_evidence=body.priority_evidence,
                idea_versions=body.idea_versions,
                scope="public" if who.kind == "guest" and guest_services is not None else "all",
                daily_limit=auth_policy.daily_run_limit(who, daily),
            )
        except (QueueFull, DailyLimitReached) as exc:
            raise HTTPException(429, str(exc)) from exc
        except RunBusy as exc:
            raise HTTPException(409, str(exc)) from exc
        return run_state_payload(state)

    @app.get(f"/{API_VERSION}/runs")
    async def list_route(
        request: Request, limit: int = Query(default=20, ge=1, le=100)
    ) -> dict[str, Any]:
        if _who(request).is_admin and hasattr(manager, "list_all_runs"):
            states = manager.list_all_runs(limit)  # 관리자: 모든 사용자의 run (옛 run 포함)
        else:
            states = manager.list_runs(_owner_key(request), limit)
        return {
            "runs": [
                run_state_payload(
                    s, legacy=manager.is_legacy(s), title=_title(s), task_type=_task_type(s)
                )
                for s in reversed(states)
            ]
        }

    @app.get(f"/{API_VERSION}/runs/{{run_id}}")
    async def status_route(request: Request, run_id: str) -> dict[str, Any]:
        try:
            own = await _own(request, run_id)
            state = await manager.status(*own)
            # 저장하지 않은 임시 편집이 있는지 — 화면의 ⑤·⑥ 이 안내와 [저장하고…]·[버리고…] 단추를
            # 보인다. 종전에는 이 응답이 늘 false 라 화면은 모르고 요청만 409 로 막혔다 (2026-12-14)
            loader = getattr(manager, "load_working", None)
            working = await loader(*own) if loader is not None else None
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        return run_state_payload(
            state,
            legacy=manager.is_legacy(state),
            title=_title(state),
            task_type=_task_type(state),
            has_working=working is not None,
        )

    @app.get(f"/{API_VERSION}/runs/{{run_id}}/events")
    async def events_route(request: Request, run_id: str) -> StreamingResponse:
        """SSE — 상태·진행이 바뀔 때마다 event: state. 끝 상태(ACTIVE 아님)가 되면 event: end."""
        rid = _run_id(run_id)
        try:
            state = await manager.status(*await _own(request, rid))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc

        async def stream() -> AsyncIterator[bytes]:
            last: str | None = None
            waited = 0.0
            current = state
            prev = None
            while True:
                payload = json.dumps(
                    run_state_payload(current, legacy=manager.is_legacy(current)),
                    ensure_ascii=False,
                )
                if payload != last:
                    for name, data in _named_events(prev, current):
                        body = json.dumps(data, ensure_ascii=False)
                        yield f"event: {name}\ndata: {body}\n\n".encode()
                    yield f"event: state\ndata: {payload}\n\n".encode()
                    last = payload
                    prev = current
                if current.status not in ACTIVE or waited >= SSE_MAX_SEC:
                    yield f"event: end\ndata: {json.dumps({'status': current.status})}\n\n".encode()
                    return
                await asyncio.sleep(sse_poll_sec)
                waited += sse_poll_sec
                try:
                    current = await manager.status(*await _own(request, rid))
                except RunNotFound:
                    yield b'event: end\ndata: {"status": "gone"}\n\n'
                    return

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"cache-control": "no-store", "x-accel-buffering": "no"},
        )

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/resume", status_code=202)
    async def resume_route(request: Request, run_id: str) -> dict[str, Any]:
        try:
            state = await manager.resume(*await _own(request, run_id))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except RunNotResumable as exc:
            raise HTTPException(409, str(exc)) from exc
        except RunBusy as exc:
            raise HTTPException(409, str(exc)) from exc
        except QueueFull as exc:
            raise HTTPException(429, str(exc)) from exc
        return run_state_payload(state)

    @app.get(f"/{API_VERSION}/runs/{{run_id}}/draft")
    async def draft_route(
        request: Request, run_id: str, version: int | None = Query(default=None, ge=1, le=10_000)
    ) -> dict[str, Any]:
        rid = _run_id(run_id)
        try:
            if version is not None:
                found = await manager.get_version(*await _own(request, rid), version)
                return {
                    "notice": UNTRUSTED_NOTICE,
                    **version_payload(found, clean=_clean, run_id=rid),
                }
            view = await manager.get_draft(*await _own(request, rid))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except EditRejected as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"notice": UNTRUSTED_NOTICE, **draft_payload(view, clean=_clean)}

    @app.get(f"/{API_VERSION}/runs/{{run_id}}/versions")
    async def versions_route(request: Request, run_id: str) -> dict[str, Any]:
        try:
            versions, rows = await manager.version_history(*await _own(request, run_id))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        return {"run_id": run_id, "versions": versions_payload(versions, rows)}

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/revert")
    async def revert_route(request: Request, run_id: str, body: RevertIn) -> dict[str, Any]:
        try:
            version = await manager.revert(*await _own(request, run_id), body.to)
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except EditRejected as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"run_id": run_id, **version_payload(version, clean=_clean, run_id=run_id)}

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/review", status_code=202)
    async def review_route(request: Request, run_id: str) -> dict[str, Any]:
        try:
            state = await manager.review(*await _own(request, run_id))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except InvalidTransition as exc:
            raise HTTPException(409, str(exc)) from exc
        except RunBusy as exc:
            raise HTTPException(409, str(exc)) from exc
        except QueueFull as exc:
            raise HTTPException(429, str(exc)) from exc
        return run_state_payload(state, legacy=manager.is_legacy(state))

    @app.get(f"/{API_VERSION}/runs/{{run_id}}/review")
    async def review_get_route(
        request: Request, run_id: str, round: int | None = Query(default=None, ge=1, le=10_000)
    ) -> dict[str, Any]:
        try:
            owner, rid = await _own(request, run_id)
            review = await manager.get_review(owner, rid, round)
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        if review is None:
            raise HTTPException(404, "검토 결과가 없습니다.")
        return await _review_out(owner, rid, review)

    async def _save(
        request: Request, run_id: str, body: EditRequest, seen: str | None = None
    ) -> dict[str, Any]:
        rid = _run_id(run_id)
        try:
            version = await manager.apply_edits(*await _own(request, rid), body, seen=seen)
            state = await manager.status(*await _own(request, rid))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except EditRejected as exc:  # VersionConflict 포함
            raise HTTPException(409, str(exc)) from exc
        return {
            "run_id": rid,
            "status": state.status,
            "stale_edits": state.stale_edits,
            **version_payload(version, clean=_clean, run_id=rid),
        }

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/edits")
    async def edits_route(request: Request, run_id: str, body: EditRequest) -> dict[str, Any]:
        """(호환) = POST /versions"""
        return await _save(request, run_id, body)

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/versions")
    async def save_route(
        request: Request, run_id: str, body: EditRequest, seen: Seen = None
    ) -> dict[str, Any]:
        """④ 저장 — 편집을 반영한 새 버전 vN(메모 선택). 같은 내용이면 현재 버전을 그대로 돌려준다.
        base_version 이 현재와 다르면 409. 저장하면 임시 사본(working)을 지운다 — `seen` 과
        다른 사본은 다른 창의 글이라 둔다."""
        return await _save(request, run_id, body, seen)

    @app.get(f"/{API_VERSION}/runs/{{run_id}}/draft/working")
    async def working_get_route(request: Request, run_id: str) -> dict[str, Any]:
        try:
            working = await manager.load_working(*await _own(request, run_id))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        # 임시 저장이 없는 것은 오류가 아니다 — 200 + working null (화면이 열 때마다 묻는다)
        return {
            "run_id": run_id,
            "notice": UNTRUSTED_NOTICE,
            "working": working,
            "mark": mark(working),
        }

    @app.put(f"/{API_VERSION}/runs/{{run_id}}/draft/working")
    async def working_put_route(
        request: Request, run_id: str, body: WorkingIn, seen: Seen = None
    ) -> dict[str, Any]:
        """④ 임시 저장(autosave) — 서버 작업 사본. 버전이 아니다. 편집 가능한 상태에서만.
        저장된 사본이 `seen`(이 창이 아는 표식)과 다르면 덮지 않고 409 `code=working_conflict`."""
        data = body.model_dump()
        try:
            saved = await manager.save_working(*await _own(request, run_id), data, seen=seen)
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except WorkingRejected as exc:
            raise HTTPException(409, str(exc)) from exc
        # saved false = 지금 버전과 같은 글이라 사본을 두지 않았다(있던 사본은 지움)
        return {"run_id": run_id, "saved": saved, "mark": mark(data) if saved else ""}

    @app.delete(f"/{API_VERSION}/runs/{{run_id}}/draft/working", status_code=204)
    async def working_delete_route(request: Request, run_id: str, seen: Seen = None) -> Response:
        try:
            await manager.discard_working(*await _own(request, run_id), seen=seen)
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        return Response(status_code=204)

    @app.get(f"/{API_VERSION}/runs/{{run_id}}/versions/diff")
    async def diff_route(
        request: Request,
        run_id: str,
        from_v: int = Query(alias="from", ge=1, le=10_000),
        to_v: int = Query(alias="to", ge=1, le=10_000),
    ) -> dict[str, Any]:
        rid = _run_id(run_id)
        try:
            a = await manager.get_version(*await _own(request, rid), from_v)
            b = await manager.get_version(*await _own(request, rid), to_v)
            diff = await manager.diff(*await _own(request, rid), from_v, to_v)
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except EditRejected as exc:
            raise HTTPException(404, str(exc)) from exc
        return {
            "run_id": rid,
            "notice": UNTRUSTED_NOTICE,
            **diff_payload(a, b, diff, clean=_clean),
        }

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/versions/{{version}}/restore")
    async def restore_route(request: Request, run_id: str, version: int) -> dict[str, Any]:
        """복원 — 그 버전 내용으로 새 버전을 만든다 (= revert)."""
        rid = _run_id(run_id)
        try:
            new = await manager.revert(*await _own(request, rid), version)
            state = await manager.status(*await _own(request, rid))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except EditRejected as exc:
            raise HTTPException(409, str(exc)) from exc
        return {
            "run_id": rid,
            "status": state.status,
            **version_payload(new, clean=_clean, run_id=rid),
        }

    @app.get(f"/{API_VERSION}/runs/{{run_id}}/outline")
    async def outline_route(request: Request, run_id: str) -> dict[str, Any]:
        """③ 섹션 설계도(Q2, pipeline.outline). 설계도가 없는 것(단계가 꺼져 있거나 아직 전)은
        오류가 아니다 — 200 + outline null."""
        rid = _run_id(run_id)
        try:
            await manager.status(*await _own(request, rid))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        loader = getattr(manager, "load_outline", None)
        data = await loader(*await _own(request, rid)) if loader is not None else None
        return {"run_id": rid, "notice": UNTRUSTED_NOTICE, "outline": data or None}

    @app.get(f"/{API_VERSION}/runs/{{run_id}}/draft-review")
    async def draft_review_route(request: Request, run_id: str) -> dict[str, Any]:
        """③ Argon 1차 검토 결과(review_draft.json) — 점수·의견·자동 반영 여부·폐기 사유."""
        try:
            owner, rid = await _own(request, run_id)
            review = await manager.get_review(owner, rid, kind="draft")
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        if review is None:
            raise HTTPException(404, "1차 검토 결과가 없습니다.")
        return await _review_out(owner, rid, review)

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/final-review", status_code=202)
    async def final_review_route(request: Request, run_id: str) -> dict[str, Any]:
        """⑤ Argon 최종 검토 — 최신 저장 버전으로 1회(다시 받기도 여기, 횟수 기록).
        임시 편집이 있으면 409."""
        try:
            state = await manager.final_review(*await _own(request, run_id))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except (InvalidTransition, RunBusy) as exc:
            raise HTTPException(409, str(exc)) from exc
        except QueueFull as exc:
            raise HTTPException(429, str(exc)) from exc
        return run_state_payload(state, legacy=manager.is_legacy(state))

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/final-review/cancel")
    async def final_review_cancel_route(request: Request, run_id: str) -> dict[str, Any]:
        """⑤ 최종 검토 [취소] — 기다리던 Argon 검토만 멈추고 검토 전 상태로 (결과·버전 없음)."""
        try:
            state = await manager.cancel_final_review(*await _own(request, run_id))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except EditRejected as exc:
            raise HTTPException(409, str(exc)) from exc
        return run_state_payload(state, legacy=manager.is_legacy(state))

    @app.get(f"/{API_VERSION}/runs/{{run_id}}/final-review")
    async def final_review_get_route(
        request: Request, run_id: str, round: int | None = Query(default=None, ge=1, le=10_000)
    ) -> dict[str, Any]:
        """⑤ 최종 검토 결과(review_final_rN.json). round 는 최종 검토 차수(1..), 없으면 최신."""
        try:
            owner, rid = await _own(request, run_id)
            review = await manager.get_review(owner, rid, round, kind="final")
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        if review is None:
            raise HTTPException(404, "최종 검토 결과가 없습니다.")
        return await _review_out(owner, rid, review)

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/confirm")
    async def confirm_route(request: Request, run_id: str, body: ConfirmIn) -> dict[str, Any]:
        try:
            confirmation = await manager.confirm(*await _own(request, run_id), body.choices())
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except ConfirmRejected as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"run_id": run_id, "confirmed": confirmation.choices}

    @app.get(f"/{API_VERSION}/runs/{{run_id}}/render-check")
    async def render_check_route(request: Request, run_id: str) -> dict[str, Any]:
        """렌더 전 점검 — 미해결 lint 알림·칸 길이 초과·전략 빈칸. 렌더를 막지 않는다 (읽기 전용).
        제안자 칸 길이는 여기서 재지 않는다 (GET 에는 개인정보를 싣지 않는다)."""
        try:
            check = await manager.render_check(*await _own(request, run_id))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        return {"run_id": run_id, **render_check_payload(check, titles=_titles(), clean=_clean)}

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/finalize")
    async def finalize_route(
        request: Request, run_id: str, body: FinalizeIn | None = None
    ) -> Response:
        """최종 마무리 → finalized → HWPX. 양식 파일은 이 경로로만. 제안자 정보는 본문으로만 받고
        저장하지 않는다. 렌더 점검 결과는 X-RRA-Check 헤더(JSON, ASCII 이스케이프)로."""
        body = body or FinalizeIn()
        proposer = ProposerInfo(
            proposed_on=body.proposed_on,
            department=body.department,
            proposer=Person(**body.proposer.model_dump()),
            head=Person(**body.head.model_dump()),
        )
        try:
            result = await manager.finalize(
                *await _own(request, run_id),
                choices=body.choices() or None,
                proposer=proposer,
                version=body.version,
            )
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except (FinalizeRejected, RenderRejected) as exc:
            raise HTTPException(409, str(exc)) from exc
        except ConfirmRejected as exc:
            raise HTTPException(422, str(exc)) from exc
        except RenderUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        check = render_check_payload(result.check, titles=_titles(), clean=_clean)
        # 항목 2 — "<과제 제목>_v<번호>.hwpx" (RFC 5987 filename*) + ASCII 대체 이름
        filename = hwpx_filename(_clean(getattr(result, "title", "") or ""), result.version)
        return Response(
            content=result.data,
            media_type=HWPX_MEDIA_TYPE,
            headers={
                "content-disposition": content_disposition(
                    filename, ascii_filename(run_id, result.version)
                ),
                "x-rra-version": str(result.version),
                "x-rra-status": result.state.status,
                "x-rra-check": json.dumps(check, ensure_ascii=True),
            },
        )

    # ── U1 근거 원문·판단 ─────────────────────────────
    @app.get(f"/{API_VERSION}/runs/{{run_id}}/sentences/{{sid}}/evidence")
    async def sentence_evidence_route(request: Request, run_id: str, sid: str) -> dict[str, Any]:
        """U1 문장의 근거마다 원문 발췌·문서 메타(자료원·발행기관·연도·수집일)·근거 수준
        (원문/공개 요약/초록/제목/이미지 판독, 세부 확인 필요)·Argon 적합성·제안자 판단."""
        rid = _run_id(run_id)
        try:
            owner, rid = await _own(request, rid)
            items = await manager.sentence_evidence(owner, rid, sid)
            live_ids = list(getattr(await manager.status(owner, rid), "live_doc_ids", []) or [])
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except EditRejected as exc:
            raise HTTPException(404, str(exc)) from exc
        return {
            "run_id": rid,
            "sentence_id": sid,
            "notice": UNTRUSTED_NOTICE,
            "evidence": evidence_items_payload(items, clean=_clean, live_ids=live_ids),
        }

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/evidence-decisions")
    async def evidence_decisions_route(
        request: Request, run_id: str, body: EvidenceDecisionRequest
    ) -> dict[str, Any]:
        """U1 제안자 근거 판단(approve·replace·exclude) → 새 버전. replace 는 검색 집합 안의 id 만.
        base_version 이 다르면 409."""
        rid = _run_id(run_id)
        try:
            version = await manager.decide_evidence(*await _own(request, rid), body)
            state = await manager.status(*await _own(request, rid))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except EditRejected as exc:
            raise HTTPException(409, str(exc)) from exc
        return {
            "run_id": rid,
            "status": state.status,
            **version_payload(version, clean=_clean, run_id=rid),
        }

    # ── U3 섹션별 AI 다시 쓰기·보완 질문 ─────────────────
    @app.post(f"/{API_VERSION}/runs/{{run_id}}/sections/{{key}}/rewrite")
    async def rewrite_route(request: Request, run_id: str, key: str) -> dict[str, Any]:
        """U3 섹션 하나를 Argon 이 다시 쓴 후보 (반영 전, 현재 문장과 나란히; 오류면 로컬). 제안자가
        고친 문장은 보존, 선택값 불변. 반영은 …/rewrite/apply. 시간 제한 없음 — 브라우저가 끊으면
        작업을 멈춘다(cancel_on_disconnect)."""
        rid = _run_id(run_id)
        try:
            view = await cancel_on_disconnect(
                request, manager.rewrite_section(*await _own(request, rid), key)
            )
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except RewriteRejected as exc:
            raise HTTPException(409, str(exc)) from exc
        except RunBusy as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"run_id": rid, "notice": UNTRUSTED_NOTICE, **rewrite_payload(view, clean=_clean)}

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/sections/{{key}}/rewrite/apply")
    async def rewrite_apply_route(
        request: Request, run_id: str, key: str, body: RewriteApplyIn
    ) -> dict[str, Any]:
        """U3 후보 반영 → 새 버전(origin edit, note "AI 다시 쓰기"). chosen 은 후보 문장 번호."""
        rid = _run_id(run_id)
        try:
            version = await manager.apply_rewrite(
                *await _own(request, rid),
                key,
                chosen=body.chosen,
                base_version=body.base_version,
                note=body.note,
            )
            state = await manager.status(*await _own(request, rid))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except (RewriteRejected, EditRejected) as exc:
            raise HTTPException(409, str(exc)) from exc
        return {
            "run_id": rid,
            "status": state.status,
            **version_payload(version, clean=_clean, run_id=rid),
        }

    @app.get(f"/{API_VERSION}/runs/{{run_id}}/sections/{{key}}/questions")
    async def section_questions_route(
        request: Request, run_id: str, key: str, refresh: bool = False
    ) -> dict[str, Any]:
        """U3 보완 질문 — Argon 이 섹션 본문·근거·작성 지침을 읽고 빠진·약한 부분을 2~4개 묻는다
        (실패하면 로컬 → 체크리스트). source·reason 으로 누가 물었는지·왜 대신했는지. 같은 버전은
        보관한 결과(refresh=true 면 새로)."""
        rid = _run_id(run_id)
        try:
            out = await cancel_on_disconnect(
                request,
                manager.section_questions(*await _own(request, rid), key, refresh=refresh),
            )
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except EditRejected as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"run_id": rid, **out}

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/sections/{{key}}/answers")
    async def section_answers_route(
        request: Request, run_id: str, key: str, body: SectionAnswersIn
    ) -> dict[str, Any]:
        """U3 보완 질문의 답을 제안자 입력으로 저장 — 다음 다시 쓰기 프롬프트에 들어간다."""
        rid = _run_id(run_id)
        try:
            merged = await manager.save_section_answers(
                *await _own(request, rid), key, body.answers
            )
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except EditRejected as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"run_id": rid, "section": key, "answers": merged}

    register_edit_ai_routes(
        app, api_version=API_VERSION, manager=manager, svc=_svc, own=_own, clean=_clean
    )
    register_local_review_routes(app, api_version=API_VERSION, manager=manager, own=_own)
    register_problem_card_routes(  # ADR 0065 문제 정의 카드 (꺼져 있으면 진단은 status=off)
        app,
        api_version=API_VERSION,
        diagnosis=problem_diagnosis,
        editor=card_editor,
        who=_who,
        clean=_clean,
        pin=card_pin,
    )
    register_photo_routes(  # ADR 0086 현황 사진 — 보관함·제안서의 사진 묶음
        app,
        api_version=API_VERSION,
        staging=photo_staging,
        manager=manager,
        settings=getattr(manager, "photo_settings", None) or PhotoSettings(enabled=False),
        owner_key=_owner_key,
        own=_own,
        titles=_titles,
        clean=_clean,
    )
    register_progress_routes(  # ADR 0045 작성 중 섹션 먼저 보기
        app, api_version=API_VERSION, manager=manager, own=_own, clean=_clean
    )
    if recommend is not None:  # ADR 0060 과제안 SSE — 다른 분야 사례 먼저, 과제안은 이어서
        # LLM 없는 조립(시험·가짜 없음)에서는 등록하지 않는다 — 시험이 같은 경로를 직접 등록한다
        register_recommend_stream(
            app, api_version=API_VERSION, recommend_full=_recommend_full, clean=_clean
        )
    register_search_routes(  # [UI] 통합 검색 "자료" 묶음·자료 검색 화면 (공용 계정은 internal 제외)
        app,
        api_version=API_VERSION,
        repo_for=lambda request: _svc(request, "repo"),
        clean=_clean,
        known_sources=ALL_SOURCES,
        query_max_chars=query_max_chars,
    )

    # ── U7 제출 전 점검 · U8 측정·만족도 ───────────────────
    @app.get(f"/{API_VERSION}/runs/{{run_id}}/submit-check")
    async def submit_check_route(request: Request, run_id: str) -> dict[str, Any]:
        """U7 제출 전 점검 — 필수 섹션·미해결 알림(코드별)·근거 승인 비율·남은 메모·최종 검토 이후
        수정·선택형 확정·칸 길이·전략 목록 출처·검토 상태. 항목마다 target 으로 이동."""
        rid = _run_id(run_id)
        try:
            check = await manager.submit_check(*await _own(request, rid))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        return {"run_id": rid, **submit_check_payload(check, titles=_titles(), clean=_clean)}

    # ── [G] 그림 ──────────────────────────────────────────
    @app.get(f"/{API_VERSION}/runs/{{run_id}}/figures")
    async def figures_route(request: Request, run_id: str) -> dict[str, Any]:
        """현재 버전의 그림 목록(명세 글자·배지·확인 여부·그림 URL)."""
        rid = _run_id(run_id)
        try:
            view = await manager.get_draft(*await _own(request, rid))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        return {
            "run_id": rid,
            "version": view.version,
            "figures": figures_payload(view.figures, rid, clean=_clean),
            # [11] 마지막 분석 기법 추천 결과(빈 결과도 사유)·기법 목록(다른 기법으로 바꾸기)
            "techniques": technique_outcome_payload(
                await manager.figure_techniques(*await _own(request, rid)), clean=_clean
            ),
            "technique_catalog": manager.technique_catalog(),
        }

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/figures/techniques")
    async def figure_techniques_route(
        request: Request, run_id: str, body: FigureTechniquesIn
    ) -> dict[str, Any]:
        """[11] 분석 기법 [다시 추천] — 새 그림이 있으면 새 버전(created), 없으면 결과만
        (해당 없음·호출 실패·규칙에 걸러짐). 기준 버전 불일치·자리 없음 409."""
        rid = _run_id(run_id)
        try:
            # [23] 시간 제한 없음 — 브라우저가 [취소]로 끊으면 그 작업만 멈춘다 (499, 새 버전 없음)
            version, outcome = await cancel_on_disconnect(
                request,
                manager.retry_techniques(*await _own(request, rid), base_version=body.base_version),
            )
            state = await manager.status(*await _own(request, rid))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except EditRejected as exc:
            raise HTTPException(409, str(exc)) from exc
        out: dict[str, Any] = {
            "run_id": rid,
            "status": state.status,
            "created": version is not None,
            "techniques": technique_outcome_payload(outcome.model_dump(), clean=_clean),
        }
        if version is not None:
            out.update(version_payload(version, clean=_clean, run_id=rid))
        return out

    @app.get(f"/{API_VERSION}/runs/{{run_id}}/figures/{{figure_id}}/image")
    async def figure_image_route(
        request: Request,
        run_id: str,
        figure_id: str,
        variant: str = Query(default="adopted", pattern="^(adopted|baseline)$"),
        version: int | None = Query(default=None, ge=1, le=10_000),
    ) -> Response:
        """그림 파일(PNG/JPEG). 소유자만. version 을 주면 그 버전의 그림."""
        rid = _run_id(run_id)
        owner, rid = await _own(request, rid)
        try:
            if version is not None:
                figs = (await manager.get_version(owner, rid, version)).figures
            else:
                figs = (await manager.get_draft(owner, rid)).figures
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        fig = next((f for f in figs if f.id == figure_id), None)
        if fig is None:
            raise HTTPException(404, "그림이 없습니다.")
        sha = fig.baseline_sha if variant == "baseline" else fig.image_sha
        loaded = await manager.figure_image(owner, rid, sha or "") if sha else None
        if loaded is None:
            raise HTTPException(404, "그림 파일이 없습니다.")
        data, mime = loaded
        return Response(
            content=data,
            media_type=mime,
            headers={"cache-control": "no-store"},
        )

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/figures")
    async def figure_add_route(request: Request, run_id: str, body: FigureAddIn) -> dict[str, Any]:
        """[다른 그림 추가] — 종류·섹션을 골라 명세·그림을 만들고 새 버전."""
        rid = _run_id(run_id)
        try:
            version = await cancel_on_disconnect(
                request,
                manager.add_figure(
                    *await _own(request, rid),
                    body.kind,
                    body.section,
                    base_version=body.base_version,
                    technique=body.technique,
                ),
            )
            state = await manager.status(*await _own(request, rid))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except EditRejected as exc:
            raise HTTPException(409, str(exc)) from exc
        return {
            "run_id": rid,
            "status": state.status,
            **version_payload(version, clean=_clean, run_id=rid),
        }

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/figures/{{figure_id}}")
    async def figure_action_route(
        request: Request, run_id: str, figure_id: str, body: FigureActionIn
    ) -> dict[str, Any]:
        """그림 카드 동작 — words(말로 고치기)·texts(글자 고치기)·baseline(기본 그림으로)·
        regenerate·include·exclude·confirm. 저장은 새 버전(되돌리기 가능). 기준 버전 불일치 409."""
        rid = _run_id(run_id)
        try:
            # [23] 다시 만들기·말로 고치기·기법 바꾸기는 AI 호출 — [취소]로 끊으면 멈춘다 (499)
            version = await cancel_on_disconnect(
                request,
                manager.figure_action(
                    *await _own(request, rid),
                    figure_id,
                    body.action,
                    request_text=body.request,
                    texts=body.texts,
                    base_version=body.base_version,
                    technique=body.technique,
                ),
            )
            state = await manager.status(*await _own(request, rid))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except EditRejected as exc:
            raise HTTPException(409, str(exc)) from exc
        return {
            "run_id": rid,
            "status": state.status,
            **version_payload(version, clean=_clean, run_id=rid),
        }

    @app.get(f"/{API_VERSION}/runs/{{run_id}}/usage")
    async def usage_route(request: Request, run_id: str) -> dict[str, Any]:
        """U8 run 의 측정 기록 (단계 시간·근거 판단 비율·다시 쓰기 횟수·HWPX 성공·만족도)."""
        rid = _run_id(run_id)
        try:
            record = await manager.usage(*await _own(request, rid))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        return {"run_id": rid, "usage": usage_payload(record)}

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/feedback")
    async def feedback_route(request: Request, run_id: str, body: FeedbackIn) -> dict[str, Any]:
        """U8 만족도 1~5 + 한 줄 (마무리 뒤에만, 개인정보 금지)."""
        rid = _run_id(run_id)
        try:
            record = await manager.feedback(*await _own(request, rid), body.score, body.comment)
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except FeedbackRejected as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValidationError as exc:
            raise HTTPException(422, validation_message(exc)) from exc
        return {"run_id": rid, "usage": usage_payload(record)}

    @app.post(f"/{API_VERSION}/runs/{{run_id}}/reopen")
    async def reopen_route(request: Request, run_id: str) -> dict[str, Any]:
        try:
            state = await manager.reopen(*await _own(request, run_id))
        except RunNotFound as exc:
            raise HTTPException(404, "제안서를 찾을 수 없습니다.") from exc
        except EditRejected as exc:
            raise HTTPException(409, str(exc)) from exc
        return run_state_payload(state, legacy=manager.is_legacy(state))

    # 레인 D — 단계 이동(run 입력 조회·변경 다시 쓰기)·근거 일괄 승인 (routes_format.py)
    register_format_routes(app, manager=manager, own=_own, clean=_clean, titles=_titles)

    # ── 과제 폴더·기능 확장 (ADR 0092) ─────────────────────
    # 과제 폴더가 꺼져 있으면 그 주소는 어떤 메서드로 와도 404. 그 밖의 기능은 ext 패키지의 모듈이
    # 스스로 등록한다 — 이 파일을 고치지 않는다.
    if projects_on:
        register_project_routes(app, ctx, list_forms=list_forms)
    else:
        block_prefixes(app, ctx, [f"{ctx.prefix}/{name}" for name in PROJECT_PREFIXES])
    # 조립(`build_api` → `build_extensions`)을 거친 앱에만 기능 경로를 단다. `create_app` 을 직접
    # 부른 앱(부품 몇 개만 끼운 시험)에는 기능의 서비스가 없다 — 경로도 `/healthz features` 도 없다.
    if extensions is not None or route_ext_package:
        register_all(app, ctx, **({"package": route_ext_package} if route_ext_package else {}))

    # ── 정적 SPA (web/dist) ──────────────────────────────
    _mount_static(app, static_dir)
    return app


def _mount_static(app: FastAPI, static_dir: Path | None) -> None:
    """web/dist 가 있으면 "/" 에서 서빙 (SPA fallback: 파일이 없으면 index.html). 없으면 404."""
    root = Path(static_dir).resolve() if static_dir else None
    index = root / "index.html" if root else None
    if root is None or index is None or not index.is_file():

        @app.get("/", include_in_schema=False)
        async def _no_frontend() -> JSONResponse:
            return problem_response(404, "프론트엔드 빌드(web/dist)가 없습니다.")

        return

    @app.get("/{path:path}", include_in_schema=False)
    async def _spa(path: str) -> Response:
        candidate = (root / path).resolve() if path else index
        # 경로 이탈 차단: root 안의 실제 파일만. 그 외는 SPA 라우팅 → index.html
        if path and candidate.is_file() and root in candidate.parents:
            return FileResponse(candidate)
        if path.startswith(("v1/", "healthz")):
            return problem_response(404, "없는 경로입니다.")
        return FileResponse(index)
