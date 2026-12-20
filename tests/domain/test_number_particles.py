"""숫자 뒤 조사 — "청구항 2을"처럼 숫자 읽기에 맞지 않는 조사가 화면 문구에 나오지 않게.

숫자를 끼우는 문구는 조사가 숫자 읽기와 상관없는 꼴("청구항 2번을", "n건", "n개") 로 쓴다. 숫자 자리
(`{n}`·`${i + 1}`·`{count}` …) 바로 뒤에 을·를·이·가·은·는·과·와·으로·로 가 붙은 문구를 서버와 웹
소스에서 찾는다(작성 가이드 본문·시험·설명 주석은 뺀다)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from rra.domain.models.patents import PatentsSettings, SpecContent
from rra.domain.rules import patents
from rra.domain.rules.project_docs import GuardRejected

ROOT = Path(__file__).parents[2]
# 숫자가 들어가는 자리 이름 — n·i + 1·count·total·num·seq·index …
_NUMERIC_SLOT = r"\$?\{\s*(?:[\w.]*\.)?(?:n|i\s*\+\s*1|count|total|num|seq|index|idx|no)\s*\}"
_PARTICLE = re.compile(_NUMERIC_SLOT + r"(?:을|를|이|가|은|는|과|와|으로|로)(?![가-힣])")
_DIGIT_PARTICLE = re.compile(r"\d(?:을|를|이|가|은|는|과|와|으로|로)(?![가-힣])")


def _sources():
    for path in (ROOT / "src" / "rra").rglob("*.py"):
        yield path
    for ext in ("*.ts", "*.tsx"):
        for path in (ROOT / "web" / "src").rglob(ext):
            if ".test." in path.name or path.name == "content.tsx":
                continue
            yield path


def test_no_numeric_slot_followed_by_a_particle():
    found = []
    for path in _sources():
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith(("#", "//", "*", "/*")):
                continue
            if _PARTICLE.search(line):
                found.append(f"{path.relative_to(ROOT)}:{no}: {line.strip()}")
    assert not found, "숫자 자리 뒤 조사:\n" + "\n".join(found)


@pytest.mark.parametrize("n", range(1, 21))
def test_bad_claim_message_reads_for_every_number(n):
    text = patents.BAD_CLAIM.format(n=n)
    assert f"청구항 {n}번을" in text and not _DIGIT_PARTICLE.search(text)


def test_guard_spec_refusal_uses_the_message():
    current = SpecContent(
        claims=[{"n": 1, "kind": "independent", "text": "지어낸 장치."}]
    ).model_dump(mode="json")
    claims = [
        {"kind": "independent", "text": "지어낸 장치."},
        {"kind": "dependent", "refers": 5, "text": "지어낸 장치의 부품."},
    ]
    with pytest.raises(GuardRejected) as caught:
        patents.guard_spec(current, {"claims": claims}, settings=PatentsSettings(), now_iso="t")
    assert "청구항 2번을 확인해 주십시오" in str(caught.value)
