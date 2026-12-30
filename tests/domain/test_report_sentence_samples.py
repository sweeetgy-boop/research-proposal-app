"""문장 검사를 재는 묶음 (ADR 0137) — 옳은 문장을 얼마나 살리고 틀린 문장을 얼마나 놓치는가.

모두 지어낸 글이다. `first` 는 그 묶음을 처음 쟀을 때의 값(그때의 규칙) — 규칙을 맞추기 전의 값이라
보지 않은 글에서 얼마나 되는지는 이쪽이 말해 준다. 아래 표는 지금 값이고, 나빠지면 실패한다.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rra.domain.models.final_report_settings import OutlineSettings, WritingSettings
from rra.domain.rules import report_writing as rw
from rra.domain.rules.source_outline import Placed, all_units
from tests.tools.report_docs import doc

FOLDER = Path(__file__).parents[1] / "fixtures" / "final_report"
CFG = WritingSettings()
# 묶음 → (살린 옳은 문장의 아래 끝, 표시가 붙은 옳은 문장의 위 끝, 알림 없이 남은 틀린 문장의 위 끝)
NOW = {
    "reviewer": (45, 29, 0),
    "set1": (58, 32, 1),
    "set2": (30, 18, 0),
    "set3": (30, 23, 0),
    "set4": (30, 21, 1),
    "set5": (30, 22, 1),
    "set6": (30, 22, 6),
}


def measure(name: str) -> tuple[int, int, int, int, int]:
    """(옳은 문장, 살린 것, 그중 표시, 틀린 문장, 알림 없이 남은 것)."""
    data = json.loads((FOLDER / f"sentences_{name}.json").read_text("utf-8"))
    docs = {"src1": doc("1. 점검", *data["sources"])}
    spot = Placed("s", tuple(all_units(docs, OutlineSettings())), ())
    bundle = rw.Bundle(tuple(rw.passages(spot, docs, ())))

    def ask(refs: list[int], text: str) -> rw.Checked:
        return rw.check(rw.Answer(rw._clean(text), tuple(f"p{n}" for n in refs)), bundle, (), CFG)

    good = [ask(refs, text) for refs, text in data["good"]]
    kept = [c for c in good if c.kept and not c.dropped]
    bad = [ask(refs, text) for refs, text, _ in data["bad"]]
    quiet = [c for c in bad if set(c.kept) - {s for s, _ in c.checks}]
    return len(good), len(kept), sum(bool(c.checks) for c in kept), len(bad), len(quiet)


@pytest.mark.parametrize("name", NOW)
def test_rates_do_not_get_worse(name):
    _, kept, marked, _, quiet = measure(name)
    low, high, most = NOW[name]
    assert kept >= low and marked <= high and quiet <= most, (kept, marked, quiet)


def test_conditions_for_switching_on():
    """검토자의 묶음 — 옳은 문장 90% 이상을 살리고, 틀린 문장을 알림 없이 남기는 것이 10% 아래."""
    good, kept, _, bad, quiet = measure("reviewer")
    assert (good, bad) == (45, 49)
    assert kept / good >= 0.9 and quiet / bad < 0.1


def test_every_sample_file_is_measured():
    assert {p.stem.removeprefix("sentences_") for p in FOLDER.glob("sentences_*.json")} == set(NOW)
