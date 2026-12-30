"""문장 검사를 재는 묶음 (ADR 0137) — 옳은 문장을 얼마나 살리고 틀린 문장을 얼마나 놓치는가.

모두 지어낸 글이다. `first` 는 그 묶음을 처음 쟀을 때의 값(그때의 규칙) — 규칙을 맞추기 전의 값이라
보지 않은 글에서 얼마나 되는지는 이쪽이 말해 준다. 아래 표는 지금 값이고, 나빠지면 실패한다.

`advice` 는 `good` 가운데 원문의 사실에서 끌어낸 제안이다 — 틀린 문장은 아니지만 원문에 없으므로
"원문에는 없는 제안입니다" 가 늘 붙어야 한다. 옳은 문장의 표시는 이것을 뺀 것으로 센다.
셈한 값도 같다 — 전에는 버리던 문장을 "자료의 숫자로 셈한 값입니다" 로 표시하고 남기므로
`computed` 에 따로 센다("원문에 늘어놓은 것을 센 수입니다" 도). 값은 같고 글자만 다른 수
(`written`)도 따로 센다. 수는 ADR 에 적는다. set7 뒤의 묶음은 셈한 문장이 일부러 많다.

**규칙만의 값이다.** 표시는 확실한 것과 의심으로 나뉜다. 의심은 견주는 AI(`report_compare`)가 같다고
하면 보이지 않는다. 뜻을 읽어야 아는 것(일부↔전체, 말의 방향, 원문에 없는 대상)은 AI 에 넘겼으므로
틀린 문장을 놓치는 수도 규칙만의 값이다 — AI 까지 더한 값은 실제 AI 로만 잴 수 있다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import NamedTuple

import pytest

from rra.domain.models.final_report_settings import OutlineSettings, WritingSettings
from rra.domain.rules import report_writing as rw
from rra.domain.rules.source_outline import Placed, all_units
from tests.tools.report_docs import doc

FOLDER = Path(__file__).parents[1] / "fixtures" / "final_report"
CFG = WritingSettings()
APART = ("computed", "counted", "written")  # 틀렸다는 뜻이 아닌 표시 — 따로 센다
# 묶음 → (살린 옳은 문장의 아래 끝, 확실한 표시·모든 표시가 붙은 옳은 문장의 위 끝,
#          알림 없이 남은 틀린 문장의 위 끝)
NOW = {
    "reviewer": (45, 3, 9, 4),
    "set1": (60, 0, 14, 7),
    "set2": (30, 1, 7, 13),
    "set3": (30, 0, 7, 9),
    "set4": (30, 1, 5, 13),
    "set5": (30, 1, 6, 10),
    "set6": (30, 0, 5, 19),
    "set7": (39, 1, 8, 0),
    "set8": (32, 0, 6, 1),
    "set9": (29, 4, 8, 2),
    # 규칙을 고정한 뒤에 쓴 묶음 — 처음 잰 값은 28
    "set10": (29, 2, 8, 6),
    # 세는 단위 없는 수와 대상이 다른 비율 — 처음 잰 값은 22·8·0
    "set11": (22, 3, 6, 0),
}


class Rates(NamedTuple):
    good: int
    kept: int
    sure: int  # 확실한 표시가 붙은 옳은 문장 (제안·셈한 값 제외)
    marked: int  # 의심까지
    computed: int  # "자료의 숫자로 셈한 값" 이 붙은 옳은 문장 — 버리던 것을 표시하고 남긴다
    written: int  # "숫자나 단위를 원문과 다르게 적었습니다" 가 붙은 옳은 문장 — 값은 같다
    untold: int  # 제안인데 "원문에는 없는 제안" 이 붙지 않은 것
    bad: int
    quiet: int  # 알림 없이 남은 틀린 문장


def measure(name: str) -> Rates:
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
    advice = {rw._clean(t) for t in data["advice"]}
    found = [[d for _, ds in c.checks for d in ds] for c in kept if not advice & set(c.kept)]
    told = [c for c in kept if advice & set(c.kept)]
    return Rates(
        len(good),
        len(kept),
        sum(any(d.sure for d in ds if d.code not in APART) for ds in found),
        sum(any(d.code not in APART for d in ds) for ds in found),
        sum(any(d.code in ("computed", "counted") for d in ds) for ds in found),
        sum(any(d.code == "written" for d in ds) for ds in found),
        len(advice) - sum(any(d.code == "advice" for _, ds in c.checks for d in ds) for c in told),
        len(bad),
        len(quiet),
    )


@pytest.mark.parametrize("name", NOW)
def test_rates_do_not_get_worse(name):
    now = measure(name)
    low, sure, marked, quiet = NOW[name]
    assert now.kept >= low and now.sure <= sure and now.marked <= marked, now
    assert now.quiet <= quiet and now.untold == 0, now


def test_conditions_for_switching_on():
    """검토자의 묶음 — 옳은 문장 90% 이상을 살리고, 틀린 문장을 알림 없이 남기는 것이 10% 아래."""
    now = measure("reviewer")
    assert (now.good, now.bad) == (45, 49)
    assert now.kept / now.good >= 0.9 and now.quiet / now.bad < 0.1


def test_marks_are_not_on_most_sentences():
    """옳은 문장에 붙은 표시 30% 이하 — 거의 다 붙으면 아무도 보지 않는다. AI 가 지울 수 없는
    확실한 표시는 5% 이하여야 한다."""
    found = [measure(name) for name in NOW]
    kept = sum(m.kept for m in found)
    assert sum(m.marked for m in found) / kept <= 0.3
    assert sum(m.sure for m in found) / kept <= 0.05


def test_every_sample_file_is_measured():
    assert {p.stem.removeprefix("sentences_") for p in FOLDER.glob("sentences_*.json")} == set(NOW)
