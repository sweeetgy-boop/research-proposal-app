"""산출내역 → 별첨 표 (ADR 0117) — 순수 함수. 숫자·글은 지어낸 것이고 기대값은 손으로 센 값이다.

세 가지 산출내역(가득 참·일부 빈칸·'해당 없음' 섞임)으로 표의 행·열·병합·머리·주석을 본다.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
import yaml

from rra.domain.models.appendix import MAX_ROWS, Heading, Note, Table
from rra.domain.models.budget import GROSS_TITLE, NET_TITLE, BudgetSettings
from rra.domain.models.plans import BudgetInput
from rra.domain.rules import budget_appendix as rules
from rra.domain.rules import budget_carry
from rra.domain.rules import budget_estimate as estimate

ROOT = Path(__file__).parents[2]
RAW = yaml.safe_load((ROOT / "config" / "budget.yaml").read_text(encoding="utf-8"))
SETTINGS = BudgetSettings.model_validate(RAW)

# 내부 5,000×12×30% = 18,000 · 1,234.5×12×33.3% = 4,933.06… → 4,933 → 22,933
# 외부 3,000×12×50% = 18,000 · 직접 넣은 2,000 → 20,000 · 인건비 소계 42,933 → 상한 2,146
# 장비 3×1,250 = 3,750 · 직접 넣은 10,000 → 13,750 · 활동비 1,500 + 800 = 2,300 → 직접비 16,050
# 위탁 20,000 · 과학문화 2,100
# 실제 소요예산 = 20,000 + 16,050 + 20,000 + 2,100 = 58,150 · 총계 = 81,083
FULL = {
    "months": "12",
    "internal": [
        {"kind": "책임연구원", "series": "기술", "rank": "2급", "base": "5000", "rate": "30"},
        {"kind": "참여연구원", "base": "1234.5", "rate": "33.3%", "note": "하반기"},
    ],
    "external": [
        {"kind": "공동연구원", "base": "3,000", "rate": "50"},
        {"kind": "사무원", "amount": "2000"},
    ],
    "equipment": [
        {
            "kind": "재료",
            "item": "진동 센서",
            "spec": "3축",
            "unit": "개",
            "quantity": "3",
            "price": "1250",
        },
        {"kind": "장비", "item": "기록 장치", "amount": "10000", "note": "임차"},
    ],
    "activity": {
        "domestic_travel": {"basis": "현장 조사 4회", "amount": "1500"},
        "printing": {"basis": "보고서 인쇄", "amount": "800"},
    },
    "commissioned": [
        {
            "task": "현장 시험",
            "type": "용역",
            "start": "2027. 3.",
            "end": "2027. 8.",
            "months": "6",
            "total": "20000",
        }
    ],
    "indirect": [{"item": "성과 홍보물", "basis": "소책자 300부", "amount": "2100"}],
}
# 단가를 모르는 장비 한 줄 — 그 줄·합계·두 금액이 빈칸이어야 한다
PARTIAL = {
    "equipment": [{"item": "계측기", "quantity": "2"}],
    "external": [{"kind": "공동연구원", "amount": "4000"}],
}
MIXED = {
    "months": "6",
    "none": ["internal", "external", "activity", "commissioned", "indirect"],
    "equipment": [{"item": "센서", "quantity": "2.5", "price": "100"}],
}


def outcome(raw: dict, settings: BudgetSettings = SETTINGS) -> rules.AppendixOutcome:
    inp = estimate.clean_input(raw, settings)
    return rules.appendix_of(inp, estimate.compute(inp, settings), settings)


def built(raw: dict, settings: BudgetSettings = SETTINGS):
    out = outcome(raw, settings)
    assert out.appendix is not None and not out.message and not out.empty, out.message
    return out.appendix


def tables(raw: dict, settings: BudgetSettings = SETTINGS) -> list[list[tuple[str, ...]]]:
    return [t.grid for t in built(raw, settings).tables]


def headings(appendix) -> list[str]:
    return [b.text for b in appendix.blocks if isinstance(b, Heading)]


def notes(appendix) -> list[str]:
    return [b.text for b in appendix.blocks if isinstance(b, Note)]


def test_full_estimate_total_table():
    total = built(FULL).tables[0]
    assert total.grid == [
        ("구분", "", "금액", "비고"),
        ("인건비", "내부인건비", "22,933", "미지급"),
        ("", "외부인건비", "20,000", ""),
        ("", "소계", "42,933", ""),
        ("직접비", "연구시설·장비·재료비", "13,750", ""),
        ("", "연구활동비", "2,300", ""),
        ("", "소계", "16,050", ""),
        ("위탁연구비", "", "20,000", ""),
        ("간접비", "과학문화활동비", "2,100", ""),
        ("총계(내부인건비 포함)", "", "81,083", ""),
        ("실제 소요예산(내부인건비 제외)", "", "58,150", ""),
    ]
    # 서식의 병합: 구분(가로 2)·인건비 3행·직접비 3행·위탁연구비(가로 2)·총계(가로 2) + 새 행
    assert total.merges == (
        (0, 0, 0, 1),
        (1, 0, 3, 0),
        (4, 0, 6, 0),
        (7, 0, 7, 1),
        (9, 0, 9, 1),
        (10, 0, 10, 1),
    )
    assert [c.align for c in total.columns] == ["center", "center", "right", "center"]


def test_full_estimate_detail_tables_and_text():
    appendix = built(FULL)
    assert appendix.title == "연구개발비 산출내역(안)"
    assert headings(appendix) == [
        "가. 총괄표",
        "나. 소요명세서",
        "(1) 인건비",
        "⦁ 내부인건비(미지급)",
        "⦁ 외부인건비",
        "(2) 직접비",
        "⦁ 연구시설·장비·재료비",
        "⦁ 연구활동비",
        "(3) 위탁연구비",
        "(4) 간접비",
        "⦁ 과학문화활동비",
    ]
    text = notes(appendix)
    assert text[0] == "(금액단위 : 천원) · 연구기간 : 12개월"
    assert text[1] == f"근거: {estimate.basis_line(SETTINGS)}" and "2026. 2. 25." in text[1]
    assert text[2].startswith("※ 내부인건비 = 대표호봉(월)×연구기간×참여율")
    assert text[-1] == "※ 과학문화활동비는 인건비의 5% 이하 — 상한 2,146천원."
    _total, internal, external, equipment, activity, commissioned, indirect = tables(FULL)
    labor = ("구분", "성명", "직렬", "직급", "대표호봉(월)", "참여율(%)", "금액", "비고")
    assert internal == [
        labor,
        ("책임연구원", "", "기술", "2급", "5,000", "30", "18,000", ""),
        ("참여연구원", "", "", "", "1,234.5", "33.3", "4,933", "하반기"),
    ]
    assert external == [
        labor,
        ("공동연구원", "", "", "", "3,000", "50", "18,000", ""),
        ("사무원", "", "", "", "", "", "2,000", ""),
    ]
    assert equipment == [
        ("구분", "품명", "규격", "단위", "수량", "단가", "금액", "비고"),
        ("재료", "진동 센서", "3축", "개", "3", "1,250", "3,750", ""),
        ("장비", "기록 장치", "", "", "", "", "10,000", "임차"),
        ("합계", "", "", "", "", "", "13,750", ""),
    ]
    assert activity == [
        ("구분", "산출근거", "금액", "비고"),
        ("국내여비", "현장 조사 4회", "1,500", ""),
        ("학회참가비", "", "", ""),
        ("인쇄비", "보고서 인쇄", "800", ""),
        ("외부전문가자문", "", "", ""),
        ("합계", "", "2,300", ""),
    ]
    assert commissioned == [
        ("과업명", "성격(용역/공동)", "시작일", "종료일", "개월수", "총액", "비고"),
        ("현장 시험", "용역", "2027. 3.", "2027. 8.", "6", "20,000", ""),
        ("합계", "", "", "", "", "20,000", ""),
    ]
    assert indirect == [
        ("내역", "산출근거", "금액", "비고"),
        ("성과 홍보물", "소책자 300부", "2,100", ""),
        ("합계", "", "2,100", ""),
    ]
    merges = [t.merges for t in appendix.tables[1:]]
    assert merges == [(), (), ((3, 0, 3, 5),), ((5, 0, 5, 1),), ((2, 0, 2, 4),), ((2, 0, 2, 1),)]


def test_unknown_values_stay_blank():
    total, internal, external, equipment, activity, commissioned, indirect = tables(PARTIAL)
    amounts = {row[1] or row[0]: row[2] for row in total[1:] if row[1] != "소계"}
    assert amounts.pop("외부인건비") == "4,000"
    assert set(amounts.values()) == {""}  # 나머지는 모두 빈칸 — 0 도 "-" 도 아니다
    assert equipment[1:] == [
        ("", "계측기", "", "", "2", "", "", ""),
        ("합계", "", "", "", "", "", "", ""),
    ]
    # 줄이 없는 표는 서식처럼 빈 자료 행 하나
    assert internal[1:] == [("",) * 8]
    assert commissioned[1:] == [("",) * 7, ("합계", "", "", "", "", "", "")]
    assert indirect[1:] == [("",) * 4, ("합계", "", "", "")]
    assert [r[2] for r in activity[1:]] == [""] * 5
    every = [cell for grid in tables(PARTIAL) for row in grid for cell in row]
    assert "0" not in every and "—" not in every and "해당 없음" not in every
    text = notes(built(PARTIAL))
    assert text[0] == "(금액단위 : 천원) · 연구기간 : ( )개월"
    assert text[-1] == "※ 과학문화활동비는 인건비의 5% 이하."  # 상한도 모른다


def test_not_applicable_items_say_so():
    total, internal, external, equipment, activity, commissioned, indirect = tables(MIXED)
    rows = {row[1] or row[0]: row[2:] for row in total[1:] if row[1] != "소계"}
    assert rows["내부인건비"] == ("0", "미지급")
    for name in ("외부인건비", "연구활동비", "위탁연구비", "과학문화활동비"):
        assert rows[name] == ("0", "해당 없음"), name
    assert rows["연구시설·장비·재료비"] == ("250", "")
    assert rows[NET_TITLE] == ("250", "") and rows[GROSS_TITLE] == ("250", "")
    assert internal[1:] == external[1:] == [("해당 없음", "", "", "", "", "", "0", "")]
    assert equipment[1][4:7] == ("2.5", "100", "250")
    assert activity[-1] == ("합계", "", "0", "해당 없음")
    assert commissioned[1][0] == indirect[1][0] == "해당 없음"
    assert commissioned[-1][-2:] == indirect[-1][-2:] == ("0", "해당 없음")


def test_a_filled_row_wins_over_not_applicable():
    """'해당 없음'을 고르고도 줄을 넣었으면 계산도 표도 줄을 따른다."""
    total, _i, _e, equipment, *_ = tables(
        {"none": ["equipment"], "equipment": [{"item": "센서", "amount": "70"}]}
    )
    assert total[4] == ("직접비", "연구시설·장비·재료비", "70", "")
    assert equipment[1:] == [
        ("", "센서", "", "", "", "", "70", ""),
        ("합계", "", "", "", "", "", "70", ""),
    ]


def test_names_never_reach_the_table_even_when_the_input_has_one():
    raw = {"internal": [{"name": "지어낸이름", "kind": "책임연구원"}]}
    inp = BudgetInput.model_validate(raw)  # 성명을 비우는 정리를 거치지 않은 입력
    out = rules.appendix_of(inp, estimate.compute(inp, SETTINGS), SETTINGS)
    assert "지어낸이름" not in out.appendix.model_dump_json()


def test_over_the_cap_is_written_and_exactly_the_cap_is_not():
    base = {
        "months": "10",
        "internal": [{"kind": "연구원", "base": "1000", "rate": "100"}],
        "none": ["external"],
    }  # 인건비 10,000 → 상한 500
    at = built({**base, "indirect": [{"item": "홍보", "amount": "500"}]})
    assert notes(at)[-1] == "※ 과학문화활동비는 인건비의 5% 이하 — 상한 500천원."
    over = built({**base, "indirect": [{"item": "홍보", "amount": "501"}]})
    assert notes(over)[-1].endswith("— 상한 500천원. 상한을 넘었습니다.")


def test_mistyped_amount_is_blank_not_printed():
    raw = {"indirect": [{"item": "홍보", "amount": "약 5백"}], "equipment": [{"quantity": "두 개"}]}
    _t, _i, _e, equipment, _a, _c, indirect = tables(raw)
    assert indirect[1] == ("홍보", "", "", "") and indirect[-1][2] == ""
    assert equipment[1][4] == "두 개"  # 금액이 아닌 칸은 적은 그대로


def test_only_configured_items_are_drawn():
    kept = [c for c in RAW["categories"] if c["key"] not in ("labor_external", "commissioned")]
    settings = BudgetSettings.model_validate({**RAW, "categories": kept})
    raw = {k: v for k, v in FULL.items() if k not in ("external", "commissioned")}
    appendix = built(raw, settings)
    assert "외부인건비" not in appendix.model_dump_json()
    assert "위탁연구비" not in appendix.model_dump_json()
    assert [h for h in headings(appendix) if h.startswith("(")] == [
        "(1) 인건비",
        "(2) 직접비",
        "(3) 간접비",
    ]
    # 정리를 거치지 않은 입력에 그 비목이 남아 있어도 그리지 않는다
    inp = BudgetInput.model_validate(FULL)
    out = rules.appendix_of(inp, estimate.compute(inp, settings), settings)
    assert "현장 시험" not in out.appendix.model_dump_json()


@pytest.mark.parametrize("raw", [{}, {"months": "12"}, {"internal": [{}], "activity": {}}])
def test_nothing_filled_is_empty_not_an_error(raw):
    out = outcome(raw)
    assert out.empty and out.appendix is None and out.message == rules.EMPTY_MESSAGE
    state = rules.attach_state(out, attach=True)
    assert (state["will_attach"], state["state"]) == (False, "empty")


def test_too_long_cells_are_named_and_never_cut():
    lines = "\n".join(str(n) for n in range(11))
    raw = {
        "activity": {"printing": {"basis": lines}},
        "indirect": [{"item": "홍보", "basis": "짧다"}, {"item": "행사", "basis": lines}],
    }
    out = outcome(raw)
    assert out.appendix is None and not out.empty
    assert out.message == (
        "별첨을 만들 수 없습니다 — '인쇄비 산출근거'·'과학문화활동비 2번째 줄 산출근거' 칸을 "
        "500자·10줄 안으로 줄여 주십시오."
    )
    assert rules.attach_state(out, attach=True) == {
        "will_attach": False,
        "state": "refused",
        "message": out.message,
    }
    assert rules.attach_state(out, attach=False)["state"] == "off"


def test_the_row_number_is_the_one_on_the_screen():
    """저장하기 전의 화면에는 빈 줄이 섞여 있다 — 번호는 빈 줄까지 센 화면의 번호다."""
    lines = "\n".join(str(n) for n in range(11))
    bad = {"note": lines}
    for name, label in (
        ("internal", "내부인건비"),
        ("external", "외부인건비"),
        ("equipment", "연구시설·장비·재료비"),
        ("commissioned", "위탁연구비"),
        ("indirect", "과학문화활동비"),
    ):
        out = outcome({name: [{"note": "첫 줄"}, {}, bad]})
        assert f"'{label} 3번째 줄 비고' 칸을" in out.message, out.message


def test_item_names_follow_the_config():
    names = {"labor_external": "외부 인력", "indirect": "문화활동 지원"}
    renamed = [{**c, "name": names.get(c["key"], c["name"])} for c in RAW["categories"]]
    appendix = built(FULL, BudgetSettings.model_validate({**RAW, "categories": renamed}))
    assert [r[1] for r in appendix.tables[0].grid[2:3]] == ["외부 인력"]
    assert "⦁ 문화활동 지원" in headings(appendix)
    text = notes(appendix)
    assert text[3].startswith("※ 외부 인력은 ") and text[-1].startswith("※ 문화활동 지원은 ")


def test_too_many_rows_are_told():
    settings = BudgetSettings.model_validate({**RAW, "max_rows": MAX_ROWS})
    rows = [{"item": f"품목 {n}", "amount": "1"} for n in range(MAX_ROWS)]
    out = outcome({"equipment": rows}, settings)
    assert out.appendix is None and "'연구시설·장비·재료비' 표를 199줄 안으로" in out.message
    # 표마다는 상한 안이지만 칸 전체 수를 넘는다
    many = {
        name: [{"kind": f"{n}", "amount": "1"} for n in range(MAX_ROWS - 1)]
        for name in ("external", "equipment")
    } | {"internal": [{"kind": f"{n}"} for n in range(MAX_ROWS - 1)]}
    many["commissioned"] = [{"task": f"{n}", "total": "1"} for n in range(MAX_ROWS - 1)]
    out = outcome(many, settings)
    assert out.appendix is None and "줄 수를 줄여" in out.message


def test_the_editor_limits_fit_in_the_appendix_limits():
    """화면에서 넣을 수 있는 가장 긴 글·가장 많은 줄(30줄)도 별첨이 된다."""
    long = "가" * 80
    raw = {
        "external": [{"kind": "가" * 40, "note": long, "amount": "1"}] * 30,
        "internal": [{"kind": "가" * 40, "note": long}] * 30,
        "equipment": [{"item": long, "spec": long, "note": long, "amount": "1"}] * 30,
        "commissioned": [{"task": long, "note": long, "total": "1"}] * 30,
        "indirect": [{"item": long, "basis": "가" * 200, "amount": "1"}] * 30,
        "activity": {"advisory": {"basis": "가" * 200, "note": long}},
    }
    assert [len(t.rows) for t in built(raw).tables] == [10, 30, 30, 31, 5, 31, 31]
    assert all(isinstance(t, Table) for t in built(raw).tables)


# ── 연구계획서로 옮긴 뒤의 안내 ─────────────────────────
@pytest.mark.parametrize(
    ("months", "start", "due", "check"),
    [
        ("12", date(2027, 1, 1), date(2027, 12, 31), False),
        ("6", date(2027, 7, 1), date(2028, 6, 30), False),  # 1차년도가 여섯 달
        ("12", date(2027, 7, 1), date(2028, 6, 30), True),
        ("24", date(2027, 1, 1), date(2028, 12, 31), True),
        ("12", date(2027, 1, 15), date(2027, 12, 31), True),  # 달 단위로 떨어지지 않는다
        ("12", None, None, False),
        ("13", None, None, True),  # 날짜가 없어도 한 해를 넘는다
        ("", None, None, False),  # 개월 수를 모르고 날짜도 없다
        ("", date(2027, 1, 15), date(2027, 12, 31), False),  # 1차년도의 달 수도 모른다
        ("열두 달", date(2027, 1, 1), date(2027, 12, 31), False),  # 잘못 친 글
    ],
)
def test_carry_notice(months, start, due, check):
    notice = budget_carry.carry_notice(months, start, due)
    if check:
        assert notice == (
            f"제안서 산출내역(연구기간 {months}개월 기준)을 그대로 옮겼습니다 — 당해연도 기준으로 "
            "고쳐 주십시오."
        )
    else:
        assert notice == budget_carry.CARRIED


def test_carry_notice_says_when_the_plan_used_the_first_year():
    notice = budget_carry.carry_notice(" ", date(2027, 7, 1), date(2028, 6, 30))
    assert "산출내역에 연구기간이 비어 있어 과제의 1차년도 6개월로 계산했습니다" in notice
    assert "그대로" not in notice
