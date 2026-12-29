"""올린 보고서 여러 개 읽기 (ADR 0135) — 가짜 읽기로."""

from __future__ import annotations

import logging

from rra.application.usecases.read_sources import ReadSources
from rra.domain.models.source_doc import SourceFile
from tests.fakes_sources import FakeSourceReader, read_of

GOOD = read_of("제 1 장 서론", "점검 순서를 다시 정한다.")


async def test_one_bad_file_does_not_stop_the_others():
    reader = FakeSourceReader({b"one": GOOD, b"two": GOOD}, errors={b"locked": "encrypted"})
    files = [
        SourceFile(name="a.hwpx", data=b"one"),
        SourceFile(name="b.pdf", data=b"locked"),
        SourceFile(name="c.docx", data=b"two"),
    ]
    found = await ReadSources(reader)(files)
    assert [r.name for r in found] == ["a.hwpx", "b.pdf", "c.docx"]
    assert found[0].read == GOOD and found[2].read == GOOD
    assert found[1].read is None
    assert found[1].code == "encrypted" and "암호" in found[1].message


async def test_unexpected_error_is_contained_and_not_leaked(caplog):
    class Broken(FakeSourceReader):
        async def read(self, name, data):
            if data == b"boom":
                raise RuntimeError("/secret/path 안의 글")
            return await super().read(name, data)

    files = [SourceFile(name="a.pdf", data=b"boom"), SourceFile(name="b.pdf", data=b"one")]
    with caplog.at_level(logging.WARNING):
        found = await ReadSources(Broken({b"one": GOOD}))(files)
    assert found[0].code == "unreadable" and "secret" not in found[0].message
    assert found[1].read == GOOD
    assert "RuntimeError" in caplog.text and "secret" not in caplog.text
    assert "a.pdf" not in caplog.text
