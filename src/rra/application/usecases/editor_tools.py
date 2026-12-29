"""편집 화면이 쓰는 두 유스케이스의 묶음 — 조립이 만들어 REST 에 건넨다 (ADR 0132·0134).

저장하는 `desk` 와 후보만 내는 `rewriter` 는 서로를 모른다.
"""

from __future__ import annotations

from dataclasses import dataclass

from rra.application.usecases.edit_document import EditDocument
from rra.application.usecases.rewrite_passage import RewritePassage


@dataclass(frozen=True)
class EditorTools:
    desk: EditDocument
    rewriter: RewritePassage | None = None  # None 이면 AI 로 고치는 주소도 없다
