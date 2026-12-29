"""보고서 읽기의 글자 규칙 (ADR 0135) — 첨자, 줄 잇기, 되풀이되는 글, 읽을 수 없는 쪽."""

from __future__ import annotations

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


def test_script_by_place():
    assert source_script.by_place(6.5, 95, 11, 100) == "super"
    assert source_script.by_place(6.5, 102, 11, 100) == "sub"
    assert source_script.by_place(6.5, 100, 11, 100) == ""  # 작지만 같은 줄에 앉은 글
    assert source_script.by_place(10.5, 95, 11, 100) == ""


@pytest.mark.parametrize(
    ("a", "b", "flowing", "glue", "guess"),
    [
        ("약 1,234,", "567건", False, "", True),
        ("약 1,234,", "567건", True, "", False),
        ("2023, 24,", "5건", False, " ", True),
        ("비율은 3.", "2%", False, "", True),
        ("2024.", "5. 3.", False, " ", False),
        ("값은 12", "34", False, " ", True),
        ("값은 -", "5.2", False, "", False),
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
    assert source_lines.splits_number("비율은 -12.", "5")
    assert not source_lines.splits_number("앞 문장이다.", "5건")
    assert not source_lines.splits_number("2024.", "1. 개요")


# ── 되풀이되는 글 ──────────────────────────────────────────
def margin(texts: list[str], top: bool = True, place: float = 40) -> list[source_page.MarginLine]:
    return [source_page.MarginLine(n, n, x, top, place, 10) for n, x in enumerate(texts, 1)]


def kinds(texts: list[str], **more) -> list[str | None]:
    found = source_page.running(margin(texts, **more), len(texts))
    return [found.get((n, n)) for n in range(1, len(texts) + 1)]


def test_chapter_titles_are_not_a_header():
    assert kinds([f"제 {n} 장" for n in range(1, 6)]) == [None] * 5
    assert kinds([f"<표 {n}> 값" for n in range(1, 6)]) == [None] * 5
    assert kinds([f"붙임 {n}" for n in range(1, 6)]) == [None] * 5


def test_header_with_a_page_number():
    assert kinds([f"지어낸 보고서 {n}" for n in range(1, 6)]) == ["header"] * 5


def test_header_that_repeats_only_on_some_pages():
    """자리가 되풀이되는 자리가 아니어도, 세 쪽 넘게 같은 글이면 머리말이다."""
    texts = ["되풀이되는 글"] * 3 + [f"서로 다른 {'가나다라마바사'[n]} 글" for n in range(7)]
    assert kinds(texts) == ["header"] * 3 + [None] * 7


def test_lone_numbers():
    assert kinds(["3", "4", "5"], top=False) == ["page_number"] * 3
    assert kinds(["57", "글", "글이다"]) == [None] * 3
    assert kinds(["- 7 -", "글", "글이다"])[0] == "page_number"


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
