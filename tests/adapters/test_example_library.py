"""예시 자료 포트 계약 (ADR 0130) — 파일 어댑터와 메모리 가짜가 같은 시험을 지난다."""

from __future__ import annotations

import pytest
import yaml

from rra.adapters.examples import FileExampleLibrary, MemoryExampleLibrary
from rra.adapters.examples.files import MAX_BYTES
from rra.application.ports.example_library import (
    ExampleLibraryPort,
    ExampleMissing,
    ExampleUnreadable,
)
from rra.domain.models.example import ExampleSource

HEAD = {"title": "[지어낸 예시] 과제", "summary": "소개"}
DOC = {"sections": [{"title": "글", "lines": ["한 줄"]}]}


def _bundle(root, name="sample", head=HEAD, **documents):
    folder = root / name
    folder.mkdir(parents=True)
    for stem, raw in {"example": head, **documents}.items():
        (folder / f"{stem}.yaml").write_text(yaml.safe_dump(raw, allow_unicode=True), "utf-8")
    return folder


@pytest.fixture(params=["file", "memory"])
def library(request, tmp_path):
    """묶음 둘(하나는 읽지 못함)."""
    if request.param == "memory":
        source = ExampleSource(id="sample", documents={"paper": DOC}, **HEAD)
        return MemoryExampleLibrary([source], broken=["broken"])
    _bundle(tmp_path, paper=DOC)
    _bundle(tmp_path, "broken", head={"title": "제목만"})
    return FileExampleLibrary(tmp_path)


def test_port_contract(library):
    assert isinstance(library, ExampleLibraryPort)
    assert library.ids() == ["broken", "sample"]
    loaded = library.load("sample")
    assert loaded.id == "sample" and loaded.title == HEAD["title"]
    assert loaded.documents["paper"].sections[0].lines == ("한 줄",)
    assert library.load("sample") == loaded
    with pytest.raises(ExampleMissing):
        library.load("none")
    with pytest.raises(ExampleUnreadable):
        library.load("broken")


def test_port_has_no_way_to_write():
    names = {n for n in vars(ExampleLibraryPort) if not n.startswith("_")}
    assert names == {"ids", "load"}


def test_no_folder_is_no_example(tmp_path):
    assert FileExampleLibrary(tmp_path / "none").ids() == []


def test_only_listed_folders_are_opened(tmp_path):
    root = tmp_path / "examples"
    _bundle(root, paper=DOC)
    _bundle(tmp_path, "outside", paper=DOC)
    (root / "no-head").mkdir()
    _bundle(root, "Upper")
    library = FileExampleLibrary(root)
    assert library.ids() == ["sample"]
    for name in ("../outside", "Upper", "no-head", "", ".", "sample/", "sample\n"):
        with pytest.raises(ExampleMissing):
            library.load(name)


@pytest.mark.parametrize(
    "text",
    ["- 목록", "키: [", "", "!!python/object/apply:os.getcwd []", "a: " + "x" * MAX_BYTES],
)
def test_broken_file_is_unreadable(tmp_path, text):
    folder = _bundle(tmp_path, paper=DOC)
    (folder / "paper.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(ExampleUnreadable):
        FileExampleLibrary(tmp_path).load("sample")


def test_error_names_the_field_not_the_value(tmp_path):
    _bundle(tmp_path, paper={"sections": [{"title": "글", "비밀칸": "비밀글"}]})
    with pytest.raises(ExampleUnreadable) as caught:
        FileExampleLibrary(tmp_path).load("sample")
    assert "documents.paper.sections.0" in str(caught.value)
    assert "비밀글" not in str(caught.value)
