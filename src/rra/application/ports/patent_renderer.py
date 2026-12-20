"""특허 문서 → 한글 파일(HWPX) 포트 (ADR 0104).

`PatentRendererPort.render(spec, values, *, banner, notices=())` — `spec` 은 기능 안의 정리본 정의
(`domain/rules/patents.PRIOR_ART_FORM`·`DISCLOSURE_FORM`·`SPEC_FORM`, 서식 등록 없음), 값 모양은
`domain/rules/forms.normalize`. 파일의 **첫 줄은 `banner`**("변리사 검토용 초안 — 출원 서류로 바로
쓰지 마십시오"), 그다음 문서 이름, 안내 줄(`notices`), 항목들. 비워 두는 칸(blank — 발명자·기여도)은
어떤 값이 와도 빈칸. 전자출원 서식이 아니다(출원 서류로 바로 쓰지 않는다).

구현 `adapters/rendering/patent_draft.PatentDraftRenderer` — 보안 F(sanitize → 글 노드 → defusedxml
재파싱). 렌더 실패는 `RenderRejected` 계열.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol, runtime_checkable

from rra.domain.models.form import FormSpec


@runtime_checkable
class PatentRendererPort(Protocol):
    def render(
        self,
        spec: FormSpec,
        values: Mapping[str, Any],
        *,
        banner: str,
        notices: Sequence[str] = (),
    ) -> bytes: ...
