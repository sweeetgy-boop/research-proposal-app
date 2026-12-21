"""발표자료 PPTX 어댑터 (ADR 0105) — 만든 파일을 python-pptx 로 다시 열어 확인한다.
자료는 지어낸 것이다.

슬라이드 수·제목 순서·글머리·자리 표시·표 값·발표자 빈칸·노트, zip 정상, 위험 문자(제어 문자·`<&>`),
글꼴 이름만 지정(글꼴 파일 없음), 포트 꼴.
"""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime, timedelta

from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE

from rra.adapters.rendering.slides_pptx import (
    BODY,
    TABLE_BOTTOM,
    TABLE_TOP,
    PptxSlidesRenderer,
    fit_size,
    paginate,
    row_height,
    table_size,
    text_height,
)
from rra.application.ports.slides_renderer import SlidesRendererPort
from rra.domain.models.slides import (
    MAX_BULLET_CHARS,
    MAX_BULLETS,
    DeckSlide,
    DeckText,
    SlideTable,
)

TABLE = SlideTable(
    title="연구내용별 추진일정 (연구계획서)",
    source="research_plan",
    key="schedule",
    columns=["연구내용", "보합(%)"],
    rows=[["자료 수집", "30"], ["모델 <개발> & 시험", "70"]],
)
DECK = DeckText(
    title="가상 승강장 혼잡 안내 연구",
    subtitle="착수보고회 발표자료",
    notice="초안 — 내용을 확인한 뒤 쓰십시오",
    order_note="세칙 제27조(착수보고회) · 세칙 제27조 제1항의 항목 순서",
    slides=(
        DeckSlide(
            title="연구기간 및 연구범위",
            bullets=("혼잡도 추정 모델 개발", "제어\x00문자\x1f와 <태그> & 기호"),
            table=TABLE,
            notes="근거: 연구계획서 — 최종목표",
        ),
        DeckSlide(title="연구과제 수행 방법", bullets=("역사 카메라 영상 수집",)),
        DeckSlide(title="연구성과에 대한 실용화 방안", bullets=("안내 화면 운영",)),
        DeckSlide(
            title="관계부서의 협조가 필요한 사항",
            placeholder="문서에 아직 이 내용이 없습니다 — 직접 채워 주십시오",
        ),
    ),
)


def texts(slide) -> list[str]:
    return [sh.text_frame.text for sh in slide.shapes if sh.has_text_frame]


def tables(slide) -> list[list[list[str]]]:
    return [
        [[c.text for c in r.cells] for r in sh.table.rows] for sh in slide.shapes if sh.has_table
    ]


def test_port_shape():
    assert isinstance(PptxSlidesRenderer(), SlidesRendererPort)


def test_reopened_file_has_slides_in_order_with_values():
    data = PptxSlidesRenderer(font_name="Pretendard").render(DECK)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        names = z.namelist()
        assert "ppt/presentation.xml" in names
        assert not [n for n in names if n.lower().endswith((".otf", ".ttf", ".fntdata"))]
        assert not [n for n in names if n.startswith("ppt/media/")]  # 그림 없음
    prs = Presentation(io.BytesIO(data))
    slides = list(prs.slides)
    # 표는 다음 장("… (표)")으로 나눈다
    assert [s.shapes.title.text for s in slides] == [
        "가상 승강장 혼잡 안내 연구",
        "연구기간 및 연구범위",
        "연구기간 및 연구범위 (표)",
        "연구과제 수행 방법",
        "연구성과에 대한 실용화 방안",
        "관계부서의 협조가 필요한 사항",
    ]
    cover = "\n".join(texts(slides[0]))
    assert "착수보고회 발표자료" in cover and "초안 — 내용을 확인한 뒤 쓰십시오" in cover
    lines = [ln for t in texts(slides[0]) for ln in t.splitlines()]
    assert [ln for ln in lines if ln.startswith(("발표자", "부서"))] == ["발표자:", "부서:"]  # 빈칸
    body = "\n".join(texts(slides[1]))
    assert "• 혼잡도 추정 모델 개발" in body
    assert "• 제어 문자 와 <태그> & 기호" in body  # 제어 문자는 지우고 <&> 는 글자 그대로
    assert tables(slides[1]) == []
    assert tables(slides[2]) == [
        [["연구내용", "보합(%)"], ["자료 수집", "30"], ["모델 <개발> & 시험", "70"]]
    ]
    assert "연구내용별 추진일정 (연구계획서)" in "\n".join(texts(slides[2]))
    assert slides[1].notes_slide.notes_text_frame.text == "근거: 연구계획서 — 최종목표"
    assert "직접 채워 주십시오" in "\n".join(texts(slides[5]))


def test_text_boxes_use_norm_autofit():
    prs = Presentation(io.BytesIO(PptxSlidesRenderer().render(DECK)))
    frames = [sh.text_frame for s in prs.slides for sh in s.shapes if sh.has_text_frame]
    assert frames and all(f.auto_size == MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE for f in frames)
    xml = b"".join(
        zipfile.ZipFile(io.BytesIO(PptxSlidesRenderer().render(DECK))).read(n)
        for n in zipfile.ZipFile(io.BytesIO(PptxSlidesRenderer().render(DECK))).namelist()
        if n.startswith("ppt/slides/slide")
    )
    assert b"<a:normAutofit/>" in xml


def _inside(shape, prs) -> bool:
    return (
        shape.left >= 0
        and shape.top >= 0
        and shape.left + shape.width <= prs.slide_width
        and shape.top + shape.height <= prs.slide_height
    )


def test_human_edit_limits_stay_inside_the_slide():
    """사람 고치기 상한(8개 × 200자) — 상자는 슬라이드 안, 고른 글자 크기의 어림 높이도 상자 안."""
    bullets = tuple("가" * 199 + str(i) for i in range(MAX_BULLETS))
    assert all(len(b) == MAX_BULLET_CHARS for b in bullets)
    deck = DECK.model_copy(update={"slides": (DeckSlide(title="최대 글머리", bullets=bullets),)})
    prs = Presentation(io.BytesIO(PptxSlidesRenderer().render(deck)))
    slide = list(prs.slides)[1]
    assert all(_inside(sh, prs) for sh in slide.shapes)
    box = next(sh for sh in slide.shapes if sh.has_text_frame and sh != slide.shapes.title)
    size = box.text_frame.paragraphs[0].runs[0].font.size.pt
    lines = [p.text for p in box.text_frame.paragraphs]
    assert len(lines) == MAX_BULLETS
    assert text_height(lines, box.width / 914400, size) <= box.height / 914400
    assert size == fit_size(lines, BODY[2], BODY[3]) and size >= 10


def test_long_table_is_split_into_pages_with_header_repeated():
    long_rows = [[f"연구 내용 {i}" + " 긴 설명" * 30, str(i)] for i in range(10)]
    table = TABLE.model_copy(update={"rows": long_rows})
    deck = DECK.model_copy(
        update={
            "slides": (DeckSlide(title="연구기간 및 연구범위", bullets=("하나",), table=table),)
        }
    )
    prs = Presentation(io.BytesIO(PptxSlidesRenderer().render(deck)))
    slides = list(prs.slides)[1:]
    titles = [s.shapes.title.text for s in slides]
    pages = len(titles) - 1
    assert pages >= 2
    assert titles[1:] == [f"연구기간 및 연구범위 (표 {n}/{pages})" for n in range(1, pages + 1)]
    got: list[list[str]] = []
    for s in slides[1:]:
        (grid,) = tables(s)
        assert grid[0] == ["연구내용", "보합(%)"]  # 머리줄 반복
        got.extend(grid[1:])
        shape = next(sh for sh in s.shapes if sh.has_table)
        assert _inside(shape, prs)
    assert got == long_rows  # 값·순서 그대로, 빠진 행 없음
    for page in paginate(TABLE.columns, long_rows, BODY[2], TABLE_BOTTOM - TABLE_TOP):
        need = row_height(TABLE.columns, BODY[2], table_size(2)) + sum(
            row_height(r, BODY[2], table_size(2)) for r in page
        )
        assert need <= TABLE_BOTTOM - TABLE_TOP or len(page) == 1


def test_file_metadata_is_clean_and_current():
    before = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    data = PptxSlidesRenderer().render(DECK)
    prs = Presentation(io.BytesIO(data))
    core = prs.core_properties
    assert core.author == "" and core.last_modified_by == "" and core.comments == ""
    assert core.created >= before - timedelta(seconds=1) and core.modified == core.created
    app = zipfile.ZipFile(io.BytesIO(data)).read("docProps/app.xml").decode("utf-8")
    assert f"<Slides>{len(prs.slides)}</Slides>" in app
    assert "4:3" not in app and "Office Theme" not in app and "Macintosh" not in app
    core_xml = zipfile.ZipFile(io.BytesIO(data)).read("docProps/core.xml").decode("utf-8")
    assert "python-pptx" not in core_xml and "2013" not in core_xml


def test_bidi_and_zero_width_characters_are_removed():
    deck = DECK.model_copy(
        update={"slides": (DeckSlide(title="표\u202e시", bullets=("안\u2066내\u200b판\ufeff",)),)}
    )
    prs = Presentation(io.BytesIO(PptxSlidesRenderer().render(deck)))
    slide = list(prs.slides)[1]
    text = "\n".join(texts(slide))
    assert not any(ch in text for ch in "\u202e\u2066\u200b\ufeff")
    assert "안 내 판" in text


def test_font_name_only_when_given():
    def fonts(data: bytes) -> set[str]:
        prs = Presentation(io.BytesIO(data))
        return {
            r.font.name
            for s in prs.slides
            for sh in s.shapes
            if sh.has_text_frame
            for p in sh.text_frame.paragraphs
            for r in p.runs
        }

    assert fonts(PptxSlidesRenderer(font_name="Pretendard").render(DECK)) == {"Pretendard"}
    assert fonts(PptxSlidesRenderer().render(DECK)) == {None}


def test_table_only_slide_and_wide_table_and_empty_deck():
    wide = SlideTable(
        title="넓은 표",
        source="research_plan",
        key="schedule",
        columns=[f"열{i}" for i in range(20)],
        rows=[[str(i) for i in range(20)]],
    )
    deck = DECK.model_copy(update={"slides": (DeckSlide(title="표만", table=wide),)})
    prs = Presentation(io.BytesIO(PptxSlidesRenderer().render(deck)))
    assert [s.shapes.title.text for s in prs.slides][1:] == ["표만"]  # 표만 있으면 그 장에 바로
    grid = tables(list(prs.slides)[1])[0]
    assert len(grid[0]) == 16  # 열이 너무 많으면 앞 16열만
    empty = DECK.model_copy(update={"slides": ()})
    assert len(Presentation(io.BytesIO(PptxSlidesRenderer().render(empty))).slides) == 1


def test_missing_library_is_unavailable_not_a_retryable_failure(monkeypatch):
    """설치 묶음에 python-pptx 가 없으면 '다시 시도'가 아니라 '준비되지 않음'(REST 503)."""
    import sys

    from rra.application.ports.slides_renderer import (
        SlidesRendererUnavailable,
        SlidesRenderFailed,
    )

    monkeypatch.setitem(sys.modules, "pptx", None)  # import pptx → ImportError
    try:
        PptxSlidesRenderer().render(DECK)
    except SlidesRendererUnavailable as exc:
        assert isinstance(exc, SlidesRenderFailed)  # 옛 처리(409)를 쓰는 곳도 그대로 잡힌다
        assert exc.__cause__ is None
    else:  # pragma: no cover
        raise AssertionError("SlidesRendererUnavailable 이 나야 한다")


def test_other_render_errors_stay_retryable(monkeypatch):
    from rra.application.ports.slides_renderer import (
        SlidesRendererUnavailable,
        SlidesRenderFailed,
    )

    def broken(self, prs, deck):
        raise RuntimeError("그리다 실패")

    monkeypatch.setattr(PptxSlidesRenderer, "_cover", broken)
    try:
        PptxSlidesRenderer().render(DECK)
    except SlidesRenderFailed as exc:
        assert not isinstance(exc, SlidesRendererUnavailable)
    else:  # pragma: no cover
        raise AssertionError("SlidesRenderFailed 가 나야 한다")
