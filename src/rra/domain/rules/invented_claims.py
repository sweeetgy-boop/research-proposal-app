"""지어낸 주장 검사 — AI 가 다듬거나 쓴 문장이 허용 글(사용자 원문·입력)에 없는 사실을
들여왔는가 (ADR 0099).

`numbers.unsupported_numbers`(단위 환산 허용·경고용)·`grounding.ungrounded`(정책·계획 이름)보다
**엄격하다** — 문장을 버릴 때 쓴다. 과하게 버리는 쪽을 택했다. 다만 허용 글에 그대로 있는
표현은 늘 통과한다(원문 그대로의 문장은 버려지지 않는다). 순수 함수, 다른 기능도 쓸 수 있다:

    from rra.domain.rules.invented_claims import invented
    reason = invented(sentence, allowed_texts)   # None 이면 통과, 아니면 갈래 이름(REASONS)

갈래:
1. `source` — 출처 표현(에 따르면·보고서·발표·통계·조사 결과·백서·출처 …)이 든 문장은 그
   출처 구절(표현과 그 앞의 이름 부분, 앞이 없으면 표현과 그 뒤)이 허용 글에 **그대로**
   있어야 한다. 문서 어딘가에 출처 낱말이 있다는 것으로는 통과하지 않는다.
2. `korean_number` — 한글 수사·배수(한·두·세 … 열·수십·수백·수천·수만 + 단위·배, "절반",
   "n배")가 허용 글에 없으면.
3. `number` — 수치는 **같은 값·같은 단위**가 허용 글에 있어야 한다(연도·금액 환산은
   `numbers` 와 같다). 단위 있는 수치를 단위 없는 숫자로 허락하지 않는다("3단계" 가 "3%" 를,
   "15,000" 이 "15,000건" 을 허락하지 않음). 단위 없는 숫자는 같은 값이 어디든 있으면 통과.
4. `org` — 기관·회사 이름: 기관 접미사(부·청·처·국·공단·공사·연구원·연구소·위원회·연맹·
   기구·협회·학회·대학·재단·진흥원·센터·본부 …)로 끝나는 어절, ㈜·(주)·주식회사, 영문 대문자
   약어(2자 이상), "○○와(과) 협력·공동·함께" 앞의 이름이 허용 글에 없으면.
5. `policy_name` — 법·시행령·뉴딜·사업·방안·대책·전략·로드맵·계획·정책·규정·지침 꼴
   **이름**(같은 어절 안에 앞말이 붙은 것 — "철도안전법"·"디지털뉴딜"·"개선방안")이 허용 글에
   없으면. 띄어 쓴 일반어("사업 추진"·"방안 마련")와 "방법·기법·공법" 은 이름이 아니다.
   「」 안 이름·"…계획" 앞 수식어 묶음은 `grounding.ungrounded` 가 본다.
6. `superlative` — 실적형 표현(최초·유일·최고·최대·세계적·국내 첫·독보적·선도적 …)이 허용
   글에 없으면.

허용 글을 좁히는 것은 부르는 쪽 몫이다 — 문서 다듬기는 **그 항목의 원문**만 준다(현황의 "고장
12건 발생" 이 기대효과의 "고장 12건 감소" 를 허락하지 않게).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from rra.domain.rules import grounding
from rra.domain.rules import numbers as num_rules

REASONS: tuple[str, ...] = (
    "source",
    "korean_number",
    "number",
    "org",
    "policy_name",
    "superlative",
)

_PUNCT = "()[]{}<>,.;:!?'\"「」『』“”‘’·…"
# 어절 뒤 조사 (grounding 과 같은 꼴)
_PARTICLE = (
    r"(?:은|는|이|가|을|를|의|에|에서|에는|에도|에만|도|와|과|와의|과의|로|으로|로서|으로서|로써|으로써"
    r"|로의|으로의|만|부터|까지|처럼|보다|이며|며|이고|고|이다|다|입니다|이라|라|인|이란|란|임|이자|과는|와는)"
)


def squash(text: str) -> str:
    return "".join(text.split())


def _haystack(allowed: Iterable[str]) -> str:
    return squash(" ".join(t for t in allowed if t))


def _words(text: str) -> list[str]:
    return [w.strip(_PUNCT) for w in text.split() if w.strip(_PUNCT)]


# ── 1. 출처 ────────────────────────────────────────────────
SOURCE = re.compile(
    r"에\s*따르면|에\s*의하면|보고서|발표|통계|조사\s*결과|연구\s*결과|백서|출처|자료\s*[:：]"
)
_CLAUSE_END = re.compile(r"[,，;]")


def source_phrases(text: str) -> list[str]:
    """출처 표현마다 '출처 구절' — 표현 앞(같은 절)의 두 어절 + 표현. 앞이 비면 표현 +
    뒤 두 어절."""
    out: list[str] = []
    for m in SOURCE.finditer(text):
        before = _CLAUSE_END.split(text[: m.start()])[-1]
        head = before.split()[-2:]
        if head:
            phrase = " ".join([*head, m.group(0)])
        else:
            after = _CLAUSE_END.split(text[m.end() :])[0].split()[:2]
            phrase = " ".join([m.group(0), *after])
        out.append(phrase.strip(_PUNCT + " "))
    return out


# ── 2. 한글 수사·배수 ─────────────────────────────────────
_KO_NUM = (
    r"(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|스무|수십|수백|수천|수만|수억|몇십|몇백|몇천)"
)
_KO_UNIT = r"(?:배|건|회|개|명|대|곳|가지|해|년|개월|달|일|시간|번|차례|퍼센트|%|개소|톤|km)"
KOREAN_NUMBER = re.compile(
    rf"(?<![가-힣]){_KO_NUM}\s*{_KO_UNIT}(?![가-힣])|절반|\d+(?:\.\d+)?\s*배(?![가-힣]{{2}})"
)


def korean_numbers(text: str) -> list[str]:
    return [m.group(0) for m in KOREAN_NUMBER.finditer(text)]


# ── 3. 수치 ────────────────────────────────────────────────
def unmatched_numbers(text: str, allowed: Iterable[str]) -> list[str]:
    """같은 값·같은 단위가 허용 글에 없는 수치 표기."""
    allowed = list(allowed)
    known: set[tuple[str, object]] = set()
    for t in allowed:
        known.update(c for _, c in num_rules.numbers(t or ""))
    values = {v for _, v in known}
    out: list[str] = []
    for shown, (kind, value) in num_rules.numbers(text):
        ok = (kind, value) in known if kind != "bare" else value in values
        if not ok and shown not in out:
            out.append(shown)
    return out


# ── 4. 기관·회사 ───────────────────────────────────────────
_ORG_SUFFIX = (
    r"(?:부|청|처|국|공단|공사|연구원|연구소|위원회|연맹|기구|협회|학회|대학교|대학|재단|진흥원|센터|본부"
    r"|은행|공기업|그룹|회사)"
)
_ORG = re.compile(rf"\A([가-힣A-Za-z]{{2,}}{_ORG_SUFFIX}){_PARTICLE}{{0,2}}\Z")
NOT_ORG: frozenset[str] = frozenset(
    (
        "내부 외부 일부 전부 세부 대부 상부 하부 중앙부 하단부 상단부 대처 조처 출처 용처 "
        "요청 신청 민원처 결국 전국 당국 약국 보수공사 개량공사 건설공사 시설공사 공사기간 "
        "정비공사 선로공사 "
    ).split()
)
_CORP_MARK = re.compile(r"㈜|\(주\)|（주）|주식회사")
ACRONYM = re.compile(r"(?<![A-Za-z])[A-Z][A-Z0-9]{1,}(?![a-z])")
_PARTNER = re.compile(
    r"([가-힣A-Za-z0-9·]+?)(?:와|과)\s*(?:의\s*)?(?:협력|공동|함께|협업|손잡|제휴|연계)"
)
GENERIC_PARTNERS: frozenset[str] = frozenset(
    (
        "부서 관계부서 관련부서 유관부서 현장 기관 관계기관 유관기관 관련기관 업체 협력업체 "
        "전문가 담당자 운영자 사용자 현업 현업부서 외부 내부 실무자 이용자 작업자 관리자 "
    ).split()
)


def org_names(text: str) -> list[str]:
    out: list[str] = []
    for word in _words(text):
        m = _ORG.match(word)
        if m and m.group(1) not in NOT_ORG and m.group(1) not in out:
            out.append(m.group(1))
    for m in _CORP_MARK.finditer(text):
        out.append(m.group(0))
    for m in ACRONYM.finditer(text):
        if m.group(0) not in out:
            out.append(m.group(0))
    for m in _PARTNER.finditer(text):
        name = m.group(1).strip(_PUNCT)
        if name and name not in GENERIC_PARTNERS and name not in out:
            out.append(name)
    return out


# ── 5. 정책·법령 이름 ─────────────────────────────────────
_POLICY_SUFFIX = (
    r"(?:시행령|시행규칙|법령|법률|법|뉴딜|사업|방안|대책|전략|로드맵|계획|정책"
    r"|규정|지침|이니셔티브|프로젝트)"
)
_POLICY = re.compile(rf"\A([가-힣A-Za-z0-9·\-]{{2,}}?{_POLICY_SUFFIX}){_PARTICLE}{{0,2}}\Z")
NOT_POLICY: frozenset[str] = frozenset(
    (
        "방법 기법 공법 해법 용법 수법 요법 작법 문법 화법 어법 필법 측정법 분석법 시험법 "
        "검사법 탐색법 계산법 추정법 평가법 본사업 동사업 해당사업 관련사업 세부계획 추진계획 "
        "연구계획 활용계획 실용화계획 사업계획 실행계획 업무계획 개선계획 보수계획 점검계획 "
        "운영계획 관련규정 내부규정 관련정책 정부정책 경영전략 추진전략 대응전략 "
    ).split()
)


def policy_names(text: str) -> list[str]:
    out: list[str] = []
    for word in _words(text):
        m = _POLICY.match(word)
        if m is None:
            continue
        name = m.group(1)
        if name in NOT_POLICY or any(name.endswith(n) for n in ("방법", "기법", "공법", "해법")):
            continue
        if name not in out:
            out.append(name)
    return out


# ── 6. 실적형 표현 ────────────────────────────────────────
SUPERLATIVES: tuple[str, ...] = tuple(
    (
        "최초 유일 최고 최대 최상 최첨단 세계적 세계최 국내첫 "
        "국내최 업계최 첫번째 독보적 선도적 획기적 압도적"
    ).split()
)


def superlatives(text: str) -> list[str]:
    flat = squash(text)
    return [t for t in SUPERLATIVES if t in flat]


# ── 하나로 ────────────────────────────────────────────────
def invented(text: str, allowed: Sequence[str]) -> str | None:
    """허용 글에 없는 주장이 든 문장이면 갈래 이름(REASONS), 아니면 None."""
    hay = _haystack(allowed)

    def missing(items: Iterable[str]) -> bool:
        return any(squash(x) not in hay for x in items)

    if missing(source_phrases(text)):
        return "source"
    if missing(korean_numbers(text)):
        return "korean_number"
    if unmatched_numbers(text, allowed):
        return "number"
    if missing(org_names(text)):
        return "org"
    if missing(policy_names(text)) or grounding.ungrounded(text, allowed):
        return "policy_name"
    if missing(superlatives(text)):
        return "superlative"
    return None
