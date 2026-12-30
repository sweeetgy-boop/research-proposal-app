"""문서 다듬기 (ADR 0099) — 올린 제안서 HWPX → 항목별 점검 → AI 보완 초안 → 받아들인 것만 최종 글.

    desk = RefineDesk(projects=…, read_hwpx=…, spec=…, ask=…, system=…, renderer=…, settings=…)
    doc = await desk.upload(owner, data, project_id)       # 문서 만들기 + 규칙 점검 (AI 없음)
    doc = await desk.draft(owner, doc)                     # AI 보완 초안 (사용자가 눌렀을 때)
    doc = desk.decide(owner, doc, decisions, base_version) # 받아들이기·원문 유지·직접 고치기
    data = desk.render(doc)                                # 최종 글 → 별지 제2호서식 HWPX

- 작업 문서: 종류 `refined_proposal`, 서식 없음(`form_id=None` — 제안서 서식은 작업 문서로 만들지
  않는다), 내용 `RefineContent`. 원문 파일은 그 문서의 `files/original.hwpx`.
- 규칙은 `domain/rules/refine`. 여기는 순서와 저장만.
- 올린 글은 비신뢰 텍스트 — AI 에는 기존 비신뢰 구획(`trust.untrusted_block`)으로만 보낸다.
- AI 가 실패하면 규칙 점검 결과만 남는다(`draft.status = failed` + 사유, 초안 없음).
- 소유 확인은 부르는 쪽(REST `ctx.own_doc`·`own_project`) 몫이다.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from rra.application.ports.clock import Stamp
from rra.application.ports.refined_renderer import RefinedProposalRendererPort
from rra.application.usecases.read_proposal_hwpx import ReadProposalHwpx
from rra.domain.models.document import Chunk
from rra.domain.models.form import FormSpec
from rra.domain.models.project import WorkDoc
from rra.domain.models.refine import DraftOutcome, RefineContent, RefineSettings
from rra.domain.rules import forms as form_rules
from rra.domain.rules import proposal_values as pv
from rra.domain.rules import refine as rules
from rra.domain.rules.ai_record import with_ai_record
from rra.domain.rules.llm_output import parse_object
from rra.domain.rules.trust import untrusted_block

logger = logging.getLogger("rra.refine")

ORIGINAL_FILE = "original.hwpx"
MAX_TITLE = 80
REASON_NO_TARGET = "다듬을 문장이 있는 항목이 없습니다(빠진 항목은 직접 적어 주십시오)."
REASON_NO_MODEL = "호출 실패 (쓸 수 있는 AI 없음)"
REASON_FAILED = "호출 실패"


class RefineEmpty(ValueError):
    """올린 파일에 제안서 본문 항목이 하나도 없다 (빈 양식·다른 문서)."""


class NotRefineDoc(ValueError):
    """다듬는 문서가 아니거나 내용을 읽을 수 없다."""


def _title(name: str) -> str:
    name = " ".join((name or "").split()) or "제목 없는 제안서"
    text = f"문서 다듬기 — {name}"
    return text if len(text) <= MAX_TITLE else text[: MAX_TITLE - 1] + "…"


class RefineDesk:
    def __init__(
        self,
        *,
        projects: Any,  # ProjectManager
        read_hwpx: ReadProposalHwpx,  # 서식은 rules.lenient_spec(spec) 로 만든 것
        spec: FormSpec,
        ask: Any,  # ArgonFirst (parts.ask("refine"))
        system: str,  # adapters/llm/prompts/refine.md
        renderer: RefinedProposalRendererPort | None,
        settings: RefineSettings,
        limits: Mapping[str, int] | None = None,  # 항목 key → 글자 수 상한 (rules.char_limits)
        clock: Stamp,
    ):
        self.projects, self.read_hwpx = projects, read_hwpx
        self.spec, self.ask, self.system = spec, ask, system
        self.renderer, self.settings = renderer, settings
        self.limits = dict(limits or {})
        self.clock = clock

    # ── 올리기 ────────────────────────────────────────────
    def check(
        self,
        values: Mapping[str, Any],
        not_found: list[str],
        unclear: Mapping[str, str] | None = None,
    ):
        return rules.check(
            self.spec,
            values,
            not_found,
            limits=self.limits,
            max_sentence_chars=self.settings.max_sentence_chars,
            unclear=unclear,
        )

    async def upload(self, owner: str, data: bytes, project_id: str | None = None) -> WorkDoc:
        """올린 HWPX → 다듬는 문서(점검까지). 빈 양식은 문서를 만들지 않는다(RefineEmpty). 읽기
        실패는 `ProposalUnreadable`(공용 입구) 그대로."""
        parsed = await self.read_hwpx(data)
        if not pv.has_body(self.spec, parsed.values):
            raise RefineEmpty("upload")
        original = form_rules.normalize(rules.lenient_spec(self.spec), parsed.values)
        content = RefineContent(
            original=original,
            not_found=list(parsed.not_found),
            truncated=parsed.truncated,
            unclear=dict(parsed.unclear),
            check=self.check(original, list(parsed.not_found), parsed.unclear),
            final=rules.build_final(self.spec, original, None, {}),
            source={"origin": "upload", "file": ORIGINAL_FILE},
        )
        doc = self.projects.create_doc(
            owner,
            kind=rules.KIND,
            title=_title(parsed.title),
            project_id=project_id,
            form_id=None,
            content=content.model_dump(mode="json"),
        )
        self.projects.save_file(owner, doc.id, ORIGINAL_FILE, data)
        return doc

    # ── 읽기 ──────────────────────────────────────────────
    def content(self, doc: WorkDoc) -> RefineContent:
        if doc.kind != rules.KIND:
            raise NotRefineDoc(doc.id)
        try:
            return RefineContent.model_validate(doc.content)
        except ValueError:
            raise NotRefineDoc(doc.id) from None

    # ── AI 보완 초안 ──────────────────────────────────────
    def prompt(self, content: RefineContent, targets: list[str]) -> str:
        """올린 원문은 기존 비신뢰 구획(`trust.untrusted_block` — `<doc id="항목 key">`, 구획 태그
        위조 무력화)으로만 보낸다. 문장 번호 `[n]` 은 앱이 붙인다. 앱이 찾은 문제(규칙 문장 —
        원문 글을 싣지 않는다)는 구획 밖에 둔다."""
        limit = self.settings.max_item_chars
        by_key = {it.key: it for it in content.check.items}
        chunks: list[Chunk] = []
        problems: list[str] = []
        for key in targets:
            section = self.spec.section(key)
            item = by_key.get(key)
            if section is None or item is None:
                continue
            body: list[str] = []
            used = 0
            for i, text in enumerate(rules.lines_of(content.original.get(key))):
                if used >= limit:
                    break
                text = text[: limit - used]
                used += len(text)
                body.append(f"[{i}] {text}")
            chunks.append(
                Chunk(chunk_id=key, doc_id=key, ordinal=len(chunks), heading=section.title,
                      text="\n".join(body))
            )  # fmt: skip
            problems.append(f"- {key} ({section.title})")
            for p in item.problems:
                where = f" [{p.sentence}]번 문장" if p.sentence is not None else " 항목 전체"
                problems.append(f"  ·{where} — {p.kind_label}: {p.text}")
        return "\n".join(
            [
                "[다듬을 항목] 사용자가 직접 쓴 제안서 원문입니다. 구획 id 는 항목 key 입니다.",
                untrusted_block(chunks),
                "\n[앱이 찾은 문제]",
                *problems,
                "\n[출력] 지시한 모양의 JSON 객체 하나.",
            ]
        )

    async def _ask(self, content: RefineContent, targets: list[str]) -> DraftOutcome:
        if self.ask is None:
            return DraftOutcome(status="failed", reason=REASON_NO_MODEL, asked=targets)

        def check(raw: str):
            parsed = rules.parse_draft(
                parse_object(raw), spec=self.spec, original=content.original, targets=targets
            )
            if parsed is None:
                return None, "invalid"
            items, dropped = parsed
            if any(d.value for d in items.values()):
                return parsed, None
            # 고쳐 쓴 글이 하나도 없다 — 대신할 모델이 있으면 묻고, 없으면 이 결과(사유)를 보인다
            return parsed, "filtered" if dropped else "empty"

        try:
            res = await self.ask.ask(
                self.prompt(content, targets),
                system=self.system,
                check=check,
                max_tokens=self.settings.max_tokens,
            )
        except Exception as exc:  # noqa: BLE001 — AI 실패는 규칙 점검 결과로 이어 간다
            logger.warning("refine.ai_failed error=%s", type(exc).__name__)
            return DraftOutcome(status="failed", reason=REASON_FAILED, asked=targets)
        if res.value is None:
            return DraftOutcome(
                status="failed", reason=res.reason_label or REASON_FAILED, asked=targets
            )
        items, dropped = res.value
        logger.info(
            "refine.draft items=%d drafted=%d dropped=%d",
            len(targets),
            sum(1 for d in items.values() if d.value),
            dropped,
        )
        return DraftOutcome(
            status="ok",
            items=items,
            asked=targets,
            dropped=dropped,
            model="local" if res.fallback else "remote",
            made_by=res.made_by,
        )

    async def draft(self, owner: str, doc: WorkDoc) -> WorkDoc:
        """문제가 있는 항목만 AI 보완 초안. 이전 초안의 '받아들임' 결정은 지운다(글이 바뀌었다)."""
        content = self.content(doc)
        targets = rules.draft_targets(
            content.check, content.original, self.settings.max_draft_items
        )
        if not targets:
            outcome = DraftOutcome(status="skipped", reason=REASON_NO_TARGET)
        else:
            outcome = await self._ask(content, targets)
        outcome = outcome.model_copy(update={"made_at": self.clock()})
        decisions = rules.reset_accepts(content.decisions)
        updated = content.model_copy(
            update={
                "draft": outcome,
                "decisions": decisions,
                "final": rules.build_final(self.spec, content.original, outcome, decisions),
            }
        )
        return self.projects.save_doc(
            owner,
            doc.id,
            base_version=doc.version,
            content=updated.model_dump(mode="json"),
            meta=with_ai_record(doc.meta, outcome.made_by),
        ).doc

    # ── 결정 ──────────────────────────────────────────────
    def decide(
        self, owner: str, doc: WorkDoc, decisions: Mapping[str, Any], base_version: int
    ) -> WorkDoc:
        """들어온 항목별 결정만 바꾼다(없는 항목은 그대로, None 은 결정 지우기). 잘못된 결정은
        `GuardRejected`(화면 문구), 버전이 다르면 `DocConflict`."""
        content = self.content(doc)
        found = rules.apply_decisions(
            self.spec, content, decisions, max_edit_chars=self.settings.max_edit_chars
        )
        updated = content.model_copy(
            update={
                "decisions": found,
                "final": rules.build_final(self.spec, content.original, content.draft, found),
            }
        )
        return self.projects.save_doc(
            owner, doc.id, base_version=base_version, content=updated.model_dump(mode="json")
        ).doc

    # ── 내려받기 ──────────────────────────────────────────
    def render(self, doc: WorkDoc) -> bytes:
        if self.renderer is None:
            raise RuntimeError("렌더러 없음")
        return self.renderer.render(self.content(doc).final)

    @property
    def render_mode(self) -> str:
        return self.renderer.mode if self.renderer is not None else "none"

    # ── 목록 ──────────────────────────────────────────────
    def list_docs(self, owner: str) -> list[WorkDoc]:
        docs = self.projects.list_docs(owner, kind=rules.KIND)
        return sorted(docs, key=lambda d: d.updated_at, reverse=True)
