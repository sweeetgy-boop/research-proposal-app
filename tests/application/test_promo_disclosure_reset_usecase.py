"""처음 상태로 되돌리기 흐름 (ADR 0112) — 어느 상태에서든 처음 상태로, 두 저장 파일의 꼴 불변(직전
운영 버전 c074728 의 파서로 읽음), 되돌린 기록(새 파일), 채우기는 되돌린 적 있는 것을 고른 것만,
500건 상한·대상 아닌 번호·깨진 파일·쓰는 순서. 저장은 실제 파일 구현(tmp_path), 저장소·공시 목록은
대역. 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import json
import stat

import pytest

from rra.adapters.promo import FileDisclosureEvidence, FileDisclosureOk, FileDisclosureReset
from rra.application.ports.promo_disclosure import DisclosureStoreBroken
from rra.application.usecases.promo_disclosure import RESET_SKIP_REASONS, DisclosureDesk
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
from tests.promo_disclosure_c074728 import old_evidence_parse, old_locked, old_ok_parse

INITIAL = D.RowState(False, None, False, None)
RESET = D.RowState(False, None, False, D.NOTE_RESET.format(day=DAY), DAY)


def docs():
    return [
        own(1, "지어낸 과제 하나"),  # 알리오 요약: 공개(연구기간 끝 연도)
        own(2, "지어낸 과제 둘"),  # 알리오 요약: 비공개 → 잠김
        own(3, "지어낸 과제 셋"),  # 공시 목록: 공개(공시 연도 기준 — 골라야 채움)
        own(4, "지어낸 과제 넷"),  # 알리오에 없음 — 손으로 켠다
        own(5, "지어낸 과제 다섯"),  # 알리오에 없음 — 손으로 켰다 끈다
        own(6, "지어낸 과제 여섯"),  # 손대지 않는다(처음 상태)
        own(7, "지어낸 과제 일곱", status="공개"),  # 원문공개 칸이 있다 — 대상이 아니다
        alio_summary(1, "지어낸 과제 하나"),
        alio_summary(2, "지어낸 과제 둘", status="비공개"),
    ]


def desk(tmp_path, *, documents=None, marks=True):
    folder = tmp_path / "promo"
    return DisclosureDesk(
        settings=PromoSettings(),
        admin_repository=FakeRepo(documents if documents is not None else docs()),
        disclosure_ok=FileDisclosureOk(folder),
        evidence=FileDisclosureEvidence(folder),
        alio_items=FakeAlioItems([catalog_row("F-3", "지어낸 과제 셋")]),
        today=lambda: TODAY,
        reset_marks=FileDisclosureReset(folder) if marks else None,
    )


async def every_state(d):
    """다섯 상태를 만든다 — 알리오로 켬(1)·잠김(2)·알리오로 켬(3, 골라서)·관리자가 켬(4)·관리자가
    끔(5). 6 은 처음 상태."""
    await d.fill(apply=True, doc_ids=["alio:own-3"])
    await d.set_one("alio:own-4", True)
    await d.set_one("alio:own-5", True)
    await d.set_one("alio:own-5", False)
    return {r.doc.doc_id: r.state for r in (await d.listing()).rows}


async def states(d):
    return {r.doc.doc_id: r.state for r in (await d.listing()).rows}


ALL = [f"alio:own-{n}" for n in range(1, 7)]


async def test_reset_from_every_state_and_the_two_files_keep_their_shape(tmp_path):
    d = desk(tmp_path)
    before = await every_state(d)
    assert [before[k].note for k in ALL] == [
        D.NOTE_ALIO_OPEN,
        D.NOTE_ALIO_CLOSED,
        D.NOTE_ALIO_OPEN,
        D.NOTE_ADMIN_ON,
        D.NOTE_ADMIN_OFF,
        None,
    ]
    result = await d.reset_many([*ALL, "alio:own-7", "alio:none", "alio:own-1", " "])
    assert sorted(r.doc.doc_id for r in result.changed) == ALL[:5]
    assert result.same == 1  # 손대지 않은 것은 이미 처음 상태
    assert result.skipped == {"not_unknown": 1, "missing": 1}
    assert tuple(result.skipped) == RESET_SKIP_REASONS
    after = await states(d)
    assert [after[k] for k in ALL] == [RESET] * 5 + [INITIAL]  # 손대지 않은 것에는 표시가 없다
    listing = result.listing
    assert (listing.count, listing.on_count, listing.hidden_count) == (6, 0, 6)
    assert (listing.auto_on_count, listing.alio_closed_count, listing.reset_count) == (0, 0, 5)
    # 종료 단계 고르기 규칙에 넘기는 두 목록 — 켜진 것도 잠긴 것도 없다(기본 제외)
    assert d.gates() == (frozenset(), frozenset())
    for doc in docs()[:6]:
        assert R.ineligible(doc, TODAY, *d.gates()) == "unknown_disclosure"

    # 두 파일의 꼴은 그대로 — 직전 운영 버전의 파서가 읽고, 되돌린 요약문은 거기에 없다
    ok_text, ev_text = d.ok.path.read_text("utf-8"), d.evidence.path.read_text("utf-8")
    assert old_ok_parse(ok_text) == {} and old_evidence_parse(ev_text) == {}
    assert json.loads(ok_text) == {"version": 1, "items": {}}
    assert json.loads(ev_text) == {"version": 1, "items": {}}
    # 되돌린 기록은 새 파일에 번호와 날짜만
    marks = json.loads(d.reset_marks.path.read_text("utf-8"))
    assert marks == {"version": 1, "items": dict.fromkeys(ALL[:5], DAY)}
    folder = d.ok.folder
    assert sorted(p.name for p in folder.iterdir() if not p.name.startswith(".")) == [
        "disclosure_evidence.json",
        "disclosure_ok.json",
        "disclosure_reset.json",
    ]
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert stat.S_IMODE(d.reset_marks.path.stat().st_mode) == 0o600


async def test_part_reset_leaves_the_rest_readable_by_the_previous_parser(tmp_path):
    d = desk(tmp_path)
    await every_state(d)
    await d.reset_many(["alio:own-2", "alio:own-5"])  # 잠긴 것·관리자가 끈 것
    ok = old_ok_parse(d.ok.path.read_text("utf-8"))
    evidence = old_evidence_parse(d.evidence.path.read_text("utf-8"))
    assert ok == dict.fromkeys(["alio:own-1", "alio:own-3", "alio:own-4"], DAY)
    assert sorted(evidence) == ["alio:own-1", "alio:own-3", "alio:own-4"]
    assert old_locked(evidence) == frozenset()  # 옛 코드에서도 잠금이 풀렸고, 켜지지는 않았다
    assert "alio:own-2" not in ok and "alio:own-5" not in ok
    after = await states(d)
    assert after["alio:own-2"] == RESET and after["alio:own-5"] == RESET
    assert after["alio:own-1"].note == D.NOTE_ALIO_OPEN  # 고르지 않은 것은 그대로


async def test_reset_is_idempotent_and_keeps_the_first_day(tmp_path):
    d = desk(tmp_path)
    await every_state(d)
    await d.reset_many(["alio:own-2"])
    files = [p.read_bytes() for p in (d.ok.path, d.evidence.path, d.reset_marks.path)]
    d.today = lambda: TODAY.replace(day=TODAY.day + 1)
    again = await d.reset_many(["alio:own-2"])
    assert (len(again.changed), again.same) == (0, 1)
    assert [p.read_bytes() for p in (d.ok.path, d.evidence.path, d.reset_marks.path)] == files
    assert (await states(d))["alio:own-2"] == RESET


async def test_fill_refills_reset_rows_only_when_picked(tmp_path):
    d = desk(tmp_path)
    await every_state(d)
    await d.reset_many(["alio:own-1", "alio:own-2"])  # 알리오로 켬 · 잠김(둘 다 연구기간 끝 연도)
    preview = await d.fill(apply=False)
    assert preview.plan.reset_pending == ("alio:own-1", "alio:own-2")
    assert set(preview.plan.pending) == {"alio:own-1", "alio:own-2"}
    plain = await d.fill(apply=True)  # 고르지 않으면 다시 켜지도 잠기지도 않는다
    assert not plain.plan.changes
    after = await states(d)
    assert after["alio:own-1"] == RESET and after["alio:own-2"] == RESET
    assert d.reset_marks.load() == {"alio:own-1": DAY, "alio:own-2": DAY}
    # 골라 보내면 다시 잠긴다 — 그 되돌린 기록은 지운다
    picked = await d.fill(apply=True, doc_ids=["alio:own-2"])
    assert picked.plan.new_locks == ("alio:own-2",) and picked.plan.reset_done == ("alio:own-2",)
    after = await states(d)
    assert after["alio:own-2"].locked and after["alio:own-2"].reset_at is None
    assert after["alio:own-1"] == RESET
    assert d.reset_marks.load() == {"alio:own-1": DAY}
    assert d.gates()[1] == frozenset({"alio:own-2"})
    # 공개 쪽도 골라야 켜진다 · 다시 불러도 같다
    await d.fill(apply=True, doc_ids=["alio:own-1"])
    assert (await states(d))["alio:own-1"].note == D.NOTE_ALIO_OPEN
    assert d.reset_marks.load() == {}
    assert not (await d.fill(apply=True)).plan.changes


async def test_switching_on_by_hand_after_reset_wins_and_drops_the_mark(tmp_path):
    d = desk(tmp_path)
    await every_state(d)
    await d.reset_many(["alio:own-1", "alio:own-2", "alio:own-3"])
    # 잠겼던 것을 손으로 켤 수 있다(잠금이 사라졌다) — 관리자가 켬, 채우기는 끄지 않는다
    row = await d.set_one("alio:own-2", True)
    assert (row.state.on, row.state.source, row.state.reset_at) == (True, "admin", None)
    on = await d.set_many(["alio:own-1"], True)
    assert len(on.changed) == 1
    assert d.reset_marks.load() == {"alio:own-3": DAY}  # 손대지 않은 것의 기록만 남는다
    fill = await d.fill(apply=True)
    assert not fill.plan.changes and fill.plan.admin_conflict == ("alio:own-2",)
    after = await states(d)
    assert after["alio:own-1"].note == D.NOTE_ADMIN_ON
    assert after["alio:own-2"].note == D.NOTE_ADMIN_ON and after["alio:own-3"] == RESET


@pytest.mark.parametrize("how", ["one", "many"])
async def test_switching_off_by_hand_after_reset_changes_nothing(tmp_path, how):
    """되돌린 줄(잠겼던 것·알리오로 켰던 것)을 손으로 끈다(한 건·여러 건) — 이미 꺼져 있어 바뀌는
    것이 없다: 근거 기록도 되돌린 기록도 그대로이고, 고르지 않은 채우기는 다시 잠그지도 켜지도
    않는다. 여전히 '되돌린 적 있음'."""
    d = desk(tmp_path)
    await every_state(d)
    await d.reset_many(["alio:own-1", "alio:own-2"])  # 알리오로 켰던 것 · 잠겼던 것
    evidence, marks = d.evidence.path.read_bytes(), d.reset_marks.path.read_bytes()
    if how == "one":
        for ref in ("alio:own-1", "alio:own-2"):
            row = await d.set_one(ref, False)
            assert row.state == RESET
    else:
        # [보이는 것 모두 고르기] → [끄기] — 되돌린 줄도 함께 들어간다
        off = await d.set_many(ALL, False)
        # 되돌린 둘·이미 끈 하나·손대지 않은 하나는 '이미 그 상태', 켜져 있던 둘만 꺼진다
        assert off.same == 4 and sorted(r.doc.doc_id for r in off.changed) == [
            "alio:own-3",
            "alio:own-4",
        ]
        assert off.skipped == {"locked": 0, "not_unknown": 0, "missing": 0}
    after = await states(d)
    assert after["alio:own-1"] == RESET and after["alio:own-2"] == RESET
    assert d.reset_marks.path.read_bytes() == marks
    assert d.reset_marks.load() == {"alio:own-1": DAY, "alio:own-2": DAY}
    if how == "one":
        assert d.evidence.path.read_bytes() == evidence  # '관리자가 끔' 기록을 쓰지 않았다
    assert "alio:own-1" not in d.evidence.load() and "alio:own-2" not in d.evidence.load()
    # 고르지 않은 채우기 — 다시 잠기지도 켜지지도 않는다
    fill = await d.fill(apply=True)
    assert fill.plan.new_locks == () and fill.plan.turn_on == ()
    assert set(fill.plan.reset_pending) == {"alio:own-1", "alio:own-2"}
    after = await states(d)
    assert after["alio:own-1"] == RESET and after["alio:own-2"] == RESET
    assert d.gates()[1] == frozenset()  # 잠긴 것이 없다
    # 골라 보내면 그때 잠긴다
    picked = await d.fill(apply=True, doc_ids=["alio:own-2"])
    assert picked.plan.new_locks == ("alio:own-2",)


async def test_a_locked_row_cannot_be_switched_on_until_it_is_reset(tmp_path):
    d = desk(tmp_path)
    await every_state(d)
    with pytest.raises(R.PromoInputError):
        await d.set_one("alio:own-2", True)
    await d.reset_many(["alio:own-2"])
    assert (await d.set_one("alio:own-2", True)).state.on is True


async def test_bulk_cap_is_500(tmp_path):
    many = [own(n, f"지어낸 과제 {n}") for n in range(1, 503)]
    d = desk(tmp_path, documents=many)
    ids = [doc.doc_id for doc in many]
    d.ok.set_many(dict.fromkeys(ids, True), DAY)
    result = await d.reset_many(ids)
    assert len(result.changed) == D.MAX_BULK == 500
    assert sorted(d.ok.load()) == sorted(ids[500:])  # 상한을 넘은 둘은 손대지 않았다
    assert len(d.reset_marks.load()) == 500


async def test_ids_outside_the_list_are_skipped_and_nothing_is_written(tmp_path):
    d = desk(tmp_path)
    result = await d.reset_many(["alio:own-7", "alio:none", "alio:sum-1", "", None])
    assert (len(result.changed), result.same) == (0, 0)
    assert result.skipped == {"not_unknown": 2, "missing": 1}  # 알리오 요약 문서도 대상이 아니다
    assert not d.ok.path.exists() and not d.evidence.path.exists()
    assert not d.reset_marks.path.exists()


@pytest.mark.parametrize("which", ["ok", "evidence", "reset_marks"])
async def test_a_broken_store_refuses_the_reset_and_writes_nothing(tmp_path, which):
    d = desk(tmp_path)
    await every_state(d)
    await d.reset_many(["alio:own-4"])
    stores = {"ok": d.ok, "evidence": d.evidence, "reset_marks": d.reset_marks}
    stores[which].path.write_text("{", "utf-8")
    others = {k: s.path.read_bytes() for k, s in stores.items() if k != which}
    with pytest.raises(DisclosureStoreBroken):
        await d.reset_many(["alio:own-1", "alio:own-2"])
    assert stores[which].broken and not stores[which].path.exists()
    assert {k: stores[k].path.read_bytes() for k in others} == others
    # 채우기·손으로 켜기도 깨진 되돌린 기록 앞에서는 같은 거절(이번 쓰기는 하지 않는다)
    stores[which].path.write_text("{", "utf-8")
    with pytest.raises(DisclosureStoreBroken):
        await d.fill(apply=True)
    stores[which].path.write_text("{", "utf-8")
    with pytest.raises(DisclosureStoreBroken):
        await d.set_one("alio:own-6", True)
    assert {k: stores[k].path.read_bytes() for k in others} == others


def lost_docs():
    return [
        own(1, "지어낸 과제 하나"),  # 알리오 공개 → 알리오로 켬 → 되돌림
        own(2, "지어낸 과제 둘"),  # 알리오 비공개 → 잠김 → 되돌림
        own(3, "지어낸 과제 셋"),  # 알리오 공개 → 알리오로 켬(그대로)
        alio_summary(1, "지어낸 과제 하나"),
        alio_summary(2, "지어낸 과제 둘", status="비공개"),
        alio_summary(3, "지어낸 과제 셋"),
    ]


async def test_while_the_reset_file_is_lost_fill_needs_a_pick_for_every_initial_row(tmp_path):
    """되돌린 기록 파일이 깨지면 어느 요약문을 되돌렸는지 모른다 — 그동안의 채우기는 처음 상태인
    요약문을 모두 골라야 채운다(고르지 않은 채우기가 되돌렸던 '알리오로 켬'을 다시 켜거나 '잠김'을
    다시 잠그지 않는다). API 를 다시 띄워도(새 저장소 객체) 그 상태가 이어지고, 되돌리기를 한 번
    하면 새 파일이 생겨 풀린다."""
    d = desk(tmp_path, documents=lost_docs())
    d.alio_items = FakeAlioItems([])
    await d.fill(apply=True)
    await d.reset_many(["alio:own-1", "alio:own-2"])
    # 되돌린 적 없는 처음 상태의 요약문도 하나 더 — 평소라면 한 번에 채워지는 줄
    d.repository.docs["alio:own-4"] = own(4, "지어낸 과제 넷")
    d.repository.docs["alio:sum-4"] = alio_summary(4, "지어낸 과제 넷")
    d.reset_marks.path.write_text("[]", "utf-8")
    listing = await d.listing()  # 읽기가 깨진 파일을 옮긴다
    assert listing.reset_broken and not listing.broken and not listing.evidence_broken
    state = {r.doc.doc_id: r.state for r in listing.rows}
    assert state["alio:own-2"] == INITIAL and state["alio:own-1"] == INITIAL  # 표시를 잃었다
    assert listing.reset_count == 0 and d.gates() == (frozenset({"alio:own-3"}), frozenset())
    moved = [p.name for p in d.ok.folder.iterdir() if ".broken-" in p.name]
    assert len(moved) == 1 and moved[0].startswith("disclosure_reset.json.broken-")

    # API 재시작 — 새 저장소 객체도 '읽지 못하는 상태'로 시작한다
    again = desk(tmp_path, documents=list(d.repository.docs.values()))
    again.alio_items = FakeAlioItems([])
    assert again.reset_marks.broken is True
    assert (await again.listing()).reset_broken is True
    preview = await again.fill(apply=False)
    assert preview.plan.reset_lost is True
    assert set(preview.plan.pending) == {"alio:own-1", "alio:own-2", "alio:own-4"}
    plain = await again.fill(apply=True)  # 고르지 않은 채우기 — 0건
    assert not plain.plan.changes
    assert plain.plan.turn_on == () and plain.plan.new_locks == ()
    assert again.gates() == (frozenset({"alio:own-3"}), frozenset())
    # 골라 채우면 된다 — 그래도 기록 파일을 새로 만들지 않는다(안내가 조용히 사라지지 않게)
    picked = await again.fill(apply=True, doc_ids=["alio:own-2"])
    assert picked.plan.new_locks == ("alio:own-2",)
    assert not again.reset_marks.path.exists() and again.reset_marks.broken is True
    assert (await again.set_one("alio:own-4", True)).state.on is True  # 손으로 켜도 같다
    assert not again.reset_marks.path.exists()
    assert desk(tmp_path, documents=[]).reset_marks.broken is True  # 또 재시작해도
    assert (await again.listing()).reset_broken is True

    # 되돌리기를 한 번 하면 새 파일이 생기고 풀린다 — 그 뒤로는 새로 되돌린 것만 골라야 채운다
    await again.reset_many(["alio:own-3"])
    assert again.reset_marks.load() == {"alio:own-3": DAY} and again.reset_marks.broken is False
    fresh = desk(tmp_path, documents=list(again.repository.docs.values()))
    fresh.alio_items = FakeAlioItems([])
    assert fresh.reset_marks.broken is False and not (await fresh.listing()).reset_broken
    after = await fresh.fill(apply=False)
    assert after.plan.reset_lost is False
    assert after.plan.turn_on == ("alio:own-1",)  # 전에 되돌렸던 것의 보호는 돌아오지 않는다
    assert after.plan.reset_pending == ("alio:own-3",)


class _Boom(RuntimeError):
    pass


async def test_marks_are_written_first_so_a_stop_midway_never_opens_anything(tmp_path):
    d = desk(tmp_path)
    await every_state(d)

    def boom(*_a, **_k):
        raise _Boom

    # ① 켬 목록을 쓰다 멈춤 — 되돌린 기록만 써졌다. 줄은 처음 상태가 아니므로 그 기록을 세지 않는다
    real_ok = d.ok.set_many
    d.ok.set_many = boom
    with pytest.raises(_Boom):
        await d.reset_many(["alio:own-1", "alio:own-2"])
    d.ok.set_many = real_ok
    assert d.reset_marks.load() == {"alio:own-1": DAY, "alio:own-2": DAY}
    after = await states(d)
    assert after["alio:own-1"].note == D.NOTE_ALIO_OPEN and after["alio:own-1"].reset_at is None
    assert after["alio:own-2"].locked and after["alio:own-2"].reset_at is None
    assert not (await d.fill(apply=True)).plan.changes  # 채우기도 종전과 같다
    # ② 근거 기록을 쓰다 멈춤 — 켬 목록에서만 지워졌다: 꺼졌고(켜진 것이 없다) 잠금은 그대로
    real_put = d.evidence.put
    d.evidence.put = boom
    with pytest.raises(_Boom):
        await d.reset_many(["alio:own-1", "alio:own-2"])
    d.evidence.put = real_put
    after = await states(d)
    assert after["alio:own-1"] == D.RowState(False, "admin", False, D.NOTE_ADMIN_OFF_ALIO)
    assert after["alio:own-2"].locked
    assert d.gates()[0] == frozenset({"alio:own-3", "alio:own-4"})
    # ③ 다시 누르면 끝까지 간다
    done = await d.reset_many(["alio:own-1", "alio:own-2"])
    assert len(done.changed) == 2
    after = await states(d)
    assert after["alio:own-1"] == RESET and after["alio:own-2"] == RESET


async def test_previous_version_fill_relocks_and_the_new_code_reads_it_as_locked(tmp_path):
    """c074728 로 되돌린 동안: 옛 코드는 되돌린 기록을 읽지 않는다 — 옛 채우기는 되돌린 요약문을
    한 번에 다시 잠근다(보호가 약해질 뿐 자료는 그대로). 새 코드로 돌아오면 그 줄은 잠김으로
    읽히고(남은 기록은 세지 않는다) 다시 되돌릴 수 있다."""
    d = desk(tmp_path)
    await every_state(d)
    await d.reset_many(["alio:own-2"])
    old = desk(tmp_path, marks=False)  # 되돌린 기록을 모르는 코드
    relocked = await old.fill(apply=True)
    assert relocked.plan.new_locks == ("alio:own-2",)
    assert old_locked(old_evidence_parse(d.evidence.path.read_text("utf-8"))) == {"alio:own-2"}
    state = (await states(d))["alio:own-2"]
    assert state.locked and state.reset_at is None
    assert d.reset_marks.load() == {"alio:own-2": DAY}  # 기록은 남았지만 세지 않는다
    again = await d.reset_many(["alio:own-2"])
    assert len(again.changed) == 1 and (await states(d))["alio:own-2"] == RESET


async def test_desk_without_the_marks_store_still_resets(tmp_path):
    d = desk(tmp_path, marks=False)
    await every_state(d)
    result = await d.reset_many(["alio:own-2", "alio:own-4"])
    assert len(result.changed) == 2
    after = await states(d)
    assert after["alio:own-2"] == INITIAL and after["alio:own-4"] == INITIAL
    assert not (d.ok.folder / "disclosure_reset.json").exists()
