"""사람 이름과 내세우는 말 찾기 (ADR 0147). 순수 함수.

`invented_claims.person_names` 는 연구자의 호칭만 본다. 신문 기사에는 "홍길동 사장"·
"홍길동 장관" 이 흔하므로 성으로 시작하는 이름 뒤의 직함을 더 본다. "서울 시장"·"국내 시장"
처럼 이름이 아닌 말은 뺀다.
"""

from __future__ import annotations

import re
from functools import lru_cache

from rra.domain.rules import invented_claims as claims

_FAMILY = (
    "김이박최정강조윤장임한오서신권황안송류유전홍고문양손배백허남심노하곽성차주우구민진지엄채원천방공현함"
    "변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용"
)
_TITLES = (
    "부사장|사장|장관|차관|청장|원장|부회장|회장|의원|도지사|대표이사|본부장|구청장|이사장|총리|대통령|총장"
    "|상무|전무"
)
# 이름이 아닌 말 뒤에도 흔한 직함 — "국내 시장"·"대표 사례"·"감사 결과". 더 가려서 본다
_LOOSE = "시장|대표|이사|감사|위원장|위원|국장|실장|단장|센터장|소장|기자|지사|군수"
_AFTER = r"(?=(?:은|는|이|가|을|를|의|과|와|도|에게|께서|님|측|등|으로|로)?(?![가-힣]))"
_JOSA = r"(?:은|는|이|가|을|를|의|과|와|도|에게|께서)(?![가-힣])"
_NAME = (
    rf"(?<![가-힣A-Za-z])([{_FAMILY}][가-힣]{{2}}|(?:남궁|황보|제갈|선우|독고|사공)[가-힣]{{1,2}})"
)
# 직함 앞에 기관이나 지역이 끼기도 한다 — "홍길동 가상공사 사장"·"홍길동 서울시장"
_PLACE = r"(?:[가-힣]{1,12}(?:부|청|처|공사|공단|그룹|회사|원|협회|학회|은행|건설|철도)\s?)"
_NTH = r"(?:제\s?[1-9일이]\s?)?"  # "제2차관"
_NOW = r"(?:신임|전임|전|현|前|現)\s?"
_CALLED = re.compile(rf"{_NAME}(?:\s?|\s{_NOW}|\s{_PLACE}){_NTH}({_TITLES}){_AFTER}")
# 동정 자료의 제목은 이름으로 시작한다 — 부처 안의 직함("철도국장"·"정책관")도 본다
_MOVES = re.compile(
    rf"동정\s?[\])】〕]\s*{_NAME}\s[가-힣]{{0,10}}(?:국장|실장|단장|과장|차관보|정책관|심의관|대변인){_AFTER}"
)
_CALLED_LOOSE = re.compile(
    rf"{_NAME}\s(?:{_PLACE}|[가-힣]{{2,3}}(?=시장|군수))?({_LOOSE})"
    r"(?=(?:은|는|이|가|을|를|의|과|와|도|에게|께서|님)?(?:[,.()\n]|$)|(?:은|는|이|가|께서|의|과|와|에게)\s)"
)
_SHORT = re.compile(
    rf"(?<![가-힣A-Za-z])([{_FAMILY}][가-힣])\s{_NTH}(부사장|사장|장관|차관|청장|부회장|회장|의원|도지사){_AFTER}"
)
_CALLED_FIRST = re.compile(
    rf"(?:{_TITLES})\s([{_FAMILY}][가-힣]{{2}})(?=(?:은|는|이|가|을|를|의|과|와|도)?(?:[\s,()]|$))"
)
# 이름처럼 생긴 세 글자·두 글자의 여느 말
_NOT_NAME = frozenset(
    """
    한국의 한국형 전기차 고속철 신재생 이번주 이날의 유럽의 정부의 지역별 전국의 공공의 연구원
    연구소 위원회 도시철 국토부 지방청 지방의 전문가 유관부 경기도 전라도 강원도 제주도 한반도
    서울시 인천시 고양시 수원시 성남시 안양시 용인시 안산시 하남시 구리시 이천시 양주시 여주시
    원주시 강릉시 전주시 공주시 진주시 김포시 김해시 제주시 오산시 신임인 전임인 현직인 임시의
    주식의 주요한 신규의 공동의 이사회 노동부 환경부 국방부 교육부 조달청 기상청 특허청 산림청
    경찰청 소방청 검찰청 국세청 관세청 통계청 차세대 우주선 반도체 원자력 전력망 신호기 선로변
    차량용 기관차 정거장 승강장 지하철 자동차 조선업 제조업 건설업 부동산 신도시 주택의 노조위
    이집트 이라크 조지아 남아공 안전한 안전성 신뢰성 정시성 이용자 선출된 지원한 도전한 공모한
    후보자 전기료 고속선 정비창 임직원 우리말
    서울의 부산의 인천의 이어서 우리의 모든것 소속의 전담할 선임된 임명된 안전의 기술의 지난해
    올해의 내년의
    """.split()
)
_NOT_SHORT = frozenset(
    """
    신임 전임 현직 임시 공동 한국 중국 미국 영국 서울 인천 고양 성남 안양 용인 안산 하남 구리
    이천 양주 여주 원주 강릉 전주 공주 진주 김포 김해 제주 오산 국회 지방 지역 기술 안전 차량
    전기 정비 운영 연구 기획 경영 신규 주요 전국 국내 유럽 이번 현재 노조 정부 여당 야당 소속
    주민 차기 한일 한미 한중 이란 오만 기지 고객 시민 후보
    해당 우리 이전 전체 양측 양사 공사 회사 본사 지사 원청 조합 협회
    """.split()
)
_MARKET = re.compile(
    r"(?:은|는|이|가|을|를|의)?\s*(?:규모|점유|진출|성장|확대|공략|수요|경쟁|전망|가격|개척|선점|커|열)"
)


# 저절로 지워도 되는 확실한 꼴 — 이름 바로 뒤의 직함에 주어의 조사나 쉼표·따옴표가 붙은 것
_SUBJECT = r"(?=(?:은|는|이|가|께서)(?![가-힣])|\s?[,\"“‘'])"
_SURE = re.compile(
    rf"{_NAME}(?:\s?|\s{_NOW}|\s{_PLACE}){_NTH}(?:{_TITLES}){_SUBJECT}"
    rf"|{_NAME}\s(?:교수|박사|[가-힣]{{0,2}}연구원|팀장){_SUBJECT}"
)
_MOVED = re.compile(  # 동정 자료의 제목은 그 사람의 이름으로 시작한다
    rf"동정\s?[\])】〕]\s*{_NAME}\s?[가-힣\d\s]{{0,14}}?(?:{_TITLES}|국장|실장|단장|과장|차관보|정책관|심의관|대변인){_AFTER}"
)
_WORDY = "형성식화별적용객품업차철벽선장기비지치력율률량템체"  # 여느 말의 끝 — 이름의 끝이기도 하다

# 놓치기 쉬운 꼴 — 확정 전 점검만 본다
_JOBS = rf"{_TITLES}|시장|대표|이사|감사|위원장|위원|국장|실장|단장|센터장|소장|지사|군수"
_ORG = r"(?:(?![가-힣]*(?:의|은|는|을|를|한|된|할|에|로|및)\s)[가-힣A-Za-z0-9㈜()·]{2,15}\s)"
_ENDS = (
    r"(?=(?:은|는|이|가|을|를|의|과|와|도|에게|께서|님)?(?![가-힣])"
    r"(?!\s(?:사례|모델|기업|노선|후보|결과|회의|선거|간담회)))"
)
_MISSED = (
    re.compile(rf"{_NAME}\s{_ORG}{{1,2}}{_NTH}(?:{_JOBS}){_ENDS}"),  # 홍길동 가상교통 신임 사장
    re.compile(rf"(?:{_JOBS})에\s{_NAME}(?![가-힣])"),  # 사장에 홍길동
    re.compile(rf"{_NAME}\s[가-힣]{{2,4}}(?:장관|차관|지사|시장|군수|청장|사장){_ENDS}"),
    re.compile(rf"{_NAME}\s?\([^()]{{0,30}}(?:{_JOBS}|교수|박사|연구원)\)"),
    re.compile(  # [기고] 홍길동
        r"[\[<〈【](?:특별)?(?:기고|칼럼|인터뷰|인물|시론|인사|부고|동정|초대석|오피니언)[\]>〉】]\s*"
        rf"{_NAME}(?![가-힣])"
    ),
)


def sure(text: str) -> list[str]:
    """저절로 지우거나 돌려보내도 되는 확실한 이름만. 나머지는 `people` 로 담당자에게 묻는다."""
    found = [m[1] for m in _MOVED.finditer(text)]
    found += [n for m in _SURE.finditer(text) if (n := m[1] or m[2])[-1] not in _WORDY]
    return [n for n in dict.fromkeys(found) if _nameable(n)]


def _nameable(word: str) -> bool:
    return word not in _NOT_NAME and word[-1] not in "시도군구부청처의" and word[1:] not in _TAILS


def people(text: str) -> list[str]:
    """글에 있는 사람 이름으로 보이는 말 모두 — 여느 말이 섞일 수 있어 담당자가 가린다."""
    out = [
        n
        for n in claims.person_names(text)
        if n not in _NOT_NAME | _NOT_SHORT
        and n[1:] not in _TAILS
        and n[-1] not in "시도부청처의체템험객계"
    ]
    for m in _CALLED.finditer(text):
        if m[1] not in _NOT_NAME and m[1][-1] not in "시도군구부청처의" and m[1][1:] not in _TAILS:
            out.append(m[1])
    for m in _CALLED_LOOSE.finditer(text):
        name = m[1]
        noun = name in _NOT_NAME or name[-1] in "시도군구부청처의체템험지벽객차철업품기비"
        if not noun and name[1:] not in _TAILS and not _MARKET.match(text, m.end()):
            out.append(name)
    out += [m[1] for m in _SHORT.finditer(text) if m[1] not in _NOT_SHORT]
    for m in (*_CALLED_FIRST.finditer(text), *_MOVES.finditer(text)):
        if m[1] not in _NOT_NAME:
            out.append(m[1])
    for pattern in _MISSED:
        found = (m[1] for m in pattern.finditer(text))
        out += [n for n in found if _nameable(n) and n[-1] not in "형차벽객철품업템량률율력적별"]
    return list(dict.fromkeys([*out, *sure(text)]))


_TAILS = (
    "구원",
    "술원",
    "작사",
    "조사",
    "영사",
    "공사",
    "동차",
    "차선",
    "거장",
    "너지",
    "전성",
    "사업",
)


def hidden(text: str) -> str:
    """사람 이름을 ○○○ 로 가린 글."""
    for name in people(text):
        text = text.replace(name, "○○○")
    return text


@lru_cache(maxsize=2048)
def unnamed(title: str) -> str:
    """확실한 사람 이름을 뺀 제목 — "[차관동정] 홍길동 제2차관, …" 은 "[차관동정] 제2차관, …" 으로.
    뺀 자리가 어색해지는 꼴("사장 홍길동은")은 ○○○ 로 가린다."""
    if not (names := sure(title)):
        return title
    for name in names:
        title = re.sub(rf"(?<![가-힣]){name}\s?(?=[가-힣])(?!{_JOSA})", "", title)
        title = re.sub(rf"\s?(?<![가-힣]){name}(?![가-힣])", "", title)
    for name in names:
        title = title.replace(name, "○○○")
    return " ".join(title.split())


# ── 기관 이름 ─────────────────────────────────────────────
_COMPANY = re.compile(
    r"(?:㈜|\(주\)|（주）|주식회사)\s?([가-힣A-Za-z0-9]{2,20})|([가-힣A-Za-z0-9]{2,20})\s?(?:㈜|\(주\)|（주）)"
)
_SUFFIX = re.compile(
    r"(?:부|청|처|국|공단|공사|연구원|연구소|위원회|연맹|기구|협회|학회|대학교|대학|재단|센터|은행|공기업"
    r"|그룹|회사|(?:기술|과학|개발|평가|정보|교육|관리|시험|분석|인증|표준|산업|환경|진흥)원)\Z"
)


def orgs(text: str) -> list[str]:
    """꼬리말이나 회사 표시로 아는 기관 이름만 — "○○이 개발한" 의 ○○ 은 사람일 수 있어 뺀다."""
    found = [claims.stem(m[1] or m[2]) for m in _COMPANY.finditer(text)]
    found += [n for n in claims.org_names(text) if _SUFFIX.search(n)]
    return list(dict.fromkeys(n for n in found if not people(n)))


# ── 내세우는 말 ───────────────────────────────────────────
_BOAST = re.compile(
    r"(?:세계|국내|아시아|업계|사상|전국)?\s?(?:최초|유일|처음)|유례\s?없|독보적|전례\s?없"
)
_EN_BOAST = re.compile(r"world.?s first|first in the world|first[- ]ever|first of its kind", re.I)


def boasts(text: str) -> list[str]:
    """ "세계 최초"·"유일" 처럼 근거가 있어야 하는 말."""
    out = [" ".join(m[0].split()) for m in _BOAST.finditer(text)]
    if _EN_BOAST.search(text):
        out += ["세계 최초", "최초"]
    return list(dict.fromkeys(out))
