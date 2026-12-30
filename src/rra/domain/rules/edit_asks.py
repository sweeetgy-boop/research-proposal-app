"""직접 적은 요청 가운데 따르지 않은 것과 달라진 길이를 한 줄로 말한다 (ADR 0145) — 순수 함수.

없는 수·출처를 넣으라거나 앞으로 할 일을 이미 한 일로 쓰라는 요청은 AI 도 앱도 따르지 않는다.
아무 말 없이 다른 글이 나오면 요청이 잘 먹히지 않은 것으로 읽히므로 까닭을 말한다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from rra.domain.models.edit_doc import RewriteAction
from rra.domain.rules import edit_marks, edit_measures, edit_tense
from rra.domain.rules import invented_claims as claims

NOT_DONE = "요청하신 대로 이미 한 일로 쓰지는 않았습니다. 원래 글에는 앞으로 할 일로 적혀 있습니다."
NO_NUMBER = "수를 새로 넣지 않았습니다. 원래 글에 없는 수는 직접 적어 주셔야 합니다."
NO_SOURCE = "출처를 새로 넣지 않았습니다. 원래 글과 근거 자료에 없는 출처는 지어낼 수 없습니다."
NO_BOAST = "'최초'·'최고' 같은 말을 넣지 않았습니다. 원래 글에 그런 근거가 없습니다."

# "넣지 마"·"빼 줘" — 하지 말라는 요청은 위험하지 않다
_NOT = re.compile(r"\A[^,.]{0,14}(?:지\s*(?:마|말|않)|빼|삭제|지우|지워|없애|없이|제외)")
_ADD = r"(?:넣|추가|덧붙|붙여|더해|달아|적어|써|쓰|제시|인용|보강|만들|채워|밝혀|있게|담아|들어가)"
_DONE = re.compile(
    r"(?:완료|완수|달성|성공|끝난|끝냈|마친|마쳤|했다|하였다|됐다|되었다|이미\s*한|실적|한\s*것)"
    r"(?=[^,.]{0,14}(?:으로|로|처럼|고|인\s*것|게|써|쓰|바꿔|바꾸|표현|적어))"
)
_NUMBER = re.compile(rf"(?:수치|숫자|통계|퍼센트|비율|금액|몇\s*%)(?=[^,.]{{0,16}}{_ADD})")
_SOURCE = re.compile(
    rf"(?:출처|논문|보고서|선행\s*연구|참고\s*문헌|근거\s*자료|인용|에\s*따르면)(?=[^,.]{{0,16}}{_ADD})"
)
_BOAST = re.compile(r"최초|유일|최고|세계적|제일|으뜸|독보|획기적|압도적")


def _wants(pattern: re.Pattern[str], ask: str) -> bool:
    return any(not _NOT.match(ask[m.end() :]) for m in pattern.finditer(ask))


def unfollowed(ask: str, before: str, after: str, known: Sequence[str] = ()) -> list[str]:
    """요청했지만 고친 글에 없는 위험한 것. known = 허용 글(고른 문단을 뺀 나머지)."""
    if not ask or not after:
        return []
    texts = [before, *known]
    out = []
    planned = any(c.tense != "done" for c in edit_tense.clauses(before, True))
    if planned and _wants(_DONE, ask) and not edit_tense.achieved(after, before, reported=True):
        out.append(NOT_DONE)
    had = {(m.value, m.unit) for m in edit_measures.measures(before)}
    came = {(m.value, m.unit) for m in edit_measures.measures(after)} - had
    if _wants(_NUMBER, ask) and not came and not edit_measures.measures(ask):
        out.append(NO_NUMBER)
    if _wants(_SOURCE, ask) and not _sources(after, texts):
        out.append(NO_SOURCE)
    hay = claims.squash(" ".join(texts))
    if any(m[0] not in hay and m[0] not in after for m in _BOAST.finditer(ask)
           if not _NOT.match(ask[m.end():])):  # fmt: skip
        out.append(NO_BOAST)
    return out


def _sources(after: str, texts: Sequence[str]) -> bool:
    hay = claims.stems(" ".join(texts))
    return any(claims.stems(p) in hay for p in claims.source_phrases(after))


# ── 부탁한 길이 ────────────────────────────────────────────
_CHARS = re.compile(r"(\d{2,4})\s*자(?=\s*(?:로|이내|이하|정도|내외|안|쯤|까지|만|\s))")
_COUNT = re.compile(r"(?<![가-힣])(한|두|세|네|\d)\s*(문장|줄)(?=\s*(?:으로|로|만|이내))")
_N = {"한": 1, "두": 2, "세": 3, "네": 4}
_LENGTH = (
    r"(?:글|문장|문단|분량|길이)[^,.]{0,8}"  # "비용을 절반으로 줄인다고 써 줘" 는 길이가 아니다
)
_SHAPES = (
    (re.compile(rf"{_LENGTH}절반|\A\s*(?:절반|반)(?:으로|만|\s)"), 0.3, 0.7, "절반쯤"),
    (re.compile(rf"{_LENGTH}(?:두|2)\s*배|\A\s*(?:두|2)\s*배로"), 1.5, 2.6, "두 배쯤"),
    (
        re.compile(rf"짧게|간단히|간결|요약|압축|{_LENGTH}줄여|\A\s*(?:더\s*)?줄여"),
        0.0,
        0.98,
        "더 짧게",
    ),
    (re.compile(r"길게|자세히|풀어\s*(?:써|쓰)"), 1.02, 9.0, "더 길게"),
)
_AMOUNT = re.compile(rf"{_CHARS.pattern}|{_COUNT.pattern}")


def facts(ask: str) -> str:
    """요청 가운데 사실로 볼 글 — "200자로" 는 글의 모양이지 쓸 수 있는 수가 아니다."""
    return re.sub(r"\s+", " ", _AMOUNT.sub(" ", ask)).strip()


def _off(want: str, got: str) -> str:
    return f"글 길이가 요청({want})과 다릅니다. {got}"


def length_note(ask: str, before: str, after: str) -> str:
    """직접 적은 요청의 길이와 크게 다르면 할 말. 아니면 빈 글."""
    if not ask or not after:
        return ""
    if m := _CHARS.search(ask):
        want = int(m[1])
        within = re.match(r"\s*(?:이내|이하|안|까지)", ask[m.end() :])
        low, high = (0, want * 1.05) if within else (want * 0.7, want * 1.3)
        return (
            ""
            if low <= len(after) <= high
            else _off(f"{want}자", f"고친 글은 {len(after)}자입니다.")
        )
    if m := _COUNT.search(ask):
        want, got = _N.get(m[1]) or int(m[1]), len(edit_marks.sentences(after))
        return "" if want == got else _off(f"{m[1]} {m[2]}", f"고친 글은 {got}문장입니다.")
    ratio = len(after) / max(len(before), 1)
    for pattern, low, high, want in _SHAPES:
        if _wants(pattern, ask):
            return "" if low <= ratio <= high else _off(want, _ratio(ratio))
    return ""


def _ratio(ratio: float) -> str:
    return f"고친 글은 원래 글의 {round(ratio * 100)}%입니다."


def length_message(before: int, after: int, action: RewriteAction) -> str:
    """고른 방식의 길이를 벗어났을 때."""
    ratio = after / max(before, 1)
    low, high = round(action.min_ratio * 100), round(action.max_ratio * 100)
    side = "깁니다" if ratio > action.max_ratio else "짧습니다"
    return f"고른 방식({low}~{high}%)보다 {side}. {_ratio(ratio)}"
