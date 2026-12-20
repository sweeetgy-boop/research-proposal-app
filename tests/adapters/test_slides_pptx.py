"""발표자료 PPTX 어댑터 (ADR 0105) — 만든 파일을 python-pptx 로 다시 열어 확인한다.
자료는 지어낸 것이다.

슬라이드 수·제목 순서·글머리·자리 표시·표 값·발표자 빈칸·노트, zip 정상, 위험 문자(제어 문자·`<&>`),
글꼴 이름만 지정(글꼴 파일 없음), 포트 꼴.
"""

from __future__ import annotations

import io
import zipfile

from pptx import Presentation

from rra.adapters.rendering.slides_pptx import PptxSlidesRenderer
from rra.application.ports.slides_renderer import SlidesRendererPort
from rra.domain.models.slides import DeckSlide, DeckText, SlideTable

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
    assert len(slides) == 5
    assert [s.shapes.title.text for s in slides] == [
        "가상 승강장 혼잡 안내 연구",
        "연구기간 및 연구범위",
        "연구과제 수행 방법",
        "연구성과에 대한 실용화 방안",
        "관계부서의 협조가 필요한 사항",
    ]
    cover = "\n".join(texts(slides[0]))
    assert "착수보고회 발표자료" in cover and "초안 — 내용을 확인한 뒤 쓰십시오" in cover
    assert "발표자:" in cover and "부서:" in cover
    lines = [ln for t in texts(slides[0]) for ln in t.splitlines()]
    assert [ln for ln in lines if ln.startswith(("발표자", "부서"))] == ["발표자:", "부서:"]  # 빈칸
    body = "\n".join(texts(slides[1]))
    assert "• 혼잡도 추정 모델 개발" in body
    assert "• 제어 문자 와 <태그> & 기호" in body  # 제어 문자는 지우고 <&> 는 글자 그대로
    assert tables(slides[1]) == [
        [["연구내용", "보합(%)"], ["자료 수집", "30"], ["모델 <개발> & 시험", "70"]]
    ]
    assert "연구내용별 추진일정 (연구계획서)" in body
    assert slides[1].notes_slide.notes_text_frame.text == "근거: 연구계획서 — 최종목표"
    assert "직접 채워 주십시오" in "\n".join(texts(slides[4]))
    assert prs.core_properties.author == ""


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


def test_wide_table_and_empty_deck():
    wide = SlideTable(
        title="넓은 표",
        source="research_plan",
        key="schedule",
        columns=[f"열{i}" for i in range(20)],
        rows=[[str(i) for i in range(20)]],
    )
    deck = DECK.model_copy(update={"slides": (DeckSlide(title="표만", table=wide),)})
    prs = Presentation(io.BytesIO(PptxSlidesRenderer().render(deck)))
    grid = tables(list(prs.slides)[1])[0]
    assert len(grid[0]) == 16  # 열이 너무 많으면 앞 16열만
    empty = DECK.model_copy(update={"slides": ()})
    assert len(Presentation(io.BytesIO(PptxSlidesRenderer().render(empty))).slides) == 1
