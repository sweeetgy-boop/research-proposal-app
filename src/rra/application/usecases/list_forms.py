"""서식 등록 목록 (ADR 0090) — `rra forms list`·서식 목록 응답이 쓰는 한 줄 요약.

등록 정보(FormSpec)와 렌더 포트만 본다. 양식 원본은 칸 위치만 확인하고(렌더 포트가 원본을 열어
등록 정보의 머리글·주소를 찾아본다) 내용은 출력하지 않는다 — "있음/없음"과 등록 정보의 칸
위치로 찾지 못한 항목 key 만 돌려준다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from rra.application.ports.form_renderer import FormRendererPort
from rra.application.ports.renderer import RenderRejected
from rra.domain.models.form import FormSpec

ORIGINAL_NEEDED = "양식 원본 필요"


@dataclass(frozen=True)
class FormListing:
    """서식 한 건의 요약."""

    id: str
    number: str
    name: str
    regulation: str
    basis: str
    revised: str
    renderer: str
    doc_kind: str
    sections: int
    required: int
    inherits: list[str] = field(default_factory=list)  # 이어받는 문서 종류
    original: str = ""  # 받을 원본 파일 이름
    has_original: bool = False
    unfilled: list[str] = field(default_factory=list)  # 원본에서 칸을 못 찾은 항목 key
    original_error: str = ""  # 원본을 읽지 못했을 때의 사유

    @property
    def original_status(self) -> str:
        """원본 상태 한 줄 — 없으면 "양식 원본 필요"."""
        if not self.has_original:
            return ORIGINAL_NEEDED
        if self.original_error:
            return "원본 있음 — 읽지 못함"
        if self.unfilled:
            return f"원본 있음 — 칸 확인 필요 {len(self.unfilled)}건"
        return "원본 있음"


class ListForms:
    def __init__(self, forms: Mapping[str, FormSpec], renderer: FormRendererPort):
        self.forms = forms
        self.renderer = renderer

    def __call__(self) -> list[FormListing]:
        return [self._one(spec) for spec in self.forms.values()]

    def _one(self, spec: FormSpec) -> FormListing:
        has = self.renderer.has_original(spec)
        unfilled: list[str] = []
        error = ""
        if has:
            try:
                unfilled = list(self.renderer.unfilled(spec))
            except RenderRejected as exc:
                error = type(exc).__name__
        return FormListing(
            id=spec.id,
            number=spec.number,
            name=spec.name,
            regulation=spec.regulation,
            basis=spec.basis,
            revised=spec.revised,
            renderer=spec.renderer,
            doc_kind=spec.doc_kind,
            sections=len(spec.sections),
            required=sum(1 for s in spec.sections if s.required),
            inherits=[inh.source for inh in spec.inherits],
            original=spec.original,
            has_original=has,
            unfilled=unfilled,
            original_error=error,
        )
