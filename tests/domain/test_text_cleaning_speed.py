"""글 정리(강조 기호·자료 태그)가 이상한 글에서도 글 길이에 비례하는 시간만 쓰고, 결과는 전과 같다
(ADR 0132). 글자가 되풀이되는 글 하나로 서버가 멈추던 것을 막는다.

시간은 절대값이 아니라 글이 두 배일 때의 비율로 본다 — CI 가 느려도 흔들리지 않게.
"""

from __future__ import annotations

import random
import re
import time

import pytest

from rra.domain.rules import emphasis
from rra.domain.rules.llm_output import clean_sentence, strip_doc_fragments

# ── 고치기 전의 식 (결과가 같은지 견주는 기준) ──
OLD_PAIR = re.compile(r"\*{2,}([^\n*][^\n]*?)\*{2,}")
OLD_PUNCT = re.compile(r"\s+([,.;:!?)\]])")
SPACES = re.compile(r"[ \t]{2,}")
_ID = r"[^\"<>()\\\s]+"
_B = r"(?:full_text|summary|abstract)"
OLD_TAGS = re.compile(
    rf'\s?\(?\\?<doc id="{_ID}"(?: basis="{_B}")?>\)?'
    rf'|\s?\(basis="{_B}" id="{_ID}"\)'
    rf'|\s?\(id="{_ID}" basis="{_B}"\)'
    rf"|\s?\((?:文档ID|doc_?id|문서\s?ID|출처|근거|id)\s*[:：]\s*[A-Za-z]+:{_ID}"
    rf"(?:\s*,\s*[A-Za-z]+:{_ID})*\s*\)"
    rf"|\s?\\?</doc>"
)


def old_extract(raw: str) -> tuple[str, list[str]]:
    if "**" not in raw:
        return raw, []
    found: list[str] = []

    def unwrap(m):
        found.append(m.group(1).strip(" \t*"))
        return m.group(1)

    plain = re.sub(r"\*{2,}", "", OLD_PAIR.sub(unwrap, raw))
    plain = OLD_PUNCT.sub(r"\1", SPACES.sub(" ", plain)).strip()
    phrases: list[str] = []
    for phrase in found:
        phrase = SPACES.sub(" ", re.sub(r"\*{2,}", "", phrase)).strip()
        if phrase and phrase in plain and phrase not in phrases:
            phrases.append(phrase)
    return plain, phrases


def test_extract_gives_the_same_result_as_before():
    rng = random.Random(1)
    parts = [
        "*",
        "**",
        "**",
        "***",
        " ",
        "  ",
        "\t",
        "\n",
        "\u3000",
        "가",
        "나다",
        "a",
        ",",
        ".",
        ")",
    ]
    seen = 0
    for _ in range(60_000):
        text = "".join(rng.choices(parts, k=rng.randint(1, 16)))
        got = emphasis.extract(text)
        assert got == old_extract(text), repr(text)
        seen += len(got[1]) > 1
    assert seen > 500  # 구절이 여럿인 글도 충분히 견줬다


def test_source_marks_are_found_as_before():
    rng = random.Random(2)
    parts = ["a:", "b:", "x", "1", ",", ",", " ", "\n", ":", "-"]
    hit = 0
    for _ in range(120_000):
        inner = "".join(rng.choices(parts, k=rng.randint(1, 13)))
        text = f"글 (출처: {inner}) 끝 (id:{inner[::-1]})"
        want = OLD_TAGS.sub("", text)
        assert strip_doc_fragments(text)[0] == want, repr(text)
        hit += want != text
    assert hit > 1000


def test_document_tags_are_found_as_before():
    rng = random.Random(3)
    parts = ['<doc id="a:1"', ' basis="summary"', ">", "</doc>", "\\", "(", ")", " ", "가", "글"]
    parts += [
        '(basis="abstract" id="b"',
        '(id="c" basis="full_text"',
        "(doc_id: a:1",
        "(docid：b:2",
    ]
    parts += [
        "(文档ID: c:3",
        "(문서 ID: d:4",
        "(문서ID :e:5",
        "(근거:f:6",
        "(id: g:7",
        ", h:8",
        "doc",
    ]
    hit = 0
    for _ in range(60_000):
        text = "".join(rng.choices(parts, k=rng.randint(1, 8)))
        want = OLD_TAGS.sub("", text)
        assert strip_doc_fragments(text)[0] == want, repr(text)
        hit += want != text
    assert hit > 1000


def seconds(work) -> float:
    best = 9e9
    for _ in range(3):
        start = time.process_time()
        work()
        best = min(best, time.process_time() - start)
    return best


SHAPES = {
    "stars": lambda n: "*" * n,
    "stars_then_text": lambda n: "*" * (n // 2) + "가" * (n // 2),
    "lines": lambda n: "**가**" + "\n" * n + "a",
    "phrases": lambda n: "".join(f"**{i} 말** " for i in range(n // 10)),
    "phrases_not_in_text": lambda n: "".join(f"**{i} ,말** " for i in range(n // 10)),
    "single_stars": lambda n: "**" + "* " * (n // 2),
    "sources": lambda n: "(출처: " + "a:b," * (n // 4),
    "sources_spaced": lambda n: "(출처: " + "a:b, " * (n // 5),
    "source_opens": lambda n: "(출처: " * (n // 5),
}


@pytest.mark.parametrize("shape", SHAPES)
def test_time_grows_with_the_length_only(shape):
    make = SHAPES[shape]
    small, big = make(100_000), make(200_000)
    # 비례하면 2배, 제곱이면 4배. 아주 짧은 시간은 재는 오차가 커서 바닥을 둔다
    assert seconds(lambda: clean_sentence(big)) < 3 * seconds(lambda: clean_sentence(small)) + 0.05
