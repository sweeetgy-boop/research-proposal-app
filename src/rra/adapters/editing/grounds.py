"""문단의 근거 자료 (ADR 0134·0136).

제안서(`ProposalGrounds`) — 문장이 인용한 자료의 글을 초안 때의 검색 기록에서 읽는다.

공용 계정의 제안서에서는 사내(internal) 자료를 뺀다 — 초안을 쓸 때와 같은 범위다. 옛 기록이라 공개
범위를 모르는 자료는 공개로 본다(기존 규칙과 같다). 인용은 했는데
검색 기록에서 찾을 수 없는 자료는 글 없이 사내로 표시한다 — 사내 자료를 보내지 않는
설정이면 그 문단을 보내지 않게.

작업 문서(`WorkDocGrounds`) — 그 문서에 적혀 있는 근거만(`rules/edit_grounds`).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from rra.application.ports.edit_ai import Ground
from rra.application.ports.editable_doc import EditBase
from rra.domain.models.draft import Section
from rra.domain.models.run import RetrievalSnapshot, is_valid_run_id
from rra.domain.rules import edit_grounds
from rra.domain.rules.edit_map import block_id
from rra.domain.rules.project_ids import is_doc_id
from rra.domain.rules.trust import normalize_evidence_id


class ProposalGrounds:
    """base 는 `ProposalEditor.read` 가 준 것이어야 한다."""

    def __init__(self, runs: Any, snapshot: Callable[[str, str], RetrievalSnapshot | None]):
        self.runs, self.snapshot = runs, snapshot

    def handles(self, ref: str) -> bool:
        return is_valid_run_id(ref)

    async def grounds(self, owner: str, ref: str, base: EditBase) -> dict[str, list[Ground]]:
        found = self.snapshot(owner, ref)
        public_only = (await self.runs.status(owner, ref)).scope == "public"
        version = base.doc.version
        lines = {c.key for c in base.doc.cells if c.shape == "line"}
        out: dict[str, list[Ground]] = {}
        for section in base.raw.sections:
            for i, ids in enumerate(_cited(section, joined=section.key in lines)):
                texts = _texts(found, ids, public_only) if found is not None else []
                if not public_only and any(e not in _known(found) for e in ids):
                    texts.append(Ground(text="", internal=True))  # 무엇을 인용했는지 알 수 없다
                if texts:
                    out[block_id(version, section.key, i)] = texts
        return out


class WorkDocGrounds:
    """base 는 `FormDocEditor.read` 가 준 것이어야 한다."""

    def handles(self, ref: str) -> bool:
        return is_doc_id(ref)

    async def grounds(
        self,
        owner: str,  # noqa: ARG002 — 이미 읽은 문서 안에서만 찾는다
        ref: str,  # noqa: ARG002
        base: EditBase,
    ) -> dict[str, list[Ground]] | None:
        found = edit_grounds.grounds_of(base.raw, base.doc.cells)
        if found is None:
            return None
        return {k: [Ground(text=t, internal=own) for t, own in v] for k, v in found.items() if v}


def _cited(section: Section, *, joined: bool) -> list[list[str]]:
    """문단마다 인용한 자료 번호. 한 줄 칸은 문장이 여럿이어도 문단 하나다."""
    per = [[normalize_evidence_id(e) for e in s.evidence] for s in section.sentences]
    return [list(dict.fromkeys(e for ids in per for e in ids))] if joined else per


def _known(found: RetrievalSnapshot | None) -> set[str]:
    return {x for c in found.chunks for x in (c.chunk_id, c.doc_id)} if found else set()


def _texts(found: RetrievalSnapshot, ids: list[str], public_only: bool) -> list[Ground]:
    out: list[Ground] = []
    docs: list[str] = []
    hidden = {c.doc_id for c in found.chunks if public_only and c.visibility == "internal"}
    for c in found.chunks:
        if c.chunk_id not in ids and c.doc_id not in ids:
            continue
        internal = c.visibility == "internal"
        if public_only and internal:
            continue
        out.append(Ground(text=f"{c.heading or ''}\n{c.text}".strip(), internal=internal))
        if c.doc_id not in docs:
            docs.append(c.doc_id)
    for doc_id in docs:
        facts = [] if doc_id in hidden else [f.as_text() for f in found.facts.get(doc_id, [])]
        if facts:  # 표에서 뽑은 값 — 자료 글에는 흩어져 있다
            of_doc = [c for c in found.chunks if c.doc_id == doc_id]
            internal = any(c.visibility == "internal" for c in of_doc)
            out.append(Ground(text="\n".join(facts), internal=internal))
    return out
