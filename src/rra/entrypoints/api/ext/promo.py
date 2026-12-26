"""연구과제 홍보문 초안 REST (ADR 0106, 덧붙임 — 시작·중간·종료) — 서비스는 `PromoDesk`
(조립 `rra.compose_ext.promo`). 기능 id·경로·문서 종류는 처음 이름(`promo`) 그대로다.

- GET  /v1/promo                       내 홍보문 목록 (최근 고친 것부터, 단계 표시)
- GET  /v1/promo/sources?q=            종료 — 고를 수 있는 공시 요약문 (과제명 검색) + 원문공개
여부를
                                       알 수 없어 뺀 수
- GET  /v1/promo/stages?project_id=    과제 폴더 [홍보문 만들기] — 기본 단계·단계별 후보 문서·특허
주의
- GET  /v1/promo/admin/disclosure      관리자 — 원문공개 칸 없는 요약문과 공개 확인 상태(출처·잠금·
                                       알리오 항목) + count·on_count·hidden_count·auto_on_count·
                                       alio_closed_count·alio_items (ADR 0107)
- POST /v1/promo/admin/disclosure      관리자 — 켜고 끄기 `{doc_id, on}` 또는 여러 건
                                       `{doc_ids: […], on}`(500건까지, 켤 수 없는 것은 건너뜀)
- POST /v1/promo/admin/disclosure/fill 관리자 — 알리오 자료로 채우기 `{apply, doc_ids?}`(apply
                                       false = 미리보기. 공시 연도 기준으로 맞춘 것과 처음 상태로
                                       되돌린 적 있는 것은 doc_ids 로 고른 것만 채운다)
- POST /v1/promo/admin/disclosure/reset 관리자 — 처음 상태로 되돌리기 `{doc_ids: […]}`(1~500건,
                                       어느 상태에서든 — 잠긴 것·관리자가 끈 것도. 켜지는 것은
                                       없다, ADR 0112)
- POST /v1/promo/ai/draft              새 초안 `{stage?, source_ref?, source_docs?, kinds,
project_id?}`
                                       (stage 기본 final — 옛 요청 `{source_ref, kinds}` 그대로
                                       동작.
                                       시작·중간·과제 문서 기반 종료는 project_id 필수)
- GET  /v1/promo/{doc_id}              초안 (공유받은 사람에게도 지금 버전)
- PUT  /v1/promo/{doc_id}              고친 글 저장 `{base_version, press?, news?, video?}`
                                       — 자료에 없는 수치 422 (공개 확인은 그대로)
- POST /v1/promo/{doc_id}/confirm      공개 확인 `{ok}` — 시작·중간·과제 문서 기반 종료만
- POST /v1/promo/{doc_id}/ai/redraft   다시 만들기 `{base_version}` (사용자가 눌렀을 때만) → 새 버전
                                       (AI 실패면 저장하지 않고 503 — 지금 글 그대로). 공개 확인을
                                       지운다
- GET  /v1/promo/{doc_id}/hwpx         한글 파일 (정리본 — 첫 줄 "홍보 단계: …", 영상 대본은 표,
                                       문의처는 빈칸). 공개 확인이 필요한데 없으면 409

로그인한 누구나. 종료 단계에서 고를 수 있는 공시 요약문은 완료 과제의 공시용 요약문(public, 원문공개
칸 있음)뿐 — 그 밖의 id 를 직접 보내도 422(없는 것과 같은 문구). 과제 폴더 문서는 그 과제 소유자의
것만(남의 과제 404).

특허 출원 전 주의(시작·중간)는 다른 기능의 상태로 정한다 — `ctx.services.get("patents")`·
`.get("outcomes")` 를 요청 때 Protocol(`application/ports/promo_inputs`)로 확인해 넘긴다. 없으면
(기능 꺼짐·메서드 없음) 그 조건은 거짓. 고르기 목록의 `ref` 는 화면이 다시 보낼 때만 쓰는
꼴(`DocRef`)이고 화면에
그 번호를 그리지 않는다. 초안 응답에는 저장소 문서 번호가 없다 — 근거는 과제명·연도·부서로만.
AI 를 부르는 POST 는 `/ai/` 구간이 있다(공용 계정 상한 규약). 글은 모두 `clean` 을 거친다.
로직은 여기 두지 않는다 — 서비스 호출과 응답 모양 변환만.

공용 경로(`POST /v1/projects/{id}/docs`·`PUT /v1/docs/{id}`)에는 저장 규칙(`ctx.add_doc_guard`)을
건다 — 만들기는 거절, 고치기는 글만(요약문에 없는 수치 거절), 앱이 정한 칸은 지금 문서의 값.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from rra.application.ports import DocNotFound, DocUnreadable, ProjectNotFound, ProjectUnreadable
from rra.application.ports.promo_disclosure import DisclosureStoreBroken
from rra.application.ports.promo_inputs import OutcomePatentPort, PatentFilingPort
from rra.application.ports.renderer import RenderRejected
from rra.application.services.project_manager import DocConflict, DocRejected, ProjectRejected
from rra.application.usecases.argon_first import reason_label
from rra.application.usecases.promo import CautionSources, PromoAiFailed, PromoNotConfirmed
from rra.domain.models.promo import KIND_LABELS
from rra.domain.rules import promo as rules
from rra.domain.rules import promo_disclosure as disclosure
from rra.domain.rules import promo_stages as stages
from rra.domain.rules.doc_refs import doc_ref
from rra.domain.rules.project_docs import GuardRejected
from rra.domain.rules.run_title import safe_title
from rra.domain.rules.shared_view import shared_response
from rra.entrypoints.api.cancellable import cancel_on_disconnect
from rra.entrypoints.api.context import DOC_NOT_FOUND, PROJECT_NOT_FOUND
from rra.entrypoints.views import content_disposition

DOC_KINDS = ("promo",)
CAPS = ("promo.confirm",)  # 이 기능이 아는 규칙(ADR 0108) — 공개 확인이 걸린 홍보문의 표식
HWPX_MEDIA_TYPE = "application/hwp+zip"
RENDER_FAILED = "한글 파일을 만들지 못했습니다. 관리자에게 알려 주십시오."
CONFLICT = "다른 창에서 먼저 저장했습니다. 새로 불러온 뒤 다시 눌러 주십시오."


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PromoSourceRefIn(BaseModel):
    """고르기 목록의 `ref`(DocRef 꼴) — doc_id 만 쓴다(제목 등 표시 칸은 와도 무시)."""

    model_config = ConfigDict(extra="ignore")
    doc_id: str = Field(max_length=200)


class PromoDraftIn(_In):
    """새 초안. stage 가 없으면 종료(공시 요약문 — 옛 요청 꼴 그대로). 시작·중간은 project_id 필수,
    source_docs 는 그 단계 후보 문서 가운데 고른 것(없으면 후보 전부)."""

    stage: Literal["start", "interim", "final"] = "final"
    source_ref: PromoSourceRefIn | None = None
    source_docs: list[str] | None = Field(default=None, max_length=10)
    # 중간·완료를 모르는 보고서에 화면에서 고른 값 {문서 id: interim|final} — 그 문서에도 남긴다
    report_phases: dict[str, Literal["interim", "final"]] | None = Field(
        default=None, max_length=10
    )
    kinds: list[str] = Field(max_length=3)
    project_id: str | None = Field(default=None, max_length=40)


class PromoDisclosureIn(_In):
    """관리자 — 원문공개 여부를 알 수 없는 공시 요약문의 공개 확인 켬/끔. 한 건(`doc_id`) 또는
    여러 건(`doc_ids`, 500건까지) 가운데 하나만 보낸다."""

    doc_id: str | None = Field(default=None, min_length=1, max_length=200)
    doc_ids: list[Annotated[str, Field(max_length=200)]] | None = Field(
        default=None, min_length=1, max_length=disclosure.MAX_BULK
    )
    on: bool

    @model_validator(mode="before")
    @classmethod
    def _bulk_on_is_a_real_boolean(cls, data: Any) -> Any:
        """여러 건은 `on` 이 불리언일 때만("yes"·1 거절 — 한꺼번에 바뀌는 수가 많다). 한 건 경로는
        처음 동작 그대로."""
        if isinstance(data, dict) and data.get("doc_ids") is not None:
            if not isinstance(data.get("on"), bool):
                raise ValueError("on 은 true 또는 false 여야 합니다.")
        return data

    @model_validator(mode="after")
    def _one_of(self) -> PromoDisclosureIn:
        if (self.doc_id is None) == (self.doc_ids is None):
            raise ValueError("doc_id 와 doc_ids 가운데 하나만 보내십시오.")
        return self


class PromoDisclosureFillIn(_In):
    """관리자 — 알리오 자료로 채우기. apply=false 는 미리보기(저장 없음). 연구기간 끝 연도로 맞춘
    것은 그냥 채우고, 공시 연도 기준으로 맞춘 것은 `doc_ids` 로 고른 것만 채운다."""

    apply: StrictBool = False
    doc_ids: list[Annotated[str, Field(max_length=200)]] | None = Field(
        default=None, max_length=disclosure.MAX_BULK
    )


class PromoDisclosureResetIn(_In):
    """관리자 — 요약문을 처음 상태(기본 제외·출처 없음·잠금 없음)로 되돌린다(ADR 0112). 어느
    상태에서든 된다. 되돌린 요약문은 알리오 자료로 채울 때 `doc_ids` 로 골라야 채워진다."""

    doc_ids: list[Annotated[str, Field(max_length=200)]] = Field(
        min_length=1, max_length=disclosure.MAX_BULK
    )


class PromoConfirmIn(_In):
    """공개 확인 — ok=true 면 남기고 false 면 지운다."""

    ok: bool


class PromoRedraftIn(_In):
    base_version: int = Field(ge=1, le=10_000)


class PromoPressIn(_In):
    title: str = Field(default="", max_length=1000)
    subtitle: str = Field(default="", max_length=1000)
    body: list[str] = Field(default_factory=list, max_length=60)
    contact: str = Field(default="", max_length=200)


class PromoNewsIn(_In):
    title: str = Field(default="", max_length=1000)
    body: list[str] = Field(default_factory=list, max_length=60)


class PromoSceneIn(_In):
    scene: str = Field(default="", max_length=1000)
    caption: str = Field(default="", max_length=1000)
    narration: str = Field(default="", max_length=1000)


class PromoVideoIn(_In):
    scenes: list[PromoSceneIn] = Field(default_factory=list, max_length=40)


class PromoEditIn(_In):
    base_version: int = Field(ge=1, le=10_000)
    press: PromoPressIn | None = None
    news: PromoNewsIn | None = None
    video: PromoVideoIn | None = None


# ── 응답 모양 ───────────────────────────────────────────
def source_view(ctx: Any, doc: Any) -> dict[str, Any]:
    row = rules.source_row(doc)
    ref = doc_ref(
        doc.doc_id, row["title"], source=doc.source, url=doc.url, visibility=doc.visibility
    )
    return ctx.clean_data({**row, "ref": ref, "trust": "untrusted"})


def caution_block(notice: str) -> dict[str, Any]:
    """특허 안내 — `patent`(none·caution·filed_notice), 출원 전 주의면 `on`·제목·글, 출원 완료
    표시면 안내 한 줄(`filed_notice`)만."""
    on = notice == "caution"
    return {
        "patent": notice,
        "on": on,
        "title": stages.CAUTION_TITLE if on else None,
        "text": stages.CAUTION_TEXT if on else None,
        "filed_notice": stages.FILED_NOTICE if notice == "filed_notice" else None,
    }


def promo_view(ctx: Any, doc: Any, *, shared: bool = False, notice: str = "none") -> dict[str, Any]:
    content = rules.read_content(doc.content)
    source = rules.read_source(doc.meta)
    meta = rules.stage_meta(doc.meta)
    drafts = {k: getattr(content, k) for k in content.kinds}
    has = rules.has_text(drafts)
    needs = stages.needs_confirm(content.stage, meta.basis)
    found_terms = (
        stages.method_terms_in(rules.content_text(content), meta.method_terms)
        if notice == "caution"
        else []
    )
    view = {
        "doc_id": doc.id,
        "version": doc.version,
        "title": doc.title,
        "project_id": None if shared else doc.project_id,
        "updated_at": doc.updated_at,
        "shared": shared,
        "editable": not shared,
        "edited": content.edited,
        "stage": content.stage,
        "stage_label": stages.stage_label(content.stage),
        "stage_line": stages.stage_line(content.stage),
        "basis": meta.basis,
        "notice": rules.DRAFT_NOTICE,
        "source": {
            "title": source.title,
            "year": source.year,
            "department": source.department,
            "line": rules.source_line(source, meta),
        },
        "caution": {
            **caution_block(notice),
            "method_warning": stages.method_warning(found_terms),
        },
        # 사람이 고친 글의 단계 규칙 위반 — 경고만(저장은 막지 않는다)
        "stage_warning": rules.stage_warning(content),
        "confirm": {
            "needed": needs,
            "confirmed": bool(rules.confirmed_at(doc.meta)) if needs else True,
            "label": stages.CONFIRM_LABEL if needs else None,
        },
        "kinds": [{"key": k, "label": KIND_LABELS[k]} for k in content.kinds],
        "press": content.press.model_dump() if content.press is not None else None,
        "news": content.news.model_dump() if content.news is not None else None,
        "video": content.video.model_dump() if content.video is not None else None,
        "dropped": content.dropped.total,
        "dropped_notice": rules.dropped_notice(content.dropped, meta.basis),
        "ai": {
            "ok": content.ai.ok,
            "called": content.ai.called,
            "notice": rules.ai_notice(
                content.ai,
                has_drafts=has,
                reason_label=reason_label(content.ai.reason),
                basis=meta.basis,
            ),
        },
        "trust": "untrusted",
    }
    out = ctx.clean_data(view)
    return shared_response("promo", out) if shared else out


def list_row(ctx: Any, doc: Any) -> dict[str, Any]:
    content = rules.read_content(doc.content)
    source = rules.read_source(doc.meta)
    meta = rules.stage_meta(doc.meta)
    needs = stages.needs_confirm(content.stage, meta.basis)
    return ctx.clean_data(
        {
            "doc_id": doc.id,
            "title": doc.title,
            "source_title": source.title,
            "source_year": source.year,
            "stage": content.stage,
            "stage_label": stages.stage_label(content.stage),
            "confirmed": bool(rules.confirmed_at(doc.meta)) if needs else True,
            "kinds": [KIND_LABELS[k] for k in content.kinds],
            "version": doc.version,
            "project_id": doc.project_id,
            "updated_at": doc.updated_at,
        }
    )


BROKEN_STORE = (
    "공개 확인 목록 파일이 깨져 옆으로 옮겼습니다. 목록은 비어 있는 것으로 보고 이번 변경은 하지 "
    "않았습니다 — 다시 눌러 주십시오."
)
BROKEN_EVIDENCE = (
    "공개 확인의 근거 기록 파일이 깨져 옆으로 옮겼습니다. 알리오 자료로 채운 표시와 잠금이 "
    "지워졌습니다 — [알리오 자료로 채우기]를 다시 눌러 주십시오."
)
BROKEN_EVIDENCE_WRITE = (
    "공개 확인의 근거 기록 파일이 깨져 옆으로 옮겼습니다. 이번 변경은 하지 않았습니다 — 다시 눌러 "
    "주십시오."
)


# 전에 되돌렸던 요약문은 이미 처음 상태라 [처음 상태로]가 없고(보내도 "이미 처음 상태") 표시가 다시
# 달리지 않는다 — 화면에서 할 수 있는 일만 적는다(ADR 0112 한계와 같은 말)
BROKEN_RESET = (
    "처음 상태로 되돌린 기록 파일이 깨져 옆으로 옮겼습니다 — '되돌린 적 있음' 표시가 지워졌고, "
    "그동안 [알리오 자료로 채우기]는 처음 상태인 요약문을 모두 골라야 채웁니다. 처음 상태가 아닌 "
    "요약문 하나를 처음 상태로 되돌리면 새 기록이 만들어지고 이 안내가 사라집니다. 그 뒤에는 "
    "고르지 않은 채우기가 전에 되돌렸던 요약문을 다시 켜거나 잠글 수 있으니 채우기 미리보기에서 "
    "확인하고, 표시를 다시 달려면 그 요약문을 한 번 켰다가 되돌려 주십시오."
)
RESET_LOST = (
    "처음 상태로 되돌린 기록을 읽지 못해, 처음 상태인 요약문은 모두 골라야 채웁니다. 다시 채울 "
    "요약문만 골라 주십시오."
)
BROKEN_RESET_WRITE = (
    "처음 상태로 되돌린 기록 파일이 깨져 옆으로 옮겼습니다. 이번 변경은 하지 않았습니다 — '되돌린 "
    "적 있음' 표시가 지워졌으니 목록을 확인한 뒤 다시 눌러 주십시오."
)


def broken_problem(exc: DisclosureStoreBroken) -> HTTPException:
    """깨진 저장 파일 — 어느 파일인지에 따라 안내만 다르다(파일 이름은 내보내지 않는다)."""
    if "reset" in str(exc):
        return HTTPException(409, BROKEN_RESET_WRITE)
    evidence = "evidence" in str(exc)
    return HTTPException(409, BROKEN_EVIDENCE_WRITE if evidence else BROKEN_STORE)


def disclosure_row(ctx: Any, row: Any) -> dict[str, Any]:
    """관리자 목록 한 줄 — 제목·연도·부서·켬/끔(켠 날짜)·출처(alio|admin)·잠금·알리오 항목(종류·
    공시 번호·연도·공개 여부 — 문서 번호는 없다)·되돌린 적 있음(`reset`·`reset_at`, ADR 0112).
    `ref` 는 다시 보낼 때만."""
    base = rules.source_row(row.doc)
    state = row.state
    alio = row.evidence.alio if row.evidence is not None else None
    return ctx.clean_data(
        {
            "ref": {"doc_id": row.doc.doc_id},
            "title": base["title"],
            "year": base["year"],
            "department": base["department"],
            "on": state.on,
            "on_since": row.since if state.on else None,
            "source": state.source,
            "locked": state.locked,
            "note": state.note,
            # 처음 상태로 되돌린 적 있음 — 알리오 자료로 채울 때 골라야 채워진다
            "reset": state.reset_at is not None,
            "reset_at": state.reset_at,
            "alio": disclosure.alio_view(
                alio,
                disclosure.evidence_alio_status(row.evidence),
                summary_year=disclosure.summary_year(row.doc),
            ),
            "trust": "untrusted",
        }
    )


def disclosure_summary(listing: Any) -> dict[str, Any]:
    """목록 요약 — `count`·`on_count`·`hidden_count`(뜻은 처음 그대로) + 알리오로 켠 수·알리오
    비공개로 잠긴 수·맞출 상대(공개 여부를 읽은 알리오 항목) 수·되돌린 적 있는 수."""
    if listing.broken:
        broken = BROKEN_STORE
    elif listing.evidence_broken:
        broken = BROKEN_EVIDENCE
    else:
        broken = BROKEN_RESET if listing.reset_broken else None
    return {
        "count": listing.count,
        "on_count": listing.on_count,
        "hidden_count": listing.hidden_count,
        "auto_on_count": listing.auto_on_count,
        "alio_closed_count": listing.alio_closed_count,
        "reset_count": listing.reset_count,
        "alio_items": listing.alio_items,
        "alio_seen": listing.alio_seen,
        "alio_notice": disclosure.alio_notice(
            listing.alio_seen, listing.alio_items, failed=listing.alio_failed
        ),
        "broken_notice": broken,
    }


def fill_view(ctx: Any, result: Any) -> dict[str, Any]:
    """채우기 미리보기·결과 — 건수와 맞춘 줄(요약문 제목·연도·부서 + 알리오 항목 + 할 일)."""
    plan = result.plan

    def line(doc_id: str, **extra: Any) -> dict[str, Any]:
        base = rules.source_row(result.docs[doc_id])
        return {
            "title": base["title"],
            "year": base["year"],
            "department": base["department"],
            **extra,
        }

    def reset_pick(doc_id: str) -> dict[str, Any]:
        """되돌린 적이 있어서(또는 되돌린 기록을 읽지 못해서) 골라야 하는 줄에만 싣는 칸."""
        if doc_id not in plan.reset_pending:
            return {}
        if plan.reset_lost:  # 되돌렸는지 알 수 없다 — '되돌린 적 있음'이라고 하지 않는다
            return {"pick_note": disclosure.PICK_RESET_LOST}
        return {"was_reset": True, "pick_note": disclosure.PICK_RESET}

    def matched(doc_id: str, action: str) -> dict[str, Any]:
        item = result.matches[doc_id].item
        return line(
            doc_id,
            ref={"doc_id": doc_id},  # 고른 것을 다시 보낼 때만(화면에 그리지 않는다)
            action=action,
            # 골라야 채워지는 줄(공시 연도 기준·되돌린 적 있음) — 화면은 체크를 끈 채로 보인다
            needs_pick=doc_id in plan.pending,
            **reset_pick(doc_id),
            alio=disclosure.alio_view(
                disclosure.ref_of(item),
                item.status,
                title=item.title,
                summary_year=disclosure.summary_year(result.docs[doc_id]),
            ),
        )

    cap = disclosure.PREVIEW_ROWS
    preview = {
        "open": [matched(d, disclosure.open_action(d, plan)) for d in plan.matched_open[:cap]],
        "closed": [
            matched(d, disclosure.closed_action(d, plan)) for d in plan.matched_closed[:cap]
        ],
        "ambiguous": [
            line(
                d,
                reason=disclosure.REASON_LABELS.get(result.matches[d].reason, ""),
                candidates=result.matches[d].candidates,
            )
            for d in plan.ambiguous[:cap]
        ],
        "truncated": max(len(plan.matched_open), len(plan.matched_closed), len(plan.ambiguous))
        > cap,
    }
    return ctx.clean_data(
        {
            "applied": result.applied,
            "fill": disclosure.fill_counts(plan),
            # `fill.awaiting_pick` 가운데 처음 상태로 되돌린 적이 있어서 골라야 하는 수
            "awaiting_reset_pick": len(plan.reset_pending),
            # 되돌린 기록을 읽지 못해 처음 상태인 요약문을 모두 골라야 채운다(안내 문구와 함께)
            "reset_lost": plan.reset_lost,
            "reset_lost_notice": RESET_LOST if plan.reset_lost else None,
            "preview": preview,
            "notice": disclosure.fill_notice(plan, applied=result.applied),
            **disclosure_summary(result.listing),
            "trust": "untrusted",
        }
    )


def stage_source_view(ctx: Any, source: Any) -> dict[str, Any]:
    """후보 문서 한 줄 — 종류 이름·제목. `ref` 는 다시 보낼 때만(화면에 그리지 않는다)."""
    return ctx.clean_data(
        {
            "ref": {"doc_id": source.doc_id},
            "kind": source.kind,
            "kind_label": stages.SOURCE_LABELS.get(source.kind, source.kind),
            "title": source.title,
            "trust": "untrusted",
        }
    )


def register(app, ctx) -> None:
    svc = ctx.services["promo"]
    base = f"{ctx.prefix}/promo"

    def caution_sources() -> CautionSources:
        """다른 기능의 상태 — 요청 때마다 `ctx.services` 에서(기능끼리 import 하지 않는다). 없거나
        메서드가 없으면 None(그 조건은 거짓)."""
        patents = ctx.services.get("patents")
        outcomes = ctx.services.get("outcomes")
        return CautionSources(
            patents=patents if isinstance(patents, PatentFilingPort) else None,
            outcomes=outcomes if isinstance(outcomes, OutcomePatentPort) else None,
        )

    def view(doc: Any, *, shared: bool = False) -> dict[str, Any]:
        return promo_view(ctx, doc, shared=shared, notice=svc.notice_now(doc, caution_sources()))

    def guard(doc: Any, content: dict[str, Any], who: Any) -> dict[str, Any]:
        """공용 경로의 저장 규칙 — 동기·부작용 없음. 만들기는 거절(이 기능의 AI 경로로만), 고치기는
        글만(요약문에 없는 수치 거절), 앱이 정한 칸은 지금 문서의 값."""
        if doc is None:
            raise GuardRejected(rules.CREATE_ELSEWHERE)
        try:
            return svc.common_save(doc, content)
        except rules.PromoInputError as exc:
            raise GuardRejected(str(exc)) from None

    ctx.add_doc_guard("promo", rules.DOC_KIND, guard)

    def _own(request: Request, doc_id: str) -> tuple[str, Any]:
        owner, doc = ctx.own_doc(request, doc_id)
        if doc.kind != rules.DOC_KIND:
            raise HTTPException(404, DOC_NOT_FOUND)
        return owner, doc

    def _read(request: Request, doc_id: str) -> Any:
        view = ctx.read_doc(request, doc_id)
        if view.doc.kind != rules.DOC_KIND:
            raise HTTPException(404, DOC_NOT_FOUND)
        return view

    @app.get(base)
    async def list_promos(request: Request) -> dict[str, Any]:
        ctx.require_login(request)
        docs = svc.list_docs(ctx.owner_key(request))
        return {"promos": [list_row(ctx, d) for d in docs]}

    @app.get(f"{base}/sources")
    async def promo_sources(request: Request, q: str = "") -> dict[str, Any]:
        """고를 수 있는 공시 요약문 — 보는 사람 기준 저장소(공용 계정은 설정에 따라 internal 제외,
        internal 은 규칙이 어떤 계정에도 빼 둔다)."""
        who = ctx.require_login(request)
        docs, hidden = await svc.source_listing(who, q[:1000])
        return {
            "sources": [source_view(ctx, d) for d in docs],
            "hidden": hidden,
            "hidden_notice": rules.unknown_notice(hidden),
        }

    def desk() -> Any:
        if svc.disclosure is None:  # 조립이 늘 만든다 — 형 검사용
            raise HTTPException(404, "원문공개 확인을 쓸 수 없습니다.")
        return svc.disclosure

    @app.get(f"{base}/admin/disclosure")
    async def admin_disclosure(request: Request) -> dict[str, Any]:
        """관리자 — 원문공개 칸이 없어 종료 단계 목록에서 빠지는 공시 요약문과 공개 확인 상태."""
        ctx.require_admin(request)
        listing = await desk().listing()
        return {
            "rows": [disclosure_row(ctx, row) for row in listing.rows],
            **disclosure_summary(listing),
        }

    @app.post(f"{base}/admin/disclosure")
    async def admin_set_disclosure(request: Request, body: PromoDisclosureIn) -> dict[str, Any]:
        """관리자 — 공개 확인 켜고 끄기. 한 건은 켤 수 없으면 422, 여러 건은 켤 수 없는 것만
        건너뛰고 사유별 건수를 돌려준다. 알리오에서 비공개로 확인된 요약문은 켤 수 없다."""
        ctx.require_admin(request)
        try:
            if body.doc_ids is not None:
                result = await desk().set_many(body.doc_ids, body.on)
                return ctx.clean_data(
                    {
                        "changed": len(result.changed),
                        "same": result.same,
                        "skipped": dict(result.skipped),
                        "skipped_count": sum(result.skipped.values()),
                        "notice": disclosure.bulk_notice(
                            body.on, len(result.changed), result.same, result.skipped
                        ),
                        "rows": [disclosure_row(ctx, row) for row in result.listing.rows],
                        **disclosure_summary(result.listing),
                    }
                )
            row = await desk().set_one(body.doc_id, body.on)
        except rules.PromoInputError as exc:
            raise HTTPException(422, str(exc)) from exc
        except DisclosureStoreBroken as exc:
            raise broken_problem(exc) from None
        return {"row": disclosure_row(ctx, row)}

    @app.post(f"{base}/admin/disclosure/fill")
    async def admin_fill_disclosure(
        request: Request, body: PromoDisclosureFillIn
    ) -> dict[str, Any]:
        """관리자 — 앱에 들어온 알리오 자료로 채우기. apply=false 는 미리보기(저장 없음), true 는
        확실히 맞는 것만 반영(다시 눌러도 결과가 같다). 공시 연도 기준으로 맞춘 것은 `doc_ids` 로
        고른 것만. AI·외부 호출 없음."""
        ctx.require_admin(request)
        try:
            result = await desk().fill(apply=body.apply, doc_ids=body.doc_ids or ())
        except DisclosureStoreBroken as exc:
            raise broken_problem(exc) from None
        return fill_view(ctx, result)

    @app.post(f"{base}/admin/disclosure/reset")
    async def admin_reset_disclosure(
        request: Request, body: PromoDisclosureResetIn
    ) -> dict[str, Any]:
        """관리자 — 고른 요약문을 처음 상태(기본 제외)로 되돌린다. 어느 상태에서든 된다(잠긴 것·
        관리자가 끈 것·켜진 것). 켜지는 것은 없다. 이 목록의 요약문이 아닌 번호는 건너뛰고 사유별
        건수를 돌려준다. AI·외부 호출 없음."""
        ctx.require_admin(request)
        try:
            result = await desk().reset_many(body.doc_ids)
        except DisclosureStoreBroken as exc:
            raise broken_problem(exc) from None
        return ctx.clean_data(
            {
                "changed": len(result.changed),
                "same": result.same,
                "skipped": dict(result.skipped),
                "skipped_count": sum(result.skipped.values()),
                "notice": disclosure.reset_notice(len(result.changed), result.same, result.skipped),
                "rows": [disclosure_row(ctx, row) for row in result.listing.rows],
                **disclosure_summary(result.listing),
            }
        )

    @app.get(f"{base}/stages")
    async def promo_stages(request: Request, project_id: str = "") -> dict[str, Any]:
        """과제 폴더 [홍보문 만들기] — 기본 단계(과제 단계에서)·단계별 후보 문서·특허 출원 전
        주의."""
        ctx.require_login(request)
        owner, project = ctx.own_project(request, project_id[:40])
        opts = await svc.stage_options(owner, project, caution=caution_sources())
        return ctx.clean_data(
            {
                "project": {"id": project.id, "title": project.title},
                "project_stage": opts["project_stage"],
                "default_stage": opts["default_stage"],
                "stages": [
                    {
                        "stage": row["stage"],
                        "label": stages.stage_label(row["stage"]),
                        "sources": [stage_source_view(ctx, s) for s in row["sources"]],
                        # 중간인지 완료인지 모르는 보고서 — 화면이 묻는다(고르면 그 문서에 남긴다)
                        "ask": [stage_source_view(ctx, s) for s in row["ask"]],
                        "ask_notice": stages.ASK_PHASE if row["ask"] else None,
                        # 내용(서식 값)이 없어 자료로 쓰이지 않는 보고서
                        "empty": [stage_source_view(ctx, s) for s in row["empty"]],
                        "empty_notice": stages.EMPTY_REPORT if row["empty"] else None,
                        "missing": row["missing"],
                        "caution": caution_block(row["patent"]),
                        # 이 행의 자료(과제 문서)로 만들면 확인이 필요하다 — 종료도 보고서로 만들면
                        # 필요.
                        # 종료의 공시 요약문은 확인 없음(`summary_confirm_needed`)
                        "confirm_needed": stages.needs_confirm(row["stage"], "project"),
                        "summary_confirm_needed": (
                            stages.needs_confirm("final", "summary")
                            if row["stage"] == "final"
                            else None
                        ),
                    }
                    for row in opts["stages"]
                ],
                "trust": "untrusted",
            }
        )

    @app.post(f"{base}/ai/draft", status_code=201)
    async def make_draft(request: Request, body: PromoDraftIn) -> dict[str, Any]:
        """새 초안 — 이 요청을 받았을 때만 AI 를 부른다. 브라우저가 끊으면 멈춘다(499, 저장
        없음)."""
        ctx.require_login(request)
        owner = ctx.owner_key(request)
        project_id = None
        if body.project_id:
            owner, project = ctx.own_project(request, body.project_id)
            project_id = project.id
        try:
            doc = await cancel_on_disconnect(
                request,
                svc.create(
                    owner,
                    stage=body.stage,
                    source_ref=body.source_ref.doc_id if body.source_ref else None,
                    kinds=body.kinds,
                    project_id=project_id,
                    source_docs=[str(x)[:60] for x in body.source_docs or []] or None,
                    report_phases={str(k)[:60]: v for k, v in (body.report_phases or {}).items()},
                    caution=caution_sources(),
                ),
            )
        except rules.PromoInputError as exc:
            raise HTTPException(422, str(exc)) from exc
        except ProjectNotFound:
            raise HTTPException(404, PROJECT_NOT_FOUND) from None
        except ProjectUnreadable:
            raise ctx.unreadable("project", project_id or "") from None
        except (DocRejected, ProjectRejected) as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"promo": view(doc)}

    @app.get(f"{base}/{{doc_id}}")
    async def get_promo(request: Request, doc_id: str) -> dict[str, Any]:
        found = _read(request, doc_id)
        return {"promo": view(found.doc, shared=found.shared)}

    @app.put(f"{base}/{{doc_id}}")
    async def save_promo(request: Request, doc_id: str, body: PromoEditIn) -> dict[str, Any]:
        owner, doc = _own(request, doc_id)
        edits = {
            k: v.model_dump()
            for k, v in (("press", body.press), ("news", body.news), ("video", body.video))
            if v is not None
        }
        try:
            result = await svc.save_edit(owner, doc, base_version=body.base_version, edits=edits)
        except rules.PromoInputError as exc:
            raise HTTPException(422, str(exc)) from exc
        except DocNotFound:
            raise HTTPException(404, DOC_NOT_FOUND) from None
        except DocUnreadable:
            raise ctx.unreadable("doc", doc_id) from None
        except DocConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except DocRejected as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"promo": view(result.doc), "saved": result.saved}

    @app.post(f"{base}/{{doc_id}}/confirm")
    async def confirm_promo(request: Request, doc_id: str, body: PromoConfirmIn) -> dict[str, Any]:
        """공개 확인 — 작성자(문서 주인)만. 기록은 meta 에 시각만(공용 저장 경로가 바꿀 수 없다)."""
        owner, doc = _own(request, doc_id)
        try:
            result = svc.confirm(owner, doc, ok=body.ok)
        except rules.PromoInputError as exc:
            raise HTTPException(422, str(exc)) from exc
        except DocNotFound:
            raise HTTPException(404, DOC_NOT_FOUND) from None
        except DocUnreadable:
            # 저장하면서 다시 읽는다 — 그 사이 파일이 깨졌으면 다른 경로와 같은 안내(500 아님)
            raise ctx.unreadable("doc", doc_id) from None
        except DocConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except DocRejected as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"promo": view(result.doc), "saved": result.saved}

    @app.post(f"{base}/{{doc_id}}/ai/redraft")
    async def redraft_promo(request: Request, doc_id: str, body: PromoRedraftIn) -> dict[str, Any]:
        """다시 만들기 — 사용자가 눌렀을 때만. 같은 요약문·같은 갈래로 새 버전."""
        ctx.require_login(request)
        owner, doc = _own(request, doc_id)
        if body.base_version != doc.version:
            raise HTTPException(409, CONFLICT)
        try:
            result = await cancel_on_disconnect(
                request,
                svc.redraft(owner, doc, base_version=body.base_version, caution=caution_sources()),
            )
        except rules.PromoInputError as exc:
            raise HTTPException(422, str(exc)) from exc
        except ProjectNotFound:
            raise HTTPException(422, stages.NO_PROJECT) from None
        except PromoAiFailed as exc:
            # 저장하지 않았다 — 지금 글(사람이 고친 글 포함)은 그대로
            raise HTTPException(
                503, rules.redraft_failed_notice(reason_label(exc.reason))
            ) from None
        except DocNotFound:
            raise HTTPException(404, DOC_NOT_FOUND) from None
        except DocUnreadable:
            raise ctx.unreadable("doc", doc_id) from None
        except DocConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except DocRejected as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"promo": view(result.doc), "saved": result.saved}

    @app.get(f"{base}/{{doc_id}}/hwpx")
    async def promo_hwpx(request: Request, doc_id: str) -> Response:
        doc = _read(request, doc_id).doc
        try:
            data = svc.render(doc, notice=svc.notice_now(doc, caution_sources()))
        except PromoNotConfirmed:
            raise HTTPException(409, stages.CONFIRM_NEEDED) from None
        except (RenderRejected, RuntimeError):
            raise HTTPException(409, RENDER_FAILED) from None
        source = rules.read_source(doc.meta)
        content = rules.read_content(doc.content)
        stamp = ctx.today().strftime("%Y%m%d")
        label = stages.stage_label(content.stage)
        name = safe_title(f"{rules.SHOWN_NAME}({label}) {source.title}".strip())
        return Response(
            content=data,
            media_type=HWPX_MEDIA_TYPE,
            headers={
                "content-disposition": content_disposition(
                    f"{name}_{stamp}.hwpx", f"promo-{stamp}.hwpx"
                ),
                "x-rra-version": str(doc.version),
            },
        )
