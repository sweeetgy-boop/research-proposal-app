"""[특허 출원 완료] 표시 판정 (E1, ADR 0104 덧붙임) — 순수 함수 표 시험.

문서 종류 조합 × 표시(없음·이 과제의 것·같은 id 다른 과제의 것) → (특허 문서 있음, 출원 완료).
"""

from __future__ import annotations

from datetime import date
from itertools import combinations

import pytest

from rra.domain.models.patent_filing import FILING_CONFIRM, FilingMark, FilingStatus
from rra.domain.rules import patent_filing as rules

PID = "p-aaaaaaaaaaaa"
CREATED = "2026-12-01T00:00:00+00:00"
PATENT_KINDS = ("prior_art", "invention_disclosure", "patent_spec")
OTHER_KINDS = ("proposal", "research_plan", "expected_outcomes", "promo", "report")
ON = date(2026, 12, 21)


def mark(project_id: str = PID, created: str = CREATED) -> FilingMark:
    return FilingMark(project_id=project_id, project_created_at=created, filed_on=ON)


KIND_SETS = [
    ((), False),
    (("proposal",), False),
    (OTHER_KINDS, False),
    *[((k,), True) for k in PATENT_KINDS],
    *[(pair, True) for pair in combinations(PATENT_KINDS, 2)],
    (PATENT_KINDS, True),
    (("proposal", "patent_spec"), True),
    (("research_plan", "expected_outcomes", "prior_art"), True),
]
MARKS = [
    (None, False),
    (mark(), True),
    (mark(created="2026-12-02T00:00:00+00:00"), False),  # 지운 뒤 같은 id 로 다시 생긴 과제
    (mark(project_id="p-bbbbbbbbbbbb"), False),  # 다른 과제의 표시
]


@pytest.mark.parametrize(("kinds", "has_docs"), KIND_SETS)
@pytest.mark.parametrize(("stored", "filed"), MARKS)
def test_filing_state_table(kinds, has_docs, stored, filed):
    assert rules.filing_state(kinds, stored, PID, CREATED) == (has_docs, filed)
    st = rules.status(kinds, stored, PID, CREATED)
    assert st == FilingStatus(has_patent_docs=has_docs, filed=filed, filed_on=ON if filed else None)


def test_has_patent_docs_reads_any_iterable():
    assert rules.has_patent_docs(iter(["report", "prior_art"])) is True
    assert rules.has_patent_docs(set()) is False
    assert rules.has_patent_docs(["PRIOR_ART", "patent"]) is False  # 정확한 종류 이름만


def test_mark_applies_with_empty_created_at_on_both_sides():
    """만든 시각이 비어 있는 옛 과제 — 같은 id 의 빈 값끼리는 이 과제의 것."""
    assert rules.mark_applies(mark(created=""), PID, "") is True
    assert rules.mark_applies(mark(created=""), PID, CREATED) is False
    assert rules.mark_applies(None, PID, "") is False


def test_new_mark_keeps_only_the_date_and_the_project():
    m = rules.new_mark(PID, CREATED, ON)
    assert m.model_dump(mode="json") == {
        "project_id": PID,
        "project_created_at": CREATED,
        "filed_on": "2026-12-21",
    }
    assert set(FilingMark.model_fields) == {"project_id", "project_created_at", "filed_on"}


def test_unknown_stored_keys_are_ignored_not_kept():
    """나중 버전이 더한 칸이 있어도 읽힌다 — 출원번호 같은 값은 모델에 없다."""
    m = FilingMark.model_validate(
        {"project_id": PID, "project_created_at": CREATED, "filed_on": "2026-12-21", "no": "x"}
    )
    assert "no" not in m.model_dump()


def test_confirm_text():
    assert FILING_CONFIRM == "출원 완료로 표시하면 홍보문에서 출원 전 주의가 사라집니다."


def test_unreadable_state_is_caution():
    """읽지 못하면 출원 전으로 본다 — (특허 문서 있음, 출원 완료 아님)."""
    assert rules.UNREADABLE_STATE == (True, False)
