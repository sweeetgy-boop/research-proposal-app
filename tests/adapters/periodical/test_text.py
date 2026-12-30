"""날짜·글 다듬기·robots.txt (순수, ADR 0147)."""

from __future__ import annotations

import time
from datetime import date

import pytest

from rra.adapters.sources.periodical._attachments import Attached, in_order
from rra.adapters.sources.periodical._robots import MAX_CHARS, MAX_PATTERN, MAX_RULES, Robots
from rra.adapters.sources.periodical._text import (
    clean_english,
    clean_japanese,
    clean_korean,
    cut,
    is_about,
    source_date,
)
from tests.periodical_sites import text


@pytest.mark.parametrize(
    ("raw", "value", "precision"),
    [
        ("2026-12-27", date(2026, 12, 27), "day"),
        ("2026/12/27", date(2026, 12, 27), "day"),
        ("2026.12.27 11:00", date(2026, 12, 27), "day"),
        ("2026-12-23T09:59:05Z", date(2026, 12, 23), "day"),
        ("20261227", date(2026, 12, 27), "day"),
        ("20261200", date(2026, 12, 1), "month"),
        ("20260000", date(2026, 1, 1), "year"),
        ("2026-12", date(2026, 12, 1), "month"),
        ("2026", date(2026, 1, 1), "year"),
        ("2026-13-40", None, None),
        ("어제", None, None),
        ("", None, None),
    ],
)
def test_source_date(raw, value, precision):
    got = source_date(raw)
    assert (got.raw, got.value, got.precision) == (raw, value, precision)


def test_cut_at_the_end_of_a_sentence():
    body = "속도는 2.3배 빨라졌다. 최고 속도는 목표가 600 km 이다. 끝."
    assert cut(body, 200) == body
    assert cut(body, 30) == "속도는 2.3배 빨라졌다."
    assert cut("끝나지 않는 글 하나", 5) == ""
    assert cut("最大55.5％です。目標は50です。", 12) == "最大55.5％です。"


def test_korean_contacts():
    out = clean_korean(text("press_text.txt"))
    assert "홍" not in out and "044" not in out and "@" not in out and "과  장" not in out
    for kept in ("국토교통부는 가온선 9.9km", "국토교통부 철도국장은", "연결선 현황", "연장 9.9km"):
        assert kept in out


def test_words_that_only_look_like_contacts_do_not_drop_a_line():
    """공용 규칙(strip_pii)은 "담당" 뒤의 낱말을 이름으로 볼 수 있다 — 가려도 줄과 수는 남는다."""
    out = clean_korean(
        "안전 담당자를 두 배로 늘린다.\n□ 담당 구간은 120.5 km 이다.\n과장된 수는 없다."
    )
    assert "두 배로 늘린다." in out and "120.5 km" in out and "과장된 수는 없다." in out


def test_other_languages():
    assert clean_japanese("本文です。\n問合せ先\n架空山 TEL 03-0000-0000") == "本文です。"
    assert clean_english("Speeds rose 12%.\nMedia enquiries\nA Person") == "Speeds rose 12%."
    assert clean_english("Contact forces rose 12%.") == "Contact forces rose 12%."


def test_robots():
    rules = Robots(
        "User-agent : Googlebot\nDisallow: /\n\nUser-agent: *\nAllow: /\nDisallow : /search/\n"
        "Disallow: /*/print$\nCrawl-delay: 4\n",
        user_agent="periodical-digest/1.0",
    )
    assert rules.allowed("https://a.kr/USR/NEWS/lst.jsp?a=1") and rules.delay == 4
    assert not rules.allowed("https://a.kr/search/x")
    assert not rules.allowed("https://a.kr/doc/print")
    assert rules.allowed("https://a.kr/doc/print/2")


def test_files_in_order():
    names = ["붙임 사진.hwpx", "보도자료.pdf", "보도자료(과).hwpx", "표.xlsx", "보도자료.hwp"]
    got = [f.name for f in in_order([Attached(n, n) for n in names])]
    assert got == ["보도자료(과).hwpx", "보도자료.hwp", "보도자료.pdf", "붙임 사진.hwpx"]


RAIL = ["철도", "열차", "rail", "metro"]
FALSE = ["철도금", "열차단"]


@pytest.mark.parametrize(
    ("title", "body", "kept"),
    [
        ("가온 철도차량 및 이의 제어 방법", "", True),
        ("가온 장치", "본 발명은 열차의 제동 거리를 줄인다.", True),
        ("가온 장치", "철도 차량에 쓰는 장치에 관한 것이다.", True),
        ("가온 장치", "자동차, 철도, 선박 등에 쓴다. 특히 철도 신호에 맞춘 장치다.", True),
        ("가온 전극", "자동차, 철도, 선박 등에 쓰는 전지의 전극이다.", False),
        ("가온 수지", "항공기, 자동차 및 철도 차량 등의 내장재로 쓴다.", False),
        ("가온 수지", "철도, 항공 등 여러 분야에 쓴다.", False),
        ("가온 용접", "선박·철도·교량의 용접을 자동으로 한다.", False),
        ("가온 단열재", "열차단 성능이 높고 철도금 층을 둔다.", False),
        ("가온 전극", "", False),
        ("Imaginary railway study", "", True),
        ("Blast design", "Used for tunnels, railways, and mines.", False),
        ("Blast design", "Costs of roads, railways and tunnels fell.", False),
        ("Blast design", "A railway tunnel was excavated, and dust fell.", True),
        ("Trailing edges", "Guardrail and derailleur parts.", False),
    ],
)
def test_is_about(title, body, kept):
    assert is_about(title, body, RAIL, FALSE) is kept


def rules(*disallow):
    return Robots("User-agent: *\n" + "\n".join(f"Disallow: {p}" for p in disallow), user_agent="x")


@pytest.mark.parametrize(
    ("pattern", "path", "blocked"),
    [
        ("/a", "/abc", True),
        ("/a$", "/abc", False),
        ("/a$", "/a", True),
        ("/a*c", "/a-b-c-d", True),
        ("/a*c$", "/a-c-d", False),
        ("/a*c$", "/a-c-c", True),
        ("/ab*bc$", "/abc", False),  # 앞뒤 조각이 같은 글자를 나눠 쓰지 않는다
        ("/ab*bc$", "/abbc", True),
        ("*.pdf$", "/x/y.pdf", True),
        ("*.pdf$", "/x/y.pdf?z", False),
        ("/*?id=*&p=", "/v?id=3&p=1", True),
        ("/*?id=*&p=", "/v?p=1&id=3", False),
        ("/a*", "/a", True),
        ("/a*$", "/abc", True),
        ("/a**b", "/a-b", True),
        ("/a.c", "/abc", False),  # 정규식이 아니다
    ],
)
def test_robots_pattern(pattern, path, blocked):
    assert rules(pattern).allowed("https://a.kr" + path) is not blocked


def test_robots_many_stars_do_not_stall():
    slow = rules(*["/" + "*a" * 900 + "b$"] * 50)
    begun = time.perf_counter()
    assert slow.allowed("https://a.kr/" + "a" * 2000)
    assert time.perf_counter() - begun < 2


def test_robots_too_big_to_trust_is_refused():
    url = "https://a.kr/open"
    assert rules(*["/x"] * MAX_RULES).allowed(url)
    assert not rules(*["/x"] * (MAX_RULES + 1)).allowed(url)
    assert rules("/" + "x" * (MAX_PATTERN - 1)).allowed(url)
    assert not rules("/" + "x" * MAX_PATTERN).allowed(url)
    assert not rules("/x", "#" * MAX_CHARS).allowed(url)
