"""보고서 한글 파일 올리기 시험 도우미 (ADR 0110) — 시험 안에서 만드는 가짜 별지 제6호 양식.

실제 양식 원본·규정 문구는 쓰지 않는다. 칸 이름(머리글·선택지·열 이름)은 서식 등록 정보
(`config/forms/bylaw_annex06.yaml`)에서 **읽어서** 넣고, 안내 글·예시 글·내용은 모두 지어낸 것이다.
가짜 양식은 등록 정보의 칸 위치(anchor)를 모두 갖추고 있어 앱의 서식 렌더러(`FormFillRenderer`
원본 모드)가 그대로 채울 수 있다 — 채운 파일을 다시 읽는 왕복 시험에 쓴다.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from rra.config_loader import forms_config
from rra.domain.models.form import FormSpec
from rra.settings import Settings
from tests.form_helpers import section_xml, with_section

ROOT_CONFIG = Path(__file__).parents[1] / "config"
FORM_ID = "bylaw_annex06"
# 지어낸 안내 글 — 빈 양식에 인쇄된 것처럼 칸 안에 들어 있다(값이 아니다)
GUIDE_PERIOD = "지어낸 기간 안내"
GUIDE_FUND = "지어낸 금액 안내"
GUIDE_DETAIL = ("(가) 지어낸 내역 안내 하나", "(나) 지어낸 내역 안내 둘")
GUIDE_PLAN = "지어낸 계획 안내 글"
GUIDE_SUGGEST = "○ 지어낸 제안 안내 글"
SAMPLE_ROW = ("지어낸 예시,", "지어낸 종류 등")


def report_spec() -> FormSpec:
    return forms_config(Settings(_env_file=None, config_dir=ROOT_CONFIG))[FORM_ID]


def _p(inner: str) -> str:
    return f'<hp:p id="1" paraPrIDRef="3" styleIDRef="0">{inner}</hp:p>'


def _tp(text: str = "") -> str:
    body = f"<hp:t>{escape(text)}</hp:t>" if text else "<hp:t/>"
    return _p(f'<hp:run charPrIDRef="7">{body}</hp:run>')


def _cell(paras: str, row: int, col: int, row_span: int = 1, col_span: int = 1) -> str:
    return (
        '<hp:tc name="" borderFillIDRef="3"><hp:subList id="">'
        f"{paras}</hp:subList>"
        f'<hp:cellAddr colAddr="{col}" rowAddr="{row}"/>'
        f'<hp:cellSpan colSpan="{col_span}" rowSpan="{row_span}"/>'
        f'<hp:cellSz width="{1000 * col_span}" height="{300 * row_span}"/>'
        '<hp:cellMargin left="1" right="1" top="1" bottom="1"/></hp:tc>'
    )


_ids = iter(range(100, 100_000))


def _table(rows: list[list[str]], cols: int) -> str:
    return (
        f'<hp:tbl id="{next(_ids)}" rowCnt="{len(rows)}" colCnt="{cols}">'
        f'<hp:sz width="{1000 * cols}" height="{300 * len(rows)}"/>'
        '<hp:pos treatAsChar="1"/><hp:outMargin left="0" right="0" top="0" bottom="0"/>'
        '<hp:inMargin left="1" right="1" top="1" bottom="1"/>'
        + "".join(f"<hp:tr>{''.join(row)}</hp:tr>" for row in rows)
        + "</hp:tbl>"
    )


def _holder(table: str, text: str = "") -> str:
    """표를 품은 단락 (글이 있으면 표 앞에)."""
    lead = f'<hp:run charPrIDRef="7"><hp:t>{escape(text)}</hp:t></hp:run>' if text else ""
    return _p(f'{lead}<hp:run charPrIDRef="0">{table}</hp:run>')


def _label(spec: FormSpec, key: str) -> str:
    anchor = spec.section(key).anchor
    assert anchor is not None and anchor.label, key
    return anchor.label


def _boxes(spec: FormSpec, key: str) -> str:
    return "  ".join(f"□{o.label}" for o in spec.section(key).options)


def report_form_body(spec: FormSpec) -> str:
    """가짜 양식의 본문 XML — 등록 정보의 모든 칸 위치를 갖춘다."""
    lab = lambda key: _tp(_label(spec, key))  # noqa: E731
    info = _table(
        [
            [
                _cell(lab("field"), 0, 0),
                _cell(_tp(_boxes(spec, "field")), 0, 1),
                _cell(lab("category"), 0, 2),
                _cell(_tp(_boxes(spec, "category")), 0, 3),
            ],
            [_cell(lab("project_title"), 1, 0), _cell(_tp(), 1, 1, col_span=3)],
            [
                _cell(lab("lead"), 2, 0),
                _cell(_tp(), 2, 1),
                _cell(lab("members"), 2, 2),
                _cell(_tp(), 2, 3),
            ],
            [
                _cell(lab("period"), 3, 0),
                _cell(_tp(f".  .  . ~ .  .  . (  개월) {GUIDE_PERIOD}"), 3, 1, col_span=3),
            ],
            [
                _cell(_tp("지어낸 비용 칸") + _tp("(단위 표시)"), 4, 0, row_span=2),
                _cell(lab("fund_government"), 4, 1),
                _cell(lab("fund_korail"), 4, 2),
                _cell(lab("fund_total"), 4, 3),
            ],
            [_cell(_tp(GUIDE_FUND), 5, 1), _cell(_tp(f"- {GUIDE_FUND}"), 5, 2), _cell(_tp(), 5, 3)],
            [
                _cell(lab("conduct_method") + _tp("(지어낸 덧말)"), 6, 0, row_span=2),
                _cell(_tp(_boxes(spec, "conduct_method")), 6, 1, col_span=3),
            ],
            [_cell("".join(_tp(g) for g in GUIDE_DETAIL), 7, 1, col_span=3)],
        ],
        4,
    )

    def box(key: str, guide: str = "") -> str:
        return _holder(
            _table(
                [
                    [_cell(lab(key), 0, 0), _cell(_tp(), 0, 1)],
                    [_cell(_tp(guide), 1, 0, col_span=2)],
                ],
                2,
            )
        )

    outcomes = _holder(
        _table(
            [[_cell(_tp("지어낸 성과 머리"), 0, 0), _cell(_tp(), 0, 1)]]
            + [
                [_cell(lab(key) + _tp("  ○ "), n, 0, col_span=2)]
                for n, key in enumerate(
                    ("outcome_economic", "outcome_technical", "outcome_other"), start=1
                )
            ],
            2,
        )
    )
    task = spec.section("task_type")
    methods = spec.section("utilization_methods")
    checklist = _table(
        [
            [_cell("".join(_tp(f"{o.label}(       )") for o in methods.options), 0, 0)],
            [_cell(_tp(f"{_label(spec, 'utilization_plan')} {GUIDE_PLAN}"), 1, 0)],
        ],
        1,
    )
    use_cell = (
        _tp()
        + _tp("  (가) 지어낸 묶음 머리")
        + _tp(
            f"  ○ {_label(spec, 'task_type')} : "
            + ", ".join(f"{o.label}(    )" for o in task.options)
        )
        + _holder(checklist, f"     ○ {_label(spec, 'dissemination')}")
        + _tp()
        + _tp(f" {_label(spec, 'utilization_record')} 지어낸 꼬리말")
        + _tp() * 2  # 채움용 빈 단락 — 등록 정보의 take 와 같은 수
        + _tp(f" {_label(spec, 'obstacles')} 지어낸 꼬리말")
        + _tp() * 7
    )
    use = _holder(
        _table(
            [
                [_cell(_tp("지어낸 활용 머리"), 0, 0), _cell(_tp(), 0, 1)],
                [_cell(use_cell, 1, 0, col_span=2)],
            ],
            2,
        )
    )

    def grid(key: str, sample: tuple[str, ...] = ()) -> str:
        section = spec.section(key)
        n = len(section.columns)
        data = [_cell(_tp(sample[c]) if c < len(sample) else _tp(), 2, c) for c in range(n)]
        return _holder(
            _table(
                [
                    [_cell(_tp(f"지어낸 표 이름 {key}"), 0, 0, col_span=n)],
                    [_cell(_tp(col.title), 1, c) for c, col in enumerate(section.columns)],
                    data,
                ],
                n,
            )
        )

    other = _holder(_table([[_cell(lab("other_outcomes"), 0, 0)], [_cell(_tp(), 1, 0)]], 1))
    return "".join(
        [
            _tp("[시험 별지 서식]"),
            _tp(spec.name),
            _holder(info),
            *(box(k) for k in ("background", "goal", "main_content", "plan_changes", "results")),
            outcomes,
            use,
            box("suggestions", GUIDE_SUGGEST),
            grid("intellectual_property", SAMPLE_ROW),
            grid("licenses"),
            grid("papers"),
            grid("promotion"),
            grid("prototype"),
            other,
        ]
    )


def report_form(spec: FormSpec | None = None) -> bytes:
    """가짜 빈 양식 HWPX (별지 제6호와 같은 칸 이름, 지어낸 안내 글)."""
    from hwpx.document import HwpxDocument

    spec = spec or report_spec()
    blank = HwpxDocument.new().to_bytes()
    xml = section_xml(blank)
    return with_section(blank, xml.replace("</hs:sec>", report_form_body(spec) + "</hs:sec>"))


def edit_text(data: bytes, old: str, new: str, count: int = 1) -> bytes:
    """한/글에서 글을 고친 것처럼 섹션 XML 의 글자를 바꾼다."""
    xml = section_xml(data)
    assert xml.count(escape(old)) >= count, old
    return with_section(data, xml.replace(escape(old), escape(new), count))


def edit_rows(
    data: bytes, *, rows: int, cols: int, delete: int | None = None, insert: int | None = None
) -> bytes:
    """한/글에서 표의 행을 지우거나 끼운 것처럼 — 행 수·열 수로 고른 표(안에 다른 표가 없는 것)에서
    `delete` 행을 지우거나, `insert` 행 앞에 그 행을 본뜬 빈 행(글은 지어낸 한 줄)을 끼운다.
    행 주소·행 수를 함께 고친다. 병합이 걸친 행에는 쓰지 않는다."""
    xml = section_xml(data)
    head = next(
        m
        for m in re.finditer(r"<hp:tbl\b[^>]*>", xml)
        if f'rowCnt="{rows}"' in m.group(0) and f'colCnt="{cols}"' in m.group(0)
    )
    end = xml.index("</hp:tbl>", head.end())
    body = xml[head.end() : end]
    first = body.index("<hp:tr")
    lead, trs = body[:first], re.findall(r"<hp:tr\b.*?</hp:tr>", body[first:], flags=re.S)
    assert len(trs) == rows, (len(trs), rows)

    def shift(tr: str, by: int) -> str:
        return re.sub(r'rowAddr="(\d+)"', lambda m: f'rowAddr="{int(m.group(1)) + by}"', tr)

    if delete is not None:
        trs = trs[:delete] + [shift(tr, -1) for tr in trs[delete + 1 :]]
    if insert is not None:
        blank = re.sub(r"<hp:t>[^<]*</hp:t>", "<hp:t>지어낸 끼운 행</hp:t>", trs[insert])
        trs = trs[:insert] + [blank] + [shift(tr, 1) for tr in trs[insert:]]
    tag = head.group(0).replace(f'rowCnt="{rows}"', f'rowCnt="{len(trs)}"')
    return with_section(data, xml[: head.start()] + tag + lead + "".join(trs) + xml[end:])


REPORT_VALUES: dict[str, Any] = {
    "field": ["technology"],
    "category": ["regular"],
    "project_title": "지어낸 배수로 막힘 판독 연구",
    "lead": "지어낸 책임자",
    "members": "지어낸 연구원 둘",
    "period": "2027. 1. 1. ~ 2027. 12. 31. (12개월)",
    "fund_government": "",
    "fund_korail": "120,000",
    "fund_total": "120,000",
    "conduct_method": ["self", "advisory"],
    "conduct_detail": ["자문 한 건을 받았다."],
    "background": ["배수로가 막히면 노반이 젖는다.", "점검은 사람이 걸어서 한다."],
    "goal": ["막힘을 영상으로 판독한다."],
    "main_content": ["시험 구간 세 곳의 영상을 모았다.", "판독 규칙을 만들었다."],
    "plan_changes": [],
    "results": ["시험 구간에서 막힘 열두 건을 찾았다."],
    "outcome_economic": ["점검 인력 투입을 줄일 수 있다."],
    "outcome_technical": ["판독 규칙을 얻었다.", "영상 자료를 모았다."],
    "outcome_other": [],
    "task_type": ["applied"],
    "utilization_methods": ["facility_method", "manual"],
    "utilization_plan": ["2028년 시험 구간을 넓힌다."],
    "dissemination": ["사내 발표회에서 알린다."],
    "utilization_record": ["시설 점검 계획에 넣는다."],
    "obstacles": ["없음"],
    "suggestions": [],
    "intellectual_property": [
        {"kind": "출원", "type": "특허", "title": "지어낸 판독 장치", "date": "2027. 6. 1."},
        {"title": "지어낸 둘째 건"},
    ],
    "licenses": [],
    "papers": [{"kind": "국내", "title": "지어낸 논문", "journal": "지어낸 학술지"}],
    "promotion": [],
    "prototype": [],
    "other_outcomes": ["현장 설명회를 한 번 열었다."],
}
