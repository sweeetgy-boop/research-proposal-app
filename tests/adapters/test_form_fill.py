"""서식 렌더 어댑터 (ADR 0090) — 원본 모드(가짜 양식의 칸만 채움)와 정리본 모드.

가짜 양식은 시험 안에서 만든다(tests/form_helpers). 결과는 defusedxml 로 다시 파싱해 확인한다.
실물 양식 시험은 파일이 있을 때만(skipif).
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from rra.adapters.rendering.form_fill import (
    NO_ORIGINAL_NOTICE,
    OUTLINE_NOTICE,
    FormFillRenderer,
    FormRegistryConflict,
    FormRendererMismatch,
)
from rra.adapters.rendering.hwpx import RenderedXmlInvalid, verify_hwpx
from rra.adapters.rendering.hwpx_scan import Doc, Edit, EditConflict, ScanError, apply_edits
from rra.application.ports.form_renderer import FormFillIncomplete, FormRendererPort
from rra.domain.models.form import FormSpec
from tests.form_helpers import (
    body_paragraphs,
    fake_form,
    section_xml,
    spec_of,
    table_attrs,
    tables,
    with_section,
)

VALUES = {
    "title": "가짜 과제",
    "project": "시험 과제",
    "field": ["technology"],
    "task_type": "applied",
    "background": ["첫 문장.", "둘째 문장."],
    "review": ["검토 하나.", "검토 둘."],
    "objective": ["목적 하나."],
    "prior": [{"org": "기관1", "content": "내용1"}, {"org": "기관2", "use": "활용2"}],
}


@pytest.fixture
def original(tmp_path) -> bytes:
    data = fake_form()
    (tmp_path / "test_form_original.hwpx").write_bytes(data)
    return data


@pytest.fixture
def renderer(tmp_path, original) -> FormFillRenderer:
    return FormFillRenderer(tmp_path)


def _parts(data: bytes) -> dict[str, bytes]:
    z = zipfile.ZipFile(io.BytesIO(data))
    return {n: z.read(n) for n in z.namelist()}


def _handmade(original: bytes, body: str) -> bytes:
    """python-hwpx 가 만든 섹션의 끝에 손으로 쓴 XML 을 덧붙인 양식."""
    xml = section_xml(original)
    return with_section(original, xml.replace("</hs:sec>", body + "</hs:sec>"))


def _p(inner: str, attrs: str = 'id="1" paraPrIDRef="3" styleIDRef="0"') -> str:
    return f"<hp:p {attrs}>{inner}</hp:p>"


def _cell(inner: str, row: int, col: int, row_span: int = 1, col_span: int = 1) -> str:
    return (
        '<hp:tc name="" borderFillIDRef="3"><hp:subList id="">'
        f"{inner}</hp:subList>"
        f'<hp:cellAddr colAddr="{col}" rowAddr="{row}"/>'
        f'<hp:cellSpan colSpan="{col_span}" rowSpan="{row_span}"/>'
        '<hp:cellSz width="1000" height="300"/>'
        '<hp:cellMargin left="1" right="1" top="1" bottom="1"/></hp:tc>'
    )


def _table(table_id: int, rows: list[str], cols: int) -> str:
    """손으로 만든 표 — 한/글이 요구하는 크기·위치·여백 요소를 갖춘다."""
    return (
        f'<hp:tbl id="{table_id}" rowCnt="{len(rows)}" colCnt="{cols}">'
        f'<hp:sz width="{1000 * cols}" height="{300 * len(rows)}"/>'
        '<hp:pos treatAsChar="1"/><hp:outMargin left="0" right="0" top="0" bottom="0"/>'
        '<hp:inMargin left="1" right="1" top="1" bottom="1"/>'
        + "".join(f"<hp:tr>{row}</hp:tr>" for row in rows)
        + "</hp:tbl>"
    )


def _text_p(text: str, char_pr: str = "7") -> str:
    body = f"<hp:t>{text}</hp:t>" if text else "<hp:t/>"
    return _p(f'<hp:run charPrIDRef="{char_pr}">{body}</hp:run>')


def _grid(tmp_path, original: bytes, cells: list[tuple[str, ...]], table_id: int = 4) -> None:
    """글자 격자로 된 표 하나를 가짜 양식 끝에 붙여 원본 폴더에 둔다."""
    rows = [
        "".join(_cell(_text_p(t), r, c) for c, t in enumerate(row)) for r, row in enumerate(cells)
    ]
    table = _table(table_id, rows, len(cells[0]))
    (tmp_path / "test_form_original.hwpx").write_bytes(
        _handmade(original, _p(f'<hp:run charPrIDRef="0">{table}</hp:run>'))
    )


def _table_spec(*sections: dict):
    return spec_of(sections=[{"kind": "table", **s} for s in sections], inherits=[])


INJECT = 'x</hp:t><hp:tab/><b>&amp;&lt; "q"'  # 글자로만 들어가야 하는 값


# ── 포트 ───────────────────────────────────────────────────
def test_renderer_satisfies_the_port(renderer):
    assert isinstance(renderer, FormRendererPort)


def test_has_original_follows_the_file(tmp_path, renderer):
    assert renderer.has_original(spec_of())
    assert not renderer.has_original(spec_of(original="other_original.hwpx"))
    assert not FormFillRenderer(None).has_original(spec_of())
    assert not FormFillRenderer(tmp_path / "missing").has_original(spec_of())


# ── 원본 모드: 칸 채우기 ────────────────────────────────────
def test_values_land_in_their_cells(renderer):
    out = renderer.render(spec_of(), VALUES)
    body = body_paragraphs(out)
    assert body[2] == "과제명: 가짜 과제"  # 머리글 뒤 같은 단락, 예시 글자는 지워진다
    assert body[4:9] == ["○ 검토배경", "- 검토 하나.", "- 검토 둘.", "○ 연구목적", "목적 하나."]
    form, prior, sign = tables(out)
    assert form[0] == ["연구과제명", "시험 과제"]  # 머리글의 오른쪽 칸
    assert form[1] == ["분 야", "□경영  ■기술", "과제유형", "기초연구(    ), 응용연구( ○ )"]
    assert form[3] == ["- 첫 문장.\n- 둘째 문장."]  # 머리글의 아래 칸, 문장마다 단락
    assert prior[1] == ["기관1", "내용1", ""] and prior[2] == ["기관2", "", "활용2"]
    assert prior[3] == ["합계", ""]  # 합계 행(footer_rows)은 그대로
    assert sign == [["성 명", "(인)"]]
    assert verify_hwpx(out) == ["Contents/section0.xml"]


def test_everything_outside_the_filled_cells_is_untouched(renderer, original):
    out = renderer.render(spec_of(), VALUES)
    before, after = _parts(original), _parts(out)
    assert sorted(before) == sorted(after)
    for name in before:
        if name != "Contents/section0.xml":
            assert before[name] == after[name], name  # 글자 모양·머리말·설정은 한 바이트도 같다
    was, now = body_paragraphs(original), body_paragraphs(out)
    assert now[:2] == was[:2]  # 서식 번호·제목
    assert "□ 검토결과 : ( A / B / C )" in now and now[-1] == "맺음 단락"
    assert tables(out)[0][2] == tables(original)[0][2] == ["1. 연구배경"]  # 머리글 칸
    assert tables(out)[1][0] == tables(original)[1][0]  # 표 머리행
    # 단락·표의 모양 속성(여는 태그)은 원본에 있던 것 그대로 남는다
    src, dst = Doc(section_xml(original)), Doc(section_xml(out))
    src_heads = [src.open_tag(p) for p in src.paragraphs]
    dst_heads = [dst.open_tag(p) for p in dst.paragraphs]
    assert set(dst_heads) == set(src_heads)
    assert [dst.open_tag(t) for t in dst.tables] == [src.open_tag(t) for t in src.tables]


def test_empty_values_leave_the_original_exactly_as_it_is(tmp_path, original):
    spec = spec_of()
    plain = FormSpec.model_validate(
        {
            **spec.model_dump(by_alias=True, exclude_none=True),
            "sections": [
                {
                    **s.model_dump(exclude_none=True),
                    **(
                        {"anchor": {**s.anchor.model_dump(exclude_none=True), "sample": False}}
                        if s.anchor
                        else {}
                    ),
                }
                for s in spec.sections
            ],
        }
    )
    out = FormFillRenderer(tmp_path).render(plain, {})
    assert _parts(out) == _parts(original)  # 값이 없으면 아무것도 건드리지 않는다


def test_sample_text_is_cleared_only_where_the_registry_says_so(renderer, original):
    out = renderer.render(spec_of(), {})
    body = body_paragraphs(out)
    assert body[2] == "과제명:"  # sample: true → 예시 글자를 지운다
    assert body[4:7] == ["○ 검토배경", "", "○ 연구목적"]
    assert tables(out) == tables(original)  # 그 밖의 칸은 원본 빈칸 그대로


def test_blank_sections_are_never_filled(renderer, original):
    out = renderer.render(spec_of(), {**VALUES, "grade": "A", "sign": "홍길동"})
    assert "□ 검토결과 : ( A / B / C )" in body_paragraphs(out)
    assert tables(out)[2] == [["성 명", "(인)"]]
    assert "홍길동" not in section_xml(out) and ">A<" not in section_xml(out)


def test_special_and_control_characters_are_escaped(renderer):
    nasty = "A<b> & \"c\" 'd' ]]> {{title}}\x00\x08\x01끝"
    out = renderer.render(
        spec_of(),
        {"title": nasty, "project": nasty, "background": [nasty], "prior": [{"org": nasty}]},
    )
    clean = "A<b> & \"c\" 'd' ]]> {{title}}끝"
    assert body_paragraphs(out)[2] == f"과제명: {clean}"
    assert tables(out)[0][0][1] == clean and tables(out)[0][3] == [f"- {clean}"]
    assert tables(out)[1][1][0] == clean
    raw = section_xml(out)
    assert "<b>" not in raw and "A&lt;b&gt; &amp;" in raw
    assert "\x00" not in raw and "\x08" not in raw and "\x01" not in raw
    verify_hwpx(out)


def test_later_lines_and_cloned_rows_are_escaped_too(renderer, original):
    """여러 문장의 둘째 줄 이후(복제한 단락)·끼워 넣은 단락·복제한 표 행도 escape 를 거친다 —
    값에 든 태그 글자가 요소가 되지 않는다."""
    out = renderer.render(
        spec_of(),
        {
            "background": ["첫 줄", INJECT, f"{INJECT}3"],  # 칸: 둘째·셋째 줄은 복제 단락
            "review": ["가", INJECT],  # 채움용 단락 뒤의 복제 단락
            "objective": [INJECT, f"{INJECT}2"],  # 머리글 뒤에 끼워 넣는 단락
            "prior": [{"org": f"줄1\n{INJECT}"}] + [{"org": INJECT, "use": INJECT}] * 3,
        },
    )
    verify_hwpx(out)
    body = body_paragraphs(out)
    assert body[4:10] == ["○ 검토배경", "- 가", f"- {INJECT}", "○ 연구목적", INJECT, f"{INJECT}2"]
    assert tables(out)[0][3] == [f"- 첫 줄\n- {INJECT}\n- {INJECT}3"]
    prior = tables(out)[1]
    assert prior[1] == [f"줄1\n{INJECT}", "", ""]
    assert prior[2:5] == [[INJECT, "", INJECT]] * 3  # 마지막 두 행은 복제한 행
    raw = section_xml(out)
    assert "<b>" not in raw and "<hp:tab" not in raw  # 원본에 없던 요소가 생기지 않았다
    assert raw.count("</hp:t>") == raw.count("<hp:t>")
    assert raw.count("x&lt;/hp:t&gt;&lt;hp:tab/&gt;&lt;b&gt;&amp;amp;&amp;lt;") == 12


def test_tabs_and_line_separators_never_reach_the_text_nodes(tmp_path, renderer):
    """탭은 공백으로, 줄 나눔 문자(CR·NEL·U+2028·U+2029)는 줄바꿈(=단락)으로 — 원본·정리본 모두."""
    values = {
        "project": "한\t줄\r\n칸",
        "background": ["하나\t둘", "셋\u2028넷\r다섯"],
        "prior": [{"org": "가\t나\r다\u2028라\u2029마\x85바", "content": "\t\r\n "}],
    }
    for made in (renderer, FormFillRenderer(tmp_path / "none")):
        out = made.render(spec_of(), values)
        raw = section_xml(out)
        for ch in ("\t", "\r", "\u2028", "\u2029", "\x85"):
            assert ch not in raw.split("<hp:p ", 2)[2], repr(ch)  # 본문 어디에도 없다
        cells = [c for table in tables(out) for row in table for c in row]
        assert "한 줄 칸" in cells
        assert "가 나\n다\n라\n마\n바" in cells
        assert any(c.endswith("하나 둘\n- 셋\n- 넷\n- 다섯") for c in cells)
    assert tables(renderer.render(spec_of(), values))[1][1] == ["가 나\n다\n라\n마\n바", "", ""]


def test_output_opens_again_with_the_hwpx_library(renderer):
    from hwpx.document import HwpxDocument

    doc = HwpxDocument.open(renderer.render(spec_of(), VALUES))
    assert any("가짜 과제" in (p.text or "") for p in doc.paragraphs)


# ── 원본 모드: 표 ───────────────────────────────────────────
def test_table_rows_are_cloned_when_the_original_runs_out(renderer, original):
    rows = [{"org": f"기관{n}", "content": f"내용{n}", "use": f"활용{n}"} for n in range(1, 6)]
    out = renderer.render(spec_of(), {"prior": rows})
    prior = tables(out)[1]
    assert prior[0] == ["연구수행기관", "연구개발 내용", "활용현황"]
    assert prior[1:6] == [[f"기관{n}", f"내용{n}", f"활용{n}"] for n in range(1, 6)]
    assert prior[6] == ["합계", ""]  # 합계 행은 맨 아래로 밀린다
    attrs = table_attrs(out)[1]
    assert attrs["rowCnt"] == table_attrs(original)[1]["rowCnt"] + 3
    assert sorted({row for row, _col, _span in attrs["cells"]}) == list(range(7))
    assert [c for c in attrs["cells"] if c[0] == 6] == [(6, 0, 1), (6, 2, 1)]
    verify_hwpx(out)


def test_cloned_rows_do_not_copy_text_from_the_source_row(tmp_path, original):
    """원본의 마지막 자료 행에 인쇄 글자가 있어도, 복제한 행의 빈 열에는 그 글자가 따라오지 않는다.
    원본 행 자체는 값이 비면 그대로다(인쇄 글자는 양식의 것)."""
    _grid(tmp_path, original, [("이름", "비고"), ("", ""), ("", "인쇄된 안내")])
    spec = _table_spec(
        {
            "key": "items",
            "title": "내역",
            "anchor": {"label": "이름"},
            "columns": [{"key": "name", "title": "이름"}, {"key": "note", "title": "비고"}],
        }
    )
    rows = [
        {"name": "가", "note": "ㄱ"},
        {"name": "나"},
        {"name": "다"},
        {"name": "라", "note": "ㄹ"},
    ]
    out = FormFillRenderer(tmp_path).render(spec, {"items": rows})
    assert tables(out)[-1] == [
        ["이름", "비고"],
        ["가", "ㄱ"],
        ["나", "인쇄된 안내"],  # 원본 행 — 빈 값은 원본 칸 그대로
        ["다", ""],  # 복제한 행 — 원본 행의 글자를 물려받지 않는다
        ["라", "ㄹ"],
    ]


def test_two_row_repeat_sections_on_one_table_are_refused(tmp_path, original):
    """한 표를 행 반복 항목 둘이 가리키면(위 항목이 footer_rows 로 아래를 뺀 꼴) 저마다 행을 늘려
    행 수·행 주소가 어긋난 표가 된다 — 조용히 내보내지 않고 등록 정보 오류로 거부한다."""
    _grid(tmp_path, original, [("이름", "값"), ("", ""), ("", ""), ("", ""), ("", "")])
    columns = [{"key": "name", "title": "이름"}, {"key": "value", "title": "값"}]
    spec = _table_spec(
        {
            "key": "upper",
            "title": "위",
            "anchor": {"label": "이름", "footer_rows": 2},
            "columns": columns,
        },
        {
            "key": "lower",
            "title": "아래",
            "anchor": {"label": "이름", "row": 3},
            "columns": columns,
        },
    )
    renderer = FormFillRenderer(tmp_path)
    assert renderer.unfilled(spec) == ["upper", "lower"]
    four = [{"name": f"행{n}", "value": str(n)} for n in range(4)]
    for values in (
        {"upper": four, "lower": four},  # 양쪽 다 2행씩 넘침
        {"upper": four, "lower": four[:3]},  # 넘치는 행 수가 다름
        {"upper": four[:1]},  # 넘치지 않아도 등록 정보는 같은 오류다
    ):
        with pytest.raises(FormRegistryConflict, match="한 표를 행 반복 항목 둘이.*upper, lower"):
            renderer.render(spec, values)


def test_fixed_rows_below_a_growing_row_repeat_section_stay_in_place(tmp_path, original):
    """한 표에 행 반복 항목 하나 + 정해진 행 항목은 된다 — 위가 늘어도 아래 값은 제 행에 든다."""
    _grid(tmp_path, original, [("이름", "값"), ("", ""), ("월별", ""), ("누계", "")])
    spec = _table_spec(
        {
            "key": "items",
            "title": "내역",
            "anchor": {"label": "이름", "footer_rows": 2},
            "columns": [{"key": "name", "title": "이름"}, {"key": "value", "title": "값"}],
        },
        {
            "key": "progress",
            "title": "공정",
            "anchor": {"label": "이름", "row": 2},
            "rows": [{"key": "monthly", "title": "월별"}, {"key": "total", "title": "누계"}],
            "columns": [{"key": "value", "title": "값", "col": 1}],
        },
    )
    renderer = FormFillRenderer(tmp_path)
    assert renderer.unfilled(spec) == []
    out = renderer.render(
        spec,
        {
            "items": [{"name": f"행{n}", "value": str(n)} for n in range(3)],
            "progress": {"monthly": {"value": "30"}, "total": {"value": "90"}},
        },
    )
    assert tables(out)[-1] == [
        ["이름", "값"],
        ["행0", "0"],
        ["행1", "1"],
        ["행2", "2"],
        ["월별", "30"],
        ["누계", "90"],
    ]
    attrs = table_attrs(out)[-1]
    assert attrs["rowCnt"] == 6
    assert [row for row, col, _span in attrs["cells"] if col == 0] == [0, 1, 2, 3, 4, 5]


def test_sample_clearing_stops_at_the_registered_fixed_rows(tmp_path, original):
    """`sample: true` + 정해진 행: 등록한 행까지만 예시를 지운다 — 그 아래 인쇄 글자는 그대로."""
    _grid(
        tmp_path,
        original,
        [
            ("비목", "금액"),
            ("인건비", "예시 1"),
            ("직접비", "예시 2"),
            ("합계", "인쇄된 합계 안내"),
        ],
    )
    spec = _table_spec(
        {
            "key": "budget",
            "title": "총괄표",
            "anchor": {"label": "비목", "sample": True},
            "rows": [{"key": "labor", "title": "인건비"}, {"key": "direct", "title": "직접비"}],
            "columns": [{"key": "amount", "title": "금액", "col": 1}],
        }
    )
    renderer = FormFillRenderer(tmp_path)
    head = ["비목", "금액"]
    assert tables(renderer.render(spec, {}))[-1] == [
        head,
        ["인건비", ""],
        ["직접비", ""],
        ["합계", "인쇄된 합계 안내"],
    ]
    out = renderer.render(spec, {"budget": {"labor": {"amount": "100"}}})
    assert tables(out)[-1] == [
        head,
        ["인건비", "100"],
        ["직접비", ""],
        ["합계", "인쇄된 합계 안내"],
    ]


def test_two_columns_on_one_merged_cell_are_a_render_rejection(tmp_path, original):
    """두 열이 같은(병합된) 칸을 가리키면 — 행을 복제하는 길에서도 포트의 거부 예외로 나온다."""
    from rra.application.ports.renderer import RenderRejected

    head = "".join(_cell(_text_p(t), 0, c) for c, t in enumerate(("이름", "값 가", "값 나")))
    row = _cell(_text_p(""), 1, 0) + _cell(_text_p(""), 1, 1, col_span=2)
    table = _table(3, [head, row], 3)
    (tmp_path / "test_form_original.hwpx").write_bytes(
        _handmade(original, _p(f'<hp:run charPrIDRef="0">{table}</hp:run>'))
    )
    spec = _table_spec(
        {
            "key": "items",
            "title": "내역",
            "anchor": {"label": "이름"},
            "columns": [
                {"key": "name", "title": "이름", "col": 0},
                {"key": "a", "title": "값 가", "col": 1},
                {"key": "b", "title": "값 나", "col": 2},
            ],
        }
    )
    renderer = FormFillRenderer(tmp_path)
    assert renderer.unfilled(spec) == ["items"]
    rows = [{"name": "하나", "a": "1", "b": "2"}, {"name": "둘", "a": "3", "b": "4"}]
    for values in ({"items": rows}, {"items": rows[:1]}, {"items": [{"a": "같음", "b": "같음"}]}):
        with pytest.raises(RenderRejected) as err:  # EditConflict 가 그대로 새지 않는다
            renderer.render(spec, values)
        assert isinstance(err.value, FormRegistryConflict)


def test_a_merged_cell_above_grows_with_the_cloned_rows(tmp_path, original):
    head = "".join(_cell(_text_p(t), 0, c) for c, t in enumerate(("묶음", "이름", "금액")))
    row1 = (
        _cell(_text_p("세로"), 1, 0, row_span=2)
        + _cell(_text_p(""), 1, 1)
        + _cell(_text_p(""), 1, 2)
    )
    row2 = _cell(_text_p(""), 2, 1) + _cell(_text_p(""), 2, 2)
    table = _table(9, [head, row1, row2], 3)
    host = _p(
        f'<hp:run charPrIDRef="0">{table}</hp:run>'
        '<hp:linesegarray><hp:lineseg textpos="0"/></hp:linesegarray>'
    )
    (tmp_path / "test_form_original.hwpx").write_bytes(_handmade(original, host))
    spec = spec_of(
        sections=[
            {
                "key": "items",
                "title": "내역",
                "kind": "table",
                "anchor": {"label": "이름"},
                "columns": [
                    {"key": "name", "title": "이름", "col": 1},
                    {"key": "amount", "title": "금액", "col": 2},
                ],
            }
        ],
        inherits=[],
    )
    rows = [{"name": f"이름{n}", "amount": str(n)} for n in range(1, 5)]
    out = FormFillRenderer(tmp_path).render(spec, {"items": rows})
    made = tables(out)[-1]
    assert made[1] == ["세로", "이름1", "1"]
    assert made[2:] == [["이름2", "2"], ["이름3", "3"], ["이름4", "4"]]
    attrs = table_attrs(out)[-1]
    assert attrs["rowCnt"] == 5
    assert (1, 0, 4) in attrs["cells"]  # 세로로 병합된 칸이 두 행 더 내려온다
    assert [c[0] for c in attrs["cells"] if c[1] == 1] == [0, 1, 2, 3, 4]
    raw = section_xml(out)
    assert 'height="1500"' in raw  # 표 높이 = 원래 900 + 300 × 2
    assert (
        "<hp:linesegarray>" not in raw.split('<hp:tbl id="9"')[1]
    )  # 표를 품은 단락의 줄 배치 캐시


def test_fixed_rows_fill_by_column_address_and_keep_other_columns(tmp_path, original):
    cells = [("비목", "금액", "비고"), ("인건비", "", "미지급"), ("직접비", "", "")]
    trs = [
        "".join(_cell(_text_p(t), r, c) for c, t in enumerate(row)) for r, row in enumerate(cells)
    ]
    table = _table(8, trs, 3)
    (tmp_path / "test_form_original.hwpx").write_bytes(
        _handmade(original, _p(f'<hp:run charPrIDRef="0">{table}</hp:run>'))
    )
    spec = spec_of(
        sections=[
            {
                "key": "budget",
                "title": "총괄표",
                "kind": "table",
                "anchor": {"label": "비목"},
                "rows": [{"key": "labor", "title": "인건비"}, {"key": "direct", "title": "직접비"}],
                "columns": [{"key": "amount", "title": "금액", "col": 1}],
            }
        ],
        inherits=[],
    )
    out = FormFillRenderer(tmp_path).render(spec, {"budget": {"direct": {"amount": "300"}}})
    assert tables(out)[-1] == [
        ["비목", "금액", "비고"],
        ["인건비", "", "미지급"],
        ["직접비", "300", ""],
    ]
    assert FormFillRenderer(tmp_path).unfilled(spec) == []


# ── 원본 모드: 손으로 만든 XML (한/글이 저장한 모양) ──────────
def test_inline_fill_handles_split_runs_entities_and_line_cache(tmp_path, original):
    label = (
        '<hp:run charPrIDRef="4"><hp:t>예산</hp:t></hp:run>'
        '<hp:run charPrIDRef="5"><hp:t>과목<hp:tab width="100"/>'
        "          금액 R&amp;D :</hp:t></hp:run>"
        '<hp:run charPrIDRef="6"><hp:t>      천원</hp:t></hp:run>'
        '<hp:linesegarray><hp:lineseg textpos="0" vertpos="0"/></hp:linesegarray>'
    )
    title = (
        '<hp:run charPrIDRef="9"><hp:t>          조사</hp:t></hp:run>'
        '<hp:linesegarray><hp:lineseg textpos="0"/></hp:linesegarray>'
    )
    keep = _p('<hp:run charPrIDRef="2"><hp:t>그대로 둘 단락</hp:t></hp:run><hp:linesegarray/>')
    (tmp_path / "test_form_original.hwpx").write_bytes(
        _handmade(original, _p(label) + keep + _p(title))
    )
    spec = spec_of(
        sections=[
            {
                "key": "account",
                "title": "예산과목",
                "kind": "text",
                "anchor": {"label": "예산과목", "fill": "same", "until": "금액"},
            },
            {
                "key": "amount",
                "title": "금액",
                "kind": "text",
                "anchor": {"label": "금액 R&D :", "fill": "same", "until": "천원"},
            },
            {
                "key": "name",
                "title": "과제명",
                "kind": "text",
                "anchor": {"label": "조사", "fill": "before"},
            },
        ],
        inherits=[],
    )
    renderer = FormFillRenderer(tmp_path)
    assert renderer.unfilled(spec) == []
    out = renderer.render(spec, {"account": "연구비 <A&B>", "amount": "5,000", "name": "시험 과제"})
    body = body_paragraphs(out)
    assert body[-3] == "예산과목 연구비 <A&B> 금액 R&D : 5,000 천원"
    assert body[-2] == "그대로 둘 단락"
    assert body[-1] == "시험 과제 조사"
    raw = section_xml(out)
    assert keep in raw  # 손대지 않은 단락은 줄 배치 캐시까지 그대로
    assert raw.count("<hp:linesegarray>") == section_xml(original).count("<hp:linesegarray>")
    assert 'charPrIDRef="4"><hp:t>예산</hp:t>' in raw and 'charPrIDRef="6"' in raw  # 글자 모양


def test_cells_with_empty_text_nodes_and_control_runs_are_filled(tmp_path, original):
    ctrl = '<hp:run charPrIDRef="3"><hp:ctrl><hp:colPr id="" type="NEWSPAPER"/></hp:ctrl></hp:run>'
    cells = (
        _cell(_text_p("머리 하나"), 0, 0)
        + _cell(_p('<hp:run charPrIDRef="5"><hp:t/></hp:run>'), 0, 1)
        + _cell(_text_p("머리 둘"), 0, 2)
        + _cell(_p(ctrl), 0, 3)
        + _cell(_text_p("머리 셋"), 0, 4)
        + _cell(_p('<hp:run charPrIDRef="8"/>', 'id="1" paraPrIDRef="3" pageBreak="1"'), 0, 5)
    )
    table = _table(7, [cells], 6)
    (tmp_path / "test_form_original.hwpx").write_bytes(
        _handmade(original, _p(f'<hp:run charPrIDRef="0">{table}</hp:run>'))
    )
    sections = [
        {"key": k, "title": t, "kind": "paragraphs", "anchor": {"label": t, "fill": "right"}}
        for k, t in (("one", "머리 하나"), ("two", "머리 둘"), ("three", "머리 셋"))
    ]
    spec = spec_of(sections=sections, inherits=[])
    out = FormFillRenderer(tmp_path).render(
        spec, {"one": ["가", "나"], "two": ["다"], "three": ["라", "마"]}
    )
    assert tables(out)[-1] == [["머리 하나", "가\n나", "머리 둘", "다", "머리 셋", "라\n마"]]
    raw = section_xml(out)
    assert ctrl in raw  # 컨트롤만 든 run 은 그대로 두고 글 run 을 더한다
    assert '<hp:run charPrIDRef="3"><hp:t>다</hp:t></hp:run>' in raw
    assert '<hp:run charPrIDRef="8"><hp:t>라</hp:t></hp:run>' in raw
    assert raw.count('pageBreak="1"') == 1  # 복제한 단락은 쪽 나눔을 옮기지 않는다


def test_cell_marks_and_label_plus_address_anchors(tmp_path, original):
    rows = [
        ("구분", "점검항목", "네", "아니오"),
        ("하나", "문항 1", "", ""),
        ("둘", "문항 2", "", ""),
    ]
    trs = [
        "".join(_cell(_text_p(t), r, c) for c, t in enumerate(row)) for r, row in enumerate(rows)
    ]
    table = _table(6, trs, 4)
    (tmp_path / "test_form_original.hwpx").write_bytes(
        _handmade(original, _p(f'<hp:run charPrIDRef="0">{table}</hp:run>'))
    )

    def check(n: int) -> dict:
        return {
            "key": f"check_{n}",
            "title": f"점검 {n}",
            "kind": "choice",
            "mark": "cell",
            "options": [
                {"key": "yes", "label": "네", "anchor": {"label": "점검항목", "row": n, "col": 2}},
                {
                    "key": "no",
                    "label": "아니오",
                    "anchor": {"label": "점검항목", "row": n, "col": 3},
                },
            ],
        }

    spec = spec_of(sections=[check(1), check(2)], inherits=[])
    renderer = FormFillRenderer(tmp_path)
    assert renderer.unfilled(spec) == []
    out = renderer.render(spec, {"check_1": "no", "check_2": "yes"})
    assert tables(out)[-1][1:] == [["하나", "문항 1", "", "○"], ["둘", "문항 2", "○", ""]]


# ── 원본 모드: 칸을 못 찾을 때 ──────────────────────────────
def _moved(spec: FormSpec, key: str, anchor: dict) -> FormSpec:
    data = spec.model_dump(by_alias=True, exclude_none=True)
    for s in data["sections"]:
        if s["key"] == key:
            s["anchor"] = anchor
    return FormSpec.model_validate(data)


def test_missing_cell_with_a_value_is_reported_not_skipped(renderer):
    spec = _moved(spec_of(), "project", {"label": "없는 머리글", "fill": "right"})
    with pytest.raises(FormFillIncomplete) as err:
        renderer.render(spec, VALUES)
    assert err.value.unfilled == ("project",)
    assert "시험 과제" not in str(err.value)  # 메시지에 문서 내용은 없다
    assert renderer.unfilled(spec) == ["project"]


def test_missing_cell_without_a_value_does_not_block(renderer):
    spec = _moved(spec_of(), "project", {"label": "없는 머리글", "fill": "right"})
    out = renderer.render(spec, {k: v for k, v in VALUES.items() if k != "project"})
    assert body_paragraphs(out)[2] == "과제명: 가짜 과제"


def test_sections_without_an_anchor_count_as_unfilled(renderer):
    data = spec_of().model_dump(by_alias=True, exclude_none=True)
    for s in data["sections"]:
        if s["key"] in ("project", "prior"):
            s.pop("anchor")
    spec = FormSpec.model_validate(data)
    assert renderer.unfilled(spec) == ["project", "prior"]
    with pytest.raises(FormFillIncomplete):
        renderer.render(spec, {"prior": [{"org": "기관"}]})


def test_cells_holding_a_table_are_not_overwritten(renderer):
    # "맺음 단락" 은 표 밖이라 오른쪽 칸이 없다 / 1×2 서명 표의 칸에는 아래 칸이 없다
    for anchor in ({"label": "맺음 단락", "fill": "right"}, {"label": "성 명", "fill": "below"}):
        spec = _moved(spec_of(), "project", anchor)
        assert renderer.unfilled(spec) == ["project"]


def test_two_sections_on_one_cell_are_a_registry_conflict(renderer):
    spec = _moved(spec_of(), "background", {"label": "연구과제명", "fill": "right"})
    with pytest.raises(FormRegistryConflict, match="background, project"):
        renderer.render(spec, VALUES)
    assert renderer.unfilled(spec) == ["project", "background"]


def test_overlap_is_caught_even_when_both_sections_carry_the_same_text(renderer):
    """같은 칸을 두 항목이 가리킬 때 값이 글자까지 같아도 합쳐지지 않는다 (사전 점검도 잡는다)."""
    data = spec_of().model_dump(by_alias=True, exclude_none=True)
    twin = {
        "key": "project_again",
        "title": "연구과제명(다시)",
        "kind": "text",
        "anchor": {"label": "연구과제명", "fill": "right"},
    }
    data["sections"] = [*data["sections"][:2], twin, *data["sections"][2:]]
    spec = FormSpec.model_validate(data)
    assert renderer.unfilled(spec) == ["project", "project_again"]
    with pytest.raises(FormRegistryConflict, match="project, project_again"):
        renderer.render(spec, {"project": "같은 글", "project_again": "같은 글"})
    out = renderer.render(spec, {"project": "한쪽만"})  # 한 항목만 값이 있으면 겹치지 않는다
    assert tables(out)[0][0] == ["연구과제명", "한쪽만"]


def test_unknown_values_are_rejected_before_rendering(renderer):
    from rra.domain.rules.forms import FormValueError

    with pytest.raises(FormValueError):
        renderer.render(spec_of(), {"nope": "x"})


def test_broken_original_is_refused(tmp_path, original):
    (tmp_path / "test_form_original.hwpx").write_bytes(b"not a zip")
    with pytest.raises(RenderedXmlInvalid):
        FormFillRenderer(tmp_path).render(spec_of(), VALUES)
    bad = with_section(original, section_xml(original).replace("</hs:sec>", "<!-- x --></hs:sec>"))
    (tmp_path / "test_form_original.hwpx").write_bytes(bad)
    with pytest.raises(RenderedXmlInvalid):
        FormFillRenderer(tmp_path).render(spec_of(), VALUES)


def test_original_the_library_will_not_save_is_refused(tmp_path, original):
    """한/글이 요구하는 표 요소(크기·위치·여백)가 없는 원본 — 채운 결과를 내보내지 않는다."""
    bare = '<hp:tbl id="5" rowCnt="1" colCnt="2"><hp:tr>' + "".join(
        f'<hp:tc><hp:subList id="">{_text_p(t)}</hp:subList>'
        f'<hp:cellAddr colAddr="{c}" rowAddr="0"/><hp:cellSpan colSpan="1" rowSpan="1"/></hp:tc>'
        for c, t in enumerate(("머리", ""))
    )
    (tmp_path / "test_form_original.hwpx").write_bytes(
        _handmade(original, _p(f'<hp:run charPrIDRef="0">{bare}</hp:tr></hp:tbl></hp:run>'))
    )
    spec = spec_of(
        sections=[
            {
                "key": "a",
                "title": "머리",
                "kind": "text",
                "anchor": {"label": "머리", "fill": "right"},
            }
        ],
        inherits=[],
    )
    with pytest.raises(RenderedXmlInvalid, match="저장할 수 없습니다"):
        FormFillRenderer(tmp_path).render(spec, {"a": "값"})


# ── 보안 F 의 마지막 단계 (빠지면 실패하는 시험) ─────────────
def test_output_is_reparsed_before_it_leaves_the_renderer(tmp_path, renderer, monkeypatch):
    """render() 는 내보내기 직전에 결과를 다시 파싱한다 — 그 검사가 거부하면 결과도 없다."""
    import rra.adapters.rendering.form_fill as module

    seen: list[bytes] = []

    def spy(data: bytes):
        seen.append(data)
        return verify_hwpx(data)

    monkeypatch.setattr(module, "verify_hwpx", spy)
    out = renderer.render(spec_of(), VALUES)
    assert seen[-1] == out and len(seen) == 2  # 원본 한 번 + 결과 한 번
    outline = FormFillRenderer(tmp_path / "none").render(spec_of(), VALUES)
    assert seen[-1] == outline and len(seen) == 3  # 정리본도 결과를 다시 파싱한다

    def refuse_output(data: bytes):
        if (
            b"\xea\xb0\x80\xec\xa7\x9c \xea\xb3\xbc\xec\xa0\x9c"
            in _parts(data)["Contents/section0.xml"]
        ):
            raise RenderedXmlInvalid("결과 거부")  # "가짜 과제" 가 든 것 = 채운 결과
        return verify_hwpx(data)

    monkeypatch.setattr(module, "verify_hwpx", refuse_output)
    for made in (renderer, FormFillRenderer(tmp_path / "none")):
        with pytest.raises(RenderedXmlInvalid, match="결과 거부"):
            made.render(spec_of(), VALUES)


def test_oversized_original_is_refused(renderer, monkeypatch):
    import rra.adapters.rendering.form_fill as module

    monkeypatch.setattr(module, "MAX_ORIGINAL_BYTES", 100)
    with pytest.raises(RenderedXmlInvalid, match="너무 큽니다"):
        renderer.render(spec_of(), VALUES)
    with pytest.raises(RenderedXmlInvalid, match="너무 큽니다"):
        renderer.unfilled(spec_of())


def test_changed_package_contents_are_refused(renderer, monkeypatch):
    """채운 뒤 zip 의 파일 구성이 원본과 다르면 내보내지 않는다."""
    real_open = FormFillRenderer._open

    class Shifted:
        def __init__(self, pkg):
            self._pkg = pkg

        def __getattr__(self, name):
            return getattr(self._pkg, name)

        def files(self):
            return [*self._pkg.files(), "Contents/extra.xml"]  # 저장 뒤에는 없는 파일

    def shifted_open(self, spec):
        pkg, docs = real_open(self, spec)
        return Shifted(pkg), docs

    monkeypatch.setattr(FormFillRenderer, "_open", shifted_open)
    with pytest.raises(RenderedXmlInvalid, match="구성이 바뀌었습니다"):
        renderer.render(spec_of(), VALUES)


# ── 정리본 모드 ────────────────────────────────────────────
def test_outline_when_there_is_no_original(tmp_path):
    renderer = FormFillRenderer(tmp_path / "none")
    spec = spec_of()
    assert renderer.mode(spec) == "outline" and renderer.unfilled(spec) == []
    out = renderer.render(spec, {**VALUES, "title": "과제 <1> & 2\x07", "grade": "A"})
    verify_hwpx(out)
    body = body_paragraphs(out)
    assert body[0] == NO_ORIGINAL_NOTICE  # 문서 첫 줄
    assert body[1] == "시험 별지 제99호서식 시험 검토서"
    assert body[2] == "시험 규정 · 근거 제1조 · 개정 2026.01.01."
    rows = {row[0]: row[1] for table in tables(out) for row in table if len(row) == 2}
    assert rows["과제명"] == "과제 <1> & 2"
    assert rows["분야"] == "□ 경영   ■ 기술"
    assert rows["연구배경"] == "- 첫 문장.\n- 둘째 문장."
    assert rows["검토결과"] == "" and rows["성명"] == ""  # 비워 두는 칸
    prior = next(t for t in tables(out) if t[0] == ["연구수행기관", "연구개발 내용", "활용현황"])
    assert prior[1:] == [["기관1", "내용1", ""], ["기관2", "", "활용2"]]
    assert "선행연구" in body


def test_outline_with_no_values_is_blank_not_invented(tmp_path):
    out = FormFillRenderer(None).render(spec_of(basis="", revised=""), {})
    assert body_paragraphs(out)[2] == "시험 규정"  # 모르는 근거·개정일은 적지 않는다
    rows = {row[0]: row[1] for table in tables(out) for row in table if len(row) == 2}
    assert rows["과제명"] == "" and rows["연구배경"] == ""
    assert rows["분야"] == "□ 경영   □ 기술"


def test_outline_shows_fixed_rows_and_groups(tmp_path):
    spec = spec_of(
        sections=[
            {"key": "a", "title": "가", "kind": "text", "group": "묶음 하나"},
            {"key": "b", "title": "나", "kind": "text", "group": "묶음 둘"},
            {
                "key": "budget",
                "title": "총괄표",
                "kind": "table",
                "group": "묶음 둘",
                "rows": [{"key": "labor", "title": "인건비"}, {"key": "direct", "title": "직접비"}],
                "columns": [{"key": "amount", "title": "금액"}],
            },
        ],
        inherits=[],
    )
    out = FormFillRenderer(None).render(spec, {"a": "값", "budget": {"direct": {"amount": "3"}}})
    made = tables(out)
    assert made[0] == [["묶음 하나"], ["가", "값"]] and made[1] == [["묶음 둘"], ["나", ""]]
    assert made[2] == [["", "금액"], ["인건비", ""], ["직접비", "3"]]
    assert "묶음 둘 — 총괄표" in body_paragraphs(out)


def test_outline_renderer_ignores_an_existing_original(tmp_path, original):
    spec = spec_of(renderer="outline")
    renderer = FormFillRenderer(tmp_path)
    assert renderer.has_original(spec) and renderer.mode(spec) == "outline"
    assert body_paragraphs(renderer.render(spec, VALUES))[0] == OUTLINE_NOTICE


def test_proposal_forms_belong_to_the_proposal_renderer(renderer):
    spec = spec_of(renderer="proposal")
    assert renderer.mode(spec) == "proposal" and renderer.unfilled(spec) == []
    with pytest.raises(FormRendererMismatch):
        renderer.render(spec, {})


# ── 스캐너 ─────────────────────────────────────────────────
def test_scanner_refuses_what_it_cannot_read_safely():
    for xml in ("<a><!-- c --></a>", "<a><![CDATA[x]]></a>", "<a><b></a>", "<a>", "<a/><?pi x?>"):
        with pytest.raises(ScanError):
            Doc(xml)


def test_edits_refuse_overlap_and_silent_merging():
    xml = "0123456789"
    edits = [Edit(2, 4, "AB", "x"), Edit(4, 4, "+", "z"), Edit(8, 9, "", "w")]
    assert apply_edits(xml, edits) == "01AB+45679"
    with pytest.raises(EditConflict) as err:
        apply_edits(xml, [Edit(2, 5, "A", "x"), Edit(4, 6, "B", "y")])
    assert err.value.owners == ("x", "y")
    with pytest.raises(EditConflict):
        apply_edits(xml, [Edit(3, 3, "A", "x"), Edit(3, 3, "B", "y")])
    # 글자까지 같은 교체가 둘이면 합치지 않고 겹침으로 본다 (같은 항목이 낸 것이어도)
    for other in ("y", "x"):
        with pytest.raises(EditConflict):
            apply_edits(xml, [Edit(2, 4, "AB", "x"), Edit(2, 4, "AB", other)])
    # 함께 써도 되는 교체(줄 배치 캐시 지우기)만 한 번으로 친다
    shared = [Edit(2, 4, "", "x", shared=True), Edit(2, 4, "", "y", shared=True)]
    assert apply_edits(xml, shared) == "01456789"
    with pytest.raises(EditConflict):
        apply_edits(xml, [Edit(2, 4, "", "x", shared=True), Edit(2, 4, "", "y")])


# ── 실물 양식 (파일이 있을 때만 — 양식 원본은 저장소에 없다) ──────────────
def _real_registry():
    from rra.config_loader import data_location, forms_config
    from rra.settings import Settings

    settings = Settings(_env_file=None, config_dir=Path(__file__).parents[2] / "config")
    try:
        return forms_config(settings), data_location(settings, "form_originals")
    except (OSError, ValueError):
        return {}, None


def _marker(section):
    """항목마다 다른 표식 값 — 실제 글이 아니다."""
    if section.kind == "text":
        return f"[{section.key}]"
    if section.kind == "paragraphs":
        return [f"[{section.key}:1]", f"[{section.key}:2]"]
    if section.kind == "table":
        count = len(section.rows) or 3  # 행 반복 표는 원본 행 수를 넘겨 복제까지 본다
        return [
            {c.key: f"[{section.key}:{n}:{c.key}]" for c in section.columns} for n in range(count)
        ]
    if section.kind == "choice":
        keys = [o.key for o in section.options]
        return keys if section.multiple else keys[-1:]
    return "[채우면 안 되는 칸]"


def test_real_originals_have_every_registered_cell():
    """실물 원본이 있으면(로컬): 등록 정보의 칸 위치로 못 찾는 항목이 0건이고, 모든 항목에 표식 값을
    넣어도 빠짐없이 들어가며, 비워 두는 칸의 값은 어디에도 들어가지 않는다. 빈 값으로 채운 결과는
    예시 글자를 지우는 서식(sample)이 아니면 원본과 같다."""
    specs, root = _real_registry()
    found = [s for s in specs.values() if root and s.original and (root / s.original).is_file()]
    if not found:
        pytest.skip("양식 원본(data/templates/*_original.hwpx)이 없다")
    renderer = FormFillRenderer(root)
    for spec in found:
        assert renderer.unfilled(spec) == [], spec.id
        if renderer.mode(spec) != "original":
            continue  # 제안서(기존 렌더러)·구성 기준(정리본)
        values = {s.key: _marker(s) for s in spec.sections}
        out = renderer.render(spec, values)
        verify_hwpx(out)
        raw = section_xml(out)
        assert "[채우면 안 되는 칸]" not in raw, spec.id
        for section in spec.sections:
            if section.kind in ("text", "paragraphs", "table"):
                assert raw.count(f"[{section.key}") >= 1, (spec.id, section.key)
        if spec.fill_style == "form":  # 글자 모양 표는 원본 그대로 (ADR 0120)
            header = "Contents/header.xml"
            assert _parts(out)[header] == _parts((root / spec.original).read_bytes())[header]
        empty = renderer.render(spec, {})
        samples = any(s.anchor and s.anchor.sample for s in spec.sections)
        original = (root / spec.original).read_bytes()
        assert samples or _parts(empty) == _parts(original), spec.id
