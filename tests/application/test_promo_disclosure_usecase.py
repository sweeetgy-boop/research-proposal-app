"""원문공개 확인 흐름 (ADR 0107) — 관리자 목록·미리보기 → 채움(멱등)·손으로 켠 것 보존·여러 건
켜고 끄기(일부 건너뜀)·잠금·저장 순서. 저장은 실제 파일 구현(tmp_path), 저장소·공시 목록은 대역.
자료는 모두 지어낸 것이다."""

from __future__ import annotations

import pytest

from rra.adapters.promo import FileDisclosureEvidence, FileDisclosureOk
from rra.application.ports.promo_disclosure import DisclosureStoreBroken
from rra.application.usecases.promo_disclosure import DisclosureDesk
from rra.domain.models.promo import PromoSettings
from rra.domain.rules import promo as R
from rra.domain.rules import promo_disclosure as D
from tests.fakes_promo_disclosure import (
    DAY,
    TODAY,
    FakeAlioItems,
    FakeRepo,
    alio_summary,
    catalog_row,
    own,
)


def docs():
    return [
        own(1, "지어낸 과제 하나"),  # 알리오 요약: 공개
        own(2, "지어낸 과제 둘"),  # 알리오 요약: 비공개
        own(3, "지어낸 과제 셋"),  # 공시 목록: 공개
        own(4, "지어낸 과제 넷"),  # 알리오 항목 둘 — 모호
        own(5, "지어낸 과제 다섯"),  # 알리오에 없음
        own(6, "지어낸 과제 여섯", status="공개"),  # 원문공개 칸이 있다 — 목록에 없다
        own(7, "지어낸 과제 일곱", status="비공개"),
        own(8, "지어낸 과제 여덟", visibility="internal"),
        alio_summary(1, "지어낸 과제 하나"),
        alio_summary(2, "지어낸 과제 둘", status="비공개"),
        alio_summary(4, "지어낸 과제 넷"),
        alio_summary(44, "지어낸 과제 넷"),
    ]


def desk(tmp_path, *, documents=None, catalog=None):
    folder = tmp_path / "promo"
    return DisclosureDesk(
        settings=PromoSettings(),
        admin_repository=FakeRepo(documents if documents is not None else docs()),
        disclosure_ok=FileDisclosureOk(folder),
        evidence=FileDisclosureEvidence(folder),
        alio_items=FakeAlioItems(
            catalog if catalog is not None else [catalog_row("F-3", "지어낸 과제 셋")]
        ),
        today=lambda: TODAY,
    )


# 공시 목록 줄(공시 연도 기준)로 맞는 요약문 — 관리자가 골라야 채워진다
PICK = ["alio:own-3"]


def ids(rows):
    return [r.doc.doc_id for r in rows]


async def test_listing_counts_and_alio_items(tmp_path):
    listing = await desk(tmp_path).listing()
    assert sorted(ids(listing.rows)) == [f"alio:own-{n}" for n in range(1, 6)]
    assert (listing.count, listing.on_count, listing.hidden_count) == (5, 0, 5)
    assert (listing.auto_on_count, listing.alio_closed_count) == (0, 0)
    assert (listing.alio_seen, listing.alio_items) == (5, 5)  # 요약 넷 + 목록 하나
    assert not listing.broken and not listing.evidence_broken and not listing.alio_failed
    assert all(r.state == D.RowState(False, None, False, None) for r in listing.rows)


async def test_preview_then_fill_then_again_is_the_same(tmp_path):
    d = desk(tmp_path)
    preview = await d.fill(apply=False)
    assert preview.applied is False
    assert D.fill_counts(preview.plan) == {
        "matched_open": 2,
        "matched_closed": 1,
        "ambiguous": 1,
        "unmatched": 1,
        "turned_on": 1,  # 연구기간 끝 연도로 맞은 것만
        "locked": 1,
        "turned_off": 0,
        "admin_conflict": 0,
        "kept_off": 0,
        "awaiting_pick": 1,  # 공시 목록 줄(공시 연도 기준)로 맞은 것 — 골라야 채운다
    }
    assert preview.plan.pending == ("alio:own-3",)
    assert D.by_published(preview.matches["alio:own-3"])
    assert not D.by_published(preview.matches["alio:own-1"])
    assert preview.matches["alio:own-4"].reason == "many_items"
    assert preview.listing.on_count == 0  # 미리보기는 저장하지 않는다
    assert d.ok.load() == {} and d.evidence.load() == {}
    assert not d.ok.path.exists() and not d.evidence.path.exists()

    # 고르지 않고 채우면 공시 연도 기준으로 맞은 것은 켜지지 않는다(기록도 남지 않는다)
    plain = await d.fill(apply=True)
    assert plain.plan.turn_on == ("alio:own-1",) and plain.plan.pending == ("alio:own-3",)
    assert "alio:own-3" not in d.ok.load() and "alio:own-3" not in d.evidence.load()
    assert (plain.listing.on_count, plain.listing.auto_on_count) == (1, 1)
    again = await d.fill(apply=True)
    assert not again.plan.changes and again.plan.pending == ("alio:own-3",)  # 멱등
    # 목록에 없는 번호·고를 수 없는 번호를 보내도 아무 일 없다
    odd = await d.fill(apply=True, doc_ids=["alio:own-5", "alio:own-6", "alio:none", ""])
    assert not odd.plan.changes

    done = await d.fill(apply=True, doc_ids=PICK)
    listing = done.listing
    assert (listing.count, listing.on_count, listing.hidden_count) == (5, 2, 3)
    assert (listing.auto_on_count, listing.alio_closed_count) == (2, 1)
    state = {r.doc.doc_id: r.state for r in listing.rows}
    assert state["alio:own-1"] == D.RowState(True, "alio", False, D.NOTE_ALIO_OPEN)
    assert state["alio:own-2"] == D.RowState(False, "alio", True, D.NOTE_ALIO_CLOSED)
    assert state["alio:own-3"].source == "alio" and state["alio:own-3"].on
    assert state["alio:own-4"] == state["alio:own-5"] == D.RowState(False, None, False, None)
    assert d.ok.load() == {"alio:own-1": DAY, "alio:own-3": DAY}  # 잠긴 것은 켬 목록에 없다
    evidence = d.evidence.load()
    assert evidence["alio:own-3"].alio.model_dump() == {
        "kind": "catalog",
        "id": "F-3",
        "number": "F-3",
        "year": 2024,
        "basis": "published",
    }
    assert evidence["alio:own-2"].status == "closed"
    ok, closed = d.gates()
    assert ok == {"alio:own-1", "alio:own-3"} and closed == {"alio:own-2"}
    assert R.ineligible(d.repository.docs["alio:own-1"], TODAY, ok, closed) is None
    assert R.ineligible(d.repository.docs["alio:own-2"], TODAY, ok, closed) == "closed_original"

    before = (d.ok.path.read_bytes(), d.evidence.path.read_bytes())
    again = await d.fill(apply=True, doc_ids=PICK)  # 멱등 — 파일도 그대로
    assert not again.plan.changes and again.plan.turn_on == ()
    assert (d.ok.path.read_bytes(), d.evidence.path.read_bytes()) == before
    assert again.listing.on_count == 2 and again.listing.alio_closed_count == 1


async def test_fill_keeps_what_the_admin_turned_on_or_off(tmp_path):
    d = desk(tmp_path)
    # 관리자가 먼저 손으로 켠다 — 하나는 알리오에서 공개, 하나는 비공개인 요약문
    assert (await d.set_one("alio:own-1", True)).state.source == "admin"
    assert (await d.set_one("alio:own-2", True)).state.source == "admin"
    done = await d.fill(apply=True, doc_ids=PICK)
    assert done.plan.admin_conflict == ("alio:own-2",)  # 끄지 않고 알린다
    state = {r.doc.doc_id: r.state for r in done.listing.rows}
    assert state["alio:own-1"] == D.RowState(True, "admin", False, D.NOTE_ADMIN_ON)
    assert state["alio:own-2"] == D.RowState(True, "admin", False, D.NOTE_ADMIN_ON)
    assert state["alio:own-3"].source == "alio"
    assert done.listing.auto_on_count == 1 and done.listing.on_count == 3
    # 알리오로 켜진 것을 관리자가 끄면 다시 채워도 켜지지 않는다
    row = await d.set_one("alio:own-3", False)
    assert row.state == D.RowState(False, "admin", False, D.NOTE_ADMIN_OFF_ALIO)
    again = await d.fill(apply=True, doc_ids=PICK)
    assert again.plan.kept_off == ("alio:own-3",) and not again.plan.changes
    assert "alio:own-3" not in d.ok.load()
    # 관리자가 켠 비공개 요약문을 끄면 다음 채우기가 잠근다
    await d.set_one("alio:own-2", False)
    last = await d.fill(apply=True, doc_ids=PICK)
    assert last.plan.new_locks == ("alio:own-2",)
    with pytest.raises(R.PromoInputError, match="알리오에서 원문 비공개로 확인된 요약문입니다"):
        await d.set_one("alio:own-2", True)
    assert "alio:own-2" not in d.ok.load()


async def test_set_one_rules(tmp_path):
    d = desk(tmp_path)
    for ref in ("alio:own-6", "alio:own-7", "alio:own-8", "alio:sum-1", "alio:none", "", None):
        with pytest.raises(R.PromoInputError, match="원문공개 여부를 알 수 없는"):
            await d.set_one(ref, True)
    row = await d.set_one("alio:own-5", True)
    assert row.state.on and row.since == DAY
    assert d.evidence.load()["alio:own-5"].model_dump(exclude_none=True) == {
        "source": "admin",
        "status": "open",
        "at": DAY,
    }
    row = await d.set_one("alio:own-5", False)
    # 손으로 켰다 끈 것은 '관리자가 끔'으로 남는다 — 다음 채우기가 켜지 않는다
    assert row.state == D.RowState(False, "admin", False, D.NOTE_ADMIN_OFF)
    assert d.evidence.load()["alio:own-5"].model_dump(exclude_none=True) == {
        "source": "admin",
        "status": "closed",
        "at": DAY,
    }
    # 켜진 적 없는 것을 끄면 기록이 남지 않는다
    row = await d.set_one("alio:own-4", False)
    assert row.state == D.RowState(False, None, False, None)
    assert "alio:own-4" not in d.evidence.load()


async def test_fill_does_not_turn_on_what_was_switched_on_then_off_by_hand(tmp_path):
    d = desk(tmp_path)
    await d.set_one("alio:own-1", True)  # 알리오에서는 공개인 요약문을 손으로 켰다가
    await d.set_one("alio:own-1", False)  # 손으로 껐다
    done = await d.fill(apply=True, doc_ids=PICK)
    assert done.plan.kept_off == ("alio:own-1",) and "alio:own-1" not in done.plan.turn_on
    assert "alio:own-1" not in d.ok.load()
    state = {r.doc.doc_id: r.state for r in done.listing.rows}
    assert state["alio:own-1"] == D.RowState(False, "admin", False, D.NOTE_ADMIN_OFF)
    assert state["alio:own-3"].on  # 다른 요약문은 그대로 채워진다
    # 관리자가 다시 손으로 켜면 켜진다
    assert (await d.set_one("alio:own-1", True)).state.on


async def test_fill_turns_off_a_locked_summary_left_on_by_the_previous_version(tmp_path):
    """되돌린 옛 코드는 잠금을 모른다 — 거기서 관리자가 잠긴 요약문을 손으로 켜면 켬 목록에 남는다.
    새 코드에서는 잠금이 이기고(목록·고르기 규칙), 다음 채우기가 켬 목록에서도 뺀다."""
    d = desk(tmp_path)
    await d.fill(apply=True, doc_ids=PICK)
    assert "alio:own-2" not in d.ok.load()
    d.ok.set("alio:own-2", True, DAY)  # 옛 코드가 한 일 — 켬 목록만 고친다
    ok, closed = d.gates()
    assert R.ineligible(d.repository.docs["alio:own-2"], TODAY, ok, closed) == "closed_original"
    preview = await d.fill(apply=False)
    assert preview.plan.turn_off == ("alio:own-2",) and "alio:own-2" in d.ok.load()
    done = await d.fill(apply=True, doc_ids=PICK)
    assert done.plan.turn_off == ("alio:own-2",) and "alio:own-2" not in d.ok.load()
    assert not (await d.fill(apply=True, doc_ids=PICK)).plan.changes


async def test_set_many_skips_only_what_cannot_be_switched(tmp_path):
    d = desk(tmp_path)
    await d.fill(apply=True, doc_ids=PICK)  # own-1·3 켬(알리오), own-2 잠금
    result = await d.set_many(
        [
            "alio:own-1",  # 이미 켜짐
            "alio:own-2",  # 잠김
            "alio:own-4",
            "alio:own-5",
            "alio:own-5",  # 같은 번호 두 번
            "alio:own-6",  # 원문공개 칸이 있다
            "alio:none",
            " ",
        ],
        True,
    )
    assert ids(result.changed) == ["alio:own-4", "alio:own-5"]
    assert result.same == 1
    assert result.skipped == {"locked": 1, "not_unknown": 1, "missing": 1}
    assert (result.listing.on_count, result.listing.hidden_count) == (4, 1)
    assert result.listing.auto_on_count == 2  # 알리오로 켠 것의 출처는 그대로
    off = await d.set_many([f"alio:own-{n}" for n in range(1, 6)], False)
    assert sorted(ids(off.changed)) == ["alio:own-1", "alio:own-3", "alio:own-4", "alio:own-5"]
    assert off.same == 1 and off.skipped == {"locked": 0, "not_unknown": 0, "missing": 0}
    assert off.listing.on_count == 0 and off.listing.alio_closed_count == 1
    assert d.ok.load() == {}
    state = {r.doc.doc_id: r.state for r in off.listing.rows}
    assert state["alio:own-1"].note == D.NOTE_ADMIN_OFF_ALIO  # 알리오로 켠 것을 손으로 끔
    assert state["alio:own-4"].note == D.NOTE_ADMIN_OFF  # 손으로 켠 것을 손으로 끔
    assert state["alio:own-2"].locked  # 잠금은 그대로
    again = await d.fill(apply=True, doc_ids=PICK)
    assert not again.plan.changes and set(again.plan.kept_off) == {"alio:own-1", "alio:own-3"}


async def test_no_alio_data_fills_nothing(tmp_path):
    only_own = [d for d in docs() if d.raw.get("origin") == "own_docs"]
    d = desk(tmp_path, documents=only_own, catalog=[])
    listing = await d.listing()
    assert (listing.count, listing.alio_seen, listing.alio_items) == (5, 0, 0)
    done = await d.fill(apply=True, doc_ids=PICK)
    assert not done.plan.changes and len(done.plan.unmatched) == 5
    assert (done.listing.on_count, done.listing.hidden_count) == (0, 5)
    assert not d.ok.path.exists() and not d.evidence.path.exists()  # 아무것도 쓰지 않는다
    assert D.alio_notice(listing.alio_seen, listing.alio_items) == D.NO_ALIO


async def test_broken_evidence_refuses_the_write_before_touching_the_ok_list(tmp_path):
    d = desk(tmp_path)
    await d.fill(apply=True, doc_ids=PICK)
    before = d.ok.path.read_bytes()
    d.evidence.path.write_text("{", "utf-8")
    with pytest.raises(DisclosureStoreBroken):
        await d.set_one("alio:own-5", True)
    assert d.ok.path.read_bytes() == before  # 켬 목록은 그대로
    assert d.evidence.broken and not d.evidence.path.exists()
    # 근거 기록이 사라지면: 알리오로 켠 것은 '관리자가 켬'으로 읽히고(켜진 채), 잠금은 풀려
    # '알 수 없음'(기본 제외)으로 돌아간다 — 다시 채우면 잠긴다
    listing = await d.listing()
    state = {r.doc.doc_id: r.state for r in listing.rows}
    assert state["alio:own-1"].source == "admin" and state["alio:own-1"].on
    assert state["alio:own-2"] == D.RowState(False, None, False, None)
    assert listing.evidence_broken and listing.hidden_count == 3
    again = await d.fill(apply=True, doc_ids=PICK)
    assert again.plan.new_locks == ("alio:own-2",) and again.plan.turn_on == ()
    assert (await d.listing()).evidence_broken is False


async def test_broken_ok_list_refuses_bulk_and_fill(tmp_path):
    d = desk(tmp_path)
    d.ok.folder.mkdir(parents=True)
    d.ok.path.write_text("[]", "utf-8")
    with pytest.raises(DisclosureStoreBroken):
        await d.fill(apply=True, doc_ids=PICK)
    assert d.evidence.load() == {}  # 근거 기록도 쓰지 않았다
    assert (await d.listing()).broken


# ── 운영 모드 조립 (compose_ext/promo.build) — 실제 파일 저장 + 실제 공시 목록 어댑터 ─────────
async def test_operating_mode_build_reads_the_catalog_file_and_fills(tmp_path):
    """가짜 모드가 아닌 조립: 켬 목록·근거 기록은 `<데이터 폴더>/promo`, 공시 목록은
    `<데이터 폴더>/catalog` 의 CSV(샌드박스 파서). CSV 를 넣으면 재시작 없이 다음 요청에 읽힌다."""
    from pathlib import Path
    from types import SimpleNamespace

    from rra.compose_ext import promo as compose_promo
    from rra.config_loader import feature_config, feature_data_dir
    from rra.settings import Settings

    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        runs_dir=tmp_path / "runs",
        config_dir=Path(__file__).parents[2] / "config",
    )
    names = ("하나", "둘", "셋", "넷", "다섯")
    repo = FakeRepo([own(n, f"지어낸 과제 {name}") for n, name in enumerate(names, 1)])
    parts = SimpleNamespace(
        settings=settings,
        fake=False,
        repo=repo,
        repository=lambda principal: repo,
        projects=object(),
        runs=object(),
        forms={},
        prompts=SimpleNamespace(named=lambda name: ""),
        ask=lambda stage, fake_llm=None: object(),
        clock=lambda: "2026-12-22T00:00:00+00:00",
        today=lambda: TODAY,
        feature_config=lambda name, model: feature_config(settings, name, model),
        data_dir=lambda name: feature_data_dir(settings, name),
    )
    desk = compose_promo.build(parts).disclosure
    assert isinstance(desk.ok, FileDisclosureOk) and isinstance(
        desk.evidence, FileDisclosureEvidence
    )
    assert desk.ok.path == tmp_path / "data" / "promo" / "disclosure_ok.json"
    assert desk.evidence.path == tmp_path / "data" / "promo" / "disclosure_evidence.json"
    assert desk.alio_items.catalog_dir == tmp_path / "data" / "catalog"

    listing = await desk.listing()  # 알리오 자료 0건 — 운영의 지금 상태
    assert (listing.count, listing.alio_seen, listing.alio_items) == (5, 0, 0)
    assert not (await desk.fill(apply=True)).plan.changes

    catalog = tmp_path / "data" / "catalog"
    catalog.mkdir(parents=True)
    (catalog / "made-up.csv").write_bytes(
        (
            "기관코드,기관명,공시번호,제목,공시일,원문공개여부\n"
            "C0268,한국철도공사,F-1,지어낸 과제 하나,2024-03-05,공개\n"
            "C0268,한국철도공사,F-2,지어낸 과제  둘.,2024-04-01,비공개\n"
            "C0268,한국철도공사,F-3,지어낸 과제 셋,2026-01-10,공개\n"  # 공시가 두 해 뒤
            "C0268,한국철도공사,F-4,지어낸 과제 넷,2025-01-10,공개\n"  # 12월 종료 → 다음 해 공시
            "C0268,한국철도공사,F-5,지어낸 과제 다섯,2024-02-01,공개\n"  # 같은 번호의 두 줄이
            "C0268,한국철도공사,F-5,지어낸 과제 다섯,2024-02-01,비공개\n"  # 엇갈린다
            "C0269,한국철도기술연구원,F-9,지어낸 과제 하나,2024-01-02,비공개\n"  # 다른 기관
        ).encode("cp949")
    )
    # 공시 목록 줄은 모두 공시 연도 기준이다 — 고르지 않으면 아무것도 채우지 않는다
    plain = await desk.fill(apply=True)
    assert not plain.plan.changes
    assert plain.plan.pending == ("alio:own-1", "alio:own-2", "alio:own-4")
    assert not desk.ok.path.exists()
    done = await desk.fill(apply=True, doc_ids=list(plain.plan.pending))
    assert done.plan.turn_on == ("alio:own-1", "alio:own-4") and done.plan.pending == ()
    assert done.plan.new_locks == ("alio:own-2",)
    assert done.plan.unmatched == ("alio:own-3",)
    assert done.plan.ambiguous == ("alio:own-5",)  # 같은 번호의 줄이 엇갈림 — 켜지 않는다
    assert done.matches["alio:own-5"].reason == "conflict"
    assert (done.listing.count, done.listing.on_count, done.listing.hidden_count) == (5, 2, 3)
    assert (done.listing.auto_on_count, done.listing.alio_closed_count) == (2, 1)
    assert (done.listing.alio_seen, done.listing.alio_items) == (6, 5)  # 엇갈린 것은 쓸 수 없다
    assert desk.evidence.load()["alio:own-4"].alio.year == 2025  # 맞춘 근거: 공시 연도
    assert desk.evidence.load()["alio:own-1"].alio.model_dump() == {
        "kind": "catalog",
        "id": "F-1",
        "number": "F-1",
        "year": 2024,
        "basis": "published",
    }
