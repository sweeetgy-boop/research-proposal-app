"""예상 성과의 글 다루기 (ADR 0097·0122) — AI 글 정리, 제목 낱말. 순수 함수.

`rules/outcomes`(특허·논문)와 `rules/outcome_facts`·`rules/outcome_kinds`(그 밖의 종류)가 함께 쓴다.
다른 기능(연구과제 홍보문·예산 품목 제안)은 종전대로 `rules.outcomes` 에서 가져온다.
"""

from __future__ import annotations

import html
import re
import unicodedata

from rra.domain.rules import trend_report as tr
from rra.domain.rules.invented_claims import stem

_WORD = re.compile(r"[0-9a-z가-힣]+")


def normalized(title: str) -> str:
    """같은 제목 판정용 글 — 유니코드 정규화·소문자, 글자·숫자만."""
    text = unicodedata.normalize("NFKC", str(title or "")).lower()
    return "".join(_WORD.findall(text))


# 같은 내용 판정에서 세지 않는 낱말 — 이어 주는 말("… 장치 및 그 방법"·"…에 대한 연구")
TITLE_STOPWORDS: frozenset[str] = frozenset("및 그 의 이 를 을 에 대한 관련".split())


def title_words(title: str) -> frozenset[str]:
    """낱말 겹침용 낱말 — 조사를 뗀 어간, 이어 주는 말(`TITLE_STOPWORDS`)은 뺀다."""
    text = unicodedata.normalize("NFKC", str(title or "")).lower()
    words = (stem(x) for x in _WORD.findall(text) if x not in TITLE_STOPWORDS)
    return frozenset(w for w in words if w and w not in TITLE_STOPWORDS)


_SCRIPT = re.compile(r"<\s*(script|style)\b[^>]*>.*?<\s*/\s*\1\s*>", re.IGNORECASE | re.DOTALL)
_HTML_TAG = re.compile(r"</?\s*[A-Za-z][A-Za-z0-9:-]*(?:\s[^<>]*)?/?\s*>")


def strip_html(text: str) -> str:
    """AI 글의 HTML 꼴(`<b>…</b>`·`<br/>`·`&lt;…&gt;`)을 지운다 — 화면은 글자로만 그리지만 저장·
    연구계획서 칸에 태그 글자가 남지 않게. script·style 은 안의 글까지 지운다."""
    out = _SCRIPT.sub(" ", text)
    out = _HTML_TAG.sub("", out)
    out = html.unescape(out)
    out = _SCRIPT.sub(" ", out)
    return _HTML_TAG.sub("", out)


def clean_text(text: object, limit: int) -> str:
    """AI 글 정리 — 자료 태그 조각·강조 기호·섞인 표식·내부 번호를 지우고 한 줄로(연구동향보고서와
    같은 정리). 상한을 넘으면 빈 글(자르지 않는다 — 잘린 제목은 다른 뜻이 된다)."""
    out = tr.clean_text(strip_html(str(text or "")))
    return out if len(out) <= limit else ""
