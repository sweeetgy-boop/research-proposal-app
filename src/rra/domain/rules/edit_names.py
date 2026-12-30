"""고친 글에 새로 든 이름과 이름 없는 근거 (ADR 0145) — 순수 함수. 편집 화면만 쓴다.

공용 검사(`invented_claims`)와 `edit_meaning.new_names` 는 이름을 **버릴 만큼** 뚜렷한 꼴만
본다. 여기는
그것이 놓치는 꼴을 본다. `quoted`·`lead` 는 버릴 것, `proper`·`grounds` 는 늘 보일 것이다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from rra.domain.rules import invented_claims as claims

_MARKED = re.compile(r"[「『《〈]([^」』》〉]{1,80})[」』》〉]")
_SURNAME = (
    "김이박최정강조윤장임한오서신권황안송류유전홍고문양손배백허남심노"
    "하곽성차주우구민진지엄채원천방공현함변염여추도소석선설마길"
)
_AFTER_NAME = r"(?=(?:은|는|이|가|을|를|의|과|와|께서|에게|님|씨)(?![가-힣])|\s*[,(·)])"
_LEAD = re.compile(
    rf"(?:연구\s*책임자|연구\s*원|발명자|작성자|검토자|발표자)(?:인|는|은)?\s*[:：]?\s*"
    rf"([{_SURNAME}][가-힣]{{2}}){_AFTER_NAME}"
)
_ROLE = re.compile(
    rf"(?:담당자|책임자|관계자|담당)(?:인)?\s*[:：]?\s*([{_SURNAME}][가-힣]{{1,2}}){_AFTER_NAME}"
)
_COMPANY = re.compile(
    r"(?:협력사|협력\s*업체|업체|시공사|제조사|공급사|용역사|운영사)\s+([가-힣]{4,}?)"
    r"(?=(?:과|와|의|이|가|은|는|에서|에)(?![가-힣]))"
)
# 회사·단체의 이름에 붙는 끝 — 앞에 두 글자가 더 있어야 한다("초정밀"·"고정밀" 은 이름이 아니다)
_FIRM = re.compile(
    r"(?<![가-힣])[가-힣]{2,}(?:테크|텍|테크놀로지|정밀|전자|중공업|엔지니어링|이엔지"
    r"|시스템즈|소프트|모터스"
    r"|랩스|솔루션즈|물산|상사|제약|신문|일보|노조|노동조합|시청|도청|군청|구청|병원)"
    r"(?=(?:은|는|이|가|을|를|의|과|와|에|에서|에게|도|로)?(?![가-힣]))"
)
_RAIL = re.compile(r"(?<![가-힣])([가-힣]{2,})철도(?![가-힣]{2})")
_RAIL_KIND = frozenset(
    "도시 고속 일반 광역 민자 전기 경량 국가 지역 국유 산업 화물 여객 관광 한국 미래 남북 "
    "대륙 첨단".split()
)
# 나라와 도시 — 다른 뜻으로 흔히 쓰는 말("인도"·"수원"·"전주")은 뒤에 시·도가 붙을 때만
_PLACE = re.compile(
    r"(?<![가-힣])(?:독일|일본|중국|미국|영국|프랑스|이탈리아|스페인|스위스|스웨덴|노르웨이"
    r"|핀란드|덴마크|네덜란드"
    r"|벨기에|오스트리아|러시아|캐나다|호주|대만|홍콩|싱가포르|베트남|태국|인도네시아|유럽|북미"
    r"|서울|부산|대구|인천|광주|대전|울산|세종|경기도|강원|충북|충남|충청|전북|전남|전라"
    r"|경북|경남|경상|제주"
    r"|(?:수원|전주|이천|경주|구리|공주|상주|진주|성남|고양|용인|부천|안산|안양|창원|청주"
    r"|천안|포항|김해|평택"
    r"|의정부|춘천|원주|강릉|목포|여수|순천|구미|김천|익산|군산)시)"
)
_WHO = (
    r"해외|국외|국내외|외국|선진국|선진|타\s*기관|타사|다른\s*(?:기관|나라|회사|도시|철도)"
    r"|전문가|업계|학계"
    r"|관계자|여러\s*(?:기관|나라|회사)|유사\s*사례|선행\s*사례|많은\s*(?:기관|나라|회사)"
)
_VOUCH = (
    r"확인|입증|검증|증명|권한(?=[\s,])|권하|권장|권고|추천|인정|호평|효과를\s*[본보]|널리"
    r"|쓰이|쓰고|도입|알려진"
    r"|제안한|지적|통용|채택|성공"
)
_GROUND = re.compile(rf"(?<![가-힣])({_WHO})[가-힣]*\s+(?:[가-힣]+\s+){{0,2}}(?:{_VOUCH})")


def _known(pool: Sequence[str]) -> str:
    return claims.squash(" ".join(pool))


def quoted(sentence: str, pool: Sequence[str]) -> bool:
    """「」·『』·《》 안에 허용 글에 없는 이름을 적었는가 — 문서의 이름이다."""
    tight = _known(pool)
    return any(claims.squash(m[1]) not in tight for m in _MARKED.finditer(sentence))


def lead(sentence: str, pool: Sequence[str]) -> bool:
    """ "연구책임자 ○○○는" — 허용 글에 없는 사람 이름."""
    tight = _known(pool)
    return any(claims.squash(m[1]) not in tight for m in _LEAD.finditer(sentence))


def proper(sentence: str, pool: Sequence[str]) -> list[str]:
    """이름의 꼴을 한 새 말 — 회사·단체·나라·도시와 "담당자 ○○○"."""
    tight = _known(pool)
    found = [m[1] for p in (_ROLE, _COMPANY) for m in p.finditer(sentence)]
    found += [m[0] for p in (_FIRM, _PLACE) for m in p.finditer(sentence)]
    found += [m[0] for m in _RAIL.finditer(sentence) if m[1] not in _RAIL_KIND]
    return list(dict.fromkeys(x for x in found if claims.squash(x) not in tight))


def grounds(sentence: str, pool: Sequence[str]) -> list[str]:
    """이름을 대지 않은 근거("해외 사례에서 확인된"·"전문가들이 권한")가 새로 붙었는가."""
    tight = _known(pool)
    return [m[0] for m in _GROUND.finditer(sentence) if claims.squash(m[1]) not in tight]
