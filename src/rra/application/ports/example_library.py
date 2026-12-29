"""예시 과제 자료 포트 (ADR 0130) — **읽기만**. 쓰기·지우기는 없다.

- `ids()` — 있는 예시 묶음의 id, 이름순. 자료 폴더가 없으면 빈 목록.
- `load(example_id)` — 묶음 하나. 없으면 `ExampleMissing`, 읽지 못하거나 모양이 다르면
  `ExampleUnreadable`. 동기 함수다(작은 파일 몇 개).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.domain.models.example import ExampleSource


class ExampleMissing(KeyError):
    """그런 예시가 없다."""


class ExampleUnreadable(RuntimeError):
    """예시 자료를 읽지 못했다."""


@runtime_checkable
class ExampleLibraryPort(Protocol):
    def ids(self) -> list[str]: ...

    def load(self, example_id: str) -> ExampleSource: ...
