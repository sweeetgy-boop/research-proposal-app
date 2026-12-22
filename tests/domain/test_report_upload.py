"""올린 보고서 한글 파일 → 서식 항목 값 규칙 (ADR 0110) — 순수 함수. 짜임(단락·표)은 시험 안에서
손으로 만든다. 서식·글은 모두 지어낸 것이다."""

from __future__ import annotations

from typing import Any

import pytest

from rra.domain.models.form import FormSpec
from rra.domain.rules import report_phase as phase_rules
from rra.domain.rules import report_upload as R

SPEC = FormSpec.model_validate(
    {
        "id": "t_report",
        "number": "시험 별지 제1호서식",
        "name": "시험 완료 (중간) 보고서",
        "original": "t_report_original.hwpx",
        "doc_kind": "report",
        "sections": [
            {
                "key": "field",
                "title": "분야",
                "kind": "choice",
                "anchor": {"label": "분야", "fill": "right"},
                "options": [{"key": "biz", "label": "경영"}, {"key": "tech", "label": "기술"}],
            },
            {
                "key": "name",
                "title": "과제명",
                "kind": "text",
                "required": True,
                "anchor": {"label": "과제명", "fill": "right"},
            },
            {
                "key": "period",
                "title": "기간",
                "kind": "text",
                "required": True,
                "anchor": {"label": "기간", "fill": "right"},
            },
            {
                "key": "amount",
                "title": "금액 합계(천원)",
                "kind": "text",
                "anchor": {"label": "합계", "fill": "below"},
            },
            {
                "key": "how",
                "title": "수행방법",
                "kind": "choice",
                "multiple": True,
                "anchor": {"label": "수행방법", "fill": "right"},
                "options": [{"key": "self", "label": "자체"}, {"key": "out", "label": "용역"}],
            },
            {
                "key": "detail",
                "title": "수행 내역",
                "kind": "paragraphs",
                "anchor": {"label": "수행방법", "row": 4, "col": 1},
            },
            {
                "key": "body",
                "title": "1. 배경",
                "kind": "paragraphs",
                "required": True,
                "anchor": {"label": "1. 배경", "fill": "below"},
            },
            {
                "key": "gain",
                "title": "(1) 성과",
                "kind": "paragraphs",
                "bullet": "○ ",
                "anchor": {"label": "(1) 성과", "fill": "after", "take": 1},
            },
            {
                "key": "type",
                "title": "유형",
                "kind": "choice",
                "mark": "paren",
                "anchor": {"label": "유형(체크)", "fill": "same"},
                "options": [{"key": "basic", "label": "기초"}, {"key": "applied", "label": "응용"}],
            },
            {
                "key": "uses",
                "title": "해당사항",
                "kind": "choice",
                "multiple": True,
                "mark": "paren",
                "options": [
                    {"key": "plan", "label": "가. 계획 반영"},
                    {"key": "rule", "label": "나. 제도 개정"},
                ],
            },
            {
                "key": "plan",
                "title": "활용 계획",
                "kind": "paragraphs",
                "anchor": {"label": "활용 계획 :", "fill": "after"},
            },
            {
                "key": "spread",
                "title": "확산 방안",
                "kind": "paragraphs",
                "anchor": {"label": "확산 방안", "fill": "after"},
            },
            {
                "key": "record",
                "title": "(2) 실적",
                "kind": "paragraphs",
                "anchor": {"label": "(2) 실적", "fill": "after"},
            },
            {
                "key": "items",
                "title": "권리",
                "kind": "table",
                "anchor": {"label": "등록번호"},
                "columns": [
                    {"key": "kind", "title": "구분"},
                    {"key": "number", "title": "등록번호"},
                ],
            },
            {
                "key": "sign",
                "title": "서명",
                "kind": "blank",
                "anchor": {"label": "서명", "fill": "right"},  # 칸 위치가 적혀 있어도 읽지 않는다
            },
        ],
    }
)


def P(text: str = "", *tables: dict) -> dict:
    return {"t": text, "b": list(tables)} if tables else {"t": text}


def C(r: int, c: int, *paras: Any, rs: int = 1, cs: int = 1) -> dict:
    items = [p if isinstance(p, dict) else P(p) for p in paras] or [P()]
    return {"r": r, "c": c, "rs": rs, "cs": cs, "p": items}


def T(*cells: dict) -> dict:
    return {"c": list(cells)}


def form(**over: Any) -> dict:
    """가짜 양식 짜임 — 값은 over 로 넣는다(없으면 인쇄된 안내 글·빈칸)."""
    v = {
        "field": "□경영  □기술",
        "name": "",
        "period": ".  .  . ~ .  .  . (  개월) 지어낸 기간 안내",
        "amount": "",
        "how": "□자체  □용역",
        "detail": ["(가) 지어낸 안내 하나", "(나) 지어낸 안내 둘"],
        "body": [""],
        "gain": ["  ○ "],
        "type": "  ○ 유형(체크) : 기초(    ), 응용(    )",
        "uses": ["가. 계획 반영(       )", "나. 제도 개정(       )"],
        "plan": ["활용 계획 : 지어낸 계획 안내"],
        "spread": [],
        "record": [],
        "items": [["지어낸 예시,", ""]],
        "title": "시험 완료 (중간) 보고서",
    }
    v.update(over)
    info = T(
        C(0, 0, "분 야"),
        C(0, 1, v["field"]),
        C(1, 0, "과제명"),
        C(1, 1, v["name"]),
        C(2, 0, "기 간"),
        C(2, 1, v["period"]),
        C(3, 0, "수행방법", "(지어낸 덧말)", rs=2),
        C(3, 1, v["how"]),
        C(4, 1, *v["detail"]),
        C(5, 0, "합계"),
        C(5, 1, "지어낸 다른 칸"),
        C(6, 0, v["amount"]),
        C(6, 1, ""),
    )
    body = T(C(0, 0, "  1. 배경"), C(0, 1, ""), C(1, 0, *v["body"], cs=2))
    checklist = T(C(0, 0, *v["uses"]), C(1, 0, *v["plan"]))
    use = T(
        C(0, 0, "지어낸 활용 머리", cs=2),
        C(1, 0, " (1) 성과", *v["gain"], cs=2),
        C(
            2,
            0,
            v["type"],
            P("     ○ 확산 방안", checklist),
            *v["spread"],
            "",
            " (2) 실적 지어낸 꼬리말",
            *v["record"],
            "",
            cs=2,
        ),
    )
    items = T(
        C(0, 0, "지어낸 표 이름", cs=2),
        C(1, 0, "구분"),
        C(1, 1, "등록번호"),
        *[C(2 + n, c, text) for n, row in enumerate(v["items"]) for c, text in enumerate(row)],
    )
    sign = T(C(0, 0, "서명"), C(0, 1, "지어낸 서명"))
    return {
        "paras": [
            P("[시험 별지 서식]"),
            P(v["title"]),
            P("", info),
            P("", body),
            P("", use),
            P("", items),
            P("", sign),
        ]
    }


BASE = R.raw_read(SPEC, R.layout_from(form()))


def read(raw: dict, *, baseline: Any = BASE):
    return R.finish(SPEC, R.raw_read(SPEC, R.layout_from(raw), baseline), baseline)


FILLED = form(
    field="□경영  ■기술",
    name="지어낸 배수로 판독 연구",
    period="2027. 1. 1. ~ 2027. 12. 31. (12개월)",
    amount="120,000",
    how="■자체  □용역",
    detail=["자문 한 건을 받았다."],
    body=["배수로가 막히면 노반이 젖는다.", "점검은 사람이 걸어서 한다."],
    gain=["  ○ 점검 인력을 줄인다.", "  ○ 판독 규칙을 얻었다."],
    type="  ○ 유형(체크) : 기초(    ), 응용( ○ )",
    uses=["가. 계획 반영( ○ )", "나. 제도 개정(       )"],
    plan=["활용 계획 : 지어낸 계획 안내", "2028년 시험 구간을 넓힌다."],
    spread=["사내 발표회에서 알린다."],
    record=["시설 점검 계획에 넣는다."],
    items=[["출원", "제10-0000000호"], ["", "제10-1111111호"]],
)


# ── 칸 채움 ────────────────────────────────────────────────
def test_every_registered_cell_is_read_back():
    got = read(FILLED)
    assert got.recognized and got.layout == "form"
    assert got.values == {
        "field": ["tech"],
        "name": "지어낸 배수로 판독 연구",
        "period": "2027. 1. 1. ~ 2027. 12. 31. (12개월)",
        "amount": "120,000",
        "how": ["self"],
        "detail": ["자문 한 건을 받았다."],
        "body": ["배수로가 막히면 노반이 젖는다.", "점검은 사람이 걸어서 한다."],
        "gain": ["점검 인력을 줄인다.", "판독 규칙을 얻었다."],
        "type": ["applied"],
        "uses": ["plan"],
        "plan": ["2028년 시험 구간을 넓힌다."],
        "spread": ["사내 발표회에서 알린다."],
        "record": ["시설 점검 계획에 넣는다."],
        "items": [
            {"kind": "출원", "number": "제10-0000000호"},
            {"number": "제10-1111111호"},
        ],
        "sign": "",
    }
    assert got.read == [k for k in SPEC.keys() if k != "sign"]
    assert got.not_found == [] and got.unclear == {} and got.too_long == []
    assert got.caution == {} and got.guides_unfiltered is False
    assert got.title == ""  # 연구과제명 key(project_title)가 없는 서식


def test_blank_form_reads_as_nothing_once_the_printed_text_is_known():
    got = read(form())
    assert got.recognized and got.read == [] and got.unclear == {}
    assert all(not v for v in got.values.values())


def test_without_a_baseline_printed_guides_are_not_told_apart():
    """서버에 양식 원본이 없으면 안내 글을 거르지 못한다 — 그대로 값이 된다(지어내지는 않는다)."""
    got = read(form(), baseline=None)
    assert got.values["detail"] == ["(가) 지어낸 안내 하나", "(나) 지어낸 안내 둘"]
    assert got.values["name"] == "" and got.values["body"] == []
    # 거르지 못했다는 것을 결과에 남기고 화면에 한 줄로 알린다
    assert got.guides_unfiltered is True
    assert R.upload_view(SPEC, R.summary(got))["guide_notice"] == R.GUIDE_NOTICE
    assert R.upload_view(SPEC, R.summary(read(form())))["guide_notice"] is None
    # 정리본에는 인쇄된 안내 글이 없다 — 바탕이 없어도 알리지 않는다
    assert read(outline(OUTLINE_VALUES), baseline=None).guides_unfiltered is False


def test_signature_cells_are_never_read():
    got = read(FILLED)
    assert got.values["sign"] == "" and "sign" not in got.read
    assert "sign" not in got.not_found  # 비워 두는 칸은 '못 읽음'도 아니다
    assert "지어낸 서명" not in repr(got.values)


# ── 머리글 맞추기 ──────────────────────────────────────────
def test_a_label_word_inside_a_value_does_not_steal_the_cell():
    """과제명 값에 '합계'·'기간' 낱말이 있어도 금액·기간 칸은 제 머리글 칸으로 찾는다."""
    got = read(form(name="기간별 합계 산정 연구", amount="9,000"))
    assert got.values["name"] == "기간별 합계 산정 연구"
    assert got.values["amount"] == "9,000"
    assert got.values["period"] == ""  # 빈 양식의 기간 칸 — 안내 글만


def test_spaced_labels_and_dot_variants_match():
    assert R.squeeze("분 야") == R.squeeze("분야")
    assert R.squeeze("제ㆍ개정") == R.squeeze("제·개정")
    line = R._Line(" 분  야 : 값")
    assert line.flat == "분야:값" and line.span("분야") == (1, 5) and line.span("없음") is None
    assert R._tier("  ○ 확산 방안", R.squeeze("확산 방안")) == 3
    assert R._tier(" (2) 실적 지어낸 꼬리말", R.squeeze("(2) 실적")) == 2
    assert R._tier("지난 해 실적 (2) 실적 비교", R.squeeze("(2) 실적")) == 1
    assert R._tier("다른 글", R.squeeze("(2) 실적")) == 0


def test_a_value_line_equal_to_a_later_label_is_resolved_by_form_order():
    """앞 칸의 값에 뒤 머리글과 같은 줄이 있어도, 차례가 맞는 쪽(앞에서 찾은 머리글 뒤)을 잡는다."""
    raw = form(
        body=["확산 방안", "이 줄은 배경 칸의 글이다."],
        spread=["진짜 확산 방안 글."],
    )
    got = read(raw)
    assert got.values["body"] == ["확산 방안", "이 줄은 배경 칸의 글이다."]
    assert got.values["spread"] == ["진짜 확산 방안 글."]
    assert got.caution == {}  # 빈 양식에 인쇄된 머리글 단락과 똑같은 쪽이 머리글이다
    # 빈 양식을 모르면 후보가 둘이다 — 차례로 고르고, 값은 둔 채 '확인할 칸'으로 알린다
    blind = read(raw, baseline=None)
    assert blind.values["spread"] == ["진짜 확산 방안 글."]
    assert blind.caution == {"spread": R.CAUTION_LABEL_LIKE}


def test_text_after_a_paragraph_label_stops_at_the_next_label():
    got = read(form(spread=["첫 줄.", "둘째 줄."], record=["실적 글."]))
    assert got.values["spread"] == ["첫 줄.", "둘째 줄."]
    assert got.values["record"] == ["실적 글."]


def test_inline_value_after_a_colon_label_is_read_and_label_tails_are_not():
    got = read(form(plan=["활용 계획 : 2028년 현장에 쓴다."]))
    assert got.values["plan"] == ["2028년 현장에 쓴다."]
    # '없음'·'0' 은 값이다(다른 칸과 같게) — 인쇄된 안내 글만 버린다
    assert read(form(plan=["활용 계획 : 없음"])).values["plan"] == ["없음"]
    assert read(form(plan=["활용 계획 :   0 "])).values["plan"] == ["0"]
    assert (
        read(form(plan=["활용 계획 : 구체적으로 작성(필요시 별지 추가)"]), baseline=None).values[
            "plan"
        ]
        == []
    )
    # "(2) 실적 지어낸 꼬리말" 의 꼬리말은 머리글의 일부다 — 값이 아니다
    assert got.values["record"] == []
    assert read(form(), baseline=None).values["record"] == []


# ── 못 읽음 ────────────────────────────────────────────────
def test_missing_cells_are_reported_not_guessed():
    raw = {"paras": [p for i, p in enumerate(FILLED["paras"]) if i != 5]}  # 권리 표를 지운 파일
    got = read(raw)
    assert got.not_found == ["items"] and got.values["items"] == []
    assert got.recognized


@pytest.mark.parametrize(
    ("cell", "want", "code"),
    [
        ("■경영  □기술", ["biz"], None),
        ("☑ 경영   ☐ 기술", ["biz"], None),
        ("□경영  □기술", [], None),
        ("■경영  ■기술", [], "multiple_marks"),
        ("경영  기술", [], "no_mark"),
        ("기술", ["tech"], None),
        ("지어낸 다른 글", [], "no_mark"),
    ],
)
def test_box_marks(cell, want, code):
    got = read(form(field=cell))
    assert got.values["field"] == want
    assert got.unclear.get("field") == code
    assert ("field" in got.read) == bool(want)


@pytest.mark.parametrize(
    ("line", "want", "code", "check"),
    [
        ("유형(체크) : 기초( ○ ), 응용(    )", ["basic"], None, None),
        ("유형(체크) : 기초(V), 응용()", ["basic"], None, None),
        ("유형(체크) : 기초( O ), 응용( X )", ["basic"], None, "text_in_mark"),  # X 는 '아님'
        ("유형(체크) : 기초( X ), 응용( X )", [], "text_in_mark", None),
        ("유형(체크) : 기초(    ), 응용(    )", [], None, None),
        ("유형(체크) : 기초( ○ ), 응용( ○ )", [], "multiple_marks", None),
        # 괄호 안에 글만 있으면 그 선택지만 표시 안 됨 — 분명한 표시가 하나면 그것 + 확인할 칸
        ("유형(체크) : 기초(해당), 응용(    )", [], "text_in_mark", None),
        ("유형(체크) : 기초(overview), 응용( ○ )", ["applied"], None, "text_in_mark"),
        # 기호 표시는 글과 함께 있어도 표시다
        ("유형(체크) : 기초(○ 해당), 응용(    )", ["basic"], None, None),
        ("유형(체크) : 기초(○ 해당), 응용( ✓ )", [], "multiple_marks", None),
    ],
)
def test_paren_marks(line, want, code, check):
    got = read(form(type=line))
    assert got.values["type"] == want and got.unclear.get("type") == code
    assert got.caution.get("type") == check


@pytest.mark.parametrize(
    ("lines", "want", "code", "check"),
    [
        (["가. 계획 반영( ○ )", "나. 제도 개정( 내규 )"], ["plan"], None, "text_in_mark"),
        (["가. 계획 반영( ○ )", "나. 제도 개정( X )"], ["plan"], None, "text_in_mark"),
        (["가. 계획 반영( O )", "나. 제도 개정( ○ 내규 )"], ["plan", "rule"], None, None),
        (["가. 계획 반영(   )", "나. 제도 개정( 내규 )"], [], "text_in_mark", None),
        (["가. 계획 반영( X )", "나. 제도 개정( X )"], [], "text_in_mark", None),
        (["가. 계획 반영( ○ )", "나. 제도 개정(   )"], ["plan"], None, None),
    ],
)
def test_text_inside_a_mark_only_unticks_that_option(lines, want, code, check):
    """여러 개 고르는 칸 — 괄호 안에 글만 있는 선택지만 표시 안 됨, 다른 표시는 그대로 값이다."""
    got = read(form(uses=lines))
    assert got.values["uses"] == want and got.unclear.get("uses") == code
    assert got.caution.get("uses") == check
    view = R.upload_view(SPEC, R.summary(got))
    if check:
        assert view["check"] == [
            {
                "key": "uses",
                "title": "해당사항",
                "reason": "괄호 안에 표시가 아닌 글이 있는 선택지는 표시하지 않았습니다",
            }
        ]


def test_multiple_choice_without_an_anchor_is_found_anywhere():
    got = read(form(uses=["가. 계획 반영( ○ )", "나. 제도 개정( v )"]))
    assert got.values["uses"] == ["plan", "rule"]
    gone = read(form(uses=["지어낸 다른 줄"]))
    assert "uses" in gone.not_found and gone.values["uses"] == []


def test_a_field_over_the_limit_is_emptied_not_cut():
    limit = phase_rules.MAX_FIELD_CHARS
    ok = read(form(body=["가" * limit]))
    assert ok.values["body"] == ["가" * limit] and ok.too_long == []
    over = read(form(body=["가" * limit, "나"]))
    assert over.values["body"] == [] and over.too_long == ["body"]
    assert "body" not in over.read and "body" not in over.not_found
    phase_rules.check_field_lengths(over.values)  # 저장 규칙(공용 경로)을 지나는 값이다


# ── 안내 글 ────────────────────────────────────────────────
def test_printed_lines_are_dropped_and_typed_lines_kept():
    got = read(form(detail=["(가) 지어낸 안내 하나", "용역 한 건을 맡겼다."]))
    assert got.values["detail"] == ["용역 한 건을 맡겼다."]


def test_guide_words_left_at_the_end_of_a_one_line_cell_are_cut():
    typed = "2027. 1. 1. ~ 2027. 6. 30. ( 6 개월) 지어낸 기간 안내"
    assert read(form(period=typed)).values["period"] == "2027. 1. 1. ~ 2027. 6. 30. ( 6 개월)"
    assert R._guide_tail("12 개월) 하나") == ""  # 한 낱말은 안내 글로 보지 않는다


def test_printed_sample_cells_in_a_table_row_are_blank():
    got = read(form(items=[["지어낸 예시,", "제10-2222222호"]]))
    assert got.values["items"] == [{"number": "제10-2222222호"}]
    assert read(form(items=[["지어낸 예시,", ""], ["", ""]])).values["items"] == []


def test_zero_and_none_are_values_not_blanks():
    got = read(form(amount="0", spread=["없음"]))
    assert got.values["amount"] == "0" and got.values["spread"] == ["없음"]
    assert R.is_blank("  ○ ") and R.is_blank(".  .  . ~ .  .  . (  )") and not R.is_blank("0")


# ── 다른 서식·빈 파일 ──────────────────────────────────────
def test_other_documents_are_not_recognized():
    proposal = {
        "paras": [
            P("연구과제 제안서"),
            P("가. 과제명 : 지어낸 과제"),
            P("1. 배경"),  # 칸이 아니라 본문 단락
            P("- 지어낸 문장."),
            P("", T(C(0, 0, "제안부서"), C(0, 1, "시험연구처"))),
        ]
    }
    got = read(proposal)
    assert not got.recognized and got.read == []
    assert not read({"paras": []}).recognized
    assert not R.finish(SPEC, R.raw_read(SPEC, R.layout_from("쓰레기"))).recognized


def test_layout_from_drops_malformed_pieces_and_caps_depth():
    raw = {"paras": [P("ok"), "x", {"t": 3}, {"t": "표", "b": ["x", {"c": [{"r": -1, "p": 1}]}]}]}
    lay = R.layout_from(raw)
    assert [p.text for p in lay.paras] == ["ok", "", "표"]
    assert lay.paras[2].tables[0].cells[0].row == 0
    deep: dict = P("끝")
    for _ in range(30):
        deep = P("", T(C(0, 0, deep)))
    lay = R.layout_from({"paras": [deep]})
    depth, para = 0, lay.paras[0]
    while para.tables and para.tables[0].cells:
        depth, para = depth + 1, para.tables[0].cells[0].paras[0]
    assert depth <= R.MAX_DEPTH + 1
    assert R.raw_read(SPEC, lay).found == frozenset()
    assert R.layout_from({"paras": [P("a\x00b\x07c")]}).paras[0].text == "abc"


# ── 앱의 항목 정리본 ───────────────────────────────────────
def outline(values: dict[str, str], *, notice: bool = True, rows: list | None = None) -> dict:
    plain = [s for s in SPEC.sections if s.kind != "table"]
    pairs = [
        cell
        for n, s in enumerate(plain, 1)
        for cell in (C(n, 0, s.title), C(n, 1, values.get(s.key, "")))
    ]
    data = [C(1 + n, c, t) for n, row in enumerate(rows or [["", ""]]) for c, t in enumerate(row)]
    return {
        "paras": [
            *([P("양식 원본 없음 — 항목 정리본")] if notice else []),
            P("시험 별지 제1호서식 시험 완료 (중간) 보고서"),
            P("", T(C(0, 0, "지어낸 묶음", cs=2), *pairs)),
            P("권리"),
            P("", T(C(0, 0, "구분"), C(0, 1, "등록번호"), *data)),
        ]
    }


OUTLINE_VALUES = {
    "field": "□ 경영   ■ 기술",
    "name": "지어낸 과제",
    "period": "2027. 1. ~ 2027. 12.",
    "body": "배경 하나.\n배경 둘.",
    "gain": "○ 성과 하나.\n○ 성과 둘.",
    "type": "■ 기초   □ 응용",
    "uses": "■ 가. 계획 반영   ■ 나. 제도 개정",
    "sign": "지어낸 서명",
}


@pytest.mark.parametrize("notice", [True, False])
def test_outline_layout_is_read_by_item_names(notice):
    got = read(outline(OUTLINE_VALUES, notice=notice, rows=[["등록", "제10-3333333호"]]))
    assert got.layout == "outline" and got.recognized
    assert got.values["field"] == ["tech"] and got.values["name"] == "지어낸 과제"
    assert got.values["body"] == ["배경 하나.", "배경 둘."]
    assert got.values["gain"] == ["성과 하나.", "성과 둘."]
    assert got.values["type"] == ["basic"] and got.values["uses"] == ["plan", "rule"]
    assert got.values["items"] == [{"kind": "등록", "number": "제10-3333333호"}]
    assert got.values["sign"] == "" and got.values["amount"] == ""
    assert got.not_found == []


def test_signature_text_is_not_even_carried_out_of_the_layout():
    """비워 두는 칸은 값 맞추기에서 지워지기 전에, 짜임을 읽는 단계에서부터 옮기지 않는다."""
    raw = R.raw_read(SPEC, R.layout_from(outline(OUTLINE_VALUES)))
    assert "sign" not in raw.found and "지어낸 서명" not in repr(raw)
    raw = R.raw_read(SPEC, R.layout_from(FILLED))
    assert "sign" not in raw.found and "지어낸 서명" not in repr(raw)


def test_empty_outline_is_recognized_but_reads_nothing():
    got = read(outline({}))
    assert got.recognized and got.read == []


def test_the_real_form_is_not_mistaken_for_an_outline():
    assert R.raw_read(SPEC, R.layout_from(FILLED)).layout == "form"


# ── 중간·완료 표시 ─────────────────────────────────────────
@pytest.mark.parametrize(
    ("line", "want"),
    [
        ("시험 완료 (중간) 보고서", None),
        ("연구완료 (중간) 보고서", None),
        ("연구완료 보고서", "final"),
        ("연구 중간 보고서", "interim"),
        ("중간보고서", "interim"),
        ("세칙 별지 제6호서식 연구완료 (중간) 보고서", None),
        ("세칙 별지 제6호서식 연구완료 보고서", "final"),
        ("지어낸 과제 완료 보고서 초안", None),
        ("", None),
    ],
)
def test_file_phase_only_when_the_form_name_line_says_one(line, want):
    assert R.file_phase(line) == want


def test_phase_notice_only_on_a_clear_mismatch():
    got = read(form(title="연구완료 보고서", name="지어낸 과제"))
    assert got.file_phase == "final"
    assert R.phase_notice("final", got.file_phase) is None
    note = R.phase_notice("interim", got.file_phase)
    assert note is not None and "완료 보고서로 표시" in note and "중간 보고서로 두었습니다" in note
    assert R.phase_notice("interim", None) is None


# ── 결과 알림 ──────────────────────────────────────────────
def test_summary_keeps_keys_only_and_the_view_uses_item_names():
    got = read(
        form(
            field="■경영  ■기술",
            name="지어낸 과제",
            body=["가" * (phase_rules.MAX_FIELD_CHARS + 1)],
            uses=["지어낸 다른 줄"],
        )
    )
    found = R.summary(got)
    assert "지어낸 과제" not in repr(found)  # 글은 싣지 않는다
    assert found["file"] == R.ORIGINAL_FILE and found["read"] == ["name"]
    view = R.upload_view(SPEC, found, "interim")
    assert view["counts"] == {"read": 1, "not_read": 2, "too_long": 1, "check": 0}
    assert view["check"] == [] and view["guide_notice"] is None
    assert view["read"] == [{"key": "name", "title": "과제명"}]
    assert [(i["key"], i["reason"]) for i in view["not_read"]] == [
        ("field", "표시가 둘 이상이라 비웠습니다"),
        ("uses", "칸을 찾지 못했습니다"),
    ]
    assert view["too_long"][0]["title"] == "1. 배경" and "5,000자" in view["too_long"][0]["reason"]
    # 저장된 요약이 깨져 있어도 모양은 그대로
    broken = R.upload_view(SPEC, {"read": "x", "unclear": ["a"], "not_found": ["없는 키", 3]})
    assert broken["counts"] == {"read": 0, "not_read": 0, "too_long": 0, "check": 0}


# ── 검토 반영: 시간·줄 길이 ────────────────────────────────
def test_marks_are_found_in_linear_time_however_often_the_label_repeats():
    """선택지 글자가 표시 없이 4만 번 되풀이되는 줄 — 줄을 한 번만 훑는다(2초 안, 실제로는
    수십 ms)."""
    import time

    text = "응용 " * 40_000
    began = time.perf_counter()
    assert R._option_state(R._Line(text), R.squeeze("응용")) == "unknown"
    assert R._option_state(R._Line(text + "응용( ○ )"), R.squeeze("응용")) == "on"
    assert time.perf_counter() - began < 2.0


def test_a_whole_file_of_repeated_labels_is_read_quickly_and_long_lines_are_skipped():
    import time

    began = time.perf_counter()
    got = read(form(field="경영 " * 40_000, uses=["가. 계획 반영 " * 20_000]))
    assert time.perf_counter() - began < 2.0
    # 2,000자 넘는 줄에서는 표시를 찾지 않는다 — 그 칸만 비우고 알린다
    assert got.values["field"] == [] and got.unclear["field"] == R.UNCLEAR_LONG_LINE
    assert got.unclear["uses"] == R.UNCLEAR_LONG_LINE
    edge = "□경영 " + "가" * (R.MAX_MARK_LINE - 8) + " ■기술"
    assert len(edge) == R.MAX_MARK_LINE and read(form(field=edge)).values["field"] == ["tech"]
    assert read(form(field=edge + " ")).unclear["field"] == R.UNCLEAR_LONG_LINE
    view = R.upload_view(SPEC, R.summary(got))
    assert ("분야", "줄이 너무 길어 표시를 읽지 못해 비웠습니다") in {
        (i["title"], i["reason"]) for i in view["not_read"]
    }


# ── 검토 반영: 주소로 찾는 칸 ──────────────────────────────
def info_rows(raw: dict, *, insert: int | None = None, delete: int | None = None) -> dict:
    """일반정보 표에 행 하나를 끼우거나 지운 파일 (한/글에서 표를 고친 것처럼)."""
    cells = raw["paras"][2]["b"][0]["c"]
    out = []
    for cell in cells:
        if delete is not None:
            if cell["r"] == delete:
                continue
            out.append({**cell, "r": cell["r"] - (cell["r"] > delete)})
        else:
            out.append({**cell, "r": cell["r"] + (cell["r"] >= insert)})
    if insert is not None:
        out += [C(insert, 0, "지어낸 끼운 칸"), C(insert, 1, "지어낸 끼운 값")]
    paras = list(raw["paras"])
    paras[2] = P("", T(*out))
    return {"paras": paras}


@pytest.mark.parametrize("change", [{"insert": 1}, {"insert": 3}, {"delete": 1}, {"delete": 2}])
def test_address_cell_follows_its_label_when_rows_move(change):
    """표에 행이 끼거나 빠져도 주소 칸(수행 내역)은 머리글 칸 기준 상대 위치로 읽는다."""
    got = read(info_rows(FILLED, **change))
    assert got.values["detail"] == ["자문 한 건을 받았다."]
    assert got.values["how"] == ["self"] and "지어낸 끼운 값" not in repr(got.values)
    assert got.unclear == {} and "detail" not in got.not_found


def test_address_cell_without_a_baseline_is_not_guessed():
    """빈 양식을 모르면 절대 주소뿐이다 — 그 자리가 다른 항목의 값 칸·머리글 칸이면 못 찾음으로."""
    moved = read(info_rows(FILLED, insert=1), baseline=None)
    assert "detail" in moved.not_found and moved.values["detail"] == []
    assert moved.values["how"] == ["self"]  # 그 칸의 주인은 그대로 읽힌다
    onto_label = read(info_rows(info_rows(FILLED, insert=0), insert=0), baseline=None)
    assert "detail" in onto_label.not_found  # 주소가 '합계' 머리글 칸을 가리킨다
    gone = read(info_rows(info_rows(FILLED, delete=6), delete=5), baseline=None)
    assert "detail" not in gone.not_found  # 뒤쪽 행이 빠진 것은 주소에 영향이 없다
    short = read(
        info_rows(info_rows(info_rows(FILLED, delete=6), delete=5), delete=1), baseline=None
    )
    assert "detail" in short.not_found  # 표에 그 주소가 없다
    same = read(FILLED, baseline=None)
    assert same.values["detail"] == ["자문 한 건을 받았다."]


def test_address_cell_is_not_read_when_the_label_cell_was_reshaped():
    raw = info_rows(FILLED, insert=1)
    cells = raw["paras"][2]["b"][0]["c"]
    for cell in cells:  # 머리글 칸의 병합이 달라졌다 (두 행 → 세 행)
        if cell["p"][0]["t"] == "수행방법":
            cell["rs"] = 3
    got = read(raw)
    assert "detail" in got.not_found and got.values["detail"] == []


def test_value_place_holding_another_label_is_not_a_value():
    """머리글 칸의 아래·오른쪽에 다른 항목의 머리글이 있으면 그 칸은 값이 아니다."""
    raw = form(amount="과제명")  # '합계' 아래 칸의 글이 다른 항목의 머리글과 같다
    got = read(raw)
    assert "amount" in got.not_found and got.values["amount"] == ""
    assert read(form(amount="과제명 관련 금액")).values["amount"] == "과제명 관련 금액"


# ── 검토 반영: 머리글을 고쳐 쓴 파일 ───────────────────────
def test_missing_next_label_marks_the_previous_cell_for_checking():
    """'(2) 실적' 머리글을 고쳐 쓰면 앞 항목(확산 방안)이 그 글까지 읽는다 — 값은 두고 알린다."""
    raw = form(spread=["확산 글."], record=["실적 글."])
    cell = raw["paras"][4]["b"][0]["c"][2]
    for para in cell["p"]:
        if para["t"].startswith(" (2) 실적"):
            para["t"] = " 둘째. 지어낸 다른 머리글"
    got = read(raw)
    assert "record" in got.not_found
    assert got.values["spread"] == ["확산 글.", "둘째. 지어낸 다른 머리글", "실적 글."]
    assert got.caution == {"spread": R.CAUTION_MIXED}
    view = R.upload_view(SPEC, R.summary(got))
    assert view["check"] == [
        {
            "key": "spread",
            "title": "확산 방안",
            "reason": "다음 항목의 머리글을 찾지 못해 글이 섞였을 수 있습니다",
        }
    ]
    assert view["counts"]["check"] == 1 and "spread" in [i["key"] for i in view["read"]]


def test_missing_label_in_another_cell_does_not_mark_the_previous_item():
    """빈 양식에서 서로 다른 칸에 있는 머리글이면 글이 섞이지 않는다 — 알리지 않는다."""
    raw = form(gain=["  ○ 성과 글."], plan=["다른 머리글", "계획 글."])
    got = read(raw)
    assert "plan" in got.not_found and got.values["gain"] == ["성과 글."]
    assert got.caution == {}
    # 빈 양식을 모르면 같은 칸인지 알 수 없다 — 그때는 알린다
    assert read(raw, baseline=None).caution == {"gain": R.CAUTION_MIXED}


def test_a_value_line_starting_like_a_label_is_kept_and_marked():
    """값 줄이 다른 머리글 글자로 시작해도 버리지 않는다 — 머리글로 잡힌 줄에서만 끊고, 알린다."""
    raw = form(spread=["첫 줄.", "(2) 실적이 아니라 확산 이야기."], record=["실적 글."])
    got = read(raw)
    # 머리글 후보가 둘(값 줄과 진짜 머리글) — 빈 양식에 인쇄된 글과 똑같은 단락이 머리글이다
    assert got.values["spread"] == ["첫 줄.", "(2) 실적이 아니라 확산 이야기."]
    assert got.values["record"] == ["실적 글."]
    assert got.caution == {"spread": R.CAUTION_LABEL_LIKE}
    # 빈 양식을 모르면 차례가 앞선 쪽을 머리글로 잡는다 — 그 칸을 알린다(값을 지우지 않는다)
    blind = read(raw, baseline=None)
    assert (
        blind.caution.get("record") == R.CAUTION_LABEL_LIKE and "실적 글." in blind.values["record"]
    )
    kept = read(form(record=["실적 글.", "확산 방안은 따로 적었다."]))
    assert kept.values["record"] == ["실적 글.", "확산 방안은 따로 적었다."]
    assert kept.caution == {"record": R.CAUTION_LABEL_LIKE}


# ── 검토 반영: 칸 위치 없는 선택 항목 ──────────────────────
def test_choice_without_an_anchor_looks_only_where_its_options_gather():
    """본문의 다른 칸에 선택지와 같은 글이 표시와 함께 있어도 읽지 않는다."""
    raw = form(
        body=["가. 계획 반영( ○ ) 라고 적어 둔 배경 글."],
        uses=["가. 계획 반영(   )", "나. 제도 개정( ○ )"],
    )
    got = read(raw)
    assert got.values["uses"] == ["rule"]
    assert R.UNCLEAR_LABELS[R.UNCLEAR_TEXT_IN_MARK] == "괄호 안에 표시가 아닌 글이 있어 비웠습니다"


# ── 검토 반영: 줄 나눔 ─────────────────────────────────────
def test_soft_line_breaks_stay_inside_one_paragraph_in_the_form():
    got = read(form(body=["첫 문단 앞줄\n첫 문단 뒷줄", "둘째 문단"], name="지어낸\n과제"))
    assert got.values["body"] == ["첫 문단 앞줄 첫 문단 뒷줄", "둘째 문단"]
    assert got.values["name"] == "지어낸 과제"


# ── 검토 반영: 개수 상한·자식 ↔ 부모 ───────────────────────
def test_layout_from_stops_at_the_node_cap(monkeypatch):
    monkeypatch.setattr(R, "MAX_NODES", 5)
    lay = R.layout_from({"paras": [P(f"줄 {n}") for n in range(50)]})
    assert len(lay.paras) == 5
    monkeypatch.setattr(R, "MAX_NODES", 4)
    lay = R.layout_from({"paras": [P("", T(*[C(n, 0, "칸") for n in range(50)]))]})
    assert len(lay.paras) == 1 and len(lay.paras[0].tables[0].cells) <= 3


def test_raw_read_survives_the_trip_to_the_child_and_back():
    assert R.raw_load(R.raw_dump(BASE)) == BASE
    assert R.raw_load("x") is None and R.raw_load({"layout": "다른 것"}) is None
    odd = R.raw_load({"layout": "form", "texts": {"a": ["x", 3]}, "anchors": {"k": [1, "2", 3, 4]}})
    assert odd is not None and odd.texts == {"a": ["x"]} and odd.anchors == {}


def test_parent_rechecks_what_the_child_returned():
    """자식의 출력은 그대로 믿지 않는다 — 값 모양·5,000자·항목 key·사유 코드를 부모가 다시 본다."""
    good = read(FILLED)
    assert R.checked(SPEC, good.model_dump(mode="json")) == good
    forged = {
        "values": {
            "name": "지어낸 과제",
            "body": ["가" * (phase_rules.MAX_FIELD_CHARS + 1)],
            "field": ["biz", "tech"],  # 하나만 고르는 칸
            "sign": "지어낸 서명",
            "없는 칸": "x",
            "items": [{"모르는 열": "x"}],
        },
        "read": ["sign", "없는 칸"],
        "not_found": ["plan", "없는 칸", 3],
        "unclear": {"type": "모르는 코드", "uses": "no_mark"},
        "caution": {"name": R.CAUTION_MIXED, "plan": R.CAUTION_MIXED, "amount": "모르는 코드"},
        "too_long": ["없는 칸"],
        "layout": "다른 것",
        "recognized": "yes",
        "file_phase": "둘 다",
    }
    got = R.checked(SPEC, forged)
    assert got.values["name"] == "지어낸 과제" and got.read == ["name"]
    assert got.values["sign"] == "" and got.values["body"] == [] and got.too_long == ["body"]
    assert got.values["field"] == [] and got.unclear["field"] == "multiple_marks"
    assert got.unclear["items"] == "bad_value" and got.unclear["uses"] == "no_mark"
    assert "type" not in got.unclear and got.not_found == ["plan"]
    assert got.caution == {"name": R.CAUTION_MIXED}  # 값이 남은 칸의 아는 코드만
    assert got.layout == "form" and got.recognized is False and got.file_phase is None
    assert R.checked(SPEC, "쓰레기").read == [] and not R.checked(SPEC, None).recognized


# ── 재검토 반영 ────────────────────────────────────────────
def test_a_label_line_padded_with_a_hundred_thousand_spaces_is_read_at_once():
    """'머리글 : 가' + 공백 10만 개 + '나' — 안내 글 거르기 전에 공백을 하나로 줄인다(1초 안)."""
    import time

    began = time.perf_counter()
    got = read(form(plan=["활용 계획 : 가" + " " * 100_000 + "나"]))
    assert time.perf_counter() - began < 1.0
    assert got.values["plan"] == ["가 나"]


def test_edited_cells_drop_out_of_the_cells_to_check():
    """확인할 칸은 올린 값의 지문과 함께 남긴다 — 그 칸을 고쳐 저장하면 알림을 거둔다."""
    raw = form(spread=["확산 글."], record=["실적 글."])
    for para in raw["paras"][4]["b"][0]["c"][2]["p"]:
        if para["t"].startswith(" (2) 실적"):
            para["t"] = " 둘째. 지어낸 다른 머리글"
    got = read(raw)
    found = R.summary(got)
    assert set(found["caution_marks"]) == {"spread"} and "확산 글" not in repr(found)
    same = R.upload_view(SPEC, found, "final", got.values)
    assert [i["key"] for i in same["check"]] == ["spread"] and same["counts"]["check"] == 1
    edited = R.upload_view(SPEC, found, "final", {**got.values, "spread": ["확산 글."]})
    assert edited["check"] == [] and edited["counts"]["check"] == 0
    assert R.upload_view(SPEC, found)["counts"]["check"] == 1  # 값을 모르면 그대로 보인다


def test_parent_recheck_strips_control_characters():
    forged = {
        "values": {
            "name": "지어낸\x00 과제\x1b[31m",
            "body": ["첫\x07 줄"],
            "items": [{"kind": "출\x00원"}],
        },
        "recognized": True,
    }
    got = R.checked(SPEC, forged)
    assert got.values["name"] == "지어낸 과제[31m" and got.values["body"] == ["첫 줄"]
    assert got.values["items"] == [{"kind": "출원"}]
