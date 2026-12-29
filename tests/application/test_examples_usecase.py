"""예시 과제 보기 (ADR 0130) — 가짜 자료로. 깨진 묶음은 빼고, 어긋난 자료는 내지 않는다."""

from __future__ import annotations

import pytest

from rra.adapters.examples import MemoryExampleLibrary
from rra.application.ports.example_library import ExampleMissing, ExampleUnreadable
from rra.application.usecases.examples import ExampleShelf
from rra.domain.models.example import ExampleSource, ExamplesSettings

CFG = ExamplesSettings.model_validate(
    {"enabled": True, "kinds": [{"kind": "extra", "label": "덧붙임"}]}
)


def source(example_id: str, title: str = "[지어낸 예시] 과제") -> ExampleSource:
    return ExampleSource.model_validate(
        {
            "id": example_id,
            "title": title,
            "summary": "소개",
            "documents": {"extra": {"sections": [{"title": "글", "lines": ["한 줄"]}]}},
        }
    )


def test_list_and_get_read_the_file_once():
    library = MemoryExampleLibrary([source("b"), source("a")])
    shelf = ExampleShelf(library, CFG, {})
    assert [v.id for v in shelf.list()] == ["a", "b"]
    assert shelf.get("a").documents[0].label == "덧붙임"
    shelf.list()
    assert library.loads == ["a", "b"]


def test_missing_example():
    with pytest.raises(ExampleMissing):
        ExampleShelf(MemoryExampleLibrary(), CFG, {}).get("none")


def test_unmarked_example_is_never_shown(caplog):
    library = MemoryExampleLibrary([source("good"), source("plain", "표시 없는 과제")])
    shelf = ExampleShelf(library, CFG, {})
    with pytest.raises(ExampleUnreadable):
        shelf.get("plain")
    assert [v.id for v in shelf.list()] == ["good"]
    assert "examples.unreadable id=plain" in caplog.text


def test_list_tells_apart_nothing_and_all_broken():
    assert ExampleShelf(MemoryExampleLibrary(), CFG, {}).list() == []
    with pytest.raises(ExampleUnreadable):
        ExampleShelf(MemoryExampleLibrary(broken=["x"]), CFG, {}).list()


def test_wrong_settings_stop_the_start():
    with pytest.raises(ValueError, match=r"config/examples\.yaml"):
        ExampleShelf(MemoryExampleLibrary(), ExamplesSettings(enabled=True), {})
