"""② 검색어 고치기 (ADR 0082) — 입력값 정리·세션 키·차단 판정과 합치기. 차단은 검색어와 무관하다."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from rra.domain.models import OverlapAlert, ProposalRequest
from rra.domain.models.live_search import LiveKeywords
from rra.domain.models.request import FORM_ONLY_FIELDS, MAX_SEARCH_TERMS, SearchTerms
from rra.domain.rules.live_search import (
    keyword_cache_key,
    session_key,
    term_language,
    terms_signature,
    user_keywords,
)
from rra.domain.rules.search_terms import merge_display, terms_view

BASE = {
    "title_hint": "역사 조류 유입 관리",
    "current_state": "승강장에 새가 들어와 민원이 반복됨",
    "root_cause": "유입 경로를 알지 못함",
    "limitation": "임시 그물은 오래가지 않음",
    "goal": "유입 경로를 감지하고 퇴치 설비 기준을 마련함",
}


def req(**terms) -> ProposalRequest:
    return ProposalRequest(**BASE, search_terms=terms or None)


def test_terms_are_limited_in_count_and_length():
    assert MAX_SEARCH_TERMS == 5
    SearchTerms(ko=["가"] * 5, en=["a"] * 5)
    with pytest.raises(ValidationError):
        SearchTerms(ko=["가"] * 6)
    with pytest.raises(ValidationError, match="40자"):
        SearchTerms(ko=["가" * 41])


def test_terms_never_enter_the_judgment_text_or_the_prompt():
    plain, edited = req(), req(ko=["조류 퇴치"], en=["bird deterrent"])
    assert "search_terms" in FORM_ONLY_FIELDS
    assert edited.search_text() == plain.search_text()  # 판정 메모·생성 게이트의 키
    assert "search_terms" not in edited.prompt_view()
    assert edited.retrieval_text() == plain.search_text() + " 조류 퇴치"  # 자료 검색에만 더한다
    assert plain.retrieval_text() == plain.search_text()
    assert edited.without_search_terms() == plain and plain.without_search_terms() is plain


def test_user_terms_are_cleaned_like_automatic_keywords():
    found = user_keywords(
        req(
            ko=[
                '"조류" | 퇴치!',
                "조류 퇴치",
                "<b>버드</b> 스파이크",
                "bird",
                "010-1234-5678 담당",
            ],
            en=["bird AND (deterrent)", "조류", "pigeon"],
        )
    )
    assert found is not None and found.origin == "user"
    # 특수문자·연산자 제거, 같은 것은 한 번, 개인정보가 든 것·언어가 맞지 않는 것은 버린다
    assert found.ko == ["조류 퇴치", "b 버드 /b 스파이크"]
    assert found.en == ["bird deterrent", "pigeon"]
    assert user_keywords(req()) is None
    assert user_keywords(req(ko=["!!!", "2026"], en=["###"])) is None  # 남는 것이 없으면 자동으로
    assert (term_language("LiDAR 검측"), term_language("track"), term_language("123")) == (
        "ko",
        "en",
        None,
    )


def test_edited_terms_open_a_new_search_session_but_keep_the_keyword_cache():
    plain, edited = req(), req(ko=["조류 퇴치"])
    assert terms_signature(plain) == "" and terms_signature(edited).startswith("terms:")
    assert session_key("u", plain) != session_key("u", edited)
    assert session_key("u", edited) == session_key("u", req(ko=[" 조류  퇴치 "]))  # 정리하면 같다
    assert session_key("u", edited) != session_key("u", req(ko=["조류 퇴치", "비둘기"]))
    # 자동 검색어의 24시간 캐시 키는 그대로 — 되돌리면 같은 자동 검색어가 나온다
    assert keyword_cache_key(plain) == keyword_cache_key(edited)


def alert(doc_id: str, **kw) -> OverlapAlert:
    base = {"doc_id": doc_id, "title": doc_id, "tier": "national_rnd", "similarity": 0.86}
    return OverlapAlert(**{**base, "blocking": False, **kw})


def test_merge_keeps_rows_that_need_confirmation_even_when_the_search_drops_them():
    content = [
        alert("a:1", blocking=True, rule_blocking=True, judgment="same", keywords=["조류"]),
        alert("a:2", judgment="partial", judgment_reason="일부 겹침", keywords=["감지"]),
        alert("a:3", judgment="different"),
    ]
    shown = [
        alert("a:2", keywords=["퇴치"], weak=True, match="퇴치 문장."),
        alert("a:9", blocking=True, rule_blocking=True, keywords=["퇴치", "스파이크"]),
    ]
    rows = merge_display(content, shown)
    assert [r.doc_id for r in rows] == ["a:1", "a:2", "a:9"]
    pinned, both, only_shown = rows
    # 검색어를 바꿔 목록에서 빠진 차단 과제 — 맨 위에 남고 차단도 그대로
    assert (pinned.pinned, pinned.blocking, pinned.judgment) == (True, True, "same")
    # 둘 다에 있는 행: 판정은 제안 내용의 것, 겹친 핵심어·표시 범위는 고친 검색어의 것
    assert (both.judgment, both.judgment_reason, both.blocking) == ("partial", "일부 겹침", False)
    assert (both.keywords, both.weak, both.match, both.pinned) == (
        ["퇴치"],
        True,
        "퇴치 문장.",
        False,
    )
    # 고친 검색어로만 나온 행은 차단으로 치지 않는다 (차단은 제안 내용으로만)
    assert (only_shown.blocking, only_shown.rule_blocking) == (False, False)


def test_merge_does_not_pin_a_blocking_row_that_is_still_listed():
    content = [alert("a:1", blocking=True, rule_blocking=True)]
    (row,) = merge_display(content, [alert("a:1", keywords=["새"])])
    assert (row.blocking, row.pinned) == (True, False)
    assert merge_display([], []) == []


def test_terms_view_marks_where_each_term_came_from():
    auto = LiveKeywords(ko=["조류 유입 감지", "퇴치 설비"], en=["bird deterrent"], origin="argon")
    same = terms_view(auto, None, widened=["조류", "조류"], sent=3)
    assert same["edited"] is False and same["widened"] == ["조류"]
    assert [c["origin"] for c in same["ko"]] == ["auto", "auto"]
    used = LiveKeywords(ko=["퇴치 설비", "버드 스파이크"], en=[], origin="user")
    view = terms_view(used, auto)
    assert view["edited"] is True
    assert view["ko"] == [
        {"text": "퇴치 설비", "origin": "auto"},
        {"text": "버드 스파이크", "origin": "user"},
    ]
    assert view["auto"] == {"ko": ["조류 유입 감지", "퇴치 설비"], "en": ["bird deterrent"]}
    assert (view["limit"], view["max_chars"], view["sent"]) == (5, 40, 3)


# ── 고친 검색어로만 나온 행을 [유사함] 으로 고르면 (ADR 0083) ──────────────
def test_chosen_rows_from_added_terms_join_the_basis_but_never_block():
    from rra.domain.rules.search_terms import chosen_user_rows, known_doc_ids

    content = [
        alert("a:1", blocking=True, rule_blocking=True, judgment="same"),
        alert("a:2", judgment="different", merged_ids=["a:2", "a:2b"]),
    ]
    shown = [
        alert("a:2b", keywords=["퇴치"]),  # 내용 판정의 연작에 묶인 판 — 이미 있는 행이다
        alert("a:8", blocking=True, rule_blocking=True, keywords=["퇴치", "스파이크"]),
        alert("a:9", keywords=["조류"]),
        alert("a:8", keywords=["퇴치"]),  # 같은 행은 한 번
    ]
    choices = {"a:2b": "similar", "a:8": "similar", "a:9": "unrelated", "a:7": "similar"}
    assert known_doc_ids(content) == {"a:1", "a:2", "a:2b"}
    (row,) = chosen_user_rows(content, shown, choices)
    assert row.doc_id == "a:8" and row.keywords == ["퇴치", "스파이크"]
    # 고친 검색어로 본 규칙 판정이 차단이었어도 차단으로 치지 않는다
    assert (row.blocking, row.rule_blocking, row.choice) == (False, False, "similar")
    assert chosen_user_rows(content, shown, {}) == []  # 고르지 않은 행은 더하지 않는다
    assert chosen_user_rows(content, [], choices) == []  # 지금 목록에 없는 옛 선택은 무시


# ── 자동 검색어가 단순하게 만들어졌을 때 (ADR 0083) ───────────────────────
def test_terms_view_says_when_the_automatic_terms_are_rule_words():
    from rra.domain.models.live_search import LiveKeywords
    from rra.domain.rules.search_terms import terms_view

    rule = LiveKeywords(ko=["역사", "유입"], origin="rule")
    assert terms_view(rule, None)["simple"] is True
    assert (
        terms_view(LiveKeywords(ko=["비둘기 유입 감지"], origin="argon"), None)["simple"] is False
    )
    assert terms_view(LiveKeywords(ko=["비둘기 유입"], origin="local"), None)["simple"] is False
    # 제안자가 고친 뒤에는 알리지 않는다 (처음 검색어가 규칙 검색어였어도)
    mine = LiveKeywords(ko=["역사", "비둘기 퇴치"], origin="user")
    assert terms_view(mine, rule)["simple"] is False
    assert terms_view(LiveKeywords(origin="rule"), None)["simple"] is False  # 검색어가 없으면
