"""HWPX 쪽 배치 어림과 쪽 채우기 (ADR 0079) — 그림 앞까지 쪽에 남는 높이로 그림 크기를 정한다.

한/글이 저장한 원본 양식에는 줄 배치 기록(lineseg)이 있어 어림이 맞는지 견줄 수 있다(원본이 있을
때만). 그 밖의 시험은 손으로 만든 작은 문서와 시험용 양식(proposal_form_like.hwpx)으로 돈다.
"""

import io
import re
import struct
import zipfile
import zlib
from pathlib import Path

import pytest
import yaml

from rra.adapters.rendering import HwpxRenderer, SlotMap
from rra.adapters.rendering import hwpx_layout as layout
from rra.domain.models import Confirmation, Draft, ProposalRequest, Section, Sentence
from rra.domain.models.figure import Figure, FigureFit, parse_spec

ROOT = Path(__file__).parents[2]
FORM_LIKE = ROOT / "tests" / "fixtures" / "hwpx" / "proposal_form_like.hwpx"
ORIGINAL = ROOT / "data" / "templates" / "proposal_form_original.hwpx"
SLOTS = ROOT / "config" / "templates" / "proposal_korail.slots.yaml"
pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")

# 손으로 만든 문서: 쪽 본문 100×1000, 글자 10(줄 높이 160% = 16)
HEADER = (
    '<hh:head xmlns:hh="h" xmlns:hc="c">'
    '<hh:charPr id="0" height="10" textColor="#000000"><hh:ratio hangul="100"/>'
    '<hh:spacing hangul="0"/></hh:charPr>'
    '<hh:charPr id="1" height="10" textColor="#000000"><hh:ratio hangul="90"/>'
    '<hh:spacing hangul="-10"/></hh:charPr>'
    '<hh:paraPr id="0"><hh:breakSetting breakNonLatinWord="BREAK_WORD" keepWithNext="0"/>'
    '<hh:margin><hc:intent value="0"/><hc:left value="0"/><hc:right value="0"/>'
    '<hc:prev value="0"/><hc:next value="0"/></hh:margin>'
    '<hh:lineSpacing type="PERCENT" value="160"/></hh:paraPr>'
    '<hh:paraPr id="1"><hh:breakSetting breakNonLatinWord="KEEP_WORD" keepWithNext="0"/>'
    '<hh:margin><hc:intent value="-20"/><hc:left value="20"/><hc:right value="10"/>'
    '<hc:prev value="4"/><hc:next value="6"/></hh:margin>'
    '<hh:lineSpacing type="PERCENT" value="200"/></hh:paraPr>'
    "</hh:head>"
)
PAGE = (
    '<hp:pagePr landscape="WIDELY" width="140" height="1100" gutterType="LEFT_ONLY">'
    '<hp:margin header="20" footer="30" gutter="0" left="20" right="20" top="20" bottom="30"/>'
    "</hp:pagePr>"
)
MARK = "[[그림:"


def para(text: str, *, style: int = 0, char: int = 0) -> str:
    return (
        f'<hp:p id="0" paraPrIDRef="{style}" styleIDRef="0" pageBreak="0">'
        f'<hp:run charPrIDRef="{char}"><hp:t>{text}</hp:t></hp:run></hp:p>'
    )


def section(*paras: str) -> str:
    return f'<hs:sec xmlns:hs="s" xmlns:hp="p">{PAGE}{"".join(paras)}</hs:sec>'


def lines(n: int) -> str:
    """글자 단위 줄바꿈 단락 — 한 줄에 한글 10자(폭 100)."""
    return para("가" * (10 * n))


def test_page_box_subtracts_margins_header_and_footer():
    assert layout.page_box(section()) == layout.PageBox(text_width=100, body_height=1000)
    assert layout.page_box("<hs:sec/>") is None


def test_styles_read_char_width_and_paragraph_margins():
    styles = layout.Styles(HEADER)
    assert styles.height("0") == 10 and styles.advance("0") == 10
    assert styles.advance("1") == pytest.approx(10 * 0.9 * 0.9)  # 장평 90% × 자간 −10%
    body = styles.para("1")
    assert (body.left, body.right, body.intent, body.prev, body.next) == (20, 10, -20, 4, 6)
    assert body.keep_word and not styles.para("0").keep_word
    assert body.pitch(10) == 20 and body.gap(10) == 10
    assert styles.para("없음").pitch(10) == 16  # 모르는 단락 모양은 160%


def test_wrap_counts_lines_by_character_or_by_word():
    full = [10.0] * 40
    assert layout.wrap("가" * 25, full, 100, 100, keep_word=False) == [0, 10, 20]
    # 어절 단위: "가가가가가가 " 여섯 자 어절은 한 줄(폭 100)에 하나씩만 들어간다
    text = "가가가가가가 가가가가가가 가가가가가가"
    assert layout.wrap(text, [10.0] * len(text), 100, 100, keep_word=True) == [0, 7, 14]
    # 영문·숫자는 반 폭, 첫 줄과 둘째 줄부터의 폭이 다를 수 있다(내어쓰기)
    assert layout.wrap("a" * 30, [10.0] * 30, 100, 100, keep_word=False) == [0, 20]
    assert layout.wrap("가" * 14, [10.0] * 14, 50, 100, keep_word=False) == [0, 5]
    # 굵은 글씨 표식(사용자 영역 문자)은 폭이 없다
    marked = "" + "가" * 10 + ""
    assert layout.wrap(marked, [10.0] * len(marked), 100, 100, keep_word=False) == [0]


def test_blocks_stack_down_the_page_and_break_when_a_line_does_not_fit():
    xml = section(lines(60), lines(5))  # 60줄 × 16 = 960, 남은 40 에 두 줄(글자 높이 10 까지 본다)
    placed, blanks = layout.paginate(xml, HEADER)
    assert [(page, y) for _b, page, y in placed] == [(1, 0), (1, 960)]
    # 둘째 단락: 1쪽에 두 줄(960·976) + 셋째 줄(992 + 10 > 1000)부터 2쪽에 세 줄
    assert blanks == [1000 - 992, 1000 - 48]


def test_paragraph_margins_and_hanging_indent_change_the_line_count():
    # 폭 100 − 왼쪽 20 − 오른쪽 10 = 70. 내어쓰기(−20)라 첫 줄 70, 둘째 줄부터 50
    xml = section(para("가" * 12, style=1))
    (block, _page, _y), *_ = layout.paginate(xml, HEADER)[0]
    assert block.lines == [20, 20] and (block.prev, block.next) == (4, 6)


def test_explicit_page_break_starts_a_new_page():
    broken = lines(1).replace('pageBreak="0"', 'pageBreak="1"')
    placed, blanks = layout.paginate(section(lines(2), broken), HEADER)
    assert [(page, y) for _b, page, y in placed] == [(1, 0), (2, 0)]
    assert blanks == [1000 - 32, 1000 - 16]


def plan(before: int, *, ratio: float = 0.5, **rules) -> layout.FigurePlan:
    """글 before 줄 뒤에 그림 표식이 있을 때의 계획 (쪽 본문 100×1000, 캡션 한 줄)."""
    marker = f"{MARK}a]]"
    xml = section(lines(before), para(marker))
    report = layout.plan_figures(
        xml,
        HEADER,
        [layout.FigureRequest(marker=marker, ratio=ratio, caption_lines=1)],
        layout.FillRules(**{"tolerance_share": 0.02, **rules}),
        marker_prefix=MARK,
    )
    assert report is not None and len(report.plans) == 1
    return report.plans[0]


def test_figure_takes_the_full_width_when_the_page_has_room():
    p = plan(10)  # 160 을 썼다 — 840 남음
    assert (p.reason, p.width, p.height, p.page, p.moved) == ("full", 100, 50, 1, False)
    assert p.remaining_before == 840 and (p.default_width, p.default_height) == (100, 50)


def test_tall_figure_grows_only_up_to_the_height_limit():
    p = plan(1, ratio=6.0, max_height_share=0.45)  # 본문 폭이면 높이 600 — 상한 450
    assert (p.reason, p.height, p.width) == ("full", 450, 75)
    assert p.height / p.width == pytest.approx(6.0)  # 가로세로 비율은 그대로


def test_figure_shrinks_to_the_space_left_when_it_is_a_little_short():
    # 58줄 = 928 → 72 남음. 여유 20(2%)과 그림 줄 간격 6 + 캡션 16 을 빼면 30 → 폭 60
    p = plan(58, min_width_share=0.5)
    assert (p.reason, p.width, p.height, p.page, p.moved) == ("shrunk", 60, 30, 1, False)
    assert p.height / p.width == pytest.approx(0.5)


def test_figure_is_not_shrunk_below_the_minimum_but_moved_to_the_next_page():
    # 59줄 = 944 → 56 남음. 그림 50 + 줄 간격 6 + 캡션 글자 10 = 66 은 들어가지 않고, 줄이면
    # 폭 28 — 최소(78) 아래라 줄이지 않는다
    p = plan(59, min_width_share=0.78)
    assert (p.reason, p.width, p.height, p.page, p.moved) == ("next_page", 100, 50, 2, True)
    assert p.remaining_before == 56


def test_a_figure_that_just_fits_stays_on_the_page_when_it_cannot_be_shrunk():
    # 58줄 → 72 남음. 여유(20)를 두면 모자라지만 여유 없이 재면 66 이 들어간다 — 한/글은 그림을
    # 그 쪽에 둔다. 최소 크기 때문에 줄일 수 없으면 그대로 둔다(넘어간다고 적지 않는다)
    p = plan(58, min_width_share=0.78)
    assert (p.reason, p.width, p.height, p.page, p.moved) == ("full", 100, 50, 1, False)


def test_a_figure_can_carry_its_own_minimum_size():
    marker = f"{MARK}a]]"
    xml = section(lines(57), para(marker))  # 88 남음 → 여유를 두고 46, 폭 92 까지 줄이면 들어간다
    rules = layout.FillRules(min_width_share=0.95, tolerance_share=0.02)

    def reason(share: float | None) -> str:
        req = layout.FigureRequest(marker=marker, ratio=0.5, min_width_share=share)
        return layout.plan_figures(xml, HEADER, [req], rules, marker_prefix=MARK).plans[0].reason

    assert reason(None) == "full"  # 최소 95% — 줄일 수 없다(여유 없이 재면 들어가므로 그대로)
    assert reason(0.6) == "shrunk"  # 글씨가 큰 그림은 더 줄여도 읽힌다


def test_plan_reports_blank_height_per_page_and_follows_several_figures():
    a, b = f"{MARK}a]]", f"{MARK}b]]"
    xml = section(lines(59), para(a), lines(20), para(b), lines(2))
    report = layout.plan_figures(
        xml,
        HEADER,
        [layout.FigureRequest(marker=m, ratio=0.5) for m in (a, b)],
        layout.FillRules(min_width_share=0.78, tolerance_share=0.02),
        marker_prefix=MARK,
    )
    first, second = report.plans
    assert (first.reason, first.page) == ("next_page", 2)
    # 2쪽: 그림 50 + 줄 간격 6 + 캡션 16 = 72, 글 20줄 320 → 392 에서 둘째 그림
    assert (second.reason, second.page, second.remaining_before) == ("full", 2, 1000 - 392)
    assert report.pages == 2 and report.blanks[0] == 56
    assert report.blanks[1] == 1000 - 392 - 72 - 32
    assert report.body_height == 1000


def test_unreadable_document_gives_no_plan():
    assert layout.plan_figures("<x/>", HEADER, [], layout.FillRules(), marker_prefix=MARK) is None


# ── 한/글이 저장한 원본 양식과 견주기 (원본이 있을 때만) ─────────────────────────────


@pytest.mark.skipif(not ORIGINAL.is_file(), reason="실물 양식 원본 없음 (data/templates)")
def test_estimate_matches_the_layout_recorded_in_the_original_form():
    with zipfile.ZipFile(ORIGINAL) as zf:
        xml = zf.read("Contents/section0.xml").decode("utf-8")
        header = zf.read("Contents/header.xml").decode("utf-8")
    placed, blanks = layout.paginate(xml, header)
    assert len(blanks) == 1  # 원본은 한 쪽
    worst = 0
    for block, page, y in placed:
        own = re.sub(r"<hp:tbl\b.*</hp:tbl>", "", xml[block.start : block.end], flags=re.S)
        segs = re.findall(r'<hp:lineseg [^>]*vertpos="(\d+)"', own)
        assert page == 1
        if block.kind == "text":
            assert len(segs) == len(block.lines)  # 줄 수가 같다
        worst = max(worst, abs(int(segs[0]) - y))
    assert worst <= 30  # 세로 위치 — 쪽 높이 69454 가운데 30(0.1mm) 안


# ── 렌더러: 시험용 양식에 그림을 넣는다 ───────────────────────────────────────

BODY = (
    "검측 이력과 보수 기록을 함께 분석하여 구간별 궤도 틀림 진행 속도를 추정하고 "
    "보수 우선순위를 산정하는 방법을 개발하며 현장 적용성을 단계적으로 검증함."
)
KEYS = [
    "policy_importance",
    "tech_importance",
    "strategy_alignment",
    "objective",
    "method",
    "expected_management",
    "expected_technology",
    "expected_standing",
    "utilization",
    "overlap_review",
]
FILL = {
    "enabled": True,
    "max_height_share": 0.45,
    "min_width_share": 0.8,
    "floor_width_share": 0.6,
    "min_text_pt": 6.0,
    "tolerance_share": 0.03,
}


def png(width: int, height: int) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))
    head = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", head)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def slots() -> SlotMap:
    return SlotMap.from_config(yaml.safe_load(SLOTS.read_text(encoding="utf-8")))


def draft(counts: list[int]) -> Draft:
    secs = [Section(key="title", sentences=[Sentence(text="궤도 보수 우선순위 산정 방법 개발")])]
    secs += [
        Section(key=key, sentences=[Sentence(text=BODY) for _ in range(n)])
        for key, n in zip(KEYS, counts, strict=True)
    ]
    req = ProposalRequest(current_state="현황", root_cause="원인", limitation="한계", goal="목표")
    return Draft(run_id="r", request=req, sections=secs)


def figures(*sections: str, fit: FigureFit | None = None) -> list[tuple[Figure, bytes, str]]:
    boxes = [{"label": label} for label in ("현황", "문제", "해결 방안", "기대효과")]
    spec = parse_spec("concept", {"boxes": boxes})
    return [
        (
            Figure(
                id=f"f:{key}:1", kind="concept", section=key, caption="개념도", spec=spec, fit=fit
            ),
            png(160, 90),
            "image/png",
        )
        for key in sections
    ]


def render(counts: list[int], figs, **kw) -> tuple[HwpxRenderer, str, str]:
    r = HwpxRenderer(slots(), template_path=FORM_LIKE, **kw)
    conf = Confirmation(choices={"task_type": ["applied"], "utilization": ["software"]})
    data, _placements, _pp = r.render_with_figures(draft(counts), confirmation=conf, figures=figs)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        xml = zf.read("Contents/section0.xml").decode("utf-8")
        header = zf.read("Contents/header.xml").decode("utf-8")
    return r, xml, header


def pictures(xml: str) -> list[tuple[int, int]]:
    return [(int(w), int(h)) for w, h in re.findall(r'<hp:curSz width="(\d+)" height="(\d+)"', xml)]


COUNTS = [3, 5, 2, 6, 6, 3, 3, 3, 3, 3]
SECTIONS = ("tech_importance", "objective", "method")


def test_renderer_sizes_each_figure_from_the_space_left_on_its_page():
    r, xml, header = render(COUNTS, figures(*SECTIONS), page_fill=FILL)
    report = r.last_layout
    assert report is not None and len(report.plans) == 3
    assert pictures(xml) == [(p.width, p.height) for p in report.plans]
    box = layout.page_box(xml)
    for p in report.plans:
        assert p.reason in ("full", "shrunk", "next_page")
        assert p.height / p.width == pytest.approx(90 / 160, rel=0.01)  # 가로세로 비율 유지
        assert p.width <= box.text_width and p.height <= box.body_height * 0.45
        if p.reason == "shrunk":
            assert p.width >= p.default_width * 0.8 - 1
    assert 'pageBreak="1"' not in xml  # 쪽 나눔을 적지 않는다 — 그림 줄은 한/글이 스스로 넘긴다
    # 계획이 본 그림 자리(쪽)와 다 만든 문서를 다시 쌓은 결과가 같다
    placed, blanks = layout.paginate(xml, header)
    assert [page for b, page, _y in placed if b.kind == "pic"] == [p.page for p in report.plans]
    assert blanks == report.blanks


def test_without_page_fill_figures_keep_the_previous_size():
    r, xml, _header = render(COUNTS, figures(*SECTIONS))
    assert r.last_layout is None
    sizes = pictures(xml)
    assert len(set(sizes)) == 1 and len(sizes) == 3  # 모두 본문 폭 그대로
    filled = pictures(render(COUNTS, figures(*SECTIONS), page_fill=FILL)[1])
    assert max(w for w, _h in filled) <= sizes[0][0]  # 키워도 본문 폭 한도까지


def test_page_fill_changes_only_the_picture_sizes():
    plain = render(COUNTS, figures(*SECTIONS))[1]
    filled = render(COUNTS, figures(*SECTIONS), page_fill=FILL)[1]

    def text(xml: str) -> list[str]:
        return re.findall(r"<hp:t>([^<]*)</hp:t>", xml)

    assert text(plain) == text(filled)
    assert plain.count("<hp:p ") == filled.count("<hp:p ")


def test_picture_and_its_caption_are_kept_on_the_same_page():
    _r, xml, header = render(COUNTS, figures(*SECTIONS), page_fill=FILL)
    keep = set(
        re.findall(r'<hh:paraPr id="(\d+)"(?:(?!</hh:paraPr>).)*?keepWithNext="1"', header, re.S)
    )
    paras = re.findall(r"<hp:p\s[^>]*>(?:(?!<hp:p\s).)*?</hp:p>", xml, re.S)
    seen = 0
    for i, p in enumerate(paras):
        if "<hp:pic" not in p:
            continue
        seen += 1
        assert re.search(r'paraPrIDRef="(\d+)"', p).group(1) in keep  # 그림 → 그림 설명과 함께
        caption = paras[i + 1]
        assert "그림 " in "".join(re.findall(r"<hp:t>([^<]*)</hp:t>", caption))
        # 그림 설명이 마지막 줄이면 그 뒤와는 묶지 않는다(다음 본문까지 끌고 가지 않는다)
        assert re.search(r'paraPrIDRef="(\d+)"', caption).group(1) not in keep
    assert seen == 3


def test_a_figure_with_large_text_may_shrink_further_than_one_with_small_text():
    r = HwpxRenderer(slots(), template_path=FORM_LIKE, page_fill=FILL)
    ((plain, _png, _mime),) = figures("method")
    limit = 43606

    def share(pt: float | None) -> float:
        fit = None if pt is None else FigureFit(width_mm=153.8, height_mm=86.5, min_text_pt=pt)
        return r._min_width_share(plain.model_copy(update={"fit": fit}), limit)

    assert share(None) == pytest.approx(0.8)  # 글씨 크기를 모른다 — 설정값
    assert share(7.2) == pytest.approx(6 / 7.2, abs=0.01)  # 6pt 가 되는 폭까지
    assert share(14.0) == pytest.approx(0.6)  # 글씨가 커도 본문 폭 60% 아래로는 줄이지 않는다
    assert share(5.5) == 1.0  # 이미 하한보다 작다 — 줄이지 않는다


def test_generated_mode_is_not_touched_by_page_fill(tmp_path):
    r = HwpxRenderer(slots(), template_path=tmp_path / "none.hwpx", page_fill=FILL)
    conf = Confirmation(choices={"task_type": ["applied"], "utilization": ["software"]})
    r.render_with_figures(draft(COUNTS), confirmation=conf, figures=figures("method"))
    assert r.last_layout is None  # 양식 원본을 채울 때만


def test_shrinking_a_figure_keeps_it_on_the_page_and_saves_blank_space():
    counts = [3, 11, 2, 4, 6, 3, 3, 3, 3, 3]
    r, xml, header = render(counts, figures(*SECTIONS), page_fill=FILL)
    plans = r.last_layout.plans
    assert [p.reason for p in plans[:2]] == ["shrunk", "shrunk"]
    for p in plans[:2]:
        assert p.width < p.default_width and not p.moved
        # 그림 + 그림 설명이 그 쪽에 남은 높이 안에 들어간다 (여유를 두고)
        assert p.height < p.remaining_before
    before = layout.paginate(*render(counts, figures(*SECTIONS))[1:])[1]
    after = layout.paginate(xml, header)[1]
    # 종전에는 둘째 그림이 다음 쪽으로 밀려 큰 빈 공간이 남았다 — 쪽 수와 빈 공간이 준다
    assert len(after) < len(before)
    assert max(after[:-1]) < max(before[:-1])


def test_shrink_or_move_is_chosen_for_the_whole_document_not_figure_by_figure(monkeypatch):
    """그림 하나를 줄이면 뒤의 글이 당겨져 다음 그림 자리가 바뀐다 — 조합을 다 쌓아 보고 고른다."""
    marks = [f"{MARK}{name}]]" for name in "abc"]
    xml = section(
        lines(56), para(marks[0]), lines(60), para(marks[1]), lines(50), para(marks[2]), lines(1)
    )
    rules = layout.FillRules(min_width_share=0.5, tolerance_share=0.02)

    def run() -> tuple[list[str], int]:
        reqs = [layout.FigureRequest(marker=m, ratio=1.0) for m in marks]
        report = layout.plan_figures(xml, HEADER, reqs, rules, marker_prefix=MARK)
        return [p.reason for p in report.plans], sum(report.blanks[:-1])

    chosen = run()
    monkeypatch.setattr(layout, "MAX_SEARCH_FIGURES", 0)  # 그림마다 따로 정할 때
    one_by_one = run()
    # 첫 그림을 줄여 넣으면 둘째·셋째 그림이 쪽 끝에 걸려 넘어간다. 첫 그림을 넘기면 뒤가 맞는다
    assert one_by_one == (["shrunk", "next_page", "next_page"], 138)
    assert chosen == (["next_page", "full", "next_page"], 104)
