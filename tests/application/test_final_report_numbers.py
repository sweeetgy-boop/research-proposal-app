"""실제 읽기를 거친 자료에서 다른 숫자 찾기 (ADR 0137) — 파일을 만들어 읽은 조각으로 견준다.

지어낸 조각으로만 시험하면 자료마다 항목을 달리 부르는 것(표의 줄·칸, 머리글의 단위)을 놓친다."""

from __future__ import annotations

import pytest

from rra.domain.rules import number_conflicts as nc
from tests.adapters.test_source_reader import read
from tests.tools import sample_reports as samples
from tests.tools.sample_reports.content import H, P, Report, T

FORMATS = ("hwpx", "docx", "pdf")


def chapter(title: str, section: str, *items):
    return (H(1, title), H(2, section), *items)


def docs(fmt: str, *chapters):
    out = {}
    for n, items in enumerate(chapters, 1):
        report = Report(f"지어낸 보고서 {n}", "점검 연구", items, toc=False)
        out[f"src{n}"] = read(fmt, samples.write(fmt, report)).doc
    return out


def text(words: str, title: str = "제 2 장 조사", section: str = "2.1 결과"):
    return chapter(title, section, P(words))


def rows(caption: str, *cells, title="제 3 장 개선", section="3.1 권고", unit=""):
    return chapter(title, section, T(caption, cells, unit=unit))


SAME_ITEM = {
    "이름이 한쪽에서 더 자세하다": (
        ("4.5mm/s", "5.0mm/s"),
        text("진동 관리 기준은 4.5mm/s로 정하였다."),
        text("교량 받침의 진동 기준을 5.0mm/s로 한다.", "제 3 장 개선", "3.1 권고"),
    ),
    "표와 글": (
        ("4.5mm/s", "5.0mm/s"),
        rows("표 3-1 관리 기준", ("항목", "기준값"), ("진동", "4.5mm/s"), ("소음", "70dB")),
        text("진동 기준은 5.0mm/s이다."),
    ),
    "단위가 머리글에 있는 표와 다른 이름의 표": (
        ("4.5", "5.0mm/s"),
        rows("표 3-1 항목별 관리 기준", ("항목", "기준값(mm/s)"), ("진동", "4.5"), ("충격", "9.0")),
        rows("표 5-2 권고 기준", ("구분", "권고값"), ("진동", "5.0mm/s"), ("충격", "9.0mm/s")),
    ),
    "단위가 표 제목 밑에 있다": (
        ("6", "8"),
        rows("표 3-1 교체 주기", ("부품", "주기"), ("공기 필터", "6"), ("벨트", "12"),
             unit="(단위: 주)"),
        rows("표 4-1 권장 교체 주기", ("부품", "권장 주기(주)"), ("공기 필터", "8"),
             ("벨트", "12")),
    ),
    "줄 이름의 일부만 말한 글": (
        ("6주", "8주"),
        rows("표 3-1 부품별 교체 주기", ("부품", "교체 주기"), ("공기 필터", "6주"),
             ("벨트", "12주"), title="제 3 장 필터"),
        text("필터 교체 주기는 8주가 알맞다."),
    ),
    "재는 것의 이름이 수 뒤에 있고 단위가 다르다": (
        ("900mm", "110cm"),
        text("손잡이 높이는 900mm가 알맞은 것으로 나타났다."),
        text("손잡이는 바닥에서 110cm 높이에 설치한다.", "제 5 장 설계", "5.1 치수"),
    ),
    "세는 말이 다르다": (
        ("9개", "11개"),
        text("이번 조사에서 살핀 역은 모두 9개 역이다."),
        text("이 연구는 11개 역을 조사하였다.", "제 1 장 서론", "1.1 범위"),
    ),
    "값이 조건으로만 나온다": (
        ("4.5mm/s", "5.0mm/s"),
        text("바닥의 진동이 4.5mm/s 이상이면 기계를 멈춘다."),
        text("진동 기준은 5.0mm/s이다.", "제 3 장 개선", "3.1 권고"),
    ),
    "위아래 이름이 다르다": (
        ("6주", "8주"),
        text("배수펌프 점검 주기는 6주로 하였다."),
        text("배수시설의 점검 주기는 8주로 정한다.", "제 5 장 관리", "5.1 주기"),
    ),
    "때가 한글 수로 나온다": (
        ("여섯 주", "8주"),
        text("새 필터를 끼운 뒤 다시 교체할 때까지 여섯 주를 두었다."),
        text("필터 교체 주기는 8주로 한다.", "제 5 장 관리", "5.1 주기"),
    ),
    "방법 속에 나오고 대상은 앞 문장에 있다": (
        ("90cm", "110cm"),
        text("손잡이는 벽에 단다. 바닥에서 90cm로 맞추는 것이 손잡이를 잡기에 알맞았다."),
        text("손잡이 높이는 110cm로 한다.", "제 5 장 설계", "5.1 치수"),
    ),
    "대상이 절 제목에만 있다": (
        ("90cm", "110cm"),
        text("바닥에서 90cm로 맞춘 계단이 알맞았다.", "제 2 장 시험", "2.1 손잡이"),
        text("계단 손잡이 높이는 110cm로 한다.", "제 5 장 설계", "5.1 치수"),
    ),
}  # fmt: skip


@pytest.mark.parametrize("fmt", FORMATS)
@pytest.mark.parametrize("name", SAME_ITEM)
def test_the_same_item_under_other_names(fmt, name):
    values, *chapters = SAME_ITEM[name]
    [found] = nc.find(docs(fmt, *chapters))
    assert tuple(s.value for s in found.sides) == values
    assert not found.sure  # 같은 항목인지는 사람이 본다


@pytest.mark.parametrize("fmt", FORMATS)
def test_two_sources_with_the_same_value_are_shown_together(fmt):
    of = rows("표 3-1 개요", ("구분", "값"), ("조사 대상 역", "11곳"), ("기간", "3개월"))
    for last in (of, text("조사 역 수는 11곳이다."), text("조사 대상 역은 11곳이었다.")):
        first = text("조사 대상 역은 9곳이다.")
        [found] = nc.find(docs(fmt, first, text("조사 대상 역은 11곳이다."), last))
        assert [(s.value, [r.source for r in s.refs]) for s in found.sides] == [
            ("9곳", ["src1"]),
            ("11곳", ["src2", "src3"]),
        ]


@pytest.mark.parametrize(
    "chapters",
    [
        (text("계단 손잡이의 높이는 90cm이다."), text("승강장 손잡이의 높이는 110cm이다.")),
        (text("공기 필터의 교체 주기는 6주이다."), text("기름 필터의 교체 주기는 8주이다.")),
        (text("진동 기준은 4.5mm/s이다."), text("소음 기준은 70dB이다.")),
        (text("조사 대상 역은 9곳이다."), text("점검 대상 역은 11곳이다.")),
        (text("2023년 막힘 건수는 52건이다."), text("2024년 막힘 건수는 56건이다.")),
        # 어느 쪽인지 알 수 없다
        (
            text("평일 운행 간격은 5분이다. 주말 운행 간격은 8분이다."),
            text("운행 간격은 6분이다.", "제 4 장 운행", "4.1 간격"),
        ),
        (
            rows("표 3-1 막힘", ("해", "건수"), ("첫째 해", "31건"), ("둘째 해", "52건")),
            text("막힘 건수는 83건이다."),
        ),
        # 단위만 같고 세거나 잰 것이 다르다
        (text("필터를 바꾸는 데 이틀이 걸렸다."), text("필터 교체 주기는 8주이다.")),
        (text("역을 이용한 승객은 하루 2만 명이었다."), text("설문에 답한 승객은 620명이다.")),
        (text("막힌 배수로는 5곳이었다."), text("새로 놓은 배수로는 2곳이다.")),
        (text("배수관 지름은 30cm이다."), text("배수펌프의 높이는 90cm이다.")),
        # 이름을 말하지 않은 수가 다른 것을 말한다
        (text("벽에서 90cm 떨어져 걷는다."), text("손잡이 높이는 110cm이다.")),
        (text("상자를 옮기는 데 여섯 주가 걸렸다."), text("필터 교체 주기는 8주이다.")),
        (text("바닥의 소음이 70dB 이상이면 멈춘다."), text("진동 기준은 5.0mm/s이다.")),
        # 이름은 다르지만 값이 같다
        (text("손잡이 높이는 900mm이다."), text("계단 손잡이의 높이는 90cm이다.")),
    ],
)
def test_other_items_are_left_alone(chapters):
    assert nc.find(docs("docx", *chapters)) == []


@pytest.mark.parametrize("fmt", FORMATS)
def test_a_shorter_telling_of_the_same_number_joins_the_item(fmt):
    """되풀이한 자리는 지우지 않고 그 항목에 더한다 — 빠지면 그 자리를 옮긴 문장이 말없이 남는다."""
    first = docs(
        fmt,
        (*text("물이 고인 역은 11곳이다."), P("조사한 역 18곳 가운데 11곳에서 물이 고였다.")),
        text("물이 고인 역은 9곳이다."),
    )
    found = nc.find(first)
    [eleven] = [s for c in found for s in c.sides if s.value == "11곳"]
    told = {b.id for b in first["src1"].blocks if "11곳" in (b.text or "")}
    assert {r.block for r in eleven.refs} == told and len(told) == 2
