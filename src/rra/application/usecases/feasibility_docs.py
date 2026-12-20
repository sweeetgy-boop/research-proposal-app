"""타당성 검토서·자가 점검 작업 문서 (ADR 0094) — 과제 폴더 문서로 만들고 고친다.

- 검토서: 문서 종류 `feasibility_review`, 서식 `standard_annex02`. 내용
  `{"values": 서식 칸 값, "review": FeasibilityReview, "source": {...}}` —
  `GET /v1/docs/{id}/hwpx` 는 `values` 만 한글 파일에 넣는다(참고 등급·4개 기준 표는 화면에만).
- 올린 HWPX: 먼저 검토서 문서를 하나 만들어 읽은 항목(`upload`)과 원문 파일(`files/proposal.hwpx`)을
  둔다(AI 를 부르지 않는다). `review_upload` 가 그 문서에 검토 내용을 채운다(새 버전).
- 자가 점검: 문서 종류 `self_check`, 서식 없음. 내용 `{"check": SelfCheck, "source": {...}}` —
  등급·사유 칸이 저장에도 응답에도 없다.
- 소유 확인은 부르는 쪽(REST `ctx.own_run`·`own_project`·`own_doc`) 몫이다. 여기는 그 소유자
  키로만 쓴다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from rra.application.usecases.feasibility import FeasibilityReviewer
from rra.application.usecases.proposal_values import ProposalValues
from rra.application.usecases.read_proposal_hwpx import ReadProposalHwpx
from rra.domain.models import Principal
from rra.domain.models.form import FormSpec
from rra.domain.models.project import DocKind, WorkDoc
from rra.domain.models.proposal_values import ParsedProposal
from rra.domain.rules import feasibility as rules
from rra.domain.rules import forms as form_rules
from rra.domain.rules import proposal_values as pv

REVIEW_KIND = DocKind.FEASIBILITY_REVIEW.value
SELF_CHECK_KIND = DocKind.SELF_CHECK.value
UPLOAD_FILE = "proposal.hwpx"
MAX_TITLE = 80


class ProposalEmpty(ValueError):
    """제안서에 검토할 글이 하나도 없다 (초안 전·빈 파일)."""


class NotAnUpload(ValueError):
    """올린 제안서를 담은 검토서 문서가 아니다."""


@dataclass
class Created:
    doc: WorkDoc
    parsed: ParsedProposal


def _title(prefix: str, proposal_title: str) -> str:
    name = " ".join((proposal_title or "").split()) or "제목 없는 제안서"
    text = f"{prefix} — {name}"
    return text if len(text) <= MAX_TITLE else text[: MAX_TITLE - 1] + "…"


class FeasibilityDesk:
    def __init__(
        self,
        *,
        projects: Any,  # ProjectManager
        reviewer: FeasibilityReviewer,
        proposal_values: ProposalValues,
        read_hwpx: ReadProposalHwpx,
        review_spec: FormSpec,
        proposal_spec: FormSpec,
        settings: Any,
    ):
        self.projects, self.reviewer = projects, reviewer
        self.proposal_values, self.read_hwpx = proposal_values, read_hwpx
        self.review_spec, self.proposal_spec = review_spec, proposal_spec
        self.settings = settings

    # ── 제안서 읽기 ───────────────────────────────────────
    async def from_run(self, owner: str, run_id: str) -> tuple[ParsedProposal, Any]:
        """(항목 값, ② 입력). 없는 제안서는 RunNotFound, 초안이 없으면 ProposalNotReady
        (공용 입구 `ProposalValues` 가 판정한다)."""
        parsed = await self.proposal_values(owner, run_id)
        return parsed, await self.proposal_values.request(owner, run_id)

    def project_for_run(self, owner: str, run_id: str, project_id: str | None) -> str | None:
        """검토서를 달 과제 — 준 과제가 있으면 그것, 없으면 그 제안서의 과제."""
        if project_id:
            return project_id
        return self.projects.ensure_project_for_run(owner, run_id).id

    # ── 검토서 ────────────────────────────────────────────
    async def review_run(
        self, owner: str, run_id: str, principal: Principal, project_id: str | None = None
    ) -> WorkDoc:
        parsed, req = await self.from_run(owner, run_id)
        outcome = await self.reviewer.review(parsed, request=req, principal=principal)
        target = self.project_for_run(owner, run_id, project_id)
        return self.projects.create_doc(
            owner,
            kind=REVIEW_KIND,
            title=_title("타당성 검토서", parsed.title),
            project_id=target,
            form_id=self.review_spec.id,
            content={
                "values": outcome.values,
                # 앱이 채운 값 — 다시 검토할 때 사람이 고친 칸을 가린다
                "generated": outcome.values,
                "review": outcome.review.model_dump(mode="json"),
                "source": {"origin": "run", "run_id": run_id, "version": parsed.version},
            },
        )

    async def upload(self, owner: str, data: bytes, project_id: str | None = None) -> Created:
        """올린 HWPX → 검토서 문서(검토 전). 읽은 항목과 원문 파일을 둔다. AI 는 부르지 않는다."""
        parsed = await self.read_hwpx(data)
        if not pv.has_body(self.proposal_spec, parsed.values):
            # 빈 양식·안내 글뿐 — 문서를 만들지 않고 AI 도 부르지 않는다
            raise ProposalEmpty("upload")
        values = rules.form_values(self.review_spec, parsed.values, rows=[], overlap_checked=False)
        doc = self.projects.create_doc(
            owner,
            kind=REVIEW_KIND,
            title=_title("타당성 검토서", parsed.title),
            project_id=project_id,
            form_id=self.review_spec.id,
            content={
                "values": values,
                "generated": values,
                "review": None,
                "upload": parsed.model_dump(mode="json"),
                "source": {"origin": "upload", "file": UPLOAD_FILE},
            },
        )
        self.projects.save_file(owner, doc.id, UPLOAD_FILE, data)
        return Created(doc=doc, parsed=parsed)

    def uploaded(self, doc: WorkDoc) -> ParsedProposal:
        """검토서 문서에 담긴 올린 제안서 — 저장된 값은 다시 서식 모양으로 맞춘다(고쳐 저장했을
        수 있다)."""
        raw = doc.content.get("upload") if doc.kind == REVIEW_KIND else None
        if not isinstance(raw, dict):
            raise NotAnUpload(doc.id)
        try:
            values = form_rules.normalize(self.proposal_spec, raw.get("values") or {})
        except form_rules.FormValueError:
            raise NotAnUpload(doc.id) from None
        not_found = [k for k in raw.get("not_found") or [] if self.proposal_spec.section(str(k))]
        stored = raw.get("unclear") if isinstance(raw.get("unclear"), dict) else {}
        unclear = {
            str(k): str(v)
            for k, v in stored.items()
            if self.proposal_spec.section(str(k)) and v in pv.UNCLEAR_LABELS
        }
        return ParsedProposal(
            origin="upload",
            values=values,
            not_found=not_found,
            unclear=unclear,
            title=pv.item_text(values, "title"),
            truncated=bool(raw.get("truncated")),
        )

    async def review_upload(self, owner: str, doc: WorkDoc, principal: Principal) -> WorkDoc:
        parsed = self.uploaded(doc)
        outcome = await self.reviewer.review(parsed, request=None, principal=principal)
        content = dict(doc.content)
        current = content.get("values") if isinstance(content.get("values"), dict) else {}
        generated = content.get("generated") if isinstance(content.get("generated"), dict) else None
        # 사람이 고친 칸(검토자·사유·기타의견 등, 앱 값과 달라진 칸)은 남기고 앱이 채우는 칸만 새로
        content["values"] = rules.keep_human_edits(
            self.review_spec, generated=generated, current=current, fresh=outcome.values
        )
        content["generated"] = outcome.values
        content["review"] = outcome.review.model_dump(mode="json")
        return self.projects.save_doc(owner, doc.id, base_version=doc.version, content=content).doc

    # ── 자가 점검 ─────────────────────────────────────────
    async def self_check(self, owner: str, run_id: str, principal: Principal) -> WorkDoc:
        parsed, req = await self.from_run(owner, run_id)
        outcome = await self.reviewer.review(
            parsed, request=req, principal=principal, self_check=True
        )
        check = outcome.self_check()
        return self.projects.create_doc(
            owner,
            kind=SELF_CHECK_KIND,
            title=_title("제출 전 자가 점검", parsed.title),
            project_id=self.project_for_run(owner, run_id, None),
            form_id=None,
            content={
                "check": check.model_dump(mode="json"),
                "source": {"origin": "run", "run_id": run_id, "version": parsed.version},
            },
        )

    # ── 목록 ──────────────────────────────────────────────
    def list_docs(self, owner: str) -> list[WorkDoc]:
        docs = [
            d for d in self.projects.list_docs(owner) if d.kind in (REVIEW_KIND, SELF_CHECK_KIND)
        ]
        return sorted(docs, key=lambda d: d.updated_at, reverse=True)
