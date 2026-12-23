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


def doc(
    kind: str,
    basis: str = "summary",
    *,
    doc_id: str = "alio:sum-0123456789abcdef",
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


# ── 같은 묶음 안 ──────────────────────────────────────────
def test_short_own_summary_stays_and_longer_alio_summary_is_refused_in_any_order():
    own = doc("own", body="짧다")
    alio = doc("alio", body="훨씬 긴 알리오 요약 " * 40)
    for docs in ([own, alio], [alio, own]):
        result = dedup_guarded(docs)
        assert result.kept == [own]
        assert result.refused == [(alio, own)]
        assert dedup(docs) == [own]


def test_lower_basis_document_is_refused_too():
    own, lower = doc("own", "summary"), doc("other", "abstract", doc_id="scienceon:R1")
    for docs in ([own, lower], [lower, own]):
        result = dedup_guarded(docs)
        assert result.kept == [own] and result.refused == [(lower, own)]


def test_full_text_still_wins_over_own_summary_and_nothing_is_refused():
    """원문 > 요약 은 종전 그대로 — 묶음 안에서 원문이 남는 것은 이 규칙이 바꾸지 않는다."""
    own = doc("own", "summary", body="긴 사내 요약 " * 40)
    full = doc("alio", "full_text", doc_id="alio:2026-0001", body="짧은 원문")
    for docs in ([own, full], [full, own]):
        result = dedup_guarded(docs)
        assert result.kept == [full] and result.refused == []


def test_three_way_full_text_wins_and_alio_summary_is_a_plain_duplicate():
    own = doc("own", body="사내")
    alio = doc("alio", body="알리오 요약 " * 30)
    full = doc("alio", "full_text", doc_id="alio:2026-0001", body="원문")
    for docs in permutations([own, alio, full]):
        result = dedup_guarded(list(docs))
        assert result.kept == [full] and result.refused == []


def test_every_non_own_document_that_meets_an_own_summary_is_refused():
    own = doc("own", body="사내")
    a1 = doc("alio", body="요약 하나 " * 10)
    a2 = doc("alio", doc_id="alio:2026-0002", body="요약 둘 " * 30)
    for docs in permutations([own, a1, a2]):
        result = dedup_guarded(list(docs))
        assert result.kept == [own]
        assert {id(d) for d, _ in result.refused} == {id(a1), id(a2)}
        assert all(kept is own for _, kept in result.refused)


def test_own_summaries_among_themselves_keep_the_longer_body():
    short, long = doc("own", body="짧다"), doc("own", body="더 길다 더 길다")
    for docs in ([short, long], [long, short]):
        result = dedup_guarded(docs)
        assert result.kept == [long] and result.refused == []


def test_unrelated_documents_are_untouched():
    own = doc("own")
    other_title = doc(
        "alio", doc_id="alio:sum-ffffffffffffffff", title="가상 전차선 마모 예측 연구"
    )
    a, b = (
        doc("alio", body="짧다", title="가상 역사 혼잡 분석"),
        doc("alio", body="더 길다 더 길다", title="가상 역사 혼잡 분석"),
    )
    result = dedup_guarded([own, other_title, a, b])
    assert result.kept == [own, other_title, b]  # 무관한 문서는 종전 규칙(긴 본문)
    assert result.refused == []


def test_kept_order_follows_first_appearance_of_each_identity():
    own = doc("own")
    alio = doc("alio", body="알리오 요약 " * 30)
    first = doc("alio", doc_id="alio:sum-1111111111111111", title="가상 차량 정비 주기 연구")
    assert dedup_guarded([alio, first, own]).kept == [own, first]
