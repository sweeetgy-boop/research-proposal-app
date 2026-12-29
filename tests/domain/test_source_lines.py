"""보고서 읽기의 글자 규칙 (ADR 0135) — 첨자, 줄 잇기, 되풀이되는 글, 읽을 수 없는 쪽."""

from __future__ import annotations

import time

import pytest

from rra.domain.models.source_raw import PageStat, StructureSettings
from rra.domain.rules import scan_check, source_lines, source_page, source_script

CFG = StructureSettings()


@pytest.mark.parametrize(
    ("text", "script", "made"),
    [
        ("6", "super", "⁶"),
        ("-3", "super", "⁻³"),
        ("2", "sub", "₂"),
        (" 2 ", "super", " ² "),
        ("주1", "super", "^(주1)"),
        ("설계", "sub", "설계"),  # 첨자 꼴이 하나도 없는 글은 그대로
        ("*", "super", "*"),
        ("6", "", "6"),
    ],
)
def test_scripts(text, script, made):
    assert source_script.write(text, script) == made


def test_script_needs_something_before_it():
    assert source_script.write("1", "super", before=False) == "1"


def test_numbers_that_are_not_scripts():
    for text in ("6", "-12", "123", "1,2", "주1)"):
        assert source_script.plausible(text)
    for text in ("2024", "1,234", "5.2"):
        assert not source_script.plausible(text)


def test_script_by_place():
    assert source_script.by_place(6.5, 95, 11, 100) == "super"
    assert source_script.by_place(6.5, 102, 11, 100) == "sub"
    assert source_script.by_place(6.5, 100, 11, 100) == ""  # 작지만 같은 줄에 앉은 글
    assert source_script.by_place(10.5, 95, 11, 100) == ""


@pytest.mark.parametrize(
    ("a", "b", "flowing", "glue", "guess"),
    [
        ("약 1,234,", "567건", False, "", True),
        ("약 1,234,", "567건", True, "", True),
        ("2023, 24,", "5건", False, " ", True),
        ("비율은 3.", "2%", False, "", True),
        ("2024.", "5. 3.", False, " ", True),
        ("값은 12", "34", False, " ", True),
        ("값은 -", "5.2", False, "", True),
        ("모두 12.", "5개", True, " ", True),
        ("모두 12.", "5개", False, " ", True),
        ("모두 12", "3개", True, " ", True),
        ("2023.", "5% 늘었다", False, " ", True),
        ("범위는 3 -", "5 이다", False, " ", True),
        ("2023-", "12", False, "", True),
        ("값은 3", ".2%", False, "", True),
        ("오차는 ±", "0.3", False, "", True),
        ("그 결과를 정", "리하였다", True, "", False),
        ("그 결과를 정", "리하였다", False, " ", False),
        ("infra-", "structure", False, "", False),
        ("값(", "3)", False, "", False),
        ("값은 ", "3", True, " ", False),
    ],
)
def test_joints(a, b, flowing, glue, guess):
    found = source_lines.joint(a, b, flowing=flowing)
    assert (found.glue, found.guess) == (glue, guess)


def test_number_split_over_lines():
    assert source_lines.splits_number("약 1,234,", "567건")
    assert source_lines.splits_number("비율은 -12.", "5%")
    assert not source_lines.splits_number("비율은 -12.", "5")
    assert not source_lines.splits_number("앞 문장이다.", "5건")
    assert not source_lines.splits_number("2024.", "1. 개요")


@pytest.mark.parametrize(
    ("text", "made", "doubts"),
    [
        ("값은 12\x1e34", "값은 12 34", 0),
        ("12\x1f34", "12 34", 1),
        ("3\x1f.5", "3 .5", 1),
        ("34\x1f건", "34건", 0),
        ("2023\x1f.", "2023.", 0),
        ("점\x1f검", "점검", 0),
        ("점\x1e검", "점 검", 0),
        ("12 \x1f 34", "12 34", 0),
    ],
)
def test_places_of_things_between_text(text, made, doubts):
    assert source_lines.settle(text) == (made, doubts)


# ── 되풀이되는 글 ──────────────────────────────────────────
def margin(texts: list[str], top: bool = True, place: float = 40) -> list[source_page.MarginLine]:
    return [source_page.MarginLine(n, n, x, top, place, 10) for n, x in enumerate(texts, 1)]


def kinds(texts: list[str], **more) -> list[str | None]:
    found = source_page.running(margin(texts, **more), len(texts))
    return [found.get((n, n)) for n in range(1, len(texts) + 1)]


def test_long_text_does_not_take_long():
    """자리마다 앞의 글을 다시 훑지 않는다."""
    for text in ("1\x1f" * 100_000, " " * 100_000 + "가\x1f"):
        start = time.process_time()
        source_lines.settle(text)
        assert time.process_time() - start < 5  # 훑으면 1분이 넘는다


def test_chapter_titles_are_not_a_header():
    assert kinds([f"제 {n} 장" for n in range(1, 6)]) == [None] * 5
    assert kinds([f"<표 {n}> 값" for n in range(1, 6)]) == [None] * 5
    assert kinds([f"붙임 {n}" for n in range(1, 6)]) == [None] * 5


def test_header_with_a_page_number():
    assert kinds([f"지어낸 보고서 {n}" for n in range(1, 6)]) == ["header"] * 5


def test_numbers_that_do_not_follow_the_pages_are_text():
    assert kinds([f"합계 1,{200 + 37 * n}" for n in range(6)]) == [None] * 6
    assert kinds([f"합계 1,{200 + n}" for n in range(1, 7)]) == [None] * 6  # 쪽을 따라 느는 듯해도
    assert kinds([f"건수 {n}" for n in (34, 35, 41, 34, 60)]) == [None] * 5


def test_first_line_of_the_body_at_the_place_of_a_repeated_line():
    texts = ["(단위: 천원)", "첫 줄 23건", "(단위: 천원)", "첫 줄 45건", "(단위: 천원)"]
    assert kinds(texts) == ["header", None, "header", None, "header"]


def test_header_that_repeats_only_on_some_pages():
    """자리가 되풀이되는 자리가 아니어도, 세 쪽 넘게 같은 글이면 머리말이다."""
    texts = ["되풀이되는 글"] * 3 + [f"서로 다른 {'가나다라마바사'[n]} 글" for n in range(7)]
    assert kinds(texts) == ["header"] * 3 + [None] * 7


def test_lone_numbers():
    assert kinds(["3", "4", "5"], top=False) == ["page_number"] * 3
    assert kinds(["57", "글", "글이다"]) == [None] * 3
    assert kinds(["- 7 -", "글", "글이다"])[0] == "page_number"


def test_lone_number_that_equals_the_page_only_at_the_edge():
    """그 쪽의 차례와 같은 수는 맨 바깥에 있을 때만 쪽번호다 — 안쪽이면 본문이나 표의 수다."""
    assert kinds(["글", "2", "글이다"], top=False) == [None, "page_number", None]
    inner = [*margin(["글", "2", "글이다"], top=False)]
    inner.append(source_page.MarginLine(2, 9, "맨 아래 글", False, 1, 10))
    assert (2, 2) not in source_page.running(inner, 3)


# ── 읽을 수 없는 쪽 ────────────────────────────────────────
@pytest.mark.parametrize(
    ("page", "bad"),
    [
        (PageStat(900, picture=0.9), False),
        (PageStat(5, picture=0.9), True),
        (PageStat(40, picture=0.9, body=3), True),  # 머리말만 글자다
        (PageStat(40, picture=0.9, body=3, captioned=True), False),
        (PageStat(5, picture=0.2), False),
        (PageStat(30, unread=600), True),
        (PageStat(700, unread=600), False),
        (PageStat(10, broken=500), True),
    ],
)
def test_unreadable_pages(page, bad):
    assert scan_check.unreadable_page(page, CFG) is bad


def test_verdicts():
    good, bad, some = PageStat(800), PageStat(3, picture=1.0), PageStat(700, unread=600)
    assert scan_check.judge([good, bad, good, some], CFG) == ("partial", [2, 4])
    assert scan_check.judge([good, bad, bad, bad], CFG) == ("whole", [2, 3, 4])
    assert scan_check.judge([PageStat(0)] * 2, CFG) == ("blank", [])
    assert scan_check.judge([good, PageStat(0)], CFG) == ("ok", [])


def test_covered_counts_overlaps_once():
    half = (0.0, 0.0, 600.0, 300.0)
    assert scan_check.covered([half, half], 600, 600) == pytest.approx(0.5)


def test_a_few_pieces_are_not_letters():
    few = [(72.0 + 12 * n, 100.0, 83.0 + 12 * n, 111.0) for n in range(scan_check.MIN_PIECES - 1)]
    assert scan_check.unread_chars(few, [], 595, 842) == 0
    assert scan_check.unread_chars([*few, (300, 100, 311, 111)], [], 595, 842) > 0
