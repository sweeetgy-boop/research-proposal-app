"""현황 사진의 순수 규칙 (ADR 0086, 계약 docs/contracts/site-photos.md).

- 이름표·번호: 묶음 유형에 따라 머리 기호((가)(나)… / ①②…)를 붙이고, "사진 n" 은 문서에 나오는
  순서(항목 순서 → 항목 안 위치 → 넣은 순서)로 매긴다. 번호는 저장하지 않는다.
- 본문 표시 "(사진 n)": 정식 꼴은 문장 끝 괄호 하나다. 다른 괄호·띄어쓰기는 정식 꼴로 고치고,
  없는 번호는 지우고, 설명·입력·근거에 없는 수치·장소가 든 AI 문장에서는 표시를 뗀다. "사진 1에서
  보듯"처럼 문장 성분으로 쓴 AI 문장은 버린다(표시만 떼면 문장이 깨진다). 제안자가 쓴 문장은
  바꾸지 않고 알리기만 한다. 본문이 가리키지 않는 묶음은 앱이 가까운 문장 끝에 표시를 붙인다.
- 묶음을 지우거나 옮기면 번호가 바뀐다 — 본문의 표시를 새 번호로 고치고 지운 묶음의 표시는 뗀다.
- 배치 격자: 유형·장수 → 줄·칸·폭 비율. 화면 미리보기와 HWPX 가 같은 격자를 쓴다(웹은
  `web/src/features/photos/model.ts` 에 같은 규칙을 두고 tests/fixtures/photos/layout_cases.json
  으로 양쪽을 맞춘다).
- 자르기: 묶음 안의 사진은 같은 비율 칸에 맞춘다. 넘치는 쪽을 `focus` 위치에서 자른다.

프롬프트에는 `prompt_block` 이 만든 글(번호·유형·설명·이름표)만 들어간다. 사진 식별자·파일은
이 모듈의 어떤 출력에도 없다.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from rra.domain.models.draft import Section, Sentence
from rra.domain.models.photo import (
    KIND_LABEL,
    MAX_PER_KIND,
    MAX_ROW,
    Photo,
    PhotoGroup,
)
from rra.domain.rules.numbers import unsupported_numbers

# 사진을 넣을 수 있는 항목(서술형 본문 항목)과, 항목을 비웠을 때의 기본 항목.
# "연구배경 및 필요성"(양식 2-가) 가운데 현황·문제를 쓰는 칸이 2-가-(2) 다.
# config/photos.yaml 이 덮는다.
PHOTO_SECTIONS: tuple[str, ...] = (
    "tech_importance",
    "objective",
    "method",
    "expected_management",
    "expected_technology",
    "expected_standing",
)
DEFAULT_SECTION = "tech_importance"

# AI 가 쓴 문장의 출처 — 이 문장들만 표시를 떼거나 버린다. 제안자 문장은 알림만
GENERATED_ORIGINS: frozenset[str] = frozenset({"llm", "argon", "argon_addition"})


# ── 이름표 ────────────────────────────────────────────────
_SIDE_MARKS = "가나다라"
_CIRCLED_ONE = 0x2460  # ①


def mark(kind: str, index: int) -> str:
    """머리 기호 — 나란히 (가)(나)(다)(라), 순서 ①②③④⑤⑥."""
    if not 0 <= index < MAX_PER_KIND[kind]:
        raise ValueError("이름표 순번이 범위를 벗어났습니다.")
    return f"({_SIDE_MARKS[index]})" if kind == "side" else chr(_CIRCLED_ONE + index)


def label_text(group: PhotoGroup, index: int) -> str:
    """사진 아래에 적는 이름표 한 줄. 나란히 1장에 이름이 없으면 빈 글(이름표 줄 없음).

    나란히: "(가) 이름" (이름이 없으면 "(가)"). 순서: "① 단계 이름 · 덧붙임"."""
    photo = group.photos[index]
    head = mark(group.kind, index)
    if group.kind == "side":
        if len(group.photos) == 1 and not photo.label:
            return ""
        return f"{head} {photo.label}".strip()
    text = f"{head} {photo.label}".strip()
    return f"{text} · {photo.note}" if photo.note else text


def has_labels(group: PhotoGroup) -> bool:
    """이름표 줄이 있는가 (나란히 1장·이름 없음만 줄이 없다)."""
    return any(label_text(group, i) for i in range(len(group.photos)))


def switch_kind(group: PhotoGroup, kind: str) -> PhotoGroup:
    """유형 바꾸기 — 사진·이름표·덧붙임은 그대로. 새 유형의 상한을 넘으면 ValueError(안내 문구)."""
    if kind not in MAX_PER_KIND:
        raise ValueError("묶음 유형은 '나란히' 또는 '순서'입니다.")
    limit = MAX_PER_KIND[kind]
    if len(group.photos) > limit:
        raise ValueError(
            f"'{KIND_LABEL[kind]}' 묶음은 사진 {limit}장까지입니다 — "
            f"사진을 {limit}장 이하로 줄인 뒤 바꿔 주세요."
        )
    return group.model_copy(update={"kind": kind})


# ── 넣을 항목·번호 ────────────────────────────────────────
def resolve(
    groups: Iterable[PhotoGroup],
    *,
    allowed: Sequence[str] = PHOTO_SECTIONS,
    default: str = DEFAULT_SECTION,
) -> list[PhotoGroup]:
    """넣을 항목을 비웠거나 사진을 넣을 수 없는 항목이면 기본 항목으로. 다른 값은 그대로."""
    return [
        g if g.section in allowed else g.model_copy(update={"section": default, "after": None})
        for g in groups
    ]


def ordered(groups: Sequence[PhotoGroup], section_order: Sequence[str]) -> list[PhotoGroup]:
    """문서에 나오는 순서 — 항목 순서 → 항목 안 위치(끝이 가장 뒤) → 목록에 넣은 순서."""
    rank = {key: i for i, key in enumerate(section_order)}
    last = len(rank)

    def key(item: tuple[int, PhotoGroup]) -> tuple[int, float, int]:
        i, g = item
        section = g.section or DEFAULT_SECTION
        return (rank.get(section, last), math.inf if g.after is None else g.after, i)

    return [g for _i, g in sorted(enumerate(groups), key=key)]


def numbering(groups: Sequence[PhotoGroup], section_order: Sequence[str]) -> dict[str, int]:
    """묶음 id → "사진 n" 의 n (1부터)."""
    return {g.id: n for n, g in enumerate(ordered(groups, section_order), start=1)}


def caption_line(number: int, group: PhotoGroup) -> str:
    """묶음 아래 설명 줄 — "사진 1. 설명"."""
    return f"사진 {number}. {group.caption}".strip()


def missing_captions(groups: Sequence[PhotoGroup], section_order: Sequence[str]) -> list[int]:
    """설명이 빈 묶음의 번호 — 제안서를 만들거나 저장하기 전에 채워야 한다."""
    numbers = numbering(groups, section_order)
    return sorted(numbers[g.id] for g in groups if not g.caption)


def count_changed(old: Sequence[PhotoGroup], new: Sequence[PhotoGroup]) -> int:
    """두 버전 사이에 바뀐 묶음 수(추가·삭제·내용 변경) — "최종 검토 이후 수정 n건" 에 더한다.
    순서만 바뀐 것도 문서의 번호가 달라지므로 바뀐 것으로 센다."""
    before = {g.id: (i, g.model_dump()) for i, g in enumerate(old)}
    after = {g.id: (i, g.model_dump()) for i, g in enumerate(new)}
    changed = sum(1 for k in after if k not in before or before[k][1] != after[k][1])
    removed = sum(1 for k in before if k not in after)
    if not changed and not removed and [g.id for g in old] != [g.id for g in new]:
        return 1
    return changed + removed


# ── 본문 표시 "(사진 n)" ──────────────────────────────────
_N = r"\d{1,2}"
_OPEN = r"[(\[<〈《＜（［]"
_CLOSE = r"[)\]>〉》＞）］]"
_SEP = r"\s*(?:,|·|및|와|과|~|-|–)\s*(?:사진\s*)?"
# 괄호 안에 사진 번호만 든 꼴 — "(사진1)", "[사진 1]", "(사진 1, 2)", "(사진 1~3)", "(사진 1 참조)"
_ANY_REF = re.compile(
    rf"{_OPEN}\s*사진\s*({_N}(?:{_SEP}{_N})*)\s*(?:번)?\s*(?:참조|참고)?\s*{_CLOSE}"
)
_REF = re.compile(rf"\(사진 ({_N})\)")  # 정식 꼴
_RANGE = re.compile(rf"({_N})\s*(?:~|-|–)\s*(?:사진\s*)?({_N})")
_COUNTERS = r"(?:\d|\.|장|매|건|개|점|컷|종|회|부)"
# 괄호 밖의 "사진 1" — 문장 성분으로 쓴 것 ("사진 1에서 보듯"). "사진 3장" 같은 수량은 아니다
_BARE = re.compile(rf"사진\s*({_N})(?!\s*{_COUNTERS})")
_SPACE_BEFORE_END = re.compile(r"\s+([.。!?,])")
_SPACES = re.compile(r"[ \t]{2,}")
_END = re.compile(r"[.。!?]+$")


def ref(number: int) -> str:
    return f"(사진 {int(number)})"


def _numbers_in(body: str) -> list[int]:
    out: list[int] = []
    rest = body
    for m in _RANGE.finditer(body):
        a, b = int(m.group(1)), int(m.group(2))
        if a <= b <= a + 10:
            out.extend(range(a, b + 1))
        rest = rest.replace(m.group(0), " ", 1)
    out.extend(int(x) for x in re.findall(_N, rest))
    return sorted(dict.fromkeys(out))


def normalize_refs(text: str) -> str:
    """표시를 정식 꼴 "(사진 n)" 으로 — 다른 괄호·띄어쓰기·여러 번호를 고친다. 글은 그대로."""

    def canonical(m: re.Match[str]) -> str:
        return " ".join(ref(n) for n in _numbers_in(m.group(1)))

    return _ANY_REF.sub(canonical, text or "")


def find_refs(text: str) -> list[int]:
    """문장이 가리키는 사진 번호 (정식 꼴로 고친 뒤, 나온 순서·중복 없이)."""
    return list(dict.fromkeys(int(m.group(1)) for m in _REF.finditer(normalize_refs(text))))


def bare_refs(text: str) -> list[int]:
    """괄호 표시가 아닌 "사진 n" — 문장 성분으로 쓴 번호."""
    outside = _REF.sub(" ", normalize_refs(text))
    return list(dict.fromkeys(int(m.group(1)) for m in _BARE.finditer(outside)))


def _tidy(text: str) -> str:
    return _SPACES.sub(" ", _SPACE_BEFORE_END.sub(r"\1", text)).strip()


def renumber_refs(text: str, mapping: Mapping[int, int | None]) -> str:
    """표시의 번호를 한꺼번에 바꾼다(1↔2 처럼 서로 바뀌어도 안전). 값이 None 이면 그 표시를 지운다.
    mapping 에 없는 번호는 그대로 둔다."""

    def swap(m: re.Match[str]) -> str:
        n = int(m.group(1))
        if n not in mapping:
            return m.group(0)
        new = mapping[n]
        return "" if new is None else ref(new)

    return _tidy(_REF.sub(swap, normalize_refs(text)))


def strip_refs(text: str, numbers: Container[int] | None = None) -> str:
    """표시를 뗀 글 — numbers 를 주면 그 번호만. 수치 검사·글자 수 세기는 이 글로 한다."""
    found = find_refs(text)
    return renumber_refs(text, {n: None for n in found if numbers is None or n in numbers})


def append_ref(text: str, number: int) -> str:
    """문장 끝(마침표 앞)에 표시를 붙인다. 이미 그 번호를 가리키면 그대로."""
    text = normalize_refs(text).strip()
    if number in find_refs(text):
        return text
    m = _END.search(text)
    if m is None:
        return f"{text} {ref(number)}".strip()
    return f"{text[: m.start()].rstrip()} {ref(number)}{m.group(0)}"


# ── 설명에 없는 사실 (수량·장소) ──────────────────────────
# 장소 이름으로 읽히는 낱말: "○○역"·"○○선"·"○○터널"·"○○기지"처럼 앞말(2자 이상) + 끝말.
# 흔한 일반 명사("취약지역"·"전차선"·"철도터널")는 뺀다. 어림 규칙이다 — 허용 글에 같은 말이 있으면
# 어차피 통과하므로, 놓치는 것보다 잘못 거르는 것을 줄이는 쪽으로 잡았다. 표본이 쌓이면 조정한다.
_PLACE_SUFFIXES: tuple[str, ...] = (
    "차량기지",
    "사업소",
    "정거장",
    "건널목",
    "변전소",
    "터널",
    "교량",
    "구간",
    "기지",
    "본부",
    "지사",
    "역",
    "선",
)
_GENERIC_ENDINGS: tuple[str, ...] = tuple(
    "지역 영역 구역 권역 광역 전역 용역 번역 현역 면역 직역 방역 하역 무역 교역 검역 수역 "
    "개선 우선 곡선 직선 무선 유선 전선 노선 차선 회선 동선 시선 일선 배선 본선 측선 지선 간선 "
    "복선 단선 점선 실선 탈선 혼선 광선 접선 수선 전차선 가공선 급전선 조가선 신호선 통신선 "
    "고속선 일반선 기존선 전용선 경계선 기준선 중심선 안전선 정지선".split()
)
_GENERIC_STEMS: frozenset[str] = frozenset(
    "철도 장대 해저 지하 지상 일반 고속 도시 노후 기존 신설 해당 대상 전체 일부 주요 인근 전국 "
    "관할 소속 지역 차량 전동차 화물 여객 곡선 직선 취약 시험 운행 작업 점검 서행 터널 교량".split()
)
_PARTICLES: tuple[str, ...] = (
    "에서는",
    "에서의",
    "에서",
    "에는",
    "에도",
    "으로",
    "까지",
    "부터",
    "이며",
    "이고",
    "이다",
    "에",
    "은",
    "는",
    "이",
    "가",
    "을",
    "를",
    "과",
    "와",
    "의",
    "로",
    "도",
    "만",
    "인",
)
_WORD = re.compile(r"[가-힣A-Za-z0-9]+")


def _place_name(word: str) -> bool:
    for suffix in _PLACE_SUFFIXES:  # 긴 끝말부터 — "차량기지" 는 "기지" 보다 먼저 본다
        if not word.endswith(suffix):
            continue
        stem = word[: -len(suffix)]
        if len(stem) < 2 or stem in _GENERIC_STEMS:
            return False
        return not any(word.endswith(g) for g in _GENERIC_ENDINGS)
    return False


def place_terms(text: str) -> list[str]:
    """장소 이름으로 읽히는 낱말 ("서울역"·"경부선"·"○○터널" …) — 조사는 떼고, 일반 명사는 뺀다."""
    out: list[str] = []
    for word in _WORD.findall(text or ""):
        forms = [word, *(word[: -len(p)] for p in _PARTICLES if word.endswith(p))]
        found = next((f for f in forms if _place_name(f)), None)
        if found is not None and found not in out:
            out.append(found)
    return out


def unsupported_claims(text: str, allowed_texts: Iterable[str]) -> list[str]:
    """사진 표시가 붙은 문장에서, 허용 글(그 묶음의 설명·이름표, 제안자 입력, 문장이 인용한 근거)에
    없는 수치·장소. 비어 있으면 통과. 표시의 번호는 수치로 보지 않는다."""
    allowed = [t for t in allowed_texts if t]
    body = strip_refs(text)
    out = list(unsupported_numbers(body, allowed))
    pool = " ".join(allowed)
    out.extend(p for p in place_terms(body) if p not in pool)
    return out


def group_texts(group: PhotoGroup) -> list[str]:
    """묶음이 말하는 글 — 설명·이름표·덧붙임 (사진 문장의 허용 글)."""
    return [group.caption, *(p.label for p in group.photos), *(p.note for p in group.photos)]


# ── 본문 표시 정리 (생성 마무리·다시 쓰기 뒤) ─────────────
@dataclass
class RefReport:
    """표시 정리 결과 — 건수와 번호만 (문장 글은 dropped 에만, 화면 알림용)."""

    unknown: int = 0  # 없는 번호 표시를 지운 수
    unsupported: int = 0  # 설명·입력에 없는 수치·장소 때문에 표시를 뗀 수
    dropped: list[str] = field(default_factory=list)  # 사진을 문장 성분으로 쓴 AI 문장 (버림)
    flagged: list[str] = field(default_factory=list)  # 제안자 문장인데 걸린 것 — 문장 id (알림만)
    attached: list[int] = field(default_factory=list)  # 앱이 표시를 붙인 사진 번호
    unreferenced: list[int] = field(default_factory=list)  # 본문이 끝내 가리키지 않는 사진 번호


def _no_evidence(_sentence: Sentence) -> Iterable[str]:
    return ()


def settle(
    sections: Sequence[Section],
    groups: Sequence[PhotoGroup],
    section_order: Sequence[str],
    *,
    input_texts: Iterable[str] = (),
    evidence_texts: Callable[[Sentence], Iterable[str]] = _no_evidence,
    attach: bool = True,
) -> tuple[list[Section], list[PhotoGroup], RefReport]:
    """본문의 사진 표시를 규칙에 맞춘다. groups 는 넣을 항목이 정해진 것(`resolve` 뒤).

    1. 표시를 정식 꼴로. 2. 없는 번호는 지운다. 3. "사진 n에서 …"처럼 문장 성분으로 쓴 AI 문장은
    버린다. 4. 표시가 붙은 AI 문장에 허용 글에 없는 수치·장소가 있으면 표시를 뗀다(문장은 남고 보통
    문장으로 검사받는다). 5. attach 면, 제 항목의 본문이 가리키지 않는 묶음은 묶음 바로 앞 문장부터
    가까운 순으로 걸리지 않는 문장 끝에 표시를 붙인다. 제안자가 쓴 문장은 2~4 에서 바꾸지 않고
    `flagged` 로만 알린다. 문장을 버리면 그 뒤 묶음의 위치(after)를 한 칸 당긴다.
    """
    numbers = numbering(groups, section_order)
    by_number = {numbers[g.id]: g for g in groups}
    inputs = [t for t in input_texts if t]
    report = RefReport()
    out_sections: list[Section] = []
    shifted: dict[str, int | None] = {g.id: g.after for g in groups}

    def allowed_for(number: int, sentence: Sentence) -> list[str]:
        return [*group_texts(by_number[number]), *inputs, *evidence_texts(sentence)]

    for section in sections:
        kept: list[Sentence] = []
        for sentence in section.sentences:
            generated = sentence.origin in GENERATED_ORIGINS
            sid = f"s:{section.key}:{len(kept)}"  # 버린 문장을 뺀 뒤의 자리
            text = normalize_refs(sentence.text)
            unknown = [n for n in find_refs(text) if n not in by_number]
            if unknown and generated:
                text = strip_refs(text, unknown)
                report.unknown += len(unknown)
            elif unknown:
                _flag(report, sid)
            if bare_refs(text):
                if generated:
                    report.dropped.append(sentence.text)
                    for g in groups:  # 버린 문장 뒤에 있던 묶음은 한 칸 당긴다
                        pos = shifted[g.id]
                        if g.section == section.key and pos is not None and pos > len(kept):
                            shifted[g.id] = pos - 1
                    continue
                _flag(report, sid)
            for n in [n for n in find_refs(text) if n in by_number]:
                if not unsupported_claims(text, allowed_for(n, sentence)):
                    continue
                if generated:
                    text = strip_refs(text, [n])
                    report.unsupported += 1
                else:
                    _flag(report, sid)
            kept.append(sentence if text == sentence.text else _retext(sentence, text))
        out_sections.append(section.model_copy(update={"sentences": kept}))

    new_groups = [
        g if shifted[g.id] == g.after else g.model_copy(update={"after": shifted[g.id]})
        for g in groups
    ]
    for i, section in enumerate(out_sections):
        here = [g for g in ordered(new_groups, section_order) if g.section == section.key]
        sentences = list(section.sentences)
        for group in here:
            n = numbers[group.id]
            if any(n in find_refs(s.text) for s in sentences):
                continue
            target = _attach_target(sentences, group, n, allowed_for) if attach else None
            if target is None:
                report.unreferenced.append(n)
                continue
            sentences[target] = _retext(sentences[target], append_ref(sentences[target].text, n))
            report.attached.append(n)
        out_sections[i] = section.model_copy(update={"sentences": sentences})
    placed = {s.key for s in out_sections}
    report.unreferenced.extend(
        numbers[g.id]
        for g in new_groups
        if g.section not in placed  # 항목이 초안에 없다
    )
    report.unreferenced.sort()
    return out_sections, new_groups, report


def _flag(report: RefReport, sid: str) -> None:
    if sid not in report.flagged:
        report.flagged.append(sid)


def _retext(sentence: Sentence, text: str) -> Sentence:
    """글만 바꾼 문장 — 근거·출처는 그대로, 굵게 할 구절은 새 글에 남은 것만."""
    return sentence.model_copy(
        update={"text": text, "bold": [b for b in sentence.bold if b in text]}
    )


def _attach_target(
    sentences: Sequence[Sentence],
    group: PhotoGroup,
    number: int,
    allowed_for: Callable[[int, Sentence], list[str]],
) -> int | None:
    """표시를 붙일 문장 — 묶음 바로 앞 문장(맨 앞 묶음은 첫 문장)부터 가까운 순으로,
    걸리지 않는 첫 문장."""
    if not sentences:
        return None
    anchor = len(sentences) - 1 if group.after is None else min(group.after, len(sentences)) - 1
    anchor = max(anchor, 0)
    for index in sorted(range(len(sentences)), key=lambda i: (abs(i - anchor), i > anchor)):
        sentence = sentences[index]
        if not sentence.text.strip() or bare_refs(sentence.text):
            continue
        if not unsupported_claims(sentence.text, allowed_for(number, sentence)):
            return index
    return None


def renumber_sections(
    sections: Sequence[Section],
    before: Sequence[PhotoGroup],
    after: Sequence[PhotoGroup],
    section_order: Sequence[str],
) -> list[Section]:
    """묶음 목록이 바뀐 뒤(삭제·이동·추가) 본문의 표시를 새 번호로 고친다. 지운 묶음의 표시는 뗀다.
    바뀐 것이 없는 문장은 같은 객체로 돌려준다."""
    old = numbering(before, section_order)
    new = numbering(after, section_order)
    mapping: dict[int, int | None] = {old[g.id]: new.get(g.id) for g in before}
    if all(k == v for k, v in mapping.items()):
        return list(sections)
    out: list[Section] = []
    for section in sections:
        sentences = []
        for s in section.sentences:
            text = renumber_refs(s.text, mapping) if find_refs(s.text) else s.text
            sentences.append(s if text == s.text else _retext(s, text))
        out.append(section.model_copy(update={"sentences": sentences}))
    return out


def remove_group(
    sections: Sequence[Section],
    groups: Sequence[PhotoGroup],
    group_id: str,
    section_order: Sequence[str],
) -> tuple[list[Section], list[PhotoGroup]]:
    """묶음 삭제 — 본문에서 그 묶음의 표시를 떼고 뒤 번호를 당긴다."""
    rest = [g for g in groups if g.id != group_id]
    if len(rest) == len(groups):
        raise ValueError("그런 사진 묶음이 없습니다.")
    return renumber_sections(sections, groups, rest, section_order), rest


def _key(text: str) -> str:
    return re.sub(r"\s+", " ", strip_refs(text)).strip().rstrip(".")


def reanchor(before: Section, after: Section, position: int | None) -> int | None:
    """문장이 바뀐 뒤(직접 수정·다시 쓰기) 묶음의 위치를 따라가게 한다.

    위치는 "문단 몇 개 뒤" 다. 바로 앞 문단이었던 문장을 새 본문에서 찾아 그 뒤로 옮기고, 그 문장이
    없어졌으면 더 앞 문장을 찾는다. 하나도 없으면 맨 앞(0). 끝(None)·맨 앞(0)은 그대로."""
    if position is None or position <= 0:
        return position
    old = [_key(s.text) for s in before.sentences]
    new = [_key(s.text) for s in after.sentences]
    for index in range(min(position, len(old)) - 1, -1, -1):
        if old[index] in new:
            return new.index(old[index]) + 1
    return 0


# ── 프롬프트 구획 (설명 글만) ─────────────────────────────
BLOCK_TITLE = "[현황 사진 설명]"
BLOCK_NOTE = (
    "제안자가 현장에서 직접 찍은 사진에 붙인 설명이다. 사진은 볼 수 없다 — 아래 글에 적힌 것만 "
    "사실로 쓰고, 사진에 무엇이 보이는지 지어내지 않는다."
)
COMPOSE_RULES = (
    "이 항목에는 {refs} 이(가) 들어간다. 그 사진이 보여 주는 현황을 말하는 문장 끝에 "
    "{example} 처럼 괄호 표시를 붙인다(마침표 앞, 사진마다 한 번 이상). "
    '"사진 1에서 보듯"처럼 문장 속 말로 쓰지 않는다. 목록에 없는 사진 번호를 쓰지 않는다. '
    "설명에 없는 수량·장소·시점을 사진에서 본 것처럼 쓰지 않는다."
)


def describe(group: PhotoGroup, number: int) -> str:
    """묶음 한 줄 — "사진 1 (나란히 2장): 설명 — (가) 이름, (나) 이름"."""
    head = f"사진 {number} ({KIND_LABEL[group.kind]} {len(group.photos)}장): {group.caption}"
    labels = [t for t in (label_text(group, i) for i in range(len(group.photos))) if t]
    named = any(p.label or p.note for p in group.photos)
    return f"{head} — {', '.join(labels)}" if labels and named else head


def prompt_block(
    groups: Sequence[PhotoGroup],
    section_order: Sequence[str],
    *,
    section: str | None = None,
    cite: bool = False,
) -> str:
    """프롬프트에 넣는 구획. 설명이 있는 묶음만, section 을 주면 그 항목에 넣는 묶음만.

    cite=True(초안 작성·다시 쓰기)면 본문 표시 규칙을 덧붙인다. 진단·과제안 추천은 cite=False —
    현황을 이해하는 데만 쓰고 번호를 인용하지 않는다. 넣을 것이 없으면 빈 글."""
    numbers = numbering(groups, section_order)
    rows = [
        (numbers[g.id], g)
        for g in ordered(groups, section_order)
        if g.caption and (section is None or g.section == section)
    ]
    if not rows:
        return ""
    lines = [BLOCK_TITLE, BLOCK_NOTE, *(describe(g, n) for n, g in rows)]
    if cite:
        refs = ", ".join(f"사진 {n}" for n, _g in rows)
        lines.append(COMPOSE_RULES.format(refs=refs, example=ref(rows[0][0])))
    return "\n".join(lines)


# ── 배치 격자 ─────────────────────────────────────────────
SINGLE_SHARE = 0.70  # 사진 1장: 본문 폭의 70%, 가운데
GAP_SHARE = 0.02  # 나란히: 사진 사이 빈 칸 (본문 폭 대비)
ARROW_SHARE = 0.05  # 순서: 화살표 칸
ARROW = "→"
# 묶음 칸의 가로÷세로 후보 — 사진들이 가장 덜 잘리는 것을 고른다
ASPECTS: tuple[float, ...] = (16 / 9, 3 / 2, 4 / 3, 1.0, 3 / 4)
DEFAULT_ASPECT = 4 / 3
MIN_ASPECT, MAX_ASPECT = 3 / 4, 16 / 9  # 1장 묶음은 제 비율 그대로, 이 범위를 벗어날 때만 자른다


@dataclass(frozen=True)
class GroupLayout:
    """묶음의 격자. 폭은 본문 폭 대비 비율 — 화면과 HWPX 가 같은 값을 쓴다."""

    kind: str
    count: int
    rows: tuple[tuple[int, ...], ...]  # 줄마다 사진 순번 (읽는 순서)
    per_row: int  # 한 줄의 사진 칸 수 (모든 줄이 같은 칸 폭)
    columns: tuple[tuple[str, float], ...]  # 왼쪽부터 ("photo" | "gap" | "arrow", 폭 비율)
    block_share: float  # 묶음 전체 폭 (가운데 정렬)
    photo_share: float  # 사진 한 칸의 폭

    @property
    def cells(self) -> tuple[tuple[tuple[str, int | None], ...], ...]:
        """줄마다 칸 내용 — ("photo", 순번) | ("arrow", None) | ("gap", None) | ("empty", None).
        화살표는 사진 사이에만, 여러 줄이면 마지막 줄이 아닌 줄의 끝에 이어짐 화살표."""
        out = []
        for r, row in enumerate(self.rows):
            cells: list[tuple[str, int | None]] = []
            slot = 0  # 지금까지 놓은 사진 칸 수
            for kind, _share in self.columns:
                if kind == "photo":
                    cells.append(("photo", row[slot]) if slot < len(row) else ("empty", None))
                    slot += 1
                elif kind == "arrow":
                    between = slot < len(row)  # 다음 사진이 이 줄에 있다
                    carry = slot == len(row) == self.per_row and r < len(self.rows) - 1
                    cells.append(("arrow", None) if between or carry else ("empty", None))
                else:
                    cells.append(("gap", None))
            out.append(tuple(cells))
        return tuple(out)


def _rows(kind: str, count: int) -> tuple[tuple[int, ...], ...]:
    if kind == "side":
        if count == 4:
            return ((0, 1), (2, 3))  # 2×2
        return (tuple(range(count)),)
    if count <= MAX_ROW:
        return (tuple(range(count)),)
    lines = math.ceil(count / MAX_ROW)
    first = math.ceil(count / lines)  # 4장 → 2+2, 5장 → 3+2, 6장 → 3+3
    return tuple(tuple(range(i, min(i + first, count))) for i in range(0, count, first))


def layout(kind: str, count: int) -> GroupLayout:
    """유형·장수 → 격자.

    나란히: 1장은 본문 폭 70% 가운데, 2장 좌우, 3장 한 줄, 4장 2×2.
    순서: 한 줄 최대 3장, 사진 사이 화살표 칸. 넘으면 다음 줄(4장 2+2, 5장 3+2, 6장 3+3)이고
    윗줄 끝에 이어짐 화살표 칸을 둔다."""
    if kind not in MAX_PER_KIND or not 1 <= count <= MAX_PER_KIND[kind]:
        raise ValueError("묶음 유형·사진 수가 범위를 벗어났습니다.")
    rows = _rows(kind, count)
    per_row = len(rows[0])
    block = SINGLE_SHARE if count == 1 else 1.0
    sep_kind, sep = ("gap", GAP_SHARE) if kind == "side" else ("arrow", ARROW_SHARE)
    separators = per_row - 1 + (1 if kind == "sequence" and len(rows) > 1 else 0)
    photo = (block - separators * sep) / per_row
    columns: list[tuple[str, float]] = []
    for i in range(per_row):
        columns.append(("photo", photo))
        if i < per_row - 1 or (kind == "sequence" and len(rows) > 1):
            columns.append((sep_kind, sep))
    return GroupLayout(
        kind=kind,
        count=count,
        rows=rows,
        per_row=per_row,
        columns=tuple(columns),
        block_share=block,
        photo_share=photo,
    )


def layout_for(group: PhotoGroup) -> GroupLayout:
    return layout(group.kind, len(group.photos))


def _cropped(aspect: float, target: float) -> float:
    """비율 aspect 인 사진을 target 칸에 채울 때 잘려 나가는 넓이 비율."""
    return 1 - (target / aspect if aspect > target else aspect / target)


def cell_aspect(photos: Sequence[Photo]) -> float:
    """묶음 칸의 가로÷세로. 묶음 안의 사진은 모두 이 비율 칸에 맞춘다(높이가 같아진다).

    1장: 제 비율 그대로(3:4 ~ 16:9 를 벗어나면 그 끝값). 여러 장: 후보(16:9·3:2·4:3·1:1·3:4) 가운데
    가장 많이 잘리는 사진의 잘림이 가장 작은 것 — 한 장만 크게 잘리지 않게. 같으면 잘림의 합이 작은
    쪽, 그래도 같으면 가로로 넓은 쪽. 크기를 모르는 사진뿐이면 4:3."""
    known = [p.aspect for p in photos if p.aspect]
    if not known:
        return DEFAULT_ASPECT
    if len(photos) == 1:
        return min(max(known[0], MIN_ASPECT), MAX_ASPECT)

    def cost(target: float) -> tuple[float, float, float]:
        cuts = [_cropped(a, target) for a in known]
        return (round(max(cuts), 6), round(sum(cuts), 6), -target)

    return min(ASPECTS, key=cost)


def crop_box(
    width: int, height: int, aspect: float, focus_x: float = 0.5, focus_y: float = 0.5
) -> tuple[int, int, int, int]:
    """저장본(width×height)에서 칸 비율(aspect)에 맞춰 잘라 낼 상자 (left, top, width, height).

    넘치는 쪽만 자른다. 자르는 위치는 CSS `object-position` 과 같은 뜻이다 — focus 0 이면 왼쪽(위)
    끝, 0.5 가운데, 1 이면 오른쪽(아래) 끝에 붙인다."""
    if width <= 0 or height <= 0 or aspect <= 0:
        raise ValueError("사진 크기를 알 수 없습니다.")
    fx = min(max(focus_x, 0.0), 1.0)
    fy = min(max(focus_y, 0.0), 1.0)
    if width / height > aspect:  # 가로가 넘친다
        w = max(1, min(width, round(height * aspect)))
        return round((width - w) * fx), 0, w, height
    h = max(1, min(height, round(width / aspect)))
    return 0, round((height - h) * fy), width, h


@dataclass(frozen=True)
class GroupSize:
    """묶음의 실제 크기 (단위는 body_width 와 같다 — HWPUNIT·px 어느 쪽이든)."""

    width: int  # 묶음(표) 폭
    height: int  # 묶음 높이 (설명 줄 제외)
    photo_width: int
    photo_height: int
    column_widths: tuple[int, ...]
    scale: float


def measure(
    grid: GroupLayout,
    aspect: float,
    body_width: int,
    *,
    scale: float = 1.0,
    label_height: int = 0,
    row_gap: int = 0,
) -> GroupSize:
    """격자 → 크기. scale 은 쪽 채우기가 줄일 때의 배율(사진·칸 폭에 곱한다, 이름표 높이는 그대로).

    label_height: 이름표 줄 높이(이름표가 없는 묶음은 0 을 준다). row_gap: 줄 사이 간격."""
    widths = tuple(round(body_width * share * scale) for _kind, share in grid.columns)
    photo_w = round(body_width * grid.photo_share * scale)
    photo_h = max(1, round(photo_w / aspect))
    lines = len(grid.rows)
    height = lines * (photo_h + label_height) + (lines - 1) * row_gap
    return GroupSize(
        width=sum(widths),
        height=height,
        photo_width=photo_w,
        photo_height=photo_h,
        column_widths=widths,
        scale=scale,
    )


def fit_scale(
    grid: GroupLayout,
    aspect: float,
    body_width: int,
    max_height: int,
    *,
    label_height: int = 0,
    row_gap: int = 0,
    min_scale: float = 0.7,
) -> float | None:
    """묶음 높이가 max_height 안에 들어가는 가장 큰 배율(1 이하). min_scale 로도 안 들어가면 None
    — 줄이지 않고 다음 쪽으로 넘긴다 (ADR 0079 의 그림 규칙과 같은 판단)."""
    full = measure(grid, aspect, body_width, label_height=label_height, row_gap=row_gap)
    if full.height <= max_height:
        return 1.0
    lines = len(grid.rows)
    fixed = lines * label_height + (lines - 1) * row_gap
    scalable = full.height - fixed
    if scalable <= 0 or max_height <= fixed:
        return None
    scale = (max_height - fixed) / scalable
    while scale >= min_scale:  # 반올림 때문에 한 단위 넘는 것을 막는다
        size = measure(
            grid, aspect, body_width, scale=scale, label_height=label_height, row_gap=row_gap
        )
        if size.height <= max_height:
            return scale
        scale -= 0.001
    return None


# ── 알림·비교 (2단계, ADR 0086) ───────────────────────────
@dataclass(frozen=True)
class RefAlert:
    """본문 표시 알림 하나 — 코드·항목·문장 순번·사진 번호 (글 없음)."""

    code: str  # photo_unreferenced | photo_ref_unknown | photo_ref_form | photo_claim
    section: str
    sentence: int | None
    number: int


def ref_alerts(
    sections: Sequence[Section],
    groups: Sequence[PhotoGroup],
    section_order: Sequence[str],
    *,
    input_texts: Iterable[str] = (),
    evidence_texts: Callable[[Sentence], Iterable[str]] = _no_evidence,
) -> list[RefAlert]:
    """지금 본문의 표시 상태를 알림으로 — 글을 바꾸지 않는다(④ 직접 수정 저장·알림 다시 계산).

    문장마다: 괄호 꼴이 정식이 아니거나 문장 성분으로 썼으면 photo_ref_form, 없는 번호면
    photo_ref_unknown, 허용 글에 없는 수치·장소면 photo_claim. 묶음마다: 제 항목의 본문이
    가리키지 않으면 photo_unreferenced. 사진이 없으면 빈 목록(표시가 있으면 photo_ref_unknown)."""
    numbers = numbering(groups, section_order)
    by_number = {numbers[g.id]: g for g in groups}
    inputs = [t for t in input_texts if t]
    out: list[RefAlert] = []
    for section in sections:
        for i, sentence in enumerate(section.sentences):
            text = sentence.text
            canonical = normalize_refs(text)
            bare = bare_refs(text)
            if bare or (canonical != text and find_refs(text)):
                out.append(RefAlert("photo_ref_form", section.key, i, (bare or find_refs(text))[0]))
            for n in find_refs(canonical):
                if n not in by_number:
                    out.append(RefAlert("photo_ref_unknown", section.key, i, n))
                    continue
                allowed = [*group_texts(by_number[n]), *inputs, *evidence_texts(sentence)]
                if unsupported_claims(canonical, allowed):
                    out.append(RefAlert("photo_claim", section.key, i, n))
    body = {s.key: s for s in sections}
    for g in groups:
        n = numbers[g.id]
        sec = body.get(g.section or DEFAULT_SECTION)
        if sec is None or not any(n in find_refs(s.text) for s in sec.sentences):
            out.append(RefAlert("photo_unreferenced", g.section or DEFAULT_SECTION, None, n))
    return out


def referenced(sections: Sequence[Section], group: PhotoGroup, number: int) -> bool:
    """제 항목의 본문이 "(사진 n)" 으로 가리키는가."""
    sec = next((s for s in sections if s.key == (group.section or DEFAULT_SECTION)), None)
    return sec is not None and any(number in find_refs(s.text) for s in sec.sentences)


def photo_diff(
    old: Sequence[PhotoGroup], new: Sequence[PhotoGroup], section_order: Sequence[str]
) -> list[dict[str, object]]:
    """두 버전의 묶음 차이 — {number, change: added|removed|changed|moved, caption}. 번호는 새 버전
    기준(지운 묶음은 옛 버전 번호). 순서만 바뀐 묶음은 moved."""
    old_n = numbering(old, section_order)
    new_n = numbering(new, section_order)
    before = {g.id: g for g in old}
    after = {g.id: g for g in new}
    out: list[dict[str, object]] = []
    for g in ordered(new, section_order):
        prev = before.get(g.id)
        if prev is None:
            change = "added"
        elif prev.model_dump() != g.model_dump():
            change = "changed"
        elif old_n[g.id] != new_n[g.id]:
            change = "moved"
        else:
            continue
        out.append({"number": new_n[g.id], "change": change, "caption": g.caption})
    for g in ordered(old, section_order):
        if g.id not in after:
            out.append({"number": old_n[g.id], "change": "removed", "caption": g.caption})
    return out


def carry_positions(
    before: Sequence[Section], after: Sequence[Section], groups: Sequence[PhotoGroup]
) -> list[PhotoGroup]:
    """문장이 바뀐 새 버전으로 묶음을 이어받을 때 위치(after)가 그 문단을 따라가게 한다."""
    old = {s.key: s for s in before}
    new = {s.key: s for s in after}
    out: list[PhotoGroup] = []
    for g in groups:
        key = g.section or DEFAULT_SECTION
        if g.after is None or key not in old or key not in new or old[key] == new[key]:
            out.append(g)
            continue
        pos = reanchor(old[key], new[key], g.after)
        pos = None if pos is None else min(pos, len(new[key].sentences))
        out.append(g if pos == g.after else g.model_copy(update={"after": pos}))
    return out
