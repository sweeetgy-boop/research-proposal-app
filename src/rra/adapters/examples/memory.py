"""메모리 예시 자료 — 시험용 가짜 (`FileExampleLibrary` 와 같은 약속)."""

from __future__ import annotations

from collections.abc import Iterable

from rra.application.ports.example_library import ExampleMissing, ExampleUnreadable
from rra.domain.models.example import ExampleSource


class MemoryExampleLibrary:
    def __init__(self, sources: Iterable[ExampleSource] = (), *, broken: Iterable[str] = ()):
        self._sources = {s.id: s for s in sources}
        self._broken = set(broken)
        self.loads: list[str] = []

    def ids(self) -> list[str]:
        return sorted({*self._sources, *self._broken})

    def load(self, example_id: str) -> ExampleSource:
        self.loads.append(example_id)
        if example_id in self._broken:
            raise ExampleUnreadable(example_id)
        if example_id not in self._sources:
            raise ExampleMissing(example_id)
        return self._sources[example_id]
