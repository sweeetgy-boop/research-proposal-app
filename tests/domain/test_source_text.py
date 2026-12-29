"""보고서 글의 꼴 — 번호·목록·표와 그림 제목·목차 줄 (ADR 0135)."""

from __future__ import annotations

import pytest

from rra.domain.models.source_raw import PageStat, StructureSettings
from rra.domain.rules import scan_check, source_messages, source_page
from rra.domain.rules import source_text as text

CFG = StructureSettings()


@pytest.mark.parametrize(
    ("line", "kind", "number", "title"),
    [
        ("<표 3-1> 해마다의 건수", "table", "3-1", "해마다의 건수"),
        ("[그림 2.1] 막힘 분포", "figure", "2.1", "막힘 분포"),
        ("표 1. 점검 순서", "table", "1", "점검 순서"),
        ("그림 4: 원인", "figure", "4", "원인"),
        ("〈표 Ⅱ-3〉 견줌", "table", "Ⅱ-3", "견줌"),
        ("<표 3.1  점검 결과>", "table", "3.1", "점검 결과"),
        ("[사진 2] 현장", "figure", "2", "현장"),
        ("Table 2. Results", "table", "2", "Results"),
    ],
)
def test_captions(line, kind, number, title):
    found = text.caption(line)
    assert found is not None
    assert (found.kind, found.number, found.title) == (kind, number, title)


@pytest.mark.parametrize(
    "line",
    [
        "표 3-1은 해마다의 건수이다.",
        "<표 3-1>에서 보듯 막힘이 줄었다.",
        "그림 2.1과 같다.",
        "표면 처리 방법",
        "그림자가 진 자리",
        "표 2 는 원인을 정리한 것이다",
    ],
)
def test_sentences_about_a_table_are_not_captions(line):
    assert text.caption(line) is None


@pytest.mark.parametrize(
    ("line", "family", "parts"),
    [
        ("제 1 장 서론", "chapter", (1,)),
        ("제2절 현황", "section", (2,)),
        ("Ⅲ. 분석", "roman", (3,)),
        ("IV. 분석", "roman", (4,)),
        ("2.1.3 해마다의 건수", "dotted", (2, 1, 3)),
        ("1.1연구 목적", "dotted", (1, 1)),
        ("3. 결론", "number", (3,)),
        ("나. 범위", "hangul", (2,)),
        ("2) 방법", "paren", (2,)),
    ],
)
def test_numbering(line, family, parts):
    found = text.numbering(line)
    assert found is not None and (found.family, found.parts) == (family, parts)


@pytest.mark.parametrize("line", ["제2장에서 살핀 것", "제1부터 본다", "2.5는 큰 값이다", "120곳"])
def test_not_a_numbering(line):
    assert text.numbering(line) is None


@pytest.mark.parametrize(
    ("line", "marker", "rest"),
    [
        ("○ 기록 정리", "○", "기록 정리"),
        ("○기록 정리", "○", "기록 정리"),
        ("- 값", "-", "값"),
        ("① 첫째", "①", "첫째"),
        ("\uf0a7 기호 글꼴", "•", "기호 글꼴"),
    ],
)
def test_list_marker(line, marker, rest):
    assert text.list_marker(line) == (marker, rest)


@pytest.mark.parametrize("line", ["-3도까지 내려갔다", "·", "가나다"])
def test_not_a_list(line):
    assert text.list_marker(line) is None


def test_toc_lines():
    assert text.toc_entry("1.1 연구 목적 ·········· 3") == "1.1 연구 목적"
    assert text.toc_entry("제 1 장 서론 ..... 12") == "제 1 장 서론"
    assert text.toc_entry("막힘 건수는 42") is None
    assert text.toc_entry("제 1 장 서론  12", loose=True) == "제 1 장 서론"


def test_page_numbers():
    assert all(text.is_page_number(x) for x in ("- 3 -", "12", "iv", "3 / 40", "5쪽"))
    assert not any(text.is_page_number(x) for x in ("3건", "2.1 현황", "가"))


def test_clean_drops_control_characters_only():
    assert text.clean("가\x00나\u200b다  라 \r\n\n 마") == "가나다 라\n마"


# ── 스캔본 ────────────────────────────────────────────────
FULL, SCAN, EMPTY = PageStat(400, 0, 0.1), PageStat(3, 0, 0.98), PageStat(0, 0, 0.0)


def test_scan_verdicts():
    assert scan_check.judge([FULL, FULL], CFG) == ("ok", [])
    assert scan_check.judge([SCAN] * 5, CFG) == ("whole", [1, 2, 3, 4, 5])
    assert scan_check.judge([FULL, SCAN, FULL, SCAN], CFG) == ("partial", [2, 4])
    assert scan_check.judge([EMPTY, EMPTY], CFG) == ("blank", [])


def test_blank_page_is_not_a_scan_and_does_not_hide_one():
    assert scan_check.judge([FULL, EMPTY, FULL], CFG) == ("ok", [])
    # 빈 쪽이 끼어 있어도 글자 있는 쪽이 없으면 파일 전체가 스캔본이다
    assert scan_check.judge([SCAN, EMPTY, SCAN], CFG)[0] == "whole"


def test_page_whose_letters_cannot_be_decoded_is_unreadable():
    assert scan_check.judge([FULL, PageStat(5, 300, 0.0)], CFG) == ("partial", [2])
    assert scan_check.count_text("가\ufffd\ue001 나") == (2, 2)


def test_photo_page_with_text_is_readable():
    assert scan_check.judge([PageStat(60, 0, 0.9)], CFG) == ("ok", [])


def test_scan_verdict_without_pages():
    assert scan_check.judge_whole("가" * 500, 3, CFG) == "ok"
    assert scan_check.judge_whole("", 12, CFG) == "whole"
    assert scan_check.judge_whole("짧은 글만 있다", 0, CFG) == "ok"
    assert scan_check.judge_whole(" ", 0, CFG) == "blank"


# ── 문구 ───────────────────────────────────────────────────
def test_messages_name_pages_and_formats():
    assert source_messages.page_list([5, 3, 4, 9]) == "3~5, 9"
    assert "3~5, 9" in source_messages.issue("scanned_pages", pages=[3, 4, 5, 9])
    assert "PDF" in source_messages.unreadable("mismatch", actual="pdf")
    # 까닭마다 문구가 있고 서로 다르다 — 내부 코드는 문구에 없다
    texts = [source_messages.unreadable(code) for code in source_messages.CODES]
    assert len(set(texts)) == len(texts)
    assert not any(code in t for code, t in zip(source_messages.CODES, texts, strict=True))


# ── 머리말·꼬리말 ──────────────────────────────────────────
def margin(page: int, line: int, content: str, top: bool = True, place: float = 40.0):
    return source_page.MarginLine(page, line, content, top, place, 9.0)


def test_running_lines():
    lines = [margin(p, 0, "점검 기록") for p in range(1, 6)]
    lines += [margin(p, 9, f"- {p} -", top=False) for p in range(1, 6)]
    lines += [margin(2, 1, "한 번만 나온 글", place=70.0)]
    found = source_page.running(lines, 5)
    assert {found[(p, 0)] for p in range(1, 6)} == {"header"}
    assert {found[(p, 9)] for p in range(1, 6)} == {"page_number"}
    assert (2, 1) not in found


def test_chapter_names_in_the_header_place_are_headers_too():
    """늘 글이 있는 자리면 두 쪽만 되풀이되어도 머리말이다. 한 번뿐인 줄은 본문일 수 있어 둔다."""
    names = ["서론"] * 4 + ["현황"] * 2 + ["결론"]
    lines = [margin(p, 0, name) for p, name in enumerate(names, 1)]
    assert sorted(source_page.running(lines, 7)) == [(p, 0) for p in range(1, 7)]


def test_two_pages_are_not_enough_to_call_it_a_header():
    assert source_page.running([margin(1, 0, "같은 글"), margin(2, 0, "같은 글")], 2) == {}
