"""예시 과제 보기 (ADR 0130) — 자료를 읽어 검증한 뒤 화면 모양으로 준다. 읽기만 한다.

AI·검색·제안서·과제·문서 저장소를 받지 않는다 — 예시가 유사과제 검색·사용 실적·기한·공유에 섞일
길이 없다. 한 번 읽은 것은 앱이 떠 있는 동안 다시 읽지 않는다.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

from rra.application.ports.example_library import ExampleLibraryPort, ExampleUnreadable
from rra.domain.models.example import ExamplesSettings, ExampleView
from rra.domain.models.form import FormSpec
from rra.domain.rules import examples as rules

logger = logging.getLogger("rra.examples")


class ExampleShelf:
    def __init__(
        self,
        library: ExampleLibraryPort,
        settings: ExamplesSettings,
        forms: Mapping[str, FormSpec],
    ):
        found = rules.settings_problems(settings, forms)
        if found:
            raise ValueError("config/examples.yaml: " + "; ".join(found))
        self.library = library
        self.settings = settings
        self.forms = forms
        self._views: dict[str, ExampleView] = {}

    def get(self, example_id: str) -> ExampleView:
        """묶음 하나 — 없으면 ExampleMissing, 읽지 못하거나 규칙에 어긋나면 ExampleUnreadable."""
        if example_id not in self._views:
            source = self.library.load(example_id)
            try:
                self._views[example_id] = rules.build_view(source, self.settings, self.forms)
            except rules.ExampleInvalid as exc:
                raise ExampleUnreadable(str(exc)) from exc
        return self._views[example_id]

    def list(self) -> list[ExampleView]:
        """보일 수 있는 묶음 모두. 읽지 못한 것은 빼고 로그에 남긴다 — 하나도 못 읽으면
        ExampleUnreadable(자료가 아예 없으면 빈 목록)."""
        out: list[ExampleView] = []
        failed = 0
        for example_id in self.library.ids():
            try:
                out.append(self.get(example_id))
            except ExampleUnreadable as exc:
                failed += 1
                logger.warning("examples.unreadable id=%s reason=%s", example_id, exc)
        if failed and not out:
            raise ExampleUnreadable("읽을 수 있는 예시가 없습니다.")
        return out
