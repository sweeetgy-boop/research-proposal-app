"""고른 문단을 AI 로 고친 글의 검사와 차이 (ADR 0134) — 순수 함수.

원칙: 고친 글은 **원래 글의 말만** 다시 쓴 것이어야 한다. 허용 글은 고른 문단의 원문 + 같은 칸의 글
+ 그 문단에 이어진 근거 자료다. 문서의 다른 칸은 흐름을 보라고 줄 뿐 허용 글이 아니다. 사용자가 직접
적은 요청에 든 수·이름은 사용자가 준 자료로 보되 어디서 왔는지 알린다.

- **버린다**(`judge`): 허용 글에 없는 주장(`invented_claims`·`edit_meaning.new_claims`), 바뀐
  수·단위· 주기와 뒤집힌 조건(`edit_measures`), 반대로 된 뜻(`edit_meaning.flipped`), 계획이
  실적으로 바뀐 말투와 끝이 잘려 예정·부정이 사라진 문장(`edit_tense` — 그 문단의 원문하고만
  견준다), 원문과 이어지지 않는 문장(`edit_words.unrelated`), 다른 나라 글자·내부 번호.
- **알린다**(`notices`): 사라진 수·조건·부정·조심스러운 말, 다른 문단이나 근거·직접 입력에서 온
  말, 원문에 없던 명사. 규칙으로 잡히는 만큼만 — 늘 뜨는 알림은 읽지 않게 되므로 표현만 바뀐 것은
  알리지 않는다.
- **문장 전체**가 원문과 같으면 늘 통과한다(일부만 같은 것은 모든 검사를 지난다).
- 문단은 나눌 수 있지만 합치지 않는다 — 합치면 사라진 문단의 근거가 끊긴다.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from typing import Any

from rra.domain.models.document import Chunk
from rra.domain.models.edit_doc import EditAllow, EditParagraph, RewriteAction
from rra.domain.models.edit_rewrite import (
    DiffPart,
    DroppedSentence,
    PassageChange,
    RewriteNotice,
)
from rra.domain.rules import (
    edit_map,
    edit_meaning,
    edit_measures,
    edit_tense,
    edit_words,
    emphasis,
    trust,
)
from rra.domain.rules import invented_claims as claims
from rra.domain.rules.doc_refs import has_internal_id
from rra.domain.rules.foreign_script import foreign_script_chars
from rra.domain.rules.llm_output import clean_sentence
from rra.domain.rules.promo_stages import RESULT_NOUN_VERBS

MAX_SENTENCE = 600  # 이보다 긴 문장은 검사하지 못한다(`invented` 의 상한) — 받아들이지 않는다
MAX_ITEMS = 8  # 알림 하나에 적는 말의 수

DROP_MESSAGES: dict[str, str] = {
    "source": "원래 글에 없는 출처가 들어 있습니다.",
    "korean_number": "원래 글에 없는 수가 들어 있습니다.",
    "number": "원래 글에 없는 수가 들어 있습니다.",
    "unit": "수의 단위나 주기, 부호가 원래 글과 다릅니다.",
    "bound": "이상·이하 같은 조건이 원래 글과 다릅니다.",
    "flipped": "원래 글과 반대이거나 어긋나는 말입니다.",
    "cut": "예정·부정하는 말이 잘려 나가 뜻이 달라졌습니다.",
    "org": "원래 글에 없는 기관·회사 이름이 들어 있습니다.",
    "person": "원래 글에 없는 사람 이름이 들어 있습니다.",
    "latin_name": "원래 글에 없는 영문 이름이 들어 있습니다.",
    "url": "원래 글에 없는 인터넷 주소가 들어 있습니다.",
    "policy_name": "원래 글에 없는 정책·법령·사업 이름이 들어 있습니다.",
    "superlative": "원래 글에 없는 '최초'·'제일' 같은 내세우는 말이 들어 있습니다.",
    "achieved": "앞으로 할 일을 이미 한 일처럼 썼습니다.",
    "unrelated": "원래 글에 없는 내용입니다.",
    "foreign": "다른 나라 글자가 섞였습니다.",
    "format": "글이 아닌 표시가 섞였습니다.",
    "long_sentence": "한 문장이 너무 길어 확인하지 못했습니다.",
}
NOTICE_MESSAGES: dict[str, str] = {
    "sentence_dropped": "받아들이지 않은 문장을 뺀 글입니다. 빠진 내용이 없는지 보십시오.",
    "number_lost": "원래 글에 있던 수가 없어졌습니다.",
    "number_order": "수가 나오는 순서가 바뀌었습니다. 수와 대상이 맞는지 보십시오.",
    "bound_changed": "수에 붙은 조건(이상·이하·약 등)이 없어지거나 새로 붙었습니다.",
    "negation_changed": "부정하는 말(않다·없다)의 수가 달라졌습니다. 뜻이 같은지 보십시오.",
    "direction_changed": "늘어난다·줄어든다의 방향이 달라졌습니다.",
    "will_lost": "'~할 것이다·~하고자 한다' 같은 앞으로의 일이라는 말이 없어졌습니다.",
    "hedge_lost": "'기대된다·할 수 있다' 같은 조심스러운 말이 없어졌습니다.",
    "done_to_plan": "이미 한 일을 앞으로 할 일처럼 썼습니다.",
    "tense_unclear": "이미 한 일로 읽힐 수 있는 말이 있습니다.",
    "from_elsewhere": "이 문단이 아니라 같은 칸의 다른 글이나 근거 자료에 있던 말입니다.",
    "from_instruction": "입력하신 말에서 온 것입니다.",
    "new_words": "원래 글에 없던 말입니다. 뜻이 같은지 보십시오.",
    "swapped_words": "문장에서 이 말이 바뀌었습니다. 뜻이 같은지 보십시오.",
    "split_grounds": "나뉜 문단에는 근거 표시가 이어지지 않을 수 있습니다.",
    "length_off": "글 길이가 고른 방식과 다릅니다.",
    "too_long": "고친 글이 이 칸에 넣을 수 있는 길이를 넘어 원래 글을 둡니다.",
    "too_many": "나뉜 문단이 이 칸에 넣을 수 있는 수를 넘어 원래 글을 둡니다.",
    "not_answered": "이 문단은 고친 글을 받지 못했습니다.",
    "planned_line": "앱이 넣은 예상 성과 줄이라 고치지 않습니다.",
}
NONE_SAME = "고칠 것이 없습니다. 원래 글을 그대로 둡니다."
NONE_DROPPED = (
    "고친 글에 원래 글에 없는 내용이 있어 받아들이지 않았습니다. 원래 글을 그대로 둡니다."
)
NONE_OTHER = "받아들일 수 있는 고친 글이 없습니다. 원래 글을 그대로 둡니다."


@dataclass(frozen=True)
class Source:
    """고른 문단 하나. grounds = 그 문단에 이어진 근거 자료의 글."""

    id: str
    text: str
    split_from: str | None = None
    bold: tuple[str, ...] = ()
    grounds: tuple[str, ...] = ()


# ── 1. 글 조각 ─────────────────────────────────────────────
_SENTENCE_END = re.compile(r"(?<=[^\d\s][.!?。])\s+")
_SPACES = re.compile(r"\s+")
_MARKER = re.compile(r"^(?:[○●•◦▪■□·*\-–]|\d{1,2}[.)]|[가-하][.)]|[①-⑳])\s+")
_LABEL = re.compile(
    r"[\[(<]\s*/?\s*(?:p|g|ctx)\d+\s*[\])>]|</?doc\b[^>]*>|\bs\d+:\w+:\d+", re.IGNORECASE
)


def flat(text: str) -> str:
    return _SPACES.sub(" ", text or "").strip()


def sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE_END.split(flat(text)) if s]


def clean_piece(text: str, source: str) -> str:
    """AI 가 쓴 문단 하나 → 기호 없는 한 줄. 앱이 붙인 표식과 머리표(원래 글에 없던 것)를 뗀다."""
    out = flat(clean_sentence(_LABEL.sub(" ", text)))
    if _MARKER.match(out) and not _MARKER.match(flat(source)):
        out = _MARKER.sub("", out, count=1)
    return out


# ── 2. 수와 이름 ───────────────────────────────────────────
def _widened(texts: Iterable[str]) -> list[str]:
    """허용 글 + 같은 수의 다른 표기 — `invented_claims` 에 넘기는 글."""
    out = [edit_measures.plain(t) for t in texts if t]
    return [*out, *(f for t in texts if t and (f := edit_measures.number_forms(t)))]


def new_items(text: str, pool: Sequence[str]) -> list[str]:
    """글에 든 수·이름 가운데 pool 에 없는 것."""
    hay = claims.squash(" ".join(_widened(pool))).lower()
    named = [
        *claims.source_phrases(text),
        *claims.korean_numbers(
            edit_measures.without_once(
                edit_measures.IDIOM.sub(" ", edit_measures.plain(text)), " ".join(pool)
            )
        ),
        *claims.org_names(text),
        *claims.person_names(text),
        *claims.latin_names(text),
        *claims.urls(text),
        *claims.policy_names(_plain_plan(text, " ".join(pool))),
    ]
    found = [shown for _, shown in edit_measures.wrong(text, pool)]
    for name in named:  # "한 번" 과 "1회" 는 같은 수다
        same = edit_measures.measures(name)
        if claims.squash(name).lower() in hay or (same and edit_measures.all_known(same, pool)):
            continue
        found.append(name)
    return list(dict.fromkeys(found))[:MAX_ITEMS]


# "구축할 계획"·"중복 구매 축소 계획" — 계획의 이름이 아니라 앞으로 하겠다는 말이다
_WILL = re.compile(r"([가-힣]+)\s+계획(?=\s*(?:이다|임|입니다|이며|이고|수립|[.,;)]|$))")
_ACTIONS = frozenset(
    (
        "강화 축소 확대 감소 교체 검토 수립 정비 개편 추진 평가 분석 조사 측정 점검 전환 "
        "설정 보완 관리 "
        "운영 시험 수집 정리 비교 도출 제시 작성 실험 진단 보급 감축 폐지 통합 조정 배치 "
        "선정 활용 단축 "
        "예측 모집 교육 공유 제안 연계 완화 신설 반영"
    ).split()
) | frozenset(RESULT_NOUN_VERBS)


def _plain_plan(text: str, source: str) -> str:
    """이름을 찾는 검사에 넘길 글 — "…할 계획이다"·"축소 계획" 을 "… 예정" 으로."""
    if "계획" not in text:
        return text
    known = edit_words.pairs(claims.squash(source))

    def swap(m: re.Match[str]) -> str:
        word = m[1]
        final = (ord(word[-1]) - 0xAC00) % 28
        action = word[-2:] in _ACTIONS or word.endswith("화")
        action = action and edit_words.pairs(word[:2]) & known
        return f"{word} 예정" if final == 8 or action or word in _ACTIONS else m[0]  # 8 = 받침 ㄹ

    return _WILL.sub(swap, text)


# 우리말로 적힌 기술 이름의 흔한 약어 — 같은 말이다
_SHORT = {"인공지능": "AI", "사물인터넷": "IoT", "폐쇄회로": "CCTV", "정보통신기술": "ICT"}


def _names(texts: Sequence[str]) -> str:
    text = " ".join(texts)
    return " ".join([text, *(v for k, v in _SHORT.items() if k in text)])


# 흔한 기술 이름(LiDAR·YOLO …)도 원문에 없으면 새 내용이다. 단위는 수치 대조가 본다.
_LATIN = re.compile(r"(?<![A-Za-z\d/])[A-Za-z][A-Za-z0-9\-]{1,}")
_WEB = re.compile(r"(?:https?://|www\.)\S+")


# 띄어쓰기 없이 이어진 글·수 — 정상 글에는 없다. 정규식이 자리마다 끝까지 훑어 느려진다
_SOLID = re.compile(r"[가-힣]{40}(?=[가-힣])|[\d,.]{40}(?=[\d,.])")


def calm(text: str) -> str:
    """검사에 넘길 글 — 아주 긴 덩어리만 끊는다. 돌려주는 글은 바꾸지 않는다."""
    return _SOLID.sub(r"\g<0> ", text)


# ── 3. 문장 하나의 판정 ────────────────────────────────────
def _bare(text: str) -> str:
    return claims.squash(text).rstrip(".!?。")


def judge(
    sentence: str, source: Source, cell_texts: Sequence[str] = (), instruction: str = ""
) -> str | None:
    """받아들이지 않을 까닭(`DROP_MESSAGES` 의 key). 받아들이면 None."""
    if has_internal_id(sentence) or _LABEL.search(sentence):
        return "format"
    if _bare(sentence) in {_bare(s) for s in [source.text, *sentences(source.text)]}:
        return None  # 원문의 문장 그대로 — 일부만 같은 것은 아래 검사를 모두 지난다
    if len(sentence) > MAX_SENTENCE:
        return "long_sentence"
    sentence = calm(sentence)
    allowed = [source.text, *cell_texts, *source.grounds]
    given = [*allowed, instruction] if instruction else allowed
    if set(foreign_script_chars(sentence)) - set("".join(given)):
        return "foreign"
    if edit_tense.achieved(sentence, source.text):
        return "achieved"
    if edit_tense.cut(sentence, source.text):
        return "cut"
    # 수·이름은 사용자가 준 것을 받지만 '최초'·'제일' 은 사용자가 시켜도 자료가 있어야 한다
    hay = claims.squash(" ".join(allowed))
    if any(
        w not in hay for w in claims.superlatives(edit_measures.up_to_known(sentence, allowed))
    ) or edit_meaning.new_praise(sentence, allowed):
        return "superlative"
    if edit_measures.flipped_bounds(sentence, source.text, [*cell_texts, *source.grounds]):
        return "bound"
    if edit_meaning.flipped(sentence, source.text, allowed[1:]):
        return "flipped"
    if reason := edit_meaning.new_claims(sentence, given):
        return reason
    if wrong := edit_measures.wrong(sentence, given):
        return wrong[0][0]
    names = _names(given)
    plain = edit_measures.plain(edit_measures.up_to_known(sentence, allowed))
    latin = {w.lower() for w in _LATIN.findall(names)}
    if any(w.lower() not in latin for w in _LATIN.findall(_WEB.sub(" ", plain))):
        return "url" if claims.urls(sentence) and not claims.latin_names(sentence) else "latin_name"
    plain = _plain_plan(
        edit_measures.without_known(edit_measures.IDIOM.sub(" ", plain), given), names
    )
    if reason := claims.invented(plain, [*_widened(given), names]):
        return reason
    return "unrelated" if edit_words.unrelated(sentence, given) else None


# ── 4. 사람이 볼 것 ────────────────────────────────────────
def _notice(code: str, items: Iterable[str] = ()) -> RewriteNotice:
    return RewriteNotice(code=code, message=NOTICE_MESSAGES[code], items=list(items)[:MAX_ITEMS])


def notices(
    after: str, source: Source, cell_texts: Sequence[str] = (), instruction: str = ""
) -> list[RewriteNotice]:
    """받아들인 글에서 사람이 볼 것 — 문단 전체로 견준다."""
    before = source.text
    known = [before, *cell_texts, *source.grounds]
    out: list[RewriteNotice] = []
    if lost := edit_measures.lost(before, after):
        out.append(_notice("number_lost", lost))
    if edit_measures.reordered(before, after):
        out.append(_notice("number_order"))
    if changed := edit_measures.bound_changes(before, after):
        out.append(_notice("bound_changed", changed))
    if edit_meaning.negation(before, after):
        out.append(_notice("negation_changed"))
    if edit_meaning.turned(before, after):
        out.append(_notice("direction_changed"))
    if edit_meaning.hedge_lost(before, after):
        out.append(_notice("hedge_lost"))
    if edit_tense.will_lost(before, after):
        out.append(_notice("will_lost"))
    if edit_tense.undone(before, after):
        out.append(_notice("done_to_plan"))
    if unclear := edit_tense.unclear(after, before):
        out.append(_notice("tense_unclear", unclear))
    fresh = new_items(after, [before])
    given = new_items(after, known) if instruction else []
    if other := [x for x in fresh if x not in given]:
        out.append(_notice("from_elsewhere", other))
    words = edit_words.new_nouns(after, [*_widened(known), _names(known)], before)
    asked = [w for w in words if instruction and w not in edit_words.new_nouns(w, [instruction])]
    if mine := list(dict.fromkeys([*given, *asked])):
        out.append(_notice("from_instruction", mine))
    words = [w for w in words if w not in asked and not any(w in x for x in mine)]
    parts = [s for t in known for s in sentences(t)]
    swapped = [w for s in sentences(after) for w in edit_words.swapped_words(s, parts, before)]
    swapped = [w for w in dict.fromkeys(swapped) if not any(n in w for n in [*words, *mine])]
    words = [w for w in words if not edit_measures.same_cycle(w, known)]
    if any(n.code == "negation_changed" for n in out):  # 이미 따로 알렸다
        swapped = [w for w in swapped if not edit_words.denial(w)]
    # 말에 대한 알림은 문단에 한 줄이다 — 두 줄로 나누면 읽지 않고 지나친다
    if words:
        out.append(_notice("new_words", [*words, *swapped]))
    elif swapped:
        out.append(_notice("swapped_words", swapped))
    return out


# ── 5. 차이 ───────────────────────────────────────────────
_TOKEN = re.compile(r"\s+|\S+")
_MAX_PAIRS = 500_000  # 같은 낱말만 되풀이한 글이면 흔한 낱말은 짝짓지 않는다 — 시간이 제곱으로 는다


def diff(before: str, after: str) -> list[DiffPart]:
    """낱말 단위 차이. same + del 을 이으면 before, same + add 를 이으면 after 다."""
    if before == after:
        return [DiffPart(op="same", text=before)] if before else []
    a, b = _TOKEN.findall(before), _TOKEN.findall(after)
    steps: list[tuple[str, str]] = []  # (빠진 글, 들어온 글) — 같으면 ("", "") 대신 아래 same
    out: list[DiffPart] = []

    def flush() -> None:
        gone, come = "".join(x for x, _ in steps), "".join(y for _, y in steps)
        steps.clear()
        if gone:
            out.append(DiffPart(op="del", text=gone))
        if come:
            out.append(DiffPart(op="add", text=come))

    there = Counter(b)
    heavy = sum(n * there[w] for w, n in Counter(a).items()) > _MAX_PAIRS
    codes = SequenceMatcher(None, a, b, autojunk=heavy).get_opcodes()
    for n, (op, i1, i2, j1, j2) in enumerate(codes):
        old, new = "".join(a[i1:i2]), "".join(b[j1:j2])
        if op != "equal":
            steps.append((old, new))
        elif not old.strip() and 0 < n < len(codes) - 1:
            steps.append((old, old))  # 바뀐 말 사이의 빈칸 — 조각나지 않게 함께 묶는다
        else:
            flush()
            out.append(DiffPart(op="same", text=old))
    flush()
    return out


# ── 6. AI 의 답 → 후보 ─────────────────────────────────────
def label(index: int) -> str:
    return f"p{index + 1}"


def parse(data: Any, count: int) -> dict[int, list[str]] | None:
    """`{"paragraphs": [{"ref": "p1", "texts": ["…"]}]}` → {고른 문단 순서: 글들}. 꼴이 다르면 None.
    모르는 표식은 버리고, 같은 표식이 또 오면 처음 것만 쓴다."""
    rows = data.get("paragraphs") if isinstance(data, Mapping) else None
    if not isinstance(rows, list):
        return None
    refs = {label(i): i for i in range(count)}
    out: dict[int, list[str]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        at, texts = refs.get(str(row.get("ref"))), row.get("texts")
        if isinstance(texts, str):
            texts = [texts]
        if at is None or at in out or not isinstance(texts, list):
            continue
        if all(isinstance(t, str) for t in texts):
            out[at] = [t for t in texts if t.strip()]
    return out or None


@dataclass
class Assessed:
    changes: list[PassageChange] = field(default_factory=list)
    retry: list[str] = field(default_factory=list)  # 다시 시킬 때 덧붙일 말 (길이·문단 수)
    off: set[int] = field(default_factory=set)  # 그 까닭이 된 문단


def better(first: Assessed, second: Assessed, room: int) -> Assessed:
    """다시 받은 답과 견주어 **문단마다** 나은 쪽 — 다른 문단 때문에 다시 시켰다고 멀쩡한 첫 답을
    버리지 않는다. 같으면 첫 답. 섞은 문단 수가 칸을 넘으면 통째로 나은 쪽."""

    def score(found: Assessed, i: int) -> tuple[int, int, int]:
        c = found.changes[i]
        rank = {"kept": 0, "same": 1, "changed": 2}[c.state]
        return rank, -len(c.dropped), -(i in found.off)

    every = range(len(first.changes))
    picks = [second if score(second, i) > score(first, i) else first for i in every]
    mixed = Assessed(changes=[p.changes[i] for i, p in enumerate(picks)])
    if sum(len(c.blocks) for c in mixed.changes) <= room:
        return mixed
    return max(first, second, key=lambda f: [sum(score(f, i)[n] for i in every) for n in range(3)])


def assess(
    answer: Mapping[int, Sequence[str]],
    sources: Sequence[Source],
    originals: Sequence[EditParagraph],
    *,
    allow: EditAllow,
    action: RewriteAction,
    room: int,
    max_pieces: int,
    mark: str,
    cell_texts: Sequence[str] = (),
    instruction: str = "",
) -> Assessed:
    """검사를 지난 후보. room = 그 자리에 둘 수 있는 문단 수, mark = 새 문단 번호에 넣을 값."""
    out = Assessed()
    pieces = {
        i: [
            p for t in texts for line in t.splitlines() if (p := clean_piece(line, sources[i].text))
        ]
        for i, texts in answer.items()
    }
    near = [calm(t) for t in cell_texts]
    crowded = sum(len(pieces.get(i) or [""]) for i in range(len(sources))) > room
    if crowded:
        out.retry.append(f"문단은 모두 합해 {room}개까지입니다. 나누지 마십시오.")
    for i, (src, original) in enumerate(zip(sources, originals, strict=True)):
        texts = pieces.get(i)
        change = PassageChange(
            id=src.id,
            before=src.text,
            blocks=[original],
            diff=diff(src.text, src.text),
        )
        out.changes.append(change)
        if not texts:
            change.notices.append(_notice("not_answered"))
            continue
        if len(texts) > max_pieces or (crowded and len(texts) > 1):
            if not crowded:
                out.retry.append(f"{label(i)}: 한 문단은 {max_pieces}개까지만 나눌 수 있습니다.")
            out.off.add(i)
            change.notices.append(_notice("too_many"))
            continue
        longest = max(allow.max_chars, len(src.text))
        if any(len(t) > longest for t in texts):
            out.retry.append(f"{label(i)}: 한 문단은 {longest}자까지입니다. 더 짧게 쓰십시오.")
            out.off.add(i)
            change.notices.append(_notice("too_long"))
            continue
        ratio = sum(map(len, texts)) / max(len(src.text), 1)
        off = not action.min_ratio <= ratio <= action.max_ratio
        if off:
            out.off.add(i)
            low, high = int(len(src.text) * action.min_ratio), int(len(src.text) * action.max_ratio)
            out.retry.append(f"{label(i)}: 글자 수를 {low}~{high}자로 맞추십시오.")
        seen = replace(src, text=calm(src.text), grounds=tuple(map(calm, src.grounds)))
        kept: list[str] = []
        for text in texts:
            good: list[str] = []
            for s in sentences(text):
                reason = judge(s, seen, near, instruction)
                if reason is None:
                    good.append(s)
                else:
                    change.dropped.append(
                        DroppedSentence(text=s, reason=reason, message=DROP_MESSAGES[reason])
                    )
            if good:
                kept.append(" ".join(good))
        if not kept:
            continue
        if [flat(src.text)] == kept:
            change.state = "same"
            continue
        change.state = "changed"
        change.blocks = _blocks(kept, src, allow, f"{mark}{i}")
        change.diff = diff(src.text, "\n".join(kept))
        if change.dropped:
            change.notices.append(_notice("sentence_dropped"))
        change.notices += notices(calm(" ".join(kept)), seen, near, instruction)
        if len(kept) > 1 and src.grounds:
            change.notices.append(_notice("split_grounds"))
        if off and not action.min_ratio * 0.9 <= ratio <= action.max_ratio * 1.1:
            change.notices.append(_notice("length_off"))
    return out


def _blocks(texts: Sequence[str], src: Source, allow: EditAllow, mark: str) -> list[EditParagraph]:
    """첫 문단이 원래 번호를 잇고 나머지는 새 번호 + `from`. 굵게 한 말은 남아 있으면 잇는다."""
    out: list[EditParagraph] = []
    for n, text in enumerate(texts):
        bold = emphasis.carry(src.bold, text) if allow.bold else []
        first = n == 0
        out.append(
            EditParagraph(
                id=src.id if first else f"n:ai{mark}-{n}",
                runs=edit_map.runs_of(text, bold),
                split_from=src.split_from if first else (src.split_from or src.id),
            )
        )
    return out


def summary(changes: Sequence[PassageChange]) -> tuple[str, str]:
    """(status, 화면에 보일 말)."""
    if any(c.state == "changed" for c in changes):
        return "ok", ""
    if any(c.dropped for c in changes):
        return "none", NONE_DROPPED
    return "none", NONE_SAME if all(c.state == "same" for c in changes) else NONE_OTHER


# ── 7. AI 에게 보내는 글 ───────────────────────────────────
def _doc(id_: str, text: str) -> str:
    return trust.wrap_untrusted([Chunk(chunk_id=id_, doc_id=id_, ordinal=0, text=text)])


def build_prompt(
    sources: Sequence[Source],
    *,
    title: str,
    action: RewriteAction,
    allow: EditAllow,
    room: int,
    max_pieces: int,
    cell_texts: Sequence[str] = (),
    context: Sequence[tuple[str, str]] = (),
    ground_chars: int = 1500,
    instruction: str = "",
) -> str:
    """문서의 글·근거 자료는 비신뢰 구획(`<doc>`) 안에만, 사용자의 요청은 구획 밖의 한 줄."""
    parts = [f"[요청] {action.label} — {flat(action.prompt)}"]
    if instruction:
        parts.append(f'[사용자의 요청] "{trust.escape_untrusted(flat(instruction))}"')
    parts += [
        f"[칸 이름] {trust.escape_untrusted(flat(title))}",
        trust.UNTRUSTED_NOTICE,
        "[고칠 문단]",
        *(_doc(label(i), s.text) for i, s in enumerate(sources)),
    ]
    if rest := "\n".join(t for t in cell_texts if t):
        parts += ["[같은 칸의 다른 글 — 고치지 않는다]", _doc("cell", rest)]
    grounds = [(i, g) for i, s in enumerate(sources) for g in s.grounds if g and ground_chars]
    if grounds:
        parts.append("[문단에 이어진 근거 자료 — 그 문단의 사실을 확인할 때만 쓴다]")
        parts += [f"{label(i)} 의 근거\n{_doc(f'g{n + 1}', g[:ground_chars])}"
                  for n, (i, g) in enumerate(grounds)]  # fmt: skip
    if context:
        parts.append("[문서의 다른 칸 — 흐름만 본다. 여기의 수·이름·사실을 옮기지 않는다]")
        parts += [_doc(f"ctx{n + 1}", f"{t}\n{body}") for n, (t, body) in enumerate(context)]
    pieces = min(max_pieces, room - len(sources) + 1)
    split = "나누지 않는다" if pieces <= 1 else f"문단 하나를 {pieces}개까지 나눌 수 있다"
    low, high = int(action.min_ratio * 100), int(action.max_ratio * 100)
    parts += [
        f"[길이] 문단마다 원래 글자 수의 {low}~{high}%, 한 문단 {allow.max_chars}자까지. {split}. "
        "문단을 합치지 않는다.",
        "[출력] 지시한 모양의 JSON 객체 하나.",
    ]
    return "\n\n".join(parts)
