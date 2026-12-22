"""모르는 문서는 잠근다 (ADR 0108) — 판정 규칙. 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import pytest

from rra.domain.models.project import DocKind, WorkDoc
from rra.domain.rules import doc_lock as L
from rra.domain.rules.doc_lock import LockReason

KNOWN = frozenset({"promo.confirm", "plans.budget_check"})


def doc(kind="promo", meta=None, **kw) -> WorkDoc:
    return WorkDoc(
        id="d-aaaaaaaaaaaa",
        user="u1",
        kind=kind,
        title="지어낸 문서",
        content={"body": "본문"},
        meta=meta or {},
        **kw,
    )


# ── 표식 이름 ────────────────────────────────────────────────
@pytest.mark.parametrize("name", ["promo.confirm", "plans.budget_check", "a.b", "x1.y_2.z"])
def test_cap_names_that_fit(name):
    assert L.is_cap(name)


@pytest.mark.parametrize(
    "name",
    [
        "",
        "promo",  # 규칙 이름 없음
        "promo.",
        ".confirm",
        "Promo.confirm",
        "promo.Confirm",
        "promo confirm",
        "promo-confirm",
        "1promo.confirm",
        "promo..confirm",
        "a.b.c.d.e",  # 너무 깊다
        "p" * 41 + ".x",
        "promo." + "x" * 80,
        None,
        7,
        ["promo.confirm"],
    ],
)
def test_cap_names_that_do_not_fit(name):
    assert not L.is_cap(name)


def test_clean_caps_takes_only_the_features_own_names():
    assert L.clean_caps("promo", ("promo.confirm", "promo.confirm", "promo.stage")) == (
        "promo.confirm",
        "promo.stage",
    )
    assert L.clean_caps("promo", ()) == () and L.clean_caps("promo", None) == ()
    for bad in (("plans.confirm",), ("promo",), "promo.confirm", 3, ("PROMO.x",), (None,)):
        with pytest.raises(ValueError):
            L.clean_caps("promo", bad)


# ── 표식 읽기 ────────────────────────────────────────────────
def test_needs_of_reads_only_a_clean_list():
    assert L.needs_of({}) == () and L.needs_of(None) == ()
    assert L.needs_of({"needs": []}) == ()
    assert L.needs_of({"needs": ["promo.confirm"], "other": 1}) == ("promo.confirm",)
    assert L.needs_of({"needs": ("a.b", "c.d")}) == ("a.b", "c.d")


@pytest.mark.parametrize(
    "broken",
    [
        None,
        "promo.confirm",
        7,
        True,
        {"promo.confirm": True},
        ["promo.confirm", 3],
        ["promo.confirm", None],
        ["Promo.Confirm"],
        ["promo"],
        [""],
        [["promo.confirm"]],
        ["promo.confirm", "promo.confirm"],
        [f"f.r{i}" for i in range(L.MAX_NEEDS + 1)],
    ],
)
def test_broken_needs_are_unreadable(broken):
    assert L.needs_of({"needs": broken}) is None
    assert L.lock_reason("promo", {"needs": broken}, KNOWN) == LockReason.BAD_NEEDS


def test_needs_at_the_limit_still_read():
    caps = [f"f.r{i}" for i in range(L.MAX_NEEDS)]
    assert L.needs_of({"needs": caps}) == tuple(caps)
    assert L.needs_of("글자") is None  # meta 자체가 dict 가 아님


# ── 잠금 판정 ────────────────────────────────────────────────
def test_unmarked_docs_of_every_known_kind_stay_open():
    for kind in DocKind:
        assert L.lock_reason(kind.value, {}, frozenset()) is None
        assert L.lock_reason(kind.value, {"promo_confirm": {"at": "x"}}, frozenset()) is None


def test_lock_reasons():
    assert L.lock_reason("promo", {"needs": ["promo.confirm"]}, KNOWN) is None
    assert L.lock_reason("promo", {"needs": ["promo.confirm"]}, frozenset()) == (
        LockReason.UNKNOWN_NEED
    )
    # 하나라도 모르면 잠긴다
    both = {"needs": ["promo.confirm", "promo.future_rule"]}
    assert L.lock_reason("promo", both, KNOWN) == LockReason.UNKNOWN_NEED
    # 모르는 종류 — 표식이 없어도, 아는 표식만 있어도
    assert L.lock_reason("hologram_brief", {}, KNOWN) == LockReason.UNKNOWN_KIND
    assert L.lock_reason("hologram_brief", {"needs": ["promo.confirm"]}, KNOWN) == (
        LockReason.UNKNOWN_KIND
    )
    for kind in (None, 3, "", "Promo"):
        assert L.lock_reason(kind, {}, KNOWN) == LockReason.UNKNOWN_KIND
    assert L.doc_lock(doc(meta={"needs": ["plans.x"]}), KNOWN) == LockReason.UNKNOWN_NEED
    assert L.doc_lock(doc(), KNOWN) is None


# ── 표식 달기·줄지 않기 ──────────────────────────────────────
def test_with_needs_adds_and_keeps_order():
    meta = {"promo_source": {"title": "지어낸"}}
    out = L.with_needs(meta, "promo.confirm")
    assert out == {"promo_source": {"title": "지어낸"}, "needs": ["promo.confirm"]}
    assert meta == {"promo_source": {"title": "지어낸"}}  # 받은 값은 바꾸지 않는다
    again = L.with_needs(out, "promo.stage", "promo.confirm")
    assert again["needs"] == ["promo.confirm", "promo.stage"]
    assert L.with_needs(None) == {} and L.with_needs({"a": 1}) == {"a": 1}


def test_with_needs_rejects_bad_input():
    with pytest.raises(ValueError):
        L.with_needs({}, "confirm")
    with pytest.raises(ValueError):
        L.with_needs({"needs": "promo.confirm"}, "promo.stage")
    with pytest.raises(ValueError):
        L.with_needs({"needs": [f"f.r{i}" for i in range(L.MAX_NEEDS)]}, "promo.confirm")


def test_needs_never_shrink():
    one, two = {"needs": ["promo.confirm"]}, {"needs": ["promo.confirm", "promo.stage"]}
    assert L.needs_kept({}, {}) and L.needs_kept({}, one) and L.needs_kept(one, two)
    assert L.needs_kept(one, {"needs": ["promo.confirm"], "x": 1})
    assert L.needs_kept(two, {"needs": ["promo.stage", "promo.confirm"]})  # 순서는 상관없다
    assert not L.needs_kept(one, {})
    assert not L.needs_kept(one, {"needs": []})
    assert not L.needs_kept(two, one)
    assert not L.needs_kept(one, {"needs": ["promo.stage"]})
    assert not L.needs_kept(one, {"needs": "promo.confirm"})  # 깨뜨려서 지우는 것도 줄인 것
    assert not L.needs_kept({"needs": None}, {})  # 깨진 표식은 지울 수 없다


# ── 잠긴 문서의 겉 ───────────────────────────────────────────
def test_stub_carries_no_content():
    full = doc(meta={"needs": ["x.y"], "secret": "값"}, form_id="bylaw_annex06", version=3)
    bare = L.stub(full)
    assert bare.content == {} and bare.meta == {} and bare.form_id is None
    assert (bare.id, bare.user, bare.kind, bare.title, bare.version) == (
        full.id,
        full.user,
        full.kind,
        full.title,
        3,
    )
    assert full.content == {"body": "본문"}  # 원래 문서는 그대로


def test_locked_kind_label():
    assert L.locked_kind_label("promo") == "연구과제 홍보문"
    assert L.locked_kind_label("hologram_brief") == "알 수 없는 문서"


def test_message_has_no_internal_words():
    for word in ("needs", "meta", "kind", "caps", "doc_lock", "json"):
        assert word not in L.LOCKED_MESSAGE and word not in L.NEEDS_DROPPED
