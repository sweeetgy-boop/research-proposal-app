"""지어낸 주장 검사 — AI 가 다듬거나 쓴 문장이 허용 글(사용자 원문·입력)에 없는 사실을
들여왔는가 (ADR 0099).

`numbers.unsupported_numbers`(단위 환산 허용·경고용)·`grounding.ungrounded`(정책·계획 이름)보다
**엄격하다** — 문장을 버릴 때 쓴다. 과하게 버리는 쪽을 택했다. 다만 허용 글에 그대로 있는
표현은 늘 통과한다(원문 그대로의 문장은 버려지지 않는다). 순수 함수, 다른 기능도 쓸 수 있다:

    from rra.domain.rules.invented_claims import invented
    reason = invented(sentence, allowed_texts)   # None 이면 통과, 아니면 갈래 이름(REASONS)

갈래:
1. `source` — **인용 꼴**("…에 따르면"·"…에 의하면"·"…이 밝힌"·"출처:"·"자료:"·"(○○ 통계,
   2024)"·"○○가 발표한/조사한 결과")의 출처 구절이 허용 글에 있어야 한다(조사를 뗀 어간으로
   견준다 — "국토교통부의 통계" = "국토교통부 통계"). 문서 어딘가에 출처 낱말이 있다는 것으로는
   통과하지 않는다. "보고서 작성"·"발표회"·"통계 분석"·"연구 결과 활용" 같은 일반 명사 쓰임은
   출처가 아니다.
2. `korean_number` — 한글 수사·배수(한·두·세 … 열·수십·수백·수천·수만 + 단위·배, 한자어
   수사 "사십 건"·"만오천 건"·"삼 퍼센트", "절반"·"반으로", "n배", 어림 수사 "수억 원"·"수백만 원"·
   "수 배"·"몇 배"·"십여 곳"·"수십여 건")가 허용 글에 없으면.
3. `number` — 수치는 **같은 값·같은 단위**가 허용 글에 있어야 한다(연도·금액 환산은
   `numbers` 와 같다). 단위 있는 수치를 단위 없는 숫자로 허락하지 않는다("3단계" 가 "3%" 를,
   "15,000" 이 "15,000건" 을 허락하지 않음). 단위 없는 숫자는 같은 값이 어디든 있으면 통과.
4. `org` — 기관·회사 이름: 기관 접미사(부·청·처·국·공단·공사·연구원·연구소·위원회·연맹·
   기구·협회·학회·대학·재단·진흥원·센터·본부 …)로 끝나는 어절, ㈜·(주)·주식회사, 영문 대문자
   약어(2자 이상 — 흔한 기술 약어 `TECH_ACRONYMS` 는 빼고), "○○와(과) 협력·공동·함께" 앞의
   이름, "○○이 개발한·납품한 …" 의 ○○(일반 주체 낱말은 빼고)이 허용 글에 없으면.
4-2. `person` — 띄어 쓴 호칭(교수·박사·선임/책임/수석/주임연구원·연구원·소장·원장·센터장·팀장·님·씨·
   대표 …) 앞 두~네 글자
   이름("홍길동 교수의 …"·"김철수 박사 팀")이 허용 글에 없으면. 호칭 앞 일반어("담당 연구원"·
   "현장 소장")와 붙여 쓴 직위("궤도팀장")는 보지 않는다(ADR 0097).
4-3. `latin_name` — 첫 글자 대문자·셋 이상 글자·소문자가 섞인 라틴 낱말("Siemens")이 허용 글에
   없으면(대소문자 무시). 기술 약어(`TECH_ACRONYMS`)·흔한 기술 낱말(`COMMON_LATIN_TERMS` —
   Transformer·Kalman 등)은 뺀다. 한글 문장은 첫 낱말도 보고, 영문 문장만 첫 낱말을 뺀다.
4-4. `url` — `http(s)://`·`www.` 주소가 허용 글에 없으면.
   (4 `org` 에 "○○기술원·과학원·개발원·평가원 …" 꼴 기관 접미사를 더했고, 직책 "책임연구원" 등은
   기관이 아니다 — ADR 0097.)
5. `policy_name` — 법·시행령·뉴딜·사업·방안·대책·전략·로드맵·계획·정책·규정·지침 꼴
   **이름**(같은 어절 안에 앞말이 붙은 것 — "철도안전법"·"디지털뉴딜"·"개선방안")이 허용 글에
   없으면. 띄어 쓴 법·뉴딜 이름("철도안전 법"·"디지털 뉴딜")도 앞 어절과 함께 본다. 띄어 쓴
   일반어("사업 추진"·"방안 마련")와 "방법·기법·공법" 은 이름이 아니다.
   「」 안 이름·"…계획" 앞 수식어 묶음은 `grounding.ungrounded` 가 본다.
6. `superlative` — 실적형 표현(최초·유일·최고·최대·세계적·국내 첫·국내 처음·유례없는·
   독보적·선도적 …)이 허용 글에 없으면.
   실적 주장("상용화에 성공"·"등록 완료"·"게재 확정"·"인증 획득" 꼴)도 이 갈래다(ADR 0097).

추가 허용: `invented(text, allowed, *, facts=(), terms=())` — `facts` 는 근거 표 수치(`TableFact`)나
허용할 값 글, `terms` 는 허용할 이름·약어(예: 기관 이름).

허용 글을 좁히는 것은 부르는 쪽 몫이다 — 문서 다듬기는 **그 항목의 원문**만 준다(현황의 "고장
12건 발생" 이 기대효과의 "고장 12건 감소" 를 허락하지 않게).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from rra.domain.models.table_fact import TableFact
from rra.domain.rules import grounding
from rra.domain.rules import numbers as num_rules

REASONS: tuple[str, ...] = (
    "source",
    "korean_number",
    "number",
    "org",
    "person",
    "latin_name",
    "url",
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


# 어간 비교용 조사 — 긴 것부터. 남는 말이 한 글자 이상일 때만 뗀다
_STEM_PARTICLES: tuple[str, ...] = tuple(
    sorted(
        (
            "에서는 에서도 으로는 으로도 에게서 에서 에는 에도 에게 으로 로는 로도 이나 과는 와는 "
            "와의 과의 의 은 는 이 가 을 를 에 로 와 과 도 만"
        ).split(),
        key=len,
        reverse=True,
    )
)


def stem(word: str) -> str:
    """어절의 조사를 뗀 말 (한 번만)."""
    word = word.strip(_PUNCT)
    for p in _STEM_PARTICLES:
        if word.endswith(p) and len(word) > len(p):
            return word[: -len(p)]
    return word


def stems(text: str) -> str:
    """조사를 뗀 어간을 공백 없이 이은 글 — 조사만 바꾼 다듬기를 같은 글로 본다."""
    return "".join(stem(w) for w in text.split())


# ── 1. 출처 ────────────────────────────────────────────────
# 인용 꼴만 본다 — "보고서 작성"·"성과 발표회"·"통계 분석"·"연구 결과 활용" 같은 일반 명사
# 쓰임은 출처가 아니다
_CITE_BEFORE = re.compile(r"에\s*따르면|에\s*의하면|에서\s*밝힌|이\s*밝힌|가\s*밝힌")
_CITE_AFTER = re.compile(r"(?:출처|자료|인용)\s*[:：]")
_CITE_PAREN = re.compile(
    r"[(（]([^()（）]{0,40}?(?:통계|보고서|자료|조사|발표|백서|연보|보도)[^()（）]{0,20})[)）]"
)
_CITE_ACTOR = re.compile(
    r"([가-힣A-Za-z0-9·]+?)(?:이|가|에서)\s*(?:발표|조사|공개|집계|분석|보고)한\s*"
    r"(?:결과|자료|통계|보고서|내용|수치)"
)
_CLAUSE_END = re.compile(r"[,，;]")


def source_phrases(text: str) -> list[str]:
    """인용 꼴마다 '출처 구절': "…에 따르면" 앞(같은 절)의 두 어절, "출처:" 뒤 세 어절, 괄호 안
    출처, "○○가 발표한 결과" 의 ○○. 원문과는 어간(`stems`)으로 견준다."""
    out: list[str] = []
    for m in _CITE_BEFORE.finditer(text):
        head = _CLAUSE_END.split(text[: m.start()])[-1].split()[-2:]
        if head:
            out.append(" ".join(head))
    for m in _CITE_AFTER.finditer(text):
        tail = _CLAUSE_END.split(text[m.end() :])[0].split()[:3]
        out.append(" ".join(tail) or m.group(0))
    for m in _CITE_PAREN.finditer(text):
        out.append(m.group(1))
    for m in _CITE_ACTOR.finditer(text):
        out.append(m.group(1))
    return [p.strip(_PUNCT + " ") for p in out if p.strip(_PUNCT + " ")]


# ── 2. 한글 수사·배수 ─────────────────────────────────────
_KO_NUM = (
    r"(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|스무|수십|수백|수천|수만|수억|몇십|몇백|몇천)"
)
_KO_UNIT = r"(?:배|건|회|개|명|대|곳|가지|해|년|개월|달|일|시간|번|차례|퍼센트|%|개소|톤|km)"
# 한자어 수사 — 자리 글자(십·백·천·만·억)가 든 것("사십 건"·"만오천 건"), 한 자리는 퍼센트·배만
# ("삼 퍼센트") — "이 건"(this)·"일 년"(일) 같은 낱말과 헷갈리지 않게
_SINO = r"(?:[일이삼사오육칠팔구]?[십백천만억][일이삼사오육칠팔구십백천만억]{0,6})"
_SINO_UNIT = (
    r"(?:배|건|회|개|명|대|곳|가지|년|개월|일|시간|번|차례|퍼센트|프로|%|개소|톤|원|만원|억원)"
)
# 단위 뒤 — 조사("두 건을"·"두 배로"·"다섯 명에게"·"세 곳에서도")나 "씩·가량·정도·만큼" 이
# 붙어도 수사로 본다. 단위 바로 뒤가 한글이 아니거나 조사·말끝의 **시작**이면 걸린다(겹친 조사도
# 앞부분으로). 낱말 "개발" 처럼 단위 글자에 다른 글자가 이어진 것은 아니다. 기간 단위(해·년·달·
# 일·시간)는 "한 해에 걸쳐" 같은 말투가 흔해 조사를 허용하지 않는다(단위 바로 뒤 글자가 없을 때만).
_UNIT_TAIL = r"씩|가량|정도|이나|나|에게|만큼|마다|밖에|뿐|쯤|이상|이라는|이라|여"
_AFTER_UNIT = rf"(?=(?:{_PARTICLE}|{_UNIT_TAIL})|[^가-힣]|$)"
# 고유어 수사 뒤 셈 단위 — 돈 단위(원)·"프로" 는 넣지 않는다("열원"·"세원" 같은 낱말과 헷갈린다)
_COUNT_UNIT = r"(?:배|건|회|개|명|대|곳|가지|번|차례|퍼센트|%|개소|톤|km)"
# 한자어 수사 뒤 셈 단위 — 돈 단위·"프로" 까지("사십 퍼센트"·"삼 프로"·"오십억 원")
_SINO_COUNT_UNIT = rf"(?:{_COUNT_UNIT[3:-1]}|프로|원|만원|억원)"
# 어림 수사 뒤 단위 — 셈 단위·돈 단위·기간
_APPROX_UNIT = rf"(?:{_SINO_COUNT_UNIT[3:-1]}|년|개월|시간|일)"
# "몇" 뒤 — "몇 가지"·"몇 번" 같은 막연한 말은 수치 주장이 아니다
_FEW_UNIT = r"(?:배|건|곳|개소|퍼센트|%|원|만원|억원|톤|km|명|대|년|개월)"
KOREAN_NUMBER = re.compile(
    rf"(?<![가-힣]){_KO_NUM}\s*{_COUNT_UNIT}{_AFTER_UNIT}"
    rf"|(?<![가-힣]){_KO_NUM}\s*{_KO_UNIT}(?![가-힣])"
    rf"|(?<![가-힣]){_SINO}\s*{_SINO_COUNT_UNIT}{_AFTER_UNIT}"
    rf"|(?<![가-힣]){_SINO}\s*{_SINO_UNIT}(?![가-힣])"
    r"|(?<![가-힣])[일이삼사오육칠팔구]\s*(?:퍼센트|프로)"
    r"|절반|(?<![가-힣])반(?:으로|감|가량|\s*이상|\s*수준|\s*넘게)"
    r"|\d+(?:\.\d+)?\s*배(?![가-힣]{2})"
    # 어림 수사(C4 검토) — "수억 원"·"수백만 원"·"수 배"·"몇 배"·"십여 곳"·"수십여 건".
    # 홀로 쓴 "수"는 띄어 쓴 것만("수원"·"수배" 같은 낱말과 헷갈리지 않게)
    rf"|(?<![가-힣])(?:수|몇)[십백천만억조]+\s*여?\s*{_APPROX_UNIT}{_AFTER_UNIT}"
    rf"|(?<![가-힣])수\s+{_APPROX_UNIT}{_AFTER_UNIT}"
    rf"|(?<![가-힣])몇\s*{_FEW_UNIT}{_AFTER_UNIT}"
    rf"|(?<![가-힣])(?:{_SINO}|수|몇)\s*여\s*{_APPROX_UNIT}{_AFTER_UNIT}"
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
    r"|은행|공기업|그룹|회사"
    # "○○원" 꼴 기관(ADR 0097) — 낱말 "원" 하나로는 지원·자원·인원·직원과 헷갈려 기관다운 앞말만
    r"|(?:기술|과학|개발|평가|정보|교육|연수|관리|시험|분석|인증|표준|산업|보건|환경|문화|경제)원)"
)
_ORG = re.compile(rf"\A([가-힣A-Za-z]{{2,}}{_ORG_SUFFIX}){_PARTICLE}{{0,2}}\Z")
NOT_ORG: frozenset[str] = frozenset(
    (
        "내부 외부 일부 전부 세부 대부 상부 하부 중앙부 하단부 상단부 대처 조처 출처 용처 "
        "요청 신청 민원처 결국 전국 당국 약국 보수공사 개량공사 건설공사 시설공사 공사기간 "
        "정비공사 선로공사 "
        # 직책 "○○연구원" — 기관 이름이 아니다(앞말이 이름 꼴일 때만 기관으로 본다, ADR 0097)
        "책임연구원 선임연구원 수석연구원 주임연구원 전임연구원 위촉연구원 객원연구원 참여연구원 "
        "담당연구원 소속연구원 박사후연구원 학생연구원 신진연구원 초빙연구원 연구원 "
    ).split()
)
# "○○부"는 용접부·이음부·분기부처럼 부위인 때가 많다 — 하는 일로 끝나는 앞말일 때만 부서로 본다
_WORK_BEFORE_BU = re.compile(
    r"(?:영업|기획|총무|인사|재무|회계|홍보|안전|시설|전기|신호|통신|차량|운전|수송|물류|관제|운영|관리"
    r"|기술|연구|개발|사업|경영|감사|품질|환경|건설|토목|건축|정비|계약|자재|정보|지원|교육)부$"
)


def is_part(word: str) -> bool:
    """ "용접부"·"이음부"처럼 부위를 가리키는 말 — 부서가 아니다. 이 검사(`invented`)는 스스로 쓰지
    않는다 — 부위를 이름으로 보지 않을 기능이 부른다."""
    return word.endswith("부") and not word.endswith("본부") and not _WORK_BEFORE_BU.search(word)


_CORP_MARK = re.compile(r"㈜|\(주\)|（주）|주식회사")
ACRONYM = re.compile(r"(?<![A-Za-z])[A-Z][A-Z0-9]{1,}(?![a-z])")
# 흔한 기술 약어 — 기관 이름이 아니다(원문에 없어도 다듬은 문장에 남는다)
TECH_ACRONYMS: frozenset[str] = frozenset(
    (
        "AI IOT CCTV GPS GNSS LTE BIM GIS PLC SCADA LIDAR RFID DB DBMS API OCR ML DL IT ICT "
        "ESS BMS LED UAV CAD CAE CPU GPU HMI UI UX PC SW HW QR NFC VR AR XR CNN RNN LLM SNS "
        "OS URL PDF CSV IP TCP HTTP WIFI ERP MES PDCA KPI ROI TCO R&D"
    ).split()
)
# 회사 이름은 접미사로 못 잡는다 — "○○이 개발한·납품한 …" 의 ○○ (일반 주체 낱말은 뺀다)
_ACTOR = re.compile(
    r"(?<![가-힣])([가-힣A-Za-z0-9·]{2,}?)(?:이|가|사가)\s*(?:개발|납품|공급|제작|보유|출시|판매)"
    r"(?:한|함|하여|해|하고|했|하는)"
)
GENERIC_ACTORS: frozenset[str] = frozenset(
    (
        "연구팀 연구진 연구자 공사 본사 부서 업체 제작사 제조사 협력사 담당자 현장 직원 사용자 "
        "운영자 기관 시스템 장치 앱 프로그램 과제 연구 본연구 본과제 이연구 이과제"
    ).split()
)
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
        if m.group(0).upper() not in TECH_ACRONYMS and m.group(0) not in out:
            out.append(m.group(0))
    for m in _ACTOR.finditer(text):
        name = stem(m.group(1))
        if name and name not in GENERIC_ACTORS and name not in out:
            out.append(name)
    for m in _PARTNER.finditer(text):
        name = m.group(1).strip(_PUNCT)
        if name and name not in GENERIC_PARTNERS and name not in out:
            out.append(name)
    return out


# ── 4-2. 사람 이름·호칭 (ADR 0097) ──────────────────────────
# "홍길동 교수의 …"·"김철수 박사 팀" — 띄어 쓴 호칭 앞 두~네 글자가 허용 글에 없으면. 붙여 쓴
# "궤도팀장"·"기획처장" 같은 직위·부서 이름은 보지 않는다(띄어 쓴 것만)
_TITLES = (
    r"(?:교수|박사|선임연구원|책임연구원|수석연구원|주임연구원|연구원|연구위원|소장|원장|센터장|본부장"
    r"|단장|처장|팀장|부장|과장|차장|실장|위원장"
    r"|선생님|선생|님|씨|대표|이사장|총장)"
)
_PERSON = re.compile(
    rf"(?<![가-힣A-Za-z])([가-힣]{{2,4}})\s+{_TITLES}(?=(?:{_PARTICLE}|들|팀|진|님)|[^가-힣]|$)"
)
# 호칭 앞에 흔히 오는 일반어 — 사람 이름이 아니다
GENERIC_BEFORE_TITLE: frozenset[str] = frozenset(
    (
        "담당 책임 선임 수석 주임 전임 전문 외부 내부 관계 참여 해당 현장 신진 공동 객원 초빙 명예 "
        "겸임 소속 자문 관련 연구 기술 대학 대학원 해외 국내 다른 일부 여러 많은 우리 사업 과제 "
        "부서 현업 기존 신규 전공 분야 위촉 전담 실무 지역 철도 연구소 센터 시설 차량 전기 토목 "
        "건축 정보 경영 기획 안전 품질 운영 관리 총괄 모든 각각 해당분야 협력 기관 업체 관계자 "
        "학생 석사 박사 정규 비정규 계약 파견 시니어 주니어 수행 위탁 공사"
    ).split()
)
_NAME_TAIL = ("의", "에", "를", "을", "은", "는", "과", "와", "로", "도", "서")


def person_names(text: str) -> list[str]:
    out: list[str] = []
    for m in _PERSON.finditer(text):
        name = m.group(1)
        if name in GENERIC_BEFORE_TITLE or name.endswith(_NAME_TAIL) or name in out:
            continue
        out.append(name)
    return out


# ── 4-3. 라틴 문자 고유명사·주소 (ADR 0097) ──────────────────
# 첫 글자 대문자·셋 이상 글자·소문자가 섞인 낱말("Siemens") — 흔한 기술 약어·기술 낱말은 뺀다.
# 한글 문장에서는 첫 낱말도 본다(영문 문장 첫머리 대문자일 때만 뺀다)
_LATIN_NAME = re.compile(r"(?<![A-Za-z0-9])([A-Z][A-Za-z0-9\-]*[a-z][A-Za-z0-9\-]*)")
COMMON_LATIN_TERMS: frozenset[str] = frozenset(
    (
        "transformer transformers kalman fourier gaussian bayesian markov monte carlo python java "
        "linux windows android ios bluetooth ethernet zigbee lora resnet yolo u-net wi-fi wifi "
        "arduino raspberry excel simulink unity unreal opencv pytorch tensorflow keras lidar "
        "deep learning machine vision edge cloud digital twin smart"
    ).split()
)
_URL = re.compile(r"(?:https?://|www\.)[^\s)）\]>,，]+", re.IGNORECASE)


def latin_names(text: str) -> list[str]:
    hangul = re.search(r"[가-힣]", text) is not None
    first = re.match(r"\s*[\W_]*([A-Za-z][A-Za-z0-9\-]*)", text)
    out: list[str] = []
    for m in _LATIN_NAME.finditer(text):
        word = m.group(1)
        if len(word) < 3 or word.upper() in TECH_ACRONYMS or word.lower() in COMMON_LATIN_TERMS:
            continue
        if not hangul and first is not None and first.start(1) == m.start(1):
            continue  # 영문 문장 첫 낱말의 대문자
        if word not in out:
            out.append(word)
    return out


def urls(text: str) -> list[str]:
    return [m.group(0).rstrip(".") for m in _URL.finditer(text)]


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


# 띄어 쓴 법·뉴딜 이름("철도안전 법"·"한국판 뉴딜"·"디지털 뉴딜") — 앞 어절과 함께 이름으로 본다.
# 사업·방안·계획처럼 띄어 쓰면 일반어인 것은 보지 않는다
_SPACED_HEAD = re.compile(rf"\A(?:법|법률|법령|시행령|뉴딜){_PARTICLE}{{0,2}}\Z")
_GENERIC_BEFORE_LAW: frozenset[str] = frozenset(
    "관련 해당 관계 현행 기존 신규 개정 이 그 본 각".split()
)


def policy_names(text: str) -> list[str]:
    out: list[str] = []
    words = _words(text)
    for i, word in enumerate(words):
        if i > 0 and _SPACED_HEAD.match(word):
            prev = stem(words[i - 1])
            if prev and prev not in _GENERIC_BEFORE_LAW and not prev.endswith(("에", "의")):
                head = re.match(r"\A(법률|법령|시행령|뉴딜|법)", word)
                name = f"{prev} {head.group(1) if head else word}"
                if name not in out:
                    out.append(name)
            continue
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
        "최초 유일 최고 최대 최상 최첨단 세계적 세계최 국내첫 국내최 업계최 첫번째 "
        "국내처음 세계처음 업계처음 사상처음 사상최 유례없 유례가없 전례없 전례가없 "
        "독보적 선도적 획기적 압도적 "
        # 실적 주장(ADR 0097) — 상용화·등록·게재·인증을 이미 이룬 것처럼 쓰는 말
        "상용화에성공 상용화성공 상용화를완료 실용화에성공 실용화성공 개발에성공 "
        "등록완료 등록을완료 출원완료 출원을완료 게재확정 게재가확정 인증획득 인증을획득"
    ).split()
)


def superlatives(text: str) -> list[str]:
    flat = squash(text)
    return [t for t in SUPERLATIVES if t in flat]


# ── 하나로 ────────────────────────────────────────────────
def invented(
    text: str,
    allowed: Sequence[str],
    *,
    facts: Iterable[str | TableFact] = (),
    terms: Iterable[str] = (),
) -> str | None:
    """허용 글에 없는 주장이 든 문장이면 갈래 이름(REASONS), 아니면 None.

    - `facts`: 더 허용할 값(근거 표 수치 `TableFact` 또는 글) — 수치·이름 대조에 함께 쓴다.
    - `terms`: 더 허용할 이름·약어(예: 기관 이름) — 출처·기관·정책 이름·실적형 대조에 쓴다."""
    fact_texts = [f.as_text() if isinstance(f, TableFact) else str(f) for f in facts]
    pool = [*allowed, *fact_texts, *(str(t) for t in terms)]
    hay = _haystack(pool)
    hay_stems = stems(" ".join(t for t in pool if t))

    def missing(items: Iterable[str]) -> bool:
        return any(squash(x) not in hay for x in items)

    if any(stems(p) not in hay_stems for p in source_phrases(text)):
        return "source"
    if missing(korean_numbers(text)):
        return "korean_number"
    if unmatched_numbers(text, [*allowed, *fact_texts]):
        return "number"
    if any(squash(x) not in hay and stem(x) not in hay_stems for x in org_names(text)):
        return "org"
    if missing(person_names(text)):
        return "person"
    hay_lower = hay.lower()
    if any(x.lower() not in hay_lower for x in latin_names(text)):
        return "latin_name"
    if any(squash(x).lower() not in hay_lower for x in urls(text)):
        return "url"
    if missing(policy_names(text)) or grounding.ungrounded(text, pool):
        return "policy_name"
    if missing(superlatives(text)):
        return "superlative"
    return None
