"""본문 강조(굵은 글씨) — 모델이 `**구절**` 로 표시한 중요한 구절의 순수 규칙 (ADR 0074).

흐름: 모델 출력의 `**…**` → 파싱 때 기호를 떼고(`extract`) 문장 글(`Sentence.text`)은 기호 없는
글로, 굵게 할 구절은 `Sentence.bold`(구절 문자열 목록)로 따로 둔다. 그래서 글자 수 상한·중복·
근거·수치 검증·검토·복사는 전부 기호 없는 글로 돈다. 화면과 HWPX 는 내보낼 때 `shown` 이 돌려준
구절만 굵게 한다 — 저장된 값이 규칙을 넘어도 나가는 쪽에서 한 번 더 잘라 낸다.

규칙(상수):
- 한 곳은 한 구절: 2~40자, 문장 길이의 60% 이하, 줄바꿈 없음, 글자·숫자가 있어야 한다.
  문장 전체는 안 된다.
- 문단(화면·HWPX 에서 문장 하나가 "○" 단락 하나)당 최대 2곳.
- 한 항목(섹션) 전체로는 문단 수(문단이 하나면 2곳)를 넘지 않는다 — 넘으면 문단마다 첫 구절만
  남긴다(모델이 문장마다 두 곳씩 표시해 온통 굵어지는 것을 막는다).
- 제목·과제유형(선택 칸)은 굵게 하지 않는다. 앱이 만든 확정 문장(origin app)도 제외.
- 짝이 안 맞는 `**` 는 지운다(일반 글씨). 구절이 글 안에 없으면(편집으로 사라짐) 굵게 하지 않는다.
- 문서 전체에서 같은 구절은 처음 한 번만 굵게 한다(`shown_all`) — 같은 목표 수치가 항목마다 굵게
  되풀이되지 않게. "같은 구절" = 공백을 뺀 글이 같거나 한쪽이 다른 쪽을 품는 것(4자 이상일 때).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from rra.domain.models import Section, Sentence

MARK = "**"
MAX_PER_PARAGRAPH = 2
MIN_PHRASE_CHARS = 2
MAX_PHRASE_CHARS = 40
MAX_SHARE = 0.6  # 구절 길이 / 문장 길이 상한 (문장 전체 금지)
# 굵게 하지 않는 항목 — 연구과제명(제목)·과제유형(선택 칸 설명, 양식에 들어가지 않는다)
EXCLUDED_SECTIONS: frozenset[str] = frozenset({"title", "task_type"})

# 별표·공백이 길게 이어진 글에서도 글 길이에 비례하는 시간만 쓴다 — 이어진 묶음의 첫 자리에서만
# 찾기 시작하고(`(?<!…)`) 되돌아가지 않는다(`++`). 결과는 그런 제한이 없던 식과 같다
_PAIR = re.compile(r"(?<!\*)\*{2,}+([^\n*][^\n]*?)\*{2,}+")
_STARS = re.compile(r"\*{2,}")
_SPACES = re.compile(r"[ \t]{2,}")
_SPACE_BEFORE_PUNCT = re.compile(r"(?<!\s)\s++([,.;:!?)\]])")
_WORDY = re.compile(r"[0-9A-Za-z가-힣]")


def strip_marks(text: str) -> str:
    """강조 기호(`**`, 별표 둘 이상)를 지운 글. 안의 글자는 남긴다."""
    return _STARS.sub("", text or "")


def extract(text: str) -> tuple[str, list[str]]:
    """`**구절**` 표시가 든 글 → (기호 없는 글, 구절 목록). 짝이 안 맞는 기호는 지운다.

    구절은 앞뒤 공백·남은 별표를 떼고, 기호 없는 글 안에 그대로 있는 것만 돌려준다(순서 유지,
    같은 구절은 한 번). 길이·개수 규칙은 `valid_phrases`·`shown` 이 본다.
    """
    raw = text or ""
    if MARK not in raw:
        return raw, []
    found: list[str] = []

    def unwrap(m: re.Match[str]) -> str:
        inner = m.group(1)
        found.append(inner.strip(" \t*"))
        return inner

    plain = strip_marks(_PAIR.sub(unwrap, raw))
    plain = _SPACE_BEFORE_PUNCT.sub(r"\1", _SPACES.sub(" ", plain)).strip()
    phrases: dict[str, None] = {}
    at = 0  # 구절은 글에 나온 순서다 — 앞 구절의 자리부터 찾는다
    for phrase in found:
        phrase = _SPACES.sub(" ", strip_marks(phrase)).strip()
        # 글에서는 문장부호 앞 공백이 지워졌다 — 그런 공백이 든 구절은 글 안에 있을 수 없다
        if not phrase or phrase in phrases or _SPACE_BEFORE_PUNCT.search(phrase):
            continue
        here = plain.find(phrase, at)
        if here < 0:
            here = plain.find(phrase)
        if here >= 0:
            phrases[phrase] = None
            at = here
    return plain, list(phrases)


def _phrase_ok(text: str, phrase: str) -> bool:
    if not MIN_PHRASE_CHARS <= len(phrase) <= MAX_PHRASE_CHARS:
        return False
    if "\n" in phrase or not _WORDY.search(phrase) or phrase not in text:
        return False
    body = text.strip().rstrip(".。 ")
    return len(phrase) <= len(body) * MAX_SHARE


def valid_phrases(text: str, phrases: Iterable[str]) -> list[str]:
    """문장 하나에서 굵게 해도 되는 구절 — 한 구절 규칙을 지키고 서로 겹치지 않는 앞쪽
    MAX_PER_PARAGRAPH 개. 규칙을 넘는 표시는 버린다(일반 글씨)."""
    kept: list[str] = []
    taken: list[tuple[int, int]] = []
    for phrase in phrases:
        if not isinstance(phrase, str) or phrase in kept or not _phrase_ok(text, phrase):
            continue
        start = text.find(phrase)
        end = start + len(phrase)
        if any(start < b and a < end for a, b in taken):
            continue
        kept.append(phrase)
        taken.append((start, end))
        if len(kept) >= MAX_PER_PARAGRAPH:
            break
    return kept


def shown(key: str, sentences: Sequence[Sentence]) -> list[list[str]]:
    """섹션 하나에서 실제로 굵게 보일 구절 — 문장 순서대로. 화면·HWPX 가 이 값만 쓴다."""
    if key in EXCLUDED_SECTIONS:
        return [[] for _ in sentences]
    per = [
        [] if s.origin == "app" else valid_phrases(s.text, getattr(s, "bold", None) or [])
        for s in sentences
    ]
    # 항목 전체로는 문단 수(문단이 하나면 2곳)를 넘지 않는다 — 넘으면 문단마다 첫 구절만
    if sum(len(p) for p in per) > max(len(sentences), MAX_PER_PARAGRAPH):
        per = [p[:1] for p in per]
    return per


REPEAT_MIN_CHARS = 4  # 이보다 짧은 구절은 글이 똑같을 때만 "같은 구절" 로 본다


def _norm(phrase: str) -> str:
    return re.sub(r"\s+", "", phrase)


def _repeated(phrase: str, seen: list[str]) -> bool:
    """앞에서 이미 굵게 한 구절과 같은가 — 공백을 뺀 글이 같거나, 4자 이상이고 한쪽이 다른 쪽을
    품는다("정확도 95% 이상" 과 "95% 이상")."""
    key = _norm(phrase)
    for old in seen:
        if key == old:
            return True
        if min(len(key), len(old)) >= REPEAT_MIN_CHARS and (key in old or old in key):
            return True
    return False


def shown_all(sections: Sequence[Section]) -> dict[str, list[list[str]]]:
    """문서 전체에서 실제로 굵게 보일 구절 — 섹션 키 → 문장별 구절. 섹션마다 `shown` 규칙을 건 뒤,
    문서 순서로 같은 구절은 처음 한 번만 남긴다. 화면(초안·버전)과 HWPX 가 이 값을 쓴다."""
    seen: list[str] = []
    out: dict[str, list[list[str]]] = {}
    for sec in sections:
        per: list[list[str]] = []
        for phrases in shown(sec.key, sec.sentences):
            kept: list[str] = []
            for phrase in phrases:
                if _repeated(phrase, seen):
                    continue
                kept.append(phrase)
                seen.append(_norm(phrase))
            per.append(kept)
        out[sec.key] = per
    return out


# 굵게가 빠지는 까닭 (편집 화면 — ADR 0132). 규칙은 위와 같고 여기서는 어느 규칙인지만 가린다
DROP_MESSAGES: dict[str, str] = {
    "bold_too_short": f"굵게는 {MIN_PHRASE_CHARS}자 이상인 구절에만 할 수 있습니다.",
    "bold_too_long": f"굵게는 한 구절에 {MAX_PHRASE_CHARS}자까지입니다.",
    "bold_whole": f"굵게는 문단 길이의 {int(MAX_SHARE * 100)}%를 넘을 수 없습니다.",
    "bold_paragraph_limit": f"굵게는 한 문단에 {MAX_PER_PARAGRAPH}곳까지입니다.",
    "bold_cell_limit": "이 항목에 굵은 글씨가 많아 문단마다 앞의 한 곳만 남깁니다.",
    "bold_repeated": "앞에서 이미 굵게 한 말이라 처음 한 번만 굵게 합니다.",
    "bold_app_text": "앱이 쓴 문장은 굵게 하지 않습니다. 글을 고치면 굵게 할 수 있습니다.",
    "bold_not_first": "같은 말이 문단 앞에 또 있습니다. 굵게는 그 말의 첫 자리에만 할 수 있습니다.",
    "bold_not_allowed": "이 칸은 한글 파일에서 굵은 글씨를 쓰지 않습니다.",
}


def drop_reason(
    key: str, sentence: Sentence, phrase: str, wanted: Sequence[str], elsewhere: Iterable[str]
) -> str:
    """`shown_all` 이 이 구절을 뺀 까닭(`DROP_MESSAGES` 의 key). wanted = 그 문장에 표시된 구절
    (자리 순서), elsewhere = 문서의 다른 자리에서 실제로 굵게 나가는 구절."""
    if key in EXCLUDED_SECTIONS:
        return "bold_not_allowed"
    if sentence.origin == "app":
        return "bold_app_text"
    if len(phrase) > MAX_PHRASE_CHARS or "\n" in phrase:
        return "bold_too_long"
    if len(phrase) < MIN_PHRASE_CHARS or not _WORDY.search(phrase):
        return "bold_too_short"
    if not _phrase_ok(sentence.text, phrase):
        return "bold_whole"
    if phrase not in valid_phrases(sentence.text, wanted):
        return "bold_paragraph_limit"
    if _repeated(phrase, [_norm(p) for p in elsewhere]):
        return "bold_repeated"
    return "bold_cell_limit"


def _with_bold(section: Section, per: list[list[str]]) -> Section:
    if all(list(getattr(s, "bold", [])) == p for s, p in zip(section.sentences, per, strict=True)):
        return section
    sentences = [
        s.model_copy(update={"bold": p}) for s, p in zip(section.sentences, per, strict=True)
    ]
    return section.model_copy(update={"sentences": sentences})


def settle_section(section: Section) -> Section:
    """저장용 — 섹션 하나의 `bold` 를 `shown` 결과로 맞춘다(다시 쓰기 후보처럼 섹션만 있을 때).
    글은 건드리지 않는다."""
    return _with_bold(section, shown(section.key, section.sentences))


def settle(sections: Iterable[Section]) -> list[Section]:
    """저장용 — 문서 전체의 `bold` 를 `shown_all` 결과로 맞춘다(같은 구절은 처음 한 번만)."""
    listed = list(sections)
    per = shown_all(listed)
    return [_with_bold(sec, per[sec.key]) for sec in listed]


def clear_section(section: Section) -> Section:
    """강조를 끈 설정 — 모델이 표시했어도 구절을 비운다."""
    if not any(getattr(s, "bold", None) for s in section.sentences):
        return section
    return section.model_copy(
        update={"sentences": [s.model_copy(update={"bold": []}) for s in section.sentences]}
    )


def carry(phrases: Iterable[str], new_text: str) -> list[str]:
    """문장 글이 바뀔 때(직접 수정·검토 수정안) 이어받을 구절 — 새 글에 그대로 남은 것만."""
    return valid_phrases(new_text, phrases)


def segments(text: str, phrases: Iterable[str]) -> list[tuple[str, bool]]:
    """글을 (조각, 굵게 여부) 로 나눈다 — 구절마다 첫 번째 나온 자리, 겹치면 앞의 것만.
    이어 붙이면 원래 글과 같다."""
    spans: list[tuple[int, int]] = []
    for phrase in phrases:
        if not phrase:
            continue
        start = text.find(phrase)
        if start < 0:
            continue
        end = start + len(phrase)
        if any(start < b and a < end for a, b in spans):
            continue
        spans.append((start, end))
    out: list[tuple[str, bool]] = []
    pos = 0
    for start, end in sorted(spans):
        if start > pos:
            out.append((text[pos:start], False))
        out.append((text[start:end], True))
        pos = end
    if pos < len(text) or not out:
        out.append((text[pos:], False))
    return out


def count(sections: Iterable[Section]) -> dict[str, int]:
    """항목별 굵게 보일 곳 수 (0 인 항목은 뺀다) — 기록·보고용, 본문 없음."""
    out: dict[str, int] = {}
    for key, per in shown_all(list(sections)).items():
        n = sum(len(p) for p in per)
        if n:
            out[key] = n
    return out


INSTRUCTION = (
    "[강조 표시] 이 항목에서 심사자가 꼭 봐야 할 구절만 **구절** 처럼 별표 두 개로 감싼다. "
    "대상: 핵심 수치·목표값, 기존 과제와의 차별점, 최종 결과물, 기대효과의 결론. "
    "규칙: 한 문장에 최대 2곳, 항목 전체로 1~3곳 정도. 한 곳은 2~40자의 짧은 구절 하나 "
    "(문장 전체·절반 넘는 길이는 안 됨). 표시할 것이 없으면 표시하지 않는다. "
    "과제명·기관명·자료 제목은 표시하지 않는다. 별표는 text 안에서만 쓰고 반드시 짝을 맞춘다."
)
