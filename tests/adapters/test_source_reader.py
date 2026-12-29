"""보고서 파일 읽기 (ADR 0135) — 네 형식이 같은 조각이 되는가, 못 읽는 파일의 까닭, 쪽, 상한.

파일은 시험이 그때 만든다(`tests/tools/sample_reports`) — 저장소에 이진 파일을 두지 않는다. 대부분은
자식이 부르는 함수를 바로 부르고(`extract`), 격리 자식을 지나는 길은 따로 몇 개만 본다.
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import zipfile
from collections import Counter

import pytest
from PIL import Image

from rra.adapters.parsing import _source_worker as worker
from rra.adapters.parsing._source_common import Context
from rra.adapters.parsing.source_reader import SandboxSourceReader, _checked, limits_of
from rra.application.ports.source_reader import READ_CODES, SourceReaderPort, SourceUnreadable
from rra.domain.models.source_doc import STATED_BASES, SourceDoc, SourceRead
from rra.domain.models.source_settings import SourceReaderSettings
from rra.domain.rules import source_structure
from tests.fakes_sources import FakeSourceReader, read_of
from tests.tools import sample_reports as samples
from tests.tools.sample_reports import content as c
from tests.tools.sample_reports import docx, hwp, hwpx

FORMATS = samples.FORMATS


def read(fmt: str, data: bytes, **settings) -> SourceRead:
    """자식이 하는 일을 이 프로세스에서 — 결과는 부모와 같은 검사를 지난다."""
    limits = json.loads(limits_of(SourceReaderSettings(**settings)).to_json())
    limits["extra"]["expected"] = fmt
    before = Image.MAX_IMAGE_PIXELS
    try:
        out = worker.extract(data, limits)
    finally:  # 자식은 끝나면 그만이지만 여기서는 다른 시험에 남는다
        Image.MAX_IMAGE_PIXELS = before
    if "rejected" in out:
        raise SourceUnreadable(out["rejected"], actual=out["actual"])
    return _checked(json.loads(json.dumps(out)))


def why(fmt: str, data: bytes, **settings) -> str:
    with pytest.raises(SourceUnreadable) as failed:
        read(fmt, data, **settings)
    return failed.value.code


@pytest.fixture(scope="module")
def small() -> dict[str, SourceRead]:
    return {fmt: read(fmt, samples.write(fmt, samples.small())) for fmt in FORMATS}


# ── 같은 내용 → 같은 조각 ──────────────────────────────────
def expected(report: c.Report) -> list[tuple]:
    """지은 내용에서 바로 만든 정답 — 읽는 코드를 쓰지 않는다."""
    out: list[tuple] = [("paragraph", report.title)]
    for item in report.items:
        if isinstance(item, c.H):
            out.append(("heading", item.level, item.text))
        elif isinstance(item, c.P):
            out.append(("paragraph", item.text))
        elif isinstance(item, c.L):
            out.append(("list_item", item.marker, item.text))
        elif isinstance(item, c.T):
            out += [("caption", item.caption), ("table", item.cells(), item.caption)]
        elif isinstance(item, c.F):
            out += [("figure", item.size, item.caption), ("caption", item.caption)]
    return out


def pieces(found: SourceRead) -> list[tuple]:
    names = {b.id: b.text for b in found.doc.blocks}
    out: list[tuple] = []
    for b in found.doc.blocks:
        if b.kind == "heading":
            out.append(("heading", b.level, b.text))
        elif b.kind == "list_item":
            out.append(("list_item", b.marker, b.text))
        elif b.kind == "table":
            cells = [(x.row, x.col, x.row_span, x.col_span, x.text) for x in b.table.cells]
            out.append(("table", cells, names.get(b.caption)))
        elif b.kind == "figure":
            image = found.images[b.figure.image]
            out.append(("figure", (image.width, image.height), names.get(b.caption)))
        else:
            out.append((b.kind, b.text))
    return out


@pytest.mark.parametrize("fmt", FORMATS)
def test_every_format_gives_the_pieces_that_were_written(small, fmt):
    assert pieces(small[fmt]) == expected(samples.small())
    doc = small[fmt].doc
    assert doc.format == fmt and doc.title == samples.small().title
    assert doc.lost == [] and doc.issues == []
    assert all(set(b.basis) & set(STATED_BASES) for b in doc.blocks if b.kind == "heading")


@pytest.mark.parametrize("fmt", FORMATS)
def test_headings_without_styles_are_found_by_shape(fmt):
    """제목에 스타일도 개요 수준도 책갈피도 없는 파일 — 번호 꼴과 글자 크기로."""
    found = read(fmt, samples.write(fmt, samples.small(styled=False)))
    assert pieces(found) == expected(samples.small())
    for block in found.doc.blocks:
        assert not set(block.basis) & set(STATED_BASES)


@pytest.mark.parametrize("fmt", FORMATS)
def test_long_report(fmt):
    """32쪽 — 쪽을 넘는 문단이 이어지고, 목차·머리말·쪽번호가 본문에 섞이지 않는다."""
    report = samples.long("a")
    found = read(fmt, samples.write(fmt, report))
    assert pieces(found) == expected(report)
    kinds = Counter(b.kind for b in found.doc.blocks)
    assert kinds["table"] >= 10 and kinds["figure"] >= 8


def test_the_two_samples_disagree_in_some_numbers():
    a, b = (json.dumps(expected(samples.long(w)), ensure_ascii=False) for w in ("a", "b"))
    changed = set(re.findall(r"\d+건", a)) ^ set(re.findall(r"\d+건", b))
    assert len(changed) == 4  # 두 군데가 다르다 (이쪽 값과 저쪽 값)


@pytest.mark.parametrize("fmt", FORMATS)
def test_asides_are_kept_apart(small, fmt):
    asides = small[fmt].doc.asides
    heads = [i.text for i in samples.small().items if isinstance(i, c.H)]
    toc = [a.text for a in asides if a.kind == "toc"]
    assert len(toc) == len(heads) + 1
    assert all(any(line.startswith(h) for line in toc) for h in heads)
    assert {a.text for a in asides if a.kind == "header"} == {samples.small().header}
    notes = [a for a in asides if a.kind == "footnote"]
    assert len(notes) == 1 and notes[0].text.endswith("이 연구에서 지어낸 자료이다.")
    if fmt == "pdf":
        assert [a.text for a in asides if a.kind == "page_number"][-1] == "- 4 -"
    else:
        body = next(b for b in small[fmt].doc.blocks if b.text.startswith("이 연구는"))
        assert notes[0].near == body.id


@pytest.mark.parametrize("fmt", FORMATS)
def test_reading_twice_gives_the_same_numbers(small, fmt):
    assert read(fmt, samples.write(fmt, samples.small())) == small[fmt]


# ── 쪽 ─────────────────────────────────────────────────────
@pytest.mark.parametrize("fmt", ["hwpx", "hwp", "pdf"])
def test_pages_are_the_real_ones(fmt):
    report = samples.long("a")
    found = read(fmt, samples.write(fmt, report)).doc
    assert found.page_count == 32
    chapters = {b.text[:5]: b.page for b in found.blocks if b.level == 1 and b.text[0] == "제"}
    assert list(chapters.values()) == [4, 6, 11, 16, 21, 26, 31]
    assert any(b.page_end == b.page + 1 for b in found.blocks if b.kind == "paragraph")


def pages(found: SourceRead) -> set[int | None]:
    return {b.page for b in found.doc.blocks} | {found.doc.page_count}


def test_page_is_unknown_rather_than_guessed():
    report = samples.small()
    for data in (hwpx.write(report, layout=False), hwpx.write(report, columns=2)):
        assert pages(read("hwpx", data)) == {None}
    for data in (
        hwp.write(report, layout=False),
        hwp.write(report, columns=2),
        hwp.write(report, pages_off=1),  # 문서에 적힌 쪽 수와 세어 본 것이 다르다
    ):
        assert pages(read("hwp", data)) == {None}
    for data in (docx.write(report, page_marks=False), docx.write(report, pages_off=1)):
        assert {b.page for b in read("docx", data).doc.blocks} == {None}


def test_stale_layout_is_not_trusted():
    """글만 고치고 줄 배치 기록을 그대로 둔 HWPX — 그 문단부터 뒤는 쪽을 모른다."""
    data = hwpx.write(samples.small())
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        body = zf.read("Contents/section0.xml").decode()
    longer = body.replace("범위는 가온 구간의", "범위는 가온 구간의 " + "모든 자리를 살핀 뒤 " * 30)
    assert longer != body
    parts = {"Contents/section0.xml": longer.encode()}
    found = read("hwpx", hwpx.write(samples.small(), parts=parts)).doc
    at = next(n for n, b in enumerate(found.blocks) if b.text.startswith("범위는"))
    assert {b.page for b in found.blocks[1:at]} == {3}
    assert {b.page for b in found.blocks[at:]} == {None} and found.page_count is None


# ── 스캔본 ─────────────────────────────────────────────────
def scan_pdf(kinds: str) -> bytes:
    """s = 그림만 있는 쪽, t = 글자가 있는 쪽, e = 빈 쪽."""
    import pymupdf

    doc = pymupdf.open()
    picture = c.picture(c.F("", size=(300, 420)))
    for kind in kinds:
        page = doc.new_page()
        if kind == "s":
            page.insert_image(page.rect, stream=picture)
        elif kind == "t":
            for n in range(6):
                page.insert_text((72, 100 + 20 * n), "점검 순서를 다시 정한다.", fontname="korea")
    return doc.tobytes()


def test_scanned_file_is_refused():
    assert why("pdf", scan_pdf("ssss")) == "scanned"
    assert why("pdf", scan_pdf("sese")) == "scanned"
    assert "스캔본" in SourceUnreadable("scanned").message


def test_partly_scanned_file_is_read_and_names_the_pages():
    doc = read("pdf", scan_pdf("ttsst")).doc
    issue = next(i for i in doc.issues if i.code == "scanned_pages")
    assert issue.pages == [3, 4] and "3~4" in issue.message
    assert {b.page for b in doc.blocks if b.kind == "paragraph"} == {1, 2, 5}


def test_pictures_only_documents_are_scans_in_other_formats_too():
    report = c.Report(
        title="", header="", items=tuple(c.F("", seed=n) for n in range(4)), toc=False
    )
    for fmt in ("hwpx", "hwp", "docx"):
        assert why(fmt, samples.write(fmt, report)) == "scanned"


def test_document_without_any_text():
    empty = c.Report(title="", header="", items=(c.P(""),), toc=False)
    for fmt in ("hwpx", "hwp", "docx"):
        assert why(fmt, samples.write(fmt, empty)) == "no_text"
    assert why("pdf", scan_pdf("ee")) == "no_text"


# ── 못 읽는 파일 ───────────────────────────────────────────
def locked_pdf() -> bytes:
    import pymupdf

    doc = pymupdf.open(stream=scan_pdf("t"), filetype="pdf")
    return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")


def test_locked_files():
    from tests.tools.sample_reports import _cfb

    small = samples.small()
    assert why("pdf", locked_pdf()) == "encrypted"
    assert why("hwp", hwp.write(small, flags=1 | 2)) == "encrypted"
    assert why("hwp", hwp.write(small, flags=1 | 4)) == "distribution"
    assert why("docx", _cfb.build({"EncryptedPackage": b"x" * 5000})) == "encrypted"
    manifest = b'<m xmlns="x"><encryption-data/></m>'
    locked = hwpx.write(small, parts={"META-INF/manifest.xml": manifest})
    assert why("hwpx", locked) == "encrypted"


def test_old_formats_and_strangers():
    from tests.tools.sample_reports import _cfb

    assert why("hwp", b"HWP Document File V3.00 \x1a" + b"x" * 99) == "old_format"
    assert why("docx", _cfb.build({"WordDocument": b"x" * 5000})) == "old_format"
    assert why("pdf", b"just text") == "unsupported"
    assert why("hwpx", zipped({"a.txt": b"x"})) == "unsupported"


def test_extension_that_does_not_match_the_content():
    with pytest.raises(SourceUnreadable) as failed:
        read("hwpx", samples.write("docx", samples.small()))
    assert failed.value.code == "mismatch"
    assert "DOCX" in failed.value.message and ".docx" in failed.value.message


@pytest.mark.parametrize("fmt", FORMATS)
def test_damaged_files(fmt):
    data = samples.write(fmt, samples.small())
    assert why(fmt, data[: len(data) // 3]) in ("damaged", "no_text")
    middle = len(data) // 2
    broken = data[: middle - 400] + b"\x00" * 800 + data[middle + 400 :]
    try:  # 가운데가 상해도 읽히거나, 까닭을 알 수 있는 거절이다 — 그 밖의 예외는 없다
        read(fmt, broken)
    except SourceUnreadable as exc:
        assert exc.code in READ_CODES


def zipped(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return out.getvalue()


ENTITIES = '<!DOCTYPE a [<!ENTITY b "bbbbbbbbbb"><!ENTITY c "&b;&b;&b;&b;">]>'
OUTSIDE = '<!DOCTYPE a [<!ENTITY c SYSTEM "file:///etc/hosts">]>'
BODIES = {"hwpx": "Contents/section0.xml", "docx": "word/document.xml"}


@pytest.mark.parametrize("fmt", BODIES)
@pytest.mark.parametrize("dtd", [ENTITIES, OUTSIDE])
def test_entities_are_refused(fmt, dtd):
    body = f'<?xml version="1.0"?>{dtd}<a>&c;</a>'.encode()
    write = {"hwpx": hwpx.write, "docx": docx.write}[fmt]
    assert why(fmt, write(samples.small(), parts={BODIES[fmt]: body})) == "unsafe"


@pytest.mark.parametrize("fmt", BODIES)
def test_archive_limits(fmt):
    write = {"hwpx": hwpx.write, "docx": docx.write}[fmt]
    small = samples.small()
    assert why(fmt, write(small, parts={"../../x": b"x"})) == "unsafe"
    padded = b"<a>" + b" " * (8 * 1024 * 1024) + b"</a>"  # 8 MB 가 몇 KB 로 준다
    assert why(fmt, write(small, parts={BODIES[fmt]: padded})) == "too_large"
    assert why(fmt, write(small), max_unpacked_mb=0.001) == "too_large"
    assert why(fmt, write(small), max_xml_mb=0.0001) == "too_large"


def test_hwp_section_limit():
    assert why("hwp", hwp.write(samples.small()), max_xml_mb=0.001) == "too_large"


def test_deeply_nested_tables_do_not_blow_the_stack():
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    deep = "<w:tbl><w:tr><w:tc>" * 400 + "<w:p/>" + "</w:tc></w:tr></w:tbl>" * 400
    text = "<w:p><w:r><w:t>점검 순서</w:t></w:r></w:p>"
    body = f"<w:document {ns}><w:body>{text}{deep}</w:body></w:document>".encode()
    data = docx.write(samples.small(), parts={"word/document.xml": body})
    try:
        assert read("docx", data).doc.blocks[0].text == "점검 순서"
    except SourceUnreadable as exc:
        assert exc.code == "unsafe"


def test_page_and_text_limits():
    assert why("pdf", scan_pdf("ttt"), max_pages=2) == "too_many_pages"
    for fmt in FORMATS:
        found = read(fmt, samples.write(fmt, samples.long("a")), max_text_chars=5000).doc
        assert "truncated" in [i.code for i in found.issues]
        assert sum(len(b.text) for b in found.blocks) <= 5000


# ── 그림 ───────────────────────────────────────────────────
def swapped(data: bytes, **settings) -> SourceRead:
    """docx 의 첫 그림을 바꿔 읽는다."""
    changed = docx.write(samples.small(), parts={"word/media/img1.png": data})
    return read("docx", changed, **settings)


def jpeg_with_place() -> bytes:
    out = io.BytesIO()
    exif = Image.Exif()
    exif[0x010F] = "SECRET-CAMERA"
    exif[0x0112] = 6  # 오른쪽으로 90도 돌려 보라는 표시
    Image.new("RGB", (64, 32), (200, 10, 10)).save(out, "JPEG", exif=exif, comment=b"SECRET")
    return out.getvalue()


def test_images_are_written_again_without_what_was_hidden_in_them():
    found = swapped(jpeg_with_place())
    image = found.images["i001"]
    assert image.media_type == "image/jpeg" and (image.width, image.height) == (32, 64)
    assert b"SECRET" not in image.data


def test_large_image_is_reduced():
    out = io.BytesIO()
    Image.new("RGB", (5000, 1000), (0, 90, 90)).save(out, "PNG")
    image = swapped(out.getvalue()).images["i001"]
    assert (image.width, image.height) == (2400, 480)


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"\xd7\xcd\xc6\x9a" + b"\0" * 60, "vector_format"),
        (b"\x89PNG\r\n\x1a\n" + b"\0" * 40, "damaged"),
        (b"not a picture", "damaged"),
    ],
)
def test_image_that_cannot_be_moved_is_reported_with_its_name(data, reason):
    found = swapped(data)
    lost = found.doc.lost
    assert [(x.kind, x.reason, x.name) for x in lost] == [
        ("figure", reason, "[그림 2.1] 구간별 막힘 분포")
    ]
    assert list(found.images) == ["i001"]  # 다른 그림은 그대로
    assert sum(b.kind == "figure" for b in found.doc.blocks) == 2


def test_image_budgets_leave_the_text_alone(small):
    data = samples.write("docx", samples.small())
    first = len(small["docx"].images["i001"].data)
    for limit in ({"max_images": 1}, {"images_total_mb": (first + 10) / 1024 / 1024}):
        found = read("docx", data, **limit)
        assert len(found.images) == 1
        assert [x.reason for x in found.doc.lost] == ["over_budget"]
        assert len(found.doc.blocks) == len(small["docx"].doc.blocks)


@pytest.mark.parametrize("side", [1200, 4000])  # 상한을 조금 넘는 것과 크게 넘는 것
def test_pixel_limit(side):
    out = io.BytesIO()
    Image.new("1", (side, side)).save(out, "PNG")  # 몇 KB 지만 펴면 크다
    found = swapped(out.getvalue(), image_max_pixels=1_000_000)
    assert [x.reason for x in found.doc.lost] == ["too_large"]


# ── PDF 만의 것 ────────────────────────────────────────────
def test_pdf_drawing_is_taken_as_a_figure():
    """선과 도형으로 그린 그림 — 제목이 바로 아래에 있으면 그 자리를 찍어 옮긴다."""
    import pymupdf

    doc = pymupdf.open(stream=scan_pdf("t"), filetype="pdf")
    page = doc[0]
    for n in range(5):
        page.draw_rect(pymupdf.Rect(150 + n * 40, 400 - n * 20, 175 + n * 40, 480), fill=(0, 0, 1))
    page.insert_text((180, 505), "[그림 1] 해마다의 건수", fontname="korea")
    found = read("pdf", doc.tobytes())
    figure = next(b for b in found.doc.blocks if b.kind == "figure")
    assert figure.figure.drawn and figure.caption is not None
    assert found.images[figure.figure.image].width > 400


def test_pdf_table_over_two_pages_is_one_table():
    import pymupdf

    doc = pymupdf.open()
    for part, rows in enumerate((range(1, 4), range(4, 7))):
        page = doc.new_page()
        lines = [("해", "값"), *((f"{n}번째", str(n * 7)) for n in rows)]
        if not part:
            page.insert_text((72, 640), "점검한 값은 아래 표와 같다.", fontname="korea")
            page.insert_text((72, 665), "<표 1> 해마다의 값", fontname="korea")
        top = 700 if not part else 72
        for r, row in enumerate(lines):
            for k, text in enumerate(row):
                x, y = 72 + k * 200, top + r * 24
                page.draw_rect(pymupdf.Rect(x, y, x + 200, y + 24))
                page.insert_text((x + 6, y + 16), text, fontname="korea")
    found = read("pdf", doc.tobytes()).doc
    tables = [b for b in found.blocks if b.kind == "table"]
    assert len(tables) == 1
    assert (tables[0].page, tables[0].page_end) == (1, 2)
    assert [x.text for x in tables[0].table.cells if x.col == 0] == [
        "해",
        *(f"{n}번째" for n in range(1, 7)),
    ]


def test_pdf_table_finder_never_calls_a_layout_model(monkeypatch):
    import pymupdf
    from pymupdf import table

    seen = []
    real = table.find_tables

    def spy(page, **options):
        seen.append(options)
        return real(page, **options)

    monkeypatch.setattr(pymupdf.Page, "find_tables", lambda page, **o: spy(page, **o))
    read("pdf", samples.write("pdf", samples.small()))
    import inspect

    if "use_layout" in inspect.signature(real).parameters:
        assert seen and all(o == {"use_layout": False} for o in seen)


# ── 포트 계약 — 진짜와 가짜가 같이 지킨다 ──────────────────
def readers() -> dict[str, tuple[SourceReaderPort, bytes]]:
    data = samples.write("docx", samples.small())
    fake = FakeSourceReader({data: read_of("제 1 장 서론", "점검 순서를 다시 정한다.")})
    return {"real": (SandboxSourceReader(), data), "fake": (fake, data)}


@pytest.mark.parametrize("which", ["real", "fake"])
async def test_port_contract(which):
    reader, data = readers()[which]
    assert isinstance(reader, SourceReaderPort)
    found = await reader.read("보고서.DOCX", data)
    assert source_structure.consistent(found.doc, found.images)
    assert [b.id for b in found.doc.blocks][:2] == ["b0001", "b0002"]
    assert found == await reader.read("보고서.docx", data)
    for name, bad, code in (
        ("a.docx", b"", "empty"),
        ("a.txt", data, "unsupported"),
        ("이름만", data, "unsupported"),
        ("a.docx", data[:300], "damaged"),
    ):
        with pytest.raises(SourceUnreadable) as failed:
            await reader.read(name, bad)
        assert failed.value.code == code and failed.value.message


@pytest.mark.parametrize("fmt", FORMATS)
async def test_through_the_sandbox(small, fmt):
    data = samples.write(fmt, samples.small())
    assert await SandboxSourceReader().read(f"a.{fmt}", data) == small[fmt]


async def test_sandbox_limits_have_their_own_words():
    data = samples.write("docx", samples.small())
    for settings, code in (
        ({"timeout_sec": 0.02}, "timeout"),
        ({"max_file_mb": 0.001}, "too_large"),
    ):
        with pytest.raises(SourceUnreadable) as failed:
            await SandboxSourceReader(SourceReaderSettings(**settings)).read("a.docx", data)
        assert failed.value.code == code


async def test_too_large_file_never_starts_a_child(monkeypatch):
    reader = SandboxSourceReader(SourceReaderSettings(max_file_mb=0.001))
    monkeypatch.setattr(reader, "_child", None)  # 부르면 TypeError
    with pytest.raises(SourceUnreadable) as failed:
        await reader.read("a.docx", b"x" * 2000)
    assert failed.value.code == "too_large"


def test_text_is_cut_at_the_limit():
    ctx = Context({**json.loads(limits_of(SourceReaderSettings()).to_json()), "max_text_chars": 5})
    assert (ctx.take("가나다"), ctx.truncated) == ("가나다", False)
    assert (ctx.take("라마바사"), ctx.truncated) == ("라마", True)
    assert ctx.take("아") == ""


def test_pdf_image_over_the_pixel_limit():
    data = samples.write("pdf", samples.small())
    found = read("pdf", data, image_max_pixels=1_000_000)
    assert found.doc.lost == []
    import pymupdf

    doc = pymupdf.open(stream=data, filetype="pdf")
    out = io.BytesIO()
    Image.new("RGB", (1500, 900), (9, 90, 200)).save(out, "PNG")
    doc[0].insert_image(pymupdf.Rect(100, 500, 300, 620), stream=out.getvalue())
    found = read("pdf", doc.tobytes(), image_max_pixels=1_000_000)
    assert [x.reason for x in found.doc.lost] == ["too_large"]


async def test_waiting_too_long_is_busy():
    reader = SandboxSourceReader(SourceReaderSettings(max_parallel=1, queue_wait_sec=0.01))
    data = samples.write("docx", samples.small())
    done = await asyncio.gather(
        *(reader.read("a.docx", data) for _ in range(3)), return_exceptions=True
    )
    assert sorted(getattr(x, "code", "read") for x in done) == ["busy", "busy", "read"]


def test_result_of_the_child_is_checked_again():
    good = json.loads(json.dumps(worker.extract(*_docx_job())))
    assert _checked(good).doc.blocks
    for spoil in (
        lambda o: o["doc"].update(extra="x"),
        lambda o: o["doc"]["blocks"][0].update(id="b0002"),
        lambda o: o["images"].clear(),
        lambda o: o["images"]["i001"].update(b64="!!"),
        lambda o: o.pop("doc"),
    ):
        bad = json.loads(json.dumps(good))
        spoil(bad)
        with pytest.raises(SourceUnreadable) as failed:
            _checked(bad)
        assert failed.value.code == "unreadable"


def _docx_job() -> tuple[bytes, dict]:
    limits = json.loads(limits_of(SourceReaderSettings()).to_json())
    return samples.write("docx", samples.small()), limits


# ── 설정과 조립 ────────────────────────────────────────────
def test_shipped_settings_are_the_defaults():
    from pathlib import Path

    import yaml

    path = Path(__file__).resolve().parents[2] / "config" / "source_reader.yaml"
    assert SourceReaderSettings(**yaml.safe_load(path.read_text())) == SourceReaderSettings()


def test_composition_helper():
    from rra.application.usecases.read_sources import ReadSources
    from rra.compose_ext._sources import source_reader

    class Parts:
        def __init__(self, enabled):
            self.enabled = enabled

        def feature_config(self, name, model):
            assert name == "source_reader"
            return model(enabled=self.enabled)

    assert source_reader(Parts(False)) is None
    assert isinstance(source_reader(Parts(True)), ReadSources)


def test_model_round_trip(small):
    doc = small["pdf"].doc
    assert SourceDoc.model_validate_json(doc.model_dump_json()) == doc
