"""예상 성과(안)에서 특허 후보를 골랐는가 (E1 — 홍보문 "출원 전 주의" 조건) — 순수 함수."""

from __future__ import annotations

import pytest

from rra.domain.rules.outcomes import chose_patent


def content(*cands: tuple[str, str], chosen: list[str]) -> dict:
    return {
        "candidates": [
            {"id": cid, "branch": branch, "title": f"지어낸 {branch} 후보"} for cid, branch in cands
        ],
        "chosen": chosen,
    }


BOTH = (("patent-1", "patent"), ("paper-1", "paper"))


@pytest.mark.parametrize(
    ("docs", "expected"),
    [
        ([], False),  # 문서 없음
        ([content(*BOTH, chosen=["patent-1"])], True),  # 특허를 고름
        ([content(*BOTH, chosen=["paper-1"])], False),  # 논문만 고름
        ([content(*BOTH, chosen=[])], False),  # 고르지 않음
        ([content(*BOTH, chosen=["patent-1", "paper-1"])], True),
        ([content(("paper-1", "paper"), chosen=["paper-1"])], False),
        # 고른 id 가 후보에 없으면(손상) 세지 않는다
        ([content(("paper-1", "paper"), chosen=["patent-9"])], False),
        # 여러 문서 가운데 하나라도
        ([content(*BOTH, chosen=[]), content(*BOTH, chosen=["patent-1"])], True),
        ([None, {}, {"candidates": "깨짐"}], False),  # 모양이 깨진 문서
    ],
)
def test_chose_patent(docs, expected):
    assert chose_patent(docs) is expected


def test_reads_a_generator_once():
    assert chose_patent(c for c in [content(*BOTH, chosen=["patent-1"])]) is True


def test_unreadable_linked_doc_counts_as_chosen():
    """연결돼 있는데 읽지 못한 예상 성과 문서가 있으면 주의 쪽으로(True)."""
    assert chose_patent([], unreadable=1) is True
    assert chose_patent([content(*BOTH, chosen=["paper-1"])], unreadable=2) is True
    assert chose_patent([content(*BOTH, chosen=["paper-1"])], unreadable=0) is False
