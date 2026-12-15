"""② 검색어 고치기 (ADR 0082) — 제안자가 고친 검색어로 본 목록과 차단 판정을 합치는 규칙.

원칙: **중복 차단은 검색어와 무관하다.** 차단·AI 같음 판정은 늘 제안 내용(과제명·현황·원인·한계·
목표)만으로 한다. 검색어를 고치면 화면에 보이는 목록과 실시간 검색이 달라질 뿐이다 — 검색어를 지워
겹치는 과제가 목록에서 빠지더라도 그 과제는 "확인이 필요한 과제" 로 맨 위에 남는다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from rra.domain.models import OverlapAlert
from rra.domain.models.live_search import LiveKeywords
from rra.domain.models.request import MAX_SEARCH_TERMS, SEARCH_TERM_MAX_CHARS
from rra.domain.rules.live_search import normalize_query

EMPTY_TERMS = "검색어가 없습니다 — 검색어를 하나 이상 넣거나 처음 검색어로 되돌려 주세요."


def _needs_check(alert: OverlapAlert) -> bool:
    return bool(alert.blocking or alert.rule_blocking or alert.judgment == "same")


def merge_display(
    content_rows: Sequence[OverlapAlert], shown: Sequence[OverlapAlert]
) -> list[OverlapAlert]:
    """content_rows = 제안 내용만으로 본 판정(차단·AI 판정이 든 행), shown = 고친 검색어로 본
    표시용 행.

    - 확인이 필요한 행(차단·AI 같음)은 고친 검색어 목록에 없어도 맨 위에 그대로 둔다(`pinned`).
    - 표시용 행이 내용 판정에도 있으면 판정 칸(차단·AI 판정·선택)은 내용 판정의 것, 겹친 핵심어·
      표시 범위는 고친 검색어의 것.
    - 표시용 행에만 있는 과제는 차단으로 치지 않는다(차단은 제안 내용으로만 본다)."""
    by_id = {a.doc_id: a for a in content_rows}
    seen = {a.doc_id for a in shown}
    out: list[OverlapAlert] = []
    for a in content_rows:
        if _needs_check(a):
            out.append(a.model_copy(update={"pinned": a.doc_id not in seen}))
    kept = {a.doc_id for a in out}
    for row in shown:
        if row.doc_id in kept:
            continue
        base = by_id.get(row.doc_id)
        if base is not None:
            out.append(
                base.model_copy(
                    update={"keywords": row.keywords, "weak": row.weak, "match": row.match}
                )
            )
        else:
            out.append(row.model_copy(update={"blocking": False, "rule_blocking": False}))
    return out


def known_doc_ids(rows: Sequence[OverlapAlert]) -> set[str]:
    """행과 그 행에 묶인 판(같은 제목·연작)의 doc_id."""
    out: set[str] = set()
    for a in rows:
        out.add(a.doc_id)
        out.update(getattr(a, "merged_ids", None) or [])
    return out


def chosen_user_rows(
    content_rows: Sequence[OverlapAlert],
    shown: Sequence[OverlapAlert],
    choices: Mapping[str, str],
) -> list[OverlapAlert]:
    """고친 검색어로만 나온 행(shown 에는 있고 내용 판정 content_rows 에는 없는 행) 가운데 제안자가
    [유사함] 으로 고른 것 (ADR 0083). 비교표·과제안·활용 제안의 [유사함] 행에 더한다.

    **차단으로 치지 않는다** — 고친 검색어로 본 규칙 판정이 차단이었더라도 blocking·rule_blocking
    을 끈다(차단은 제안 내용으로만 본다). AI 판정이 없는 행이므로 제안자의 명시적 선택만 따른다."""
    known = known_doc_ids(content_rows)
    out: list[OverlapAlert] = []
    for row in shown:
        if row.doc_id in known or choices.get(row.doc_id) != "similar":
            continue
        known.add(row.doc_id)
        out.append(
            row.model_copy(update={"blocking": False, "rule_blocking": False, "choice": "similar"})
        )
    return out


# LiveKeywords.origin → 화면의 자동 검색어 출처. 저장된 세션·캐시의 값 이름(argon)은 바꾸지 않는다
AUTO_SOURCES = {"argon": "ai", "local": "local", "rule": "rule"}


def terms_view(
    used: LiveKeywords | None,
    auto: LiveKeywords | None,
    *,
    widened: Sequence[str] = (),
    sent: int = 3,
) -> dict[str, Any]:
    """화면의 검색어 칩 — 지금 쓰인 검색어(국문·영문)와 출처, 자동으로 넓힌 검색어.

    origin: auto(입력에서 앱이 뽑은 것) | user(제안자가 넣은 것). 넓힌 검색어(ADR 0080)는 결과가
    적을 때 앱이 덧붙인 것이라 따로 준다(지울 수 없다). sent = 외부 자료원에 보내는 개수
    (앞에서부터)."""
    used = used or LiveKeywords()
    auto = auto or used
    edited = used.origin == "user"

    def chips(words: Sequence[str], known: Sequence[str]) -> list[dict[str, str]]:
        mine = {normalize_query(w) for w in known}
        return [
            {"text": w, "origin": "auto" if (not edited or normalize_query(w) in mine) else "user"}
            for w in words
        ]

    seen: list[str] = []
    for q in widened:
        if q and q not in seen:
            seen.append(q)
    return {
        "edited": edited,
        # 모델(Argon·로컬)이 제때 답하지 못해 규칙으로 뽑은 낱말 하나짜리 검색어다 (ADR 0083) —
        # 화면이 "자동 검색어가 단순하게 만들어졌습니다" 로 알린다. 고친 뒤에는 알리지 않는다
        "simple": not edited and used.origin == "rule" and bool(used.ko or used.en),
        # 자동 검색어를 누가 만들었나 (ADR 0085) — ai(외부 모델) | local(로컬 모델) | rule(규칙).
        # 화면이 로컬·규칙일 때 칩에 표시한다. 모르는 값(옛 세션·검색어 없음)은 ai 로 본다
        "source": AUTO_SOURCES.get(str(auto.origin), "ai"),
        "ko": chips(used.ko, auto.ko),
        "en": chips(used.en, auto.en),
        "auto": {"ko": list(auto.ko), "en": list(auto.en)},
        "widened": seen,
        "limit": MAX_SEARCH_TERMS,
        "max_chars": SEARCH_TERM_MAX_CHARS,
        "sent": int(sent),
    }
