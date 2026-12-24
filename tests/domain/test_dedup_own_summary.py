"""사내 공시 요약문 보호 규칙 (ADR 0111) — 저장된 것 덮기·같은 묶음 안 dedup. 자료는 지어낸 것."""

from itertools import permutations

import pytest

from rra.domain.models import Document
from rra.domain.rules import dedup as rules
from rra.domain.rules.dedup import (
    dedup,
    dedup_guarded,
    is_own_summary,
    overwrites_own_summary,
    should_replace,
)

TITLE = "가상 선로 점검 로봇 시범 연구"
BASES = ("abstract", "summary", "full_text")
OWN_ID = "alio:sum-0123456789abcdef"
OTHER_ID = "alio:2031-0007"  # 공시 번호로 짝이 맞은 알리오 문서의 번호 꼴


def doc(
    kind: str,
    basis: str = "summary",
    *,
    doc_id: str = OWN_ID,
    body: str = "본문",
    title: str = TITLE,
) -> Document:
    """kind: own(사내 공시 요약문) · alio(알리오 요약·원문) · other(다른 자료원)."""
    source = "scienceon" if kind == "other" else "alio"
    raw = {"origin": "own_docs", "sha256": "ab" * 32} if kind == "own" else {"sha256": "cd" * 32}
    return Document(
        doc_id=doc_id,
        source=source,
        doc_type="internal_report",
        title=title,
        body=body,
        text_basis=basis,
        raw=raw,
    )


# ── 사내 공시 요약문 판별 ─────────────────────────────────
def test_own_summary_needs_alio_source_and_own_docs_origin():
    assert is_own_summary(doc("own"))
    assert not is_own_summary(doc("alio"))
    assert not is_own_summary(doc("other"))
    # 다른 자료원이 origin 칸만 흉내 낸 것은 사내 요약문이 아니다
    fake = doc("other").model_copy(update={"raw": {"origin": "own_docs"}})
    assert not is_own_summary(fake)
    assert not is_own_summary(doc("alio").model_copy(update={"raw": {"origin": "alio_summary"}}))


def test_origin_value_matches_the_other_rules():
    from rra.domain.rules import overlap, promo, promo_disclosure

    assert rules.OWN_SUMMARY_ORIGIN in overlap.OWN_DOC_ORIGINS
    assert rules.OWN_SUMMARY_ORIGIN == promo.OWN_DOCS_ORIGIN == promo_disclosure.OWN_DOCS_ORIGIN
    assert rules.OWN_SUMMARY_SOURCE == promo.SUMMARY_SOURCE == promo_disclosure.SUMMARY_SOURCE


# ── 저장된 것 덮기: 저장된 것 × 새 것 × 근거 수준 ─────────
@pytest.mark.parametrize("stored_basis", BASES)
@pytest.mark.parametrize("new_basis", BASES)
@pytest.mark.parametrize("new_kind", ["alio", "other"])
def test_stored_own_summary_is_never_replaced_by_another_document(
    stored_basis, new_basis, new_kind
):
    stored, new = doc("own", stored_basis), doc(new_kind, new_basis, body="훨씬 긴 본문 " * 40)
    assert overwrites_own_summary(stored, new)
    assert not should_replace(stored, new)  # 원문이어도, 본문이 길어도 덮지 못한다


@pytest.mark.parametrize("stored_basis", BASES)
@pytest.mark.parametrize("new_basis", BASES)
def test_own_summary_reingest_follows_the_basis_rule_only(stored_basis, new_basis):
    stored, new = doc("own", stored_basis), doc("own", new_basis)
    assert not overwrites_own_summary(stored, new)
    assert should_replace(stored, new) is (BASES.index(new_basis) >= BASES.index(stored_basis))


@pytest.mark.parametrize("stored_kind", ["alio", "other"])
@pytest.mark.parametrize("stored_basis", BASES)
@pytest.mark.parametrize("new_basis", BASES)
@pytest.mark.parametrize("new_kind", ["own", "alio", "other"])
def test_documents_that_are_not_own_summaries_keep_the_old_rule(
    stored_kind, stored_basis, new_basis, new_kind
):
    """저장된 것이 사내 요약문이 아니면 종전 그대로 — 사내 요약문이 알리오 요약을 덮는 것도 포함."""
    stored, new = doc(stored_kind, stored_basis), doc(new_kind, new_basis)
    assert not overwrites_own_summary(stored, new)
    assert should_replace(stored, new) is (BASES.index(new_basis) >= BASES.index(stored_basis))


@pytest.mark.parametrize("kind", ["own", "alio", "other"])
def test_nothing_stored_means_store(kind):
    assert not overwrites_own_summary(None, doc(kind))
    assert should_replace(None, doc(kind))


# ── 같은 묶음 안: 번호가 같은 문서 ────────────────────────
@pytest.mark.parametrize("basis", BASES)
@pytest.mark.parametrize("kind", ["alio", "other"])
def test_same_number_document_is_refused_whatever_its_basis_length_or_order(basis, kind):
    own = doc("own", body="짧다")
    same = doc(kind, basis, body="훨씬 긴 본문 " * 40)
    for docs in ([own, same], [same, own]):
        result = dedup_guarded(docs)
        assert result.kept == [own]
        assert result.refused == [same]
        assert dedup(docs) == [own]


def test_same_number_with_another_title_is_refused_too():
    """번호는 같고 제목(동일성 키)이 다른 문서 — 둘 다 남기면 저장소에서 번호가 부딪힌다.
    (사내 요약문은 요약문 머리를 뗀 제목, 알리오 글은 머리가 붙은 제목인 경우)"""
    own = doc("own")
    headed = doc("alio", title=f"요 약 문 1. 연구 제목 {TITLE}", body="알리오 요약 " * 30)
    assert rules.identity_key(own) != rules.identity_key(headed)
    for docs in ([own, headed], [headed, own]):
        result = dedup_guarded(docs)
        assert result.kept == [own] and result.refused == [headed]


def test_every_same_number_document_is_refused_not_only_the_longest():
    own = doc("own", body="사내")
    a1, a2 = doc("alio", body="요약 하나 " * 10), doc("alio", body="요약 둘 " * 30)
    for docs in permutations([own, a1, a2]):
        result = dedup_guarded(list(docs))
        assert result.kept == [own]
        assert {id(d) for d in result.refused} == {id(a1), id(a2)}


def test_refused_document_does_not_displace_another_document_first():
    """거절될 문서(사내 요약문과 같은 번호)가 같은 제목의 다른 번호 문서를 밀어내지 않는다."""
    own = doc("own", body="사내")
    same = doc("alio", body="긴 알리오 요약 " * 40)
    matched = doc("alio", doc_id=OTHER_ID, body="짧은 알리오 요약")
    for docs in permutations([own, same, matched]):
        result = dedup_guarded(list(docs))
        assert {d.doc_id for d in result.kept} == {OWN_ID, OTHER_ID}
        assert matched in result.kept and result.refused == [same]


# ── 같은 묶음 안: 번호가 다른 문서는 사내 요약문과 합치지 않는다 ──
@pytest.mark.parametrize("basis", BASES)
@pytest.mark.parametrize("kind", ["alio", "other"])
@pytest.mark.parametrize("own_body", ["짧다", "아주 긴 사내 요약 " * 60])
def test_other_number_with_the_same_title_is_kept_beside_the_own_summary(basis, kind, own_body):
    """따로 적재하면 둘 다 저장된다(번호가 다르다) — 함께 적재해도 같아야 한다. 원문이어도."""
    own = doc("own", body=own_body)
    other = doc(kind, basis, doc_id=OTHER_ID, body="다른 번호 문서 " * 20)
    assert rules.identity_key(own) == rules.identity_key(other)
    for docs in ([own, other], [other, own]):
        result = dedup_guarded(docs)
        assert result.kept == docs and result.refused == []


def test_other_number_documents_still_dedup_among_themselves():
    """사내 요약문과 제목이 같은 다른 문서끼리는 종전 규칙 — 원문 > 요약, 같은 근거면 긴 본문."""
    own = doc("own")
    summary = doc("alio", doc_id=OTHER_ID, body="알리오 요약 " * 30)
    full = doc("alio", "full_text", doc_id=OTHER_ID, body="원문")
    for docs in permutations([own, summary, full]):
        result = dedup_guarded(list(docs))
        assert sorted(result.kept, key=id) == sorted([own, full], key=id)
        assert result.refused == []


def test_own_summaries_among_themselves_keep_the_longer_body():
    short, long = doc("own", body="짧다"), doc("own", body="더 길다 더 길다")
    for docs in ([short, long], [long, short]):
        result = dedup_guarded(docs)
        assert result.kept == [long] and result.refused == []
    other_number = doc("own", doc_id="alio:own-9999999999999999", body="가장 긴 사내 요약 " * 5)
    assert dedup_guarded([short, other_number, long]).kept == [other_number]  # 같은 제목 — 하나


# ── 사내 요약문이 없는 묶음: 종전 그대로 + 같은 번호는 하나만 ──
def test_documents_without_an_own_summary_follow_the_old_rule():
    a = doc("alio", doc_id="alio:sum-aaaaaaaaaaaaaaaa", body="짧다", title="가상 역사 혼잡 분석")
    b = doc("alio", doc_id=OTHER_ID, body="더 길다 더 길다", title="가상 역사 혼잡 분석")
    full = doc(
        "alio", "full_text", doc_id="alio:2031-0008", body="원문", title="가상 차륜 마모 연구"
    )
    summary = doc(
        "alio", doc_id="alio:2031-0008", body="긴 요약 " * 30, title="가상 차륜 마모 연구"
    )
    lone = doc("other", "abstract", doc_id="scienceon:R1", title="가상 전차선 마모 예측 연구")
    result = dedup_guarded([a, summary, lone, b, full])
    assert result.kept == [b, full, lone] and result.refused == []


def test_same_number_with_different_titles_keeps_one_without_an_own_summary():
    """제목이 달라 동일성 키가 다른 같은 번호 문서(지어낸 경우) —
    둘 다 남기면 저장소에서 번호가 부딪힌다. 근거 수준이 높은 쪽 하나만 남긴다(거절 아님)."""
    summary = doc("alio", doc_id=OTHER_ID, body="긴 요약 " * 30, title="가상 차륜 마모 연구")
    full = doc(
        "alio", "full_text", doc_id=OTHER_ID, body="원문", title="가상 차륜 마모 연구 보고서"
    )
    assert rules.identity_key(summary) != rules.identity_key(full)
    for docs in ([summary, full], [full, summary]):
        result = dedup_guarded(docs)
        assert result.kept == [full] and result.refused == []


def test_kept_order_follows_first_appearance():
    own = doc("own")
    same = doc("alio", body="알리오 요약 " * 30)
    first = doc("alio", doc_id="alio:sum-1111111111111111", title="가상 차량 정비 주기 연구")
    other = doc("alio", "full_text", doc_id=OTHER_ID)
    assert dedup_guarded([same, first, other, own]).kept == [first, other, own]
