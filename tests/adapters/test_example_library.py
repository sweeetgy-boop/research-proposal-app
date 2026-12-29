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
    [
        "- 목록",
        "키: [",
        "",
        "sections: 2027-02-30",  # 없는 날짜 — yaml 이 ValueError 를 낸다
        "sections: !!int xx",
        "sections: " + "[" * 5000,  # RecursionError
        "sections: 2027-02-01",  # 있는 날짜 — 읽히지만 모양이 다르다
    ],
)
def test_broken_file_is_unreadable(tmp_path, text):
    folder = _bundle(tmp_path, paper=DOC)
    (folder / "paper.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(ExampleUnreadable):
        FileExampleLibrary(tmp_path).load("sample")


def test_not_utf8_is_unreadable(tmp_path):
    folder = _bundle(tmp_path, paper=DOC)
    (folder / "paper.yaml").write_bytes("sections: []  # 글".encode("cp949"))
    with pytest.raises(ExampleUnreadable):
        FileExampleLibrary(tmp_path).load("sample")


def test_yaml_tags_never_run_code(tmp_path):
    """값이 맞는 모양으로 풀리는 태그라도 거절한다 — 모양 검사가 아니라 읽기가 막는다."""
    folder = _bundle(tmp_path, paper=DOC)
    made = tmp_path / "made"
    (folder / "paper.yaml").write_text(
        f"sections: []\nvalues: {{x: !!python/object/apply:os.mkdir ['{made}']}}\n", "utf-8"
    )
    with pytest.raises(ExampleUnreadable, match="ConstructorError"):
        FileExampleLibrary(tmp_path).load("sample")
    assert not made.exists()


def test_size_limit(tmp_path):
    """모양이 맞는 파일 — 상한까지는 읽고, 한 바이트라도 넘으면 읽지 않는다."""
    path = _bundle(tmp_path, paper=DOC) / "paper.yaml"
    body = path.read_bytes() + b"# "
    path.write_bytes(body + b"x" * (MAX_BYTES - len(body)))
    library = FileExampleLibrary(tmp_path)
    assert library.load("sample").documents["paper"].sections
    path.write_bytes(path.read_bytes() + b"x")
    with pytest.raises(ExampleUnreadable, match="너무 큽니다"):
        library.load("sample")


def test_links_are_not_followed(tmp_path):
    root = tmp_path / "examples"
    folder = _bundle(root, paper=DOC)
    outside = _bundle(tmp_path, "outside", paper=DOC)
    (root / "linked").symlink_to(outside, target_is_directory=True)
    library = FileExampleLibrary(root)
    assert library.ids() == ["sample"]
    with pytest.raises(ExampleMissing):
        library.load("linked")
    (folder / "paper.yaml").unlink()
    (folder / "paper.yaml").symlink_to(outside / "paper.yaml")
    with pytest.raises(ExampleUnreadable, match="링크"):
        library.load("sample")


def test_error_names_the_field_not_the_value(tmp_path):
    _bundle(tmp_path, paper={"sections": [{"title": "글", "비밀칸": "비밀글"}]})
    with pytest.raises(ExampleUnreadable) as caught:
        FileExampleLibrary(tmp_path).load("sample")
    assert "documents.paper.sections.0" in str(caught.value)
    assert "비밀글" not in str(caught.value)
