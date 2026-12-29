"""연구보고서 알림 문구와 출처 표기 (ADR 0138)."""

import pytest

from rra.domain.models.final_report import Ref, Reference
from rra.domain.rules import report_notices as rn


def _refs() -> list[Reference]:
    return [
        Reference(id="r1", text="Zebra", source_id="e", lang="en"),
        Reference(id="r2", text="하늘", source_id="b"),
        Reference(id="r3", text="가을", source_id="a"),
        Reference(id="r4", text="  ", source_id="blank"),
        Reference(id="r5", text="나무"),
    ]


def test_reference_numbers_follow_the_printed_order():
    assert rn.reference_numbers(_refs()) == {"a": 1, "b": 3, "e": 4}


def test_citation_page_then_heading_then_number_only():
    numbers = {"a": 1, "b": 3}
    refs = [
        Ref(source="b", block="x", page=14, heading="무시"),
        Ref(source="a", block="y", heading=" 분석 방법 "),
        Ref(source="b", block="z", page=14),
        Ref(source="gone", block="z", page=2),
        Ref(source="a", block="q"),
    ]
    assert rn.citation(refs, numbers) == "[3, 14쪽; 1, 분석 방법; 1]"
    assert rn.citation(refs[3:4], numbers) == ""
    assert rn.citation([], numbers) == ""


@pytest.mark.parametrize("code", rn.CODES)
def test_every_message_is_complete(code):
    made = rn.notice(code, 2, ["표 1.1"])
    assert "{" not in made.message and made.message.endswith((".", "1.1"))
    assert made.count == 2


def test_long_name_lists_are_shortened_but_kept():
    names = [f"칸{i}" for i in range(rn.MAX_NAMES + 3)]
    made = rn.notice("blank_fields", 0, [*names, "칸0"])
    assert made.count == len(names) and made.names == tuple(names)
    assert made.message.endswith("외 3개") and f"칸{rn.MAX_NAMES}" not in made.message
