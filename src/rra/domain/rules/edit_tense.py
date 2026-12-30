"""앞으로 할 일을 이미 한 일처럼 고쳤는가 (ADR 0134) — 순수 함수.

원문은 **고른 문단의 글만** 본다. 원문을 절로 나누어 절마다 지난 일(done)·앞으로 할 일(plan)·지금의
일(now)로 가르고, 고친 글의 지난 일은 (1) 같은 말이 원문에 지난 일로 있거나 (2) 원문에서 가장
가까운 절이 지난 일일 때만 받는다. 원문 어딘가에 지난 일이 있다는 것만으로는 다른 계획 문장을
실적으로 쓰지 못한다.

`reported` 는 편집 화면만 켠다: "1,150건이었다"·"12% 절감."·"측정하지 않음." 처럼 지난 일을 적은
원문을 알아보고, 천 단위 쉼표에서 절을 끊지 않으며, 뒤 절의 "예정" 을 끝맺은 앞 절에 옮기지 않는다.
연구보고서의 문장 검사는 이 모듈을 함께 쓰지만 기본값(False)이라 그 결과는 달라지지 않는다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from rra.domain.rules import edit_words
from rra.domain.rules import invented_claims as claims
from rra.domain.rules.promo_stages import RESULT_NOUN_VERBS

VERBS = "|".join(sorted(RESULT_NOUN_VERBS, key=len, reverse=True))
# 이룬 물건·상태를 뜻하는 말 — "구축된다" 를 "구축됨" 으로 줄이면 이미 지은 것으로 읽힌다
_BUILD = frozenset("구축 개발 완료 완성 달성 제작 설치 구현 성공 보급 도입 종료".split())
# 되풀이하는 일 — 원문이 지금의 일이면 "~하고 있다" 로 써도 같은 뜻이다
_ACTIVITY = frozenset("수행 실시 시행 확인 운영 관리 사용 활용 가동 점검 이용".split())

# 명사로 끊은 자리 — 개조식의 끝과 이어 주는 말 앞을 같은 경계로 본다
_STOP = r"(?=\s*(?:[.,;)·ㆍ]|$)|\s+(?:및|그리고|또는)(?![가-힣])|[과와]\s)"
_NOUN_DONE = re.compile(rf"({VERBS})\s*(함|됨){_STOP}")
_ONGOING = re.compile(
    rf"({VERBS}|{'|'.join(sorted(_ACTIVITY))})\s*"
    r"(?:(?:하고|되고)\s*있|중(?:이다|임|입니다|이며|인\s|에\s*있|\s*(?:[.,;)]|$)))"
)
_DOING = re.compile(r"([가-힣]+)고\s*있")
_DONE_WORD = re.compile(
    r"(완료|완수|달성|성공|획득)"
    r"(?!\s*[을를이가은는]?\s*(?:목표|계획|예정|추진|위해|위한|위하|후|뒤|시|여부|하|할|한"
    r"|함|해|했|될|되|된"
    r"|됨|됐|도|율|률|기준|조건|까지|일|가능|못))"
)
_GOT = re.compile(rf"(확보|입증){_STOP}")  # 개조식 끝의 "방법 확보"
_SAID = re.compile(r"다\s*[.]?\s*$")  # 풀어 쓴 끝맺음
_FINISHED = re.compile(
    r"(?<![가-힣])이미(?![가-힣])|(?:마친|끝낸|끝난|끝마친)(?!\s*(?:뒤|후|다음|직후))"
    r"|마침(?!내)|마치고|끝냄|[을를]\s*거친(?=\s)"
)
_HELD = re.compile(
    r"(?<![가-힣])기(?:개발|구축|도입|확보|설치|제작|시행)|실적\s*(?:보유|확보|[이을]\s)"
)
# "제시한 바 있다"·"잠긴 적이 있다"
_KNOWN_FACT = re.compile(r"([가-힣]+)\s+(?:바|적)\s*(?:가|이|도)?\s*(?:있|없)")
_ADNOMINAL = re.compile(rf"({VERBS})\s*(?:된|한)(?=\s+(?!뒤|후|다음|경우|상태|때|바\s))")
_EFFECT = re.compile(
    r"효과[가를도]?\s*(?:보[이인여]|있다|있음|있습|나타|뚜렷|크다|큼|큽|높다|높음|높습)"
)
PLAN = re.compile(r"예정|계획|목표|고자\s*(?:하|한|함|합)|[할될킬일릴줄]\s*것|추진|차년도|단계에")
_FUTURE = re.compile(r"예정|계획|목표|고자\s*(?:하|한|함|합)|[가-힣]\s*것(?:이|으로|임)")
_CURRENT = re.compile(r"현재|지금|기존|매일|매월|매년|매주|고\s*있|(?:하루|월|주|연)\s*\d")
_TURNS_OUT = re.compile(rf"({VERBS}|{'|'.join(sorted(_ACTIVITY))})\s*(?:된다|됩니다|되며|되어)")
_PLAIN_END = re.compile(r"(?:한다|합니다|된다|됩니다)\s*[.]?\s*$")
_LINK = re.compile(
    r"[,;]\s*|(?<=[가-힣]고)(?<!사고)(?<!재고)(?<!보고)(?<!창고)(?<!신고)(?<!참고)(?<!경고)\s+"
    r"|(?<=[가-힣]며)\s+|(?<=지만)\s+|(?<=으나)\s+|(?<=되나)\s+|(?<=하여)\s+|(?<=되어)\s+"
)
_SENTENCE = re.compile(r"(?<=[^\d\s][.!?。])\s+|\n+")
_COPULA_VERBS = frozenset("줄높보붙먹들쌓녹속숙움직모")


@dataclass(frozen=True)
class Past:
    key: str  # 어간 ("수집"·"만들")
    start: int
    state: bool = False  # 있었다·없었다·이었다


# "막혔는지 본다"·"막혔을 때" — 지난 일이라고 말한 것이 아니다
_IF = re.compile(
    r"는지|는가|을지|을\s*(?:때|경우)|으면|다면|더라도|다가|다는\s*(?:신고|민원|문의|연락|접수)"
)


def _past(text: str) -> list[Past]:
    """지난 일로 활용한 말 — ㅆ 받침으로 찾는다(했·됐·썼·뒀·혔 …). "있"·"겠" 은 아니다."""
    out: list[Past] = []
    for i, ch in enumerate(text):
        at = ord(ch) - 0xAC00
        if not 0 <= at < 11172 or at % 28 != 20 or ch in "있겠":
            continue
        rest = text[i + 1 : i + 12]
        if rest[:1] not in tuple("다음고으던습지는기을네어나") or _IF.match(rest):
            continue
        start = i
        while start and "가" <= text[start - 1] <= "힣":
            start -= 1
        head = text[start:i]
        if ch in "었았":
            state = head[-1:] in ("있", "없", "이", "아") or head.endswith("아니")
            key = re.sub(r"되\Z", "", head)
        elif ch == "였":
            verb = head[-1:] in _COPULA_VERBS or head.endswith("하")
            state, key = not verb, re.sub(r"하\Z", "", head)
        elif ch in "했됐":
            state, key = False, head
        else:
            key = head + edit_words.loose(ch)
            state = key in ("그치", "머무")  # "일부에 그쳤다" 는 "일부였다" 다
        if not key:  # "점검을 했다" — 앞말이 어간이다
            before = text[max(0, start - 60) : start].split()
            key = claims.stem(before[-1]) if before else ch
        out.append(Past(key, start, state))
    return out


def is_past(word: str) -> bool:
    """지난 일로 활용한 말인가."""
    return bool(_past(word))


def _done(text: str) -> bool:
    """지난 일을 적은 글인가 (활용한 말로)."""
    return (
        any(not p.state for p in _past(text))
        or _FINISHED.search(text) is not None
        or any(_final_n(m[1]) for m in _KNOWN_FACT.finditer(text))
    )


def _done_noun(text: str) -> bool:
    """명사로 끝맺은 지난 일("조사 완료") — 뒤 절이 계획이면("… 완료를 목표로") 계획이다."""
    return _NOUN_DONE.search(text) is not None or _DONE_WORD.search(text) is not None


def _final_n(word: str) -> bool:
    return (ord(word[-1]) - 0xAC00) % 28 == 4


@dataclass(frozen=True)
class Clause:
    text: str
    tense: str  # done · plan · now
    heads: frozenset[str]

    @property
    def tight(self) -> str:
        return claims.squash(self.text)


_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
# 재거나 겪은 것을 명사로 끝맺은 절 — "12% 절감."·"균열 3건 확인," · "측정하지 않음."
_NOTED = re.compile(
    r"\d\S*\s+(?:[가-힣]+\s+)?(?:절감|감소|증가|향상|단축|개선|상승|하락|축소|확대|확인|발견|발생"
    r"|접수|적발|검출|기록|완료|달성|설치|실시|수행)\s*[.]?\s*$|지\s*(?:않|못)[았했]?[음함]\s*[.]?\s*$"
)


@lru_cache(maxsize=256)
def clauses(text: str, reported: bool = False) -> list[Clause]:
    """절 — 시제를 적지 않은 앞 절("수집하고")은 뒤 절의 시제를 따른다."""
    out: list[Clause] = []
    if reported:
        text = _THOUSANDS.sub("", text)
    for sentence in _SENTENCE.split(text):
        found: list[Clause] = []
        tense = ""
        for part in reversed([p for p in _LINK.split(sentence) if p and p.strip()]):
            told = reported and (
                bool(_past(part)) or (_NOTED.search(part) is not None and not PLAN.search(part))
            )
            if _done(part) or told or (tense != "plan" and _done_noun(part)):
                tense = "done"
            elif PLAN.search(part):
                tense = "plan"
            elif not tense or re.search(r"(?:지만|으나|되나)\s*$", part):
                tense = "now"
            found.append(Clause(part, tense, frozenset(edit_words.heads(part))))
        out += reversed(found)
    return out


def sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE.split(text) if s.strip()] or [text]


def _nearest(part: str, source: list[Clause]) -> set[str]:
    """가장 가까운 절(겹치는 낱말이 가장 많은 절)들의 시제. 겹치는 말이 없으면 빈 모음."""
    mine = edit_words.heads(part)
    scores = [(len(mine & c.heads), c.tense) for c in source]
    best = max((n for n, _ in scores), default=0)
    return {t for n, t in scores if n == best} if best else set()


def nearest(part: str, source: list[Clause]) -> set[str]:
    """`_nearest` 를 편집 쪽 규칙(`edit_swaps`)에서 쓴다."""
    return _nearest(part, source)


def _around(sentence: str, at: int) -> str:
    """그 자리가 든 절."""
    start = 0
    for m in _LINK.finditer(sentence):
        if m.end() > at:
            return sentence[start : m.end()]
        start = m.end()
    return sentence[start:]


def _uses(c: Clause, key: str) -> bool:
    return any(p.key == key for p in _past(c.text)) or (
        len(key) >= 2 and (key in c.tight or edit_words.head(key) in c.heads)
    )


def _was_done(key: str, part: str, source: list[Clause], whole: str = "") -> bool:
    if not any(c.tense == "done" for c in source):
        return False
    if all(c.tense == "done" for c in source):
        return True
    there = {c.tense == "done" for c in source if _uses(c, key)}
    if len(there) == 1:
        return there.pop()  # 원문이 그 말을 지난 일로만(또는 앞으로 할 일로만) 썼다
    if there:  # "작년에 200개를 바꾸었고 남은 것도 바꾼다" — 무엇을 말하는 절인지로 가린다
        near = _nearest(part, source)
        return (near if len(near) == 1 else _nearest(whole or part, source)) == {"done"}
    return "done" in _nearest(part, source)


def achieved(sentence: str, source: str, reported: bool = False) -> bool:
    """앞으로 할 일(원문)을 이미 했거나 하고 있는 일로 썼는가."""
    src = clauses(source, reported)
    tight = claims.squash(source)
    flat = " ".join(sentence.split())
    if reported:
        flat = _THOUSANDS.sub("", flat)

    def was(key: str, at: int) -> bool:
        return _was_done(key, _around(flat, at), src, flat)

    for p in _past(flat):
        if was(p.key, p.start):
            continue
        thing = flat[max(0, p.start - 60) : p.start].split()[
            -1:
        ]  # "효과가 있었다" — 원문에 없던 결과인가
        if p.key in ("있", "없") and thing and claims.stem(thing[0]) not in tight:
            return True
        if p.state and _nearest(_around(flat, p.start), src) == {"now"}:
            continue  # "한계가 있다" → "한계가 있었다"
        return True
    for m in _NOUN_DONE.finditer(flat):
        if was(m[1], m.start()):
            continue
        if m[1] in _BUILD or m[1] not in tight:
            return True
    for m in _ONGOING.finditer(flat):
        if was(m[1], m.start()) or re.search(rf"{m[1]}(?:하고있|되고있|중)", tight):
            continue
        if not _current(m[1], _around(flat, m.start()), src, source):
            return True
    if "고있" not in tight:  # "방법을 마련하고자 한다" → "방법을 마련하여 쓰고 있다"
        for m in _DOING.finditer(flat):
            if edit_words.head(m[1]) in {h for c in src for h in c.heads}:
                continue
            near = _nearest(_around(flat, m.start()), src) or _nearest(flat, src)
            if near == {"plan"}:
                return True
    for m in _DONE_WORD.finditer(flat):
        if was(m[1], m.start()):
            continue
        return True
    for m in _KNOWN_FACT.finditer(flat):
        if _final_n(m[1]) and not was(re.sub(r"[한된]\Z", "", m[1]), m.start()):
            return True
    for m in _GOT.finditer(flat):
        rest = flat[m.end() :].lstrip()
        if rest[:1] not in (".", ",", ";", ")", "") and (PLAN.search(rest) or _SAID.search(rest)):
            continue  # "방법 확보 및 적용 예정"·"방법 확보와 적용을 검토한다"
        if m[1] not in tight and not was(m[1], m.start()):
            return True
    if any(claims.squash(m[0]) not in tight for m in _HELD.finditer(flat)):
        return True
    for m in _FINISHED.finditer(flat):
        if m[0] not in source and not was(m[0], m.start()):
            return True
    return False


def _current(stem: str, part: str, src: list[Clause], source: str) -> bool:
    if stem not in _ACTIVITY:
        return False
    having = [c for c in src if stem in c.tight]
    if having:
        return any(c.tense == "now" for c in having)
    return _CURRENT.search(source) is not None and _nearest(part, src) == {"now"}


_FOUND = re.compile(r"(?:나타났|드러났|밝혀졌|파악[되됐]|집계[되됐]|조사[되됐]|확인[되됐]|알려졌)")


def firm(sentence: str, source: str) -> bool:
    """`achieved` 가 확실한가 — 원문에 지난 일이 하나도 없거나, 견줄 절이 지난 일이 아니다. 지난
    일도 적힌 원문에서 어느 절을 옮긴 것인지 모르거나 "~로 나타났다" 로 맺었을 뿐이면 의심이다."""
    src = clauses(source, True)
    if any(c.tense == "done" for c in src):
        near = _nearest(sentence, src)
        return bool(near) and "done" not in near
    return _FOUND.search(sentence) is None


def unclear(text: str, source: str, reported: bool = False) -> list[str]:
    """이미 한 일로 읽힐 수도 있는 말 — 버리지는 않고 알린다."""
    src, tight = clauses(source, reported), claims.squash(source)
    flat = " ".join(text.split())
    out: list[str] = []
    for m in _ADNOMINAL.finditer(flat):
        if (
            m[1] in tight
            and not re.search(rf"{m[1]}(?:된(?!다)|한(?!다))", tight)
            and not _was_done(m[1], _around(flat, m.start()), src)
        ):
            out.append(m[0])
    for m in _NOUN_DONE.finditer(flat):
        having = [c for c in src if m[1] in c.tight]
        if having and all(c.tense == "plan" for c in having):
            out.append(m[0])
    for m in _ONGOING.finditer(flat):
        having = [c for c in src if m[1] in c.tight]
        if (
            having
            and not _CURRENT.search(source)
            and all(c.tense != "done" and _PLAIN_END.search(c.text) for c in having)
        ):
            out.append(m[0].strip())
    if any(c.tense == "plan" for c in src):  # 계획뿐인 글에 없던 "운영된다"·"입증된다"
        out += [m[0] for m in _TURNS_OUT.finditer(flat) if m[1] not in tight]
    out += [m[0] for m in _EFFECT.finditer(flat) if claims.squash(m[0]) not in tight]
    return list(dict.fromkeys(out))


_WILL = re.compile(r"고자\s*(?:하|한|함|합)|[가-힣]\s*것(?:이다|임|입니다)")


def will_lost(before: str, after: str) -> bool:
    """ "~할 것이다"·"~하고자 한다" 를 개조식으로 줄이며 앞으로의 일이라는 말이 사라졌는가."""
    if not any("고자" in m[0] or (ord(m[0][0]) - 0xAC00) % 28 == 8 for m in _WILL.finditer(before)):
        return False  # 8 = 받침 ㄹ
    if PLAN.search(after) or re.search(r"기대|예상|전망|필요", after):
        return False
    return any(not _SAID.search(s) for s in _SENTENCE.split(after) if s.strip())


def undone(before: str, after: str) -> bool:
    """이미 한 일을 앞으로 할 일처럼 썼는가."""
    src = clauses(before, True)
    return any(
        c.tense == "plan" and _FUTURE.search(c.text) and _nearest(c.text, src) == {"done"}
        for c in clauses(after, True)
    )


# ── 문장 끝이 잘렸는가 ─────────────────────────────────────
_TAIL = re.compile(
    r"\A(?:[을를이가은는]|하|될|할|한|된)?(?:예정|계획|목표|여부|추진|기대|검토|가능성"
    r"|고볼수없|고보기(?:어렵|힘들)"
    r"|고할수없|고볼근거|는보장|는근거|는뜻은아니|고단정|지않|지못|지는않|지는못|수없"
    r"|할수없|수는없|것은아니|을것|ㄹ것)"
)


def cut(sentence: str, source: str) -> bool:
    """원문 문장의 앞부분만 남겨 예정·부정·유보가 사라졌는가."""
    part = claims.squash(sentence).rstrip(".!?。")
    for whole in _SENTENCE.split(source):
        tight = claims.squash(whole)
        for stem in {part, re.sub(r"다\Z", "", part)}:
            at = tight.find(stem) if len(stem) >= 4 else -1
            if at < 0:
                continue
            rest = tight[at + len(stem) :]
            if stem != part:
                rest = rest.removeprefix("다")
            if _TAIL.match(rest) or re.match(
                r"\A[^,.;]{0,6}(?:고볼수없|고보기어렵|보장이없|근거가없)", rest
            ):
                return True
    return False
