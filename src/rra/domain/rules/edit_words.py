"""고친 글을 견줄 때의 낱말 (ADR 0134) — 순수 함수.

`words` 는 내용 낱말, `new_nouns` 는 원문에 없던 **명사 꼴**의 말이다. 활용만 바뀐
말·조사·공문서에서 늘 쓰는 말까지 알리면 알림이 무뎌져서, 사람이 봐야 할 새
말(대상·장비·장소·사람·일)만 남긴다.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from difflib import SequenceMatcher
from functools import lru_cache

from rra.domain.rules import invented_claims as claims

WORD = re.compile(r"[가-힣]{2,}|[A-Za-z][A-Za-z0-9\-]+")
_TAILS = tuple(
    sorted(
        (
            "하도록 하여야 하여 하고 하는 하며 한다 하기 해서 하면 하지 하게 할 한 함 된다 되는 "
            "되어 되도록 되고 되며 된 될 됨 시킨다 시키는 시켜 시킬 적인 적으로 이다 이며 이고 "
            "임 입니다 합니다 됩니다 으로써 으로 로써 하므로 되므로 하되 하였다 되었다 했다 됐다 "
            "하거나 되거나 했고 했으며 하였으며 되었으며 하던 되던 하자 하려는 하려고 되지 되면 "
            "하는데 되는데 하였고 되었고 하였습니다 되었습니다 했습니다 됐습니다 하고자 "
            "별로 마다 씩 "
            "들의 들이 들은 들을 들 이나 까지 부터 이라 이라도 이라는 처럼 뿐 만큼 이지만 이므로 "
            "해야 돼야 되어야 해 돼 하다 되다 이자 이란 이면 인데"
        ).split(),
        key=len,
        reverse=True,
    )
)
# 고쳐 쓰는 데 흔히 드는 말 — 새 내용으로 보지 않는다 (앞 두 글자로 견준다)
FILLER = frozenset(
    (
        "않음 없음 않은 않아 없어 번씩 한번 하므 되므 그런데 그래서 그러나 그러므 저절 만약 "
        "불합격 인접 현행 "
        "지금 대상 합니 입니 됩니 없으 못한 쓰던 쓰지 쓸 줄인 줄어 낮추 모은 어느 언제 자주 "
        "통해 통하 통한 위해 위한 위하 대해 대한 대하 관한 관해 따라 따른 따르 의해 의한 인해 "
        "인한 또한 또는 그리고 그러나 이에 이를 이러한 이와 이는 이때 그에 함께 같은 같이 보다 "
        "더욱 특히 우선 먼저 다음 이후 이전 즉시 현재 앞으로 향후 각각 모두 모든 전체 여러 다양 "
        "해당 관련 기존 이루 이뤄 있는 있다 있도 있음 있으 있습 없는 없이 하는 한다 하여 하고 "
        "되는 된다 되어 않는 않도 과정 방식 방법 방안 경우 부분 측면 바탕 기반 중심 내용 사항 "
        "상황 상태 결과 목적 목표 필요 가능 중요 주요 구체 효과 효율 적극 지속 체계 원활 신속 "
        "정확 명확 분명 직접 실제 충분 적절 추진 수행 실시 진행 마련 활용 이용 사용 적용 제공 "
        "확보 개선 향상 강화 지원 도모 기여 예정 계획 하고자 것으 것이 것을 것은 것임 점을 점이 "
        "때문 만큼 정도 이상 이하 통합 작업 업무 연구 과제 본 연구는 나타 보이 보여 만들 만든 "
        "만드 줄이 줄여 높이 높여 늘리 늘려 돕는 도움 나누 나눠 살펴 알아 찾아 찾는 쓰는 쓰이 "
        "무슨 스스 그때 그대 어디 누구 언제 얼마 무엇 조금 사례 "
        "살피 살핀 살필 수밖 아니 느끼 느낀 느낄 되고 되지 돼서 생기 생긴 생길 못하 제대 "
        "걸리 걸린 걸릴 꾸준 "
        "적히 적힌 내다 게다 덧붙 묶어 묶은 비롯 커지 커진 이라 라는 라고 "
        "쓴다 갖추 갖춘 두고 두는 맞는 맞게 맞추 않고 않으 어렵 어려 쉽게 쉬운 빠르 빠른 빨리"
    ).split()
)
# 공문서·보고서의 틀을 이루는 말 — 새 사실이 아니라 같은 말을 달리 적은 것 (명사 알림에서만 뺀다)
COMMON = frozenset(
    (
        "가운데 가지 각종 감안 강구 개별 개시 거의 사례 초과 미만 성능 제기 신규 오류 검증 "
        "검토 결정 경향 계속 계기 고려 공통 관계 관점 "
        "관리 구분 구성 구축 규명 근거 금지 기간 기대 기인 기준 기초 까닭 나머지 내지 다시 "
        "단계 단위 "
        "단축 달성 당초 당해 대비 대신 대응 도달 도입 도중 도출 동안 동일 동시 뒤이 마무리 만족 "
        "매우 명시 모양 모음 목록 문제 물론 미리 미만 반대 반면 반복 반영 발견 발생 방지 "
        "방향 배경 번거 "
        "범위 변경 변화 별도 보강 보고 보류 보완 보유 부담 부족 분류 분석 불가 불편 불필요 "
        "비교 비롯 비율 "
        "비중 사실 사유 사전 사항 산출 상당 상승 상응 새로 선정 설명 설정 성격 소요 속하 "
        "수단 수립 수시 "
        "수준 수집 순서 순차 시기 시도 시작 시점 시행 실정 실태 실현 아울러 애로 어려움 "
        "여건 여부 역할 "
        "연계 연속 영향 예방 예상 완료 완화 요구 요소 요약 용이 우려 운영 원인 위주 위험 "
        "유도 유발 유의 "
        "유지 의미 의존 이동 이러 이로 이유 이점 이해 일반 일부 일정 일체 입력 자체 작성 "
        "잠재 장점 재설 "
        "저조 저하 저해 전망 전반 전제 전환 절감 감소 절차 점검 점차 정리 정립 정비 정의 "
        "제고 제시 제안 제외 "
        "제작 제한 조건 조기 조사 조성 조정 조치 조합 존재 종류 종합 종전 주기 주된 준비 중복 증가 "
        "증대 증진 지속 지연 지장 지점 지정 지향 직후 차례 차이 차지 착수 참고 참여 처리 "
        "초기 초래 최소 "
        "추가 추세 추정 추후 축소 출발 측정 치중 크기 타당 탈피 태세 토대 통상 투입 특성 "
        "특정 파악 판단 "
        "판정 편의 평가 평소 포함 표시 표현 필수 하나 하락 한계 한번 한정 합산 해결 해소 "
        "해야 핵심 현실 "
        "현장 현황 형식 형태 확대 확립 확인 확정 활동 획득 후속 흐름 사람 사이 시간 시각 "
        "정보 자료 값이 "
        "서로 스스로 제대로 그대로 곧바로 번에 번째 하루 야간 도보 우천 수작업 자동 수동 전산 종이 "
        "담당 담당자 작업자 이용자 이용객 이들 그들 무엇 어떻게 얼마 어떤 까지 부터 마다 "
        "여기 저기 거기 "
        "이곳 그곳 상기 하기 아래 위에 끝으로 가장 조금 크게 많이 적게 널리 깊이 멀리 가까 "
        "일련 일환 "
        "기회 노력 능력 가치 의견 의의 취지 요지 골자 개요 개념 원칙 원리 기본 본격 단순 "
        "복잡 곤란 불명 "
        "불충분 미흡 누락 상이 유사 별개 우수 양호 정상 비정상 적합 부적합 안정 불안정 공유 "
        "협조 논의 합의 요청 회신 통보 안내 공지 게시 배포 제출 접수 등록 기록 보관 저장 "
        "취합 집계 합계 평균 누적 산정 환산 계산 추산 진단 감지 탐지 식별 인식 탐색 선별 선택 "
        "교체 교환 대체 보수 수리 복구 회복 배치 재배치 이전 전달 전파 공급 "
        "개편 개정 제정 지침 양식 서식 문서 항목 목차 여전 결국 다만 "
        "단지 비록 만약 만일 가령 예컨 예를 즉각 당장 차츰 점점 매번 항상 늘상 언제나 간혹 "
        "가끔 때때 이따금 드물 흔히 대개 대체로 보통 일상 통해 거쳐 걸쳐 관해 더불 비해 "
        "반해 의거 근거 "
        "입각 준하 준수 부합 배수 재차 재발 여유 여지 소지 정도 가량 안팎 내외 전후 좌우 "
        "상하 앞뒤 안쪽 "
        "바깥 주변 인근 근처 부근 일대 곳곳 각지 구간별 시기별 종류별 유형 유형별 갈래 묶음 "
        "완성 정착 확산 전개 운용 가동 작동 동작 구동 실행 이행 집행 시범 시험 실험 적기 제때 "
        "그동안 지금까지 아직 이제 오늘 당일 익일 다음날 전날 "
        "시간대 시간 분석용 용도 목적상 성과 산출물 결과물 초안 최종 중간 "
        "이용률 활용률 사용량 사용률 발생률 발생량 증가율 감소율 도입률 건수 횟수 빈도 수량 "
        "물량 규모 "
        "분량 길이 높이 넓이 깊이 두께 간격 거리 방면 분야 영역 대목 지적 언급 거론 서술 기술 "
        "이후 직전 사후 상시 실시간 즉시 주기적 정기 비정기 정기적 지속적 체계적 효율적 "
        "종합적 전반적"
    ).split()
)
_NOT_PREDICATE = frozenset(
    (
        "사고 창고 보고 경고 광고 신고 재고 참고 권고 원고 금고 냉장고 차고 최고 선고 예고 "
        "공고 충고 "
        "사진 추진 촉진 지진 전진 후진 선진 부진 취약지 유지 방지 정지 금지 단지 휴지 용지 "
        "부지 토지 요지 "
        "처지 번지 의지 편지 배터리지 이미지 메시지 패키지 에너지 게이지 페이지 기어 언어 "
        "단어 제어 용어 "
        "소프트웨어 하드웨어 펌웨어 센터 데이터 모니터 필터 미터 배터리 여부 도면 화면 표면 "
        "단면 측면 전면 "
        "후면 지면 장면 수면 노면 내면 외면 반면 국면 가면 라면 비면 겉면 벽면 바닥면 게임 "
        "책임 모임 움직임 "
        "흐름 이름 구름 어려움 도움 미끄럼 얼음 소음 마음 처음 기운 여운 불운 행운 주인 "
        "원인 확인 승인 요인 "
        "개인 법인 노인 본인 타인 군인 상인 경영인 화인 자는 마른 부채 하자 투자 종사자 "
        "관리자 담당자 "
        "기자 환자 승객 재료 원료 자료 완료 종료 치료 의료 음료 진료 요금 온라인 라인 "
        "디자인 고은 은 "
        "부도 정도 제도 온도 습도 농도 속도 각도 강도 밀도 빈도 한도 용도 의도 태도 진도 "
        "궤도 철도 도로 "
        "선로 경로 통로 회로 진로 수로 배수로 활주로 터널 채널 패널"
    ).split()
)
# 활용한 꼴의 끝 — 명사 꼴이 아니다
_PREDICATE = re.compile(
    r"(?:다|은|는|던|고|며|면|서|게|도록|지|니|니까|므로|려고|려면|고자|거나|든|듯|어|아|여"
    r"|워|와|해|돼|춰|려|겨|쳐|켜|"
    r"져|내|운|른|진|린|힌|긴|친|킨|튼|큰|찬|될|할|릴|길|칠|킬|질|볼|쓸|둘|올|갈|일수록"
    r"|수록|습니다|니다|기|이|음|"
    r"임|됨|함|님|림|침|짐|김|킴|춤|움|름|죠|네|까)$"
)
_ENDS_N = re.compile(
    r"(?:하|되|시키|스럽|롭|답)(?:는|던|고|며|면|게|도록|지|니|므로|려고|려면|고자|거나|기|여|어)$"
)


@lru_cache(maxsize=4096)
def stem(word: str) -> str:
    word = claims.stem(word)
    for tail in _TAILS:
        if word.endswith(tail) and len(word) - len(tail) >= 2:
            return word[: -len(tail)]
    return word


def words(text: str) -> list[str]:
    out = [stem(w) for w in WORD.findall(text)]
    return [w for w in out if len(w) >= 2 and w not in FILLER and w[:2] not in FILLER]


_VOWELS = {6: 20, 9: 8, 14: 13}  # ㅕ→ㅣ, ㅘ→ㅗ, ㅝ→ㅜ — "막혀·막힌·막히" 를 같은 말로


def loose(ch: str) -> str:
    """활용에 따라 바뀌는 끝소리를 뗀 글자."""
    at = ord(ch) - 0xAC00
    if not 0 <= at < 11172:
        return ch.lower()
    lead, vowel = at // 588, at % 588 // 28
    return chr(0xAC00 + lead * 588 + _VOWELS.get(vowel, vowel) * 28)


@lru_cache(maxsize=256)
def pairs(text: str) -> frozenset[tuple[str, str]]:
    return frozenset((a.lower(), loose(b)) for a, b in zip(text, text[1:], strict=False))


@lru_cache(maxsize=4096)
def head(word: str) -> str:
    """견주는 데 쓰는 앞 두 글자 (끝소리 무시)."""
    return word[:1].lower() + "".join(loose(c) for c in word[1:2])


@lru_cache(maxsize=1024)
def heads(text: str) -> frozenset[str]:
    return frozenset(head(w) for w in words(text))


def new_words(text: str, pool: Sequence[str]) -> list[str]:
    """내용 낱말 가운데 앞 두 글자가 pool 의 어디에도 없는 것 (띄어쓰기·활용 무시)."""
    known = pairs(claims.squash(" ".join(pool)))
    return list(dict.fromkeys(w for w in words(text) if not pairs(w[:2]) & known))


UNRELATED_WORDS = 4  # 내용 낱말이 이만큼은 있어야 "이어지지 않는 문장" 으로 본다
UNRELATED_SHARE = 0.7


def unrelated(text: str, pool: Sequence[str]) -> bool:
    found = set(words(text))
    fresh = {w for w in new_words(text, pool) if w not in COMMON and w[:2] not in COMMON}
    return len(found) >= UNRELATED_WORDS and len(fresh) >= len(found) * UNRELATED_SHARE


# 조사일 수 없는 끝 — 명사가 아니다
_ENDING = re.compile(
    r"(?:다|던|며|면서|도록|므로|니까|려고|려면|고자|거나|는지|[길일할될힐릴을]지|수록|지만|으나"
    r"|어서|아서|여서|라서|어야|아야|여야|혀|[끼피히우추쓰르키줄늘들]는|힌|힐|온|쉬운"
    r"|[가-힣]{2}히|[^가-힣]은)$"
)
# 요즘의 형편이나 좋고 나쁨을 말하는 말 — 원문에 없으면 새 사실이다
TREND = re.compile(
    r"최근|근래|요즘|잇따르|잇따라|급증|급감|빈번|속출|안전하|우수|탁월|편리|뛰어나|완벽|경제적"
    r"|상당수|대다수|대부분|과반|태반"
)
_KEEP_TAIL = re.compile(
    r"(?:기한|제한|권한|상한|하한|무한|모임|책임|게임|부임|위임|역할|분할|관할|결함|명함"
    r"|보험|위험)$"
)
# 명사에만 붙는 조사 ("은·는" 은 활용한 말의 끝과 헷갈려 뺀다)
_PARTICLE = re.compile(
    r"(?:[이가을를의와과도만에]|에서|에서는|에서도|에는|에도|으로|로|으로는|로는)$"
)


def noun(token: str) -> str:
    """명사 꼴이면 그 말, 활용한 말이면 빈 글."""
    bare = claims.stem(token)
    if _KEEP_TAIL.search(bare) or token in _NOT_PREDICATE or bare in _NOT_PREDICATE:
        return bare
    if verbal(token):
        return re.sub(r"(?<=[가-힣]{2})(?:하|되|시키)$", "", stem(token))  # "폐기하는" → "폐기"
    if _ENDING.search(token) or _ENDING.search(bare):
        return ""
    if marked(token):
        return bare
    if _PREDICATE.search(token):
        return "" if bare == token or _PREDICATE.search(bare) else bare
    return bare


def verbal(token: str) -> bool:
    """ "폐기하는"·"폐기된" — 명사에 하다·되다가 붙은 꼴."""
    if _ENDS_N.search(token):
        return True
    return (
        re.search(r"(?<=[가-힣]{2})(?:한|된|할|될|함|됨|해|돼|합니다|됩니다|한다|된다)$", token)
        is not None
    )


def marked(token: str) -> bool:
    """명사에만 붙는 조사가 붙었는가."""
    bare = claims.stem(token)
    return len(bare) >= 2 and bare != token and _PARTICLE.search(token[len(bare) :]) is not None


def new_nouns(text: str, pool: Sequence[str], source: str = "") -> list[str]:
    """pool 에 없는 명사 꼴의 말. source 를 주면 원문의 말을 **바꿔 쓴 자리**의 말은 뺀다 — "쓰러질
    위험" → "전도될 위험". 새로 끼워 넣은 말, 조사가 붙은 말(누가·무엇을·어디서), 긴 이름은
    남는다."""
    tight = claims.squash(" ".join(pool))
    known = pairs(tight)
    tokens = WORD.findall(text)
    swapped = _swapped(WORD.findall(source), tokens) if source else set()
    out: list[str] = []
    for i, token in enumerate(tokens):
        w = noun(token)
        if m := TREND.match(token):
            if m[0] not in tight:
                out.append(m[0])
            continue
        if w[:1] == "재" and w[1:] in COMMON:
            continue  # "재정립"
        if len(w) < 2 or w in COMMON or w[:2] in COMMON or w in FILLER or w[:2] in FILLER:
            continue
        if pairs(w[:2]) & known:
            continue
        if i in swapped and (verbal(token) or (len(w) == 2 and not marked(token))):
            continue
        out.append(w)
    return list(dict.fromkeys(out))


def _swapped(before: list[str], after: list[str]) -> set[int]:
    """원문의 말이 빠진 자리에 들어온 말의 자리."""
    a, b = [head(stem(w)) for w in before], [head(stem(w)) for w in after]
    had, kept = set(a), set(b)
    out: set[int] = set()
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        gone = {h for h in a[i1:i2] if h not in kept}
        come = {h for h in b[j1:j2] if h not in had}
        if op == "replace" and len(come) <= len(gone) + 1:  # 하나를 하나로 바꾼 자리
            out |= set(range(j1, j2))
    return out


NEARLY_SAME = 0.5  # 낱말의 이만큼이 같은 문장끼리 짝짓는다
SHORT, SHORT_SAME = 5, 0.33  # 다섯 낱말까지의 문장 — 세 낱말 가운데 둘이 바뀐 것도 본다
FEW_SPOTS = 2  # 이만큼의 자리까지만 바뀐 문장은 바뀐 말을 늘 보인다
FEW_WORDS = 3  # 이보다 많은 말을 새로 썼으면 "한두 군데" 가 아니다


def swapped_words(sentence: str, source: Sequence[str], own: str = "") -> list[str]:
    """원문의 한 문장에서 **한두 군데**만 바뀌었으면 그 바뀐 말. 한 낱말만 바꿔 뜻을 뒤집은
    것("닫는다" → "연다")은 낱말표로 다 알 수 없으므로 문장이 짧든 길든 그대로 보인다.
    조사·어미만 바뀐 것과 `SAME` 에 적은 같은 말만 뺀다. 여러 말을 새로 쓴 문장은 여기서 보지
    않는다. own(그 문단)의 다른 문장에 있던 말은 다른 것이 모두 그대로일 때만 보인다 — 두
    문장을 이은 것과 가르려는 것이다."""
    mine = WORD.findall(sentence)
    b = _roots(sentence)
    size, had = len(b), Counter(b)
    best: tuple[str, ...] | None = None
    ops: list[tuple[str, int, int, int, int]] = []
    theirs: list[str] = []
    top = 0.0
    for text in dict.fromkeys(source):
        a = _roots(text)
        # 같은 낱말의 수로 먼저 거른다 — 문장끼리 모두 견주면 문장이 많을 때 느리다
        floor = SHORT_SAME if max(len(a), size) <= SHORT else NEARLY_SAME
        if 2 * (had & Counter(a)).total() < max(top, floor) * (len(a) + size):
            continue
        match = SequenceMatcher(None, a, b, autojunk=False)
        if match.ratio() > top and match.ratio() >= floor:
            top, best = match.ratio(), a
            ops, theirs = match.get_opcodes(), WORD.findall(text)
    if best is None:
        return []
    lone = sum(op[0] != "equal" for op in ops) == 1
    near = set() if lone else set(_roots(own))
    out: list[str] = []
    spots = 0
    for op, i1, i2, j1, j2 in ops:
        gone, come = theirs[i1:i2], mine[j1:j2]
        if op == "equal":  # 앞 두 글자가 같은 다른 이름 — "승강기" → "승강장"
            fresh = [y for x, y in zip(gone, come, strict=True) if _other_name(x, y)]
        elif op == "insert":  # 끼워 넣은 다른 말은 `new_nouns` 가 본다
            fresh = [w for w in come if denial(w)]
        else:
            fresh = [
                w
                for k, w in enumerate(come, j1)
                if b[k] not in best
                and b[k] not in near
                and not _plain_word(w)
                and not any(_same(x, w) for x in gone)
            ]
        out += fresh
        spots += bool(fresh)
    return out if spots <= FEW_SPOTS and len(out) <= FEW_WORDS else []


def denial(word: str) -> bool:
    return _DENIAL.search(word) is not None


def _other_name(old: str, new: str) -> bool:
    x, y = noun(old), noun(new)
    return min(len(x), len(y)) >= 3 and not x.startswith(y) and not y.startswith(x)


_DENIAL = re.compile(r"(?<![가-힣])(?:않|못|안(?![가-힣]))")
_PLAIN_SWAP = frozenset(
    (
        "이 그 및 또 또한 이에 이를 그리고 그래서 하며 하고 한다 하는 하여 해 위해 "
        "위한 때 경우 시 "
        "있다 있는 있으며 있고 있어 있음 있습니다 것이다 것으로 수 본 등 지금 지금은 "
        "현재 되는 된다 됩니다 "
        "합니다 함 됨 하고자 고자 예정 계획 때문 "
        "실정 결과 바탕 발생 소요 이다 입니다 대한 통해 따라 따른 의한"
    ).split()
)
# 바꿔 써도 같은 말 — 한 줄이 한 묶음, 말의 첫머리로 견준다. 뜻이 조금이라도 달라지면 넣지 않는다
SAME = tuple(
    tuple(line.split())
    for line in (
        "후 뒤 다음",
        "줄이 줄인 줄일 줄여 줄어 줄었 감소 축소 저감 감축",
        "늘리 늘린 늘릴 늘려 늘어 늘었 증가 확대",
        "낮추 낮춘 낮출 낮춰 낮아 저하",
        "높이 높인 높일 높여 향상",
        "늦 지연",
        "만들 만든 마련 제작",
        "모으 모은 모아 모았 수집",
        "바꾸 바꾼 바꿀 바꿔 바뀌 교체 변경",
        "재는 재어 재고 잰다 측정",
        "살피 살핀 살필 살펴 점검",
        "고치 고친 고쳐 수리 보수",
        "알리 알린 알려 통보",
        "넘는 넘지 넘으 넘어 초과",
        "쓰는 쓰고 쓴다 사용 이용 활용",
        "육안 눈으",
        "매년 해마",
        "매월 매달 달마",
        "매일 날마",
        "예정 계획",
        "예상 기대",
        "까닭 이유 원인 때문 기인",
        "밑돌 아래 미만",
        "안에 내에 이내",
        "걸어 도보",
        "어렵 어려 곤란",
        "없다 없는 없음 없습 불가",
        "승객 이용객",
        "않 못 아니 안 없",
        "작성 기록",
        "열리 열려 개방",
        "닫히 닫혀 폐쇄",
        "부족 모자라",
        "멈추 멈춘 멈춤 멈춰 정지",
        "찍는 찍은 찍어 촬영",
    )
)


def _same(old: str, new: str) -> bool:
    return head(stem(old)) == head(stem(new)) or any(
        old.startswith(group) and new.startswith(group) for group in SAME
    )


# 뜻이 없는 풀이말의 활용 — "있으므로"·"되고"·"하고자"
_AUXILIARY = re.compile(
    r"(?:있|되|된|됩|됨|하[고여며는였]|합니|이[다며]|입니|것[이으])[가-힣]{0,3}\Z"
)


def _plain_word(word: str) -> bool:
    return word in _PLAIN_SWAP or _AUXILIARY.match(word) is not None or stem(word) in _PLAIN_SWAP


@lru_cache(maxsize=4096)
def root(word: str) -> str:
    return head(stem(word))


@lru_cache(maxsize=1024)
def _roots(text: str) -> tuple[str, ...]:
    return tuple(root(w) for w in WORD.findall(text))
