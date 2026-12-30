"""편집 화면이 쓰는 두 유스케이스의 묶음 — 조립이 만들어 REST 에 건넨다 (ADR 0132·0134).

저장하는 `desk` 와 후보만 내는 `rewriter` 는 서로를 모른다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from rra.application.ports.editable_doc import OwnSavePort
from rra.application.usecases.edit_document import EditDocument
from rra.application.usecases.rewrite_passage import RewritePassage


@dataclass(frozen=True)
class EditorTools:
    desk: EditDocument
    rewriter: RewritePassage | None = None  # None 이면 AI 로 고치는 주소도 없다
    # 제 저장 길이 있는 문서 종류 → 그 기능의 서비스. 기능끼리 서로를 만들지 않으므로 앱이 뜰 때
    # `connect` 로 잇는다. None 이면(그 기능이 꺼져 있으면) 그 종류는 열리지 않는다
    owned: dict[str, OwnSavePort | None] = field(default_factory=dict)

    def connect(self, services: Mapping[str, Any]) -> None:
        """기능 이름은 문서 종류와 같다."""
        for kind in self.owned:
            self.owned[kind] = services.get(kind)
