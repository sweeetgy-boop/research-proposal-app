"""처음 상태로 되돌리기 REST (ADR 0112) — 가짜 모드 앱(build_api), 외부 호출 없음.

관리자만(사번·공용 403), 한 건·여러 건·섞인 건, 잠긴 것을 되돌린 뒤 ① 종료 단계 목록에 여전히 없음
② 손으로 켤 수 있음 ③ 고르지 않은 채우기로는 다시 잠기지 않음 ④ 골라 보내면 다시 잠김, 요약 수치,
깨진 저장 파일 409, 화면에 나가는 값에 문서 번호 없음. 여러 줄이 필요한 시험은 관리자 목록의 저장소·
공시 목록을 대역으로 바꾼다. 자료는 모두 지어낸 것이다.
"""

from __future__ import annotations

import pytest

from rra.adapters.fake.promo import FAKE_SUMMARIES
from rra.adapters.promo import FileDisclosureReset
from rra.domain.rules import guest_cap
from rra.domain.rules import promo_disclosure as D
from rra.domain.rules.doc_refs import DOC_ID
from tests.entrypoints.test_projects_api import (
    AUTH,
    TODAY,
    client_for,
    guest,
    make_settings,
    staff,
)
from tests.entrypoints.test_promo_disclosure_api import FILL, PICKED, UNKNOWN, URL, many, shown
from tests.fakes_promo_disclosure import FakeAlioItems, FakeRepo, alio_summary

RESET = f"{URL}/reset"
DAY = TODAY.isoformat()
RESET_NOTE = D.NOTE_RESET.format(day=DAY)
ONE = "1건을 처음 상태(기본 제외)로 되돌렸습니다. 알리오 자료로 채울 때는 다시 골라야 채워집니다."


@pytest.fixture
async def app(tmp_path):
    from rra.composition import build_api

    return build_api(make_settings(tmp_path), sse_poll_sec=0.01, today=lambda: TODAY)


def desk_of(app):
    return app.state.api_context.services["promo"].disclosure


def counts(body):
    keys = ("count", "on_count", "hidden_count", "auto_on_count", "alio_closed_count")
    return tuple(body[k] for k in (*keys, "reset_count"))


def by_title(body):
    return {r["title"]: r for r in body["rows"]}


async def test_admin_only_and_not_an_ai_call(app):
    body = {"doc_ids": [UNKNOWN]}
    async with client_for(app) as a:
        assert (await a.post(URL, json={"doc_id": UNKNOWN, "on": True}, headers=AUTH)).is_success
    async with client_for(app) as c:
        hs = await staff(c)
        assert (await c.post(RESET, json=body, headers=hs)).status_code == 403
    async with client_for(app) as g:
        hg = await guest(g)
        assert (await g.post(RESET, json=body, headers=hg)).status_code == 403
    async with client_for(app) as a:
        assert (await a.post(RESET, json=body)).status_code == 401
        after = (await a.get(URL, headers=AUTH)).json()
        assert counts(after) == (1, 1, 0, 0, 0, 0)  # 막힌 요청은 아무것도 바꾸지 않았다
    # 공용 계정 AI 상한 표에 걸리지 않는 경로다(`ai` 구간 없음)
    assert guest_cap.feature_post("/v1/promo/admin/disclosure/reset") == "plain"
    assert not guest_cap.is_ai_call("POST", "/v1/promo/admin/disclosure/reset")


async def test_one_row_reset_and_the_row_says_so(app):
    async with client_for(app) as a:
        fresh = (await a.get(URL, headers=AUTH)).json()
        row = fresh["rows"][0]
        assert (row["reset"], row["reset_at"], fresh["reset_count"]) == (False, None, 0)
        # 처음 상태를 되돌리면 '이미 그 상태' — 표시도 달지 않는다
        same = (await a.post(RESET, json={"doc_ids": [UNKNOWN]}, headers=AUTH)).json()
        assert (same["changed"], same["same"], same["skipped_count"]) == (0, 1, 0)
        assert same["notice"] == "처음 상태로 되돌린 요약문이 없습니다. 이미 처음 상태인 것 1건."
        assert same["rows"][0]["reset"] is False and same["reset_count"] == 0

        filled = (await a.post(FILL, json={"apply": True}, headers=AUTH)).json()
        assert counts(filled) == (1, 1, 0, 1, 0, 0)  # 알리오로 켬
        r = await a.post(RESET, json={"doc_ids": [UNKNOWN]}, headers=AUTH)
        assert r.status_code == 200, r.text
        out = r.json()
        assert (out["changed"], out["same"], out["skipped_count"]) == (1, 0, 0)
        assert out["skipped"] == {"not_unknown": 0, "missing": 0}
        assert out["notice"] == ONE
        assert counts(out) == (1, 0, 1, 0, 0, 1)
        row = out["rows"][0]
        assert (row["on"], row["on_since"], row["source"], row["locked"], row["alio"]) == (
            False,
            None,
            None,
            False,
            None,
        )
        assert (row["reset"], row["reset_at"], row["note"]) == (True, DAY, RESET_NOTE)
        assert not DOC_ID.search(shown(out))

        # 채우기 미리보기 — 연구기간 끝 연도로 맞았어도 골라야 채운다
        preview = (await a.post(FILL, json={"apply": False}, headers=AUTH)).json()
        assert preview["fill"]["turned_on"] == 0 and preview["fill"]["awaiting_pick"] == 1
        assert preview["awaiting_reset_pick"] == 1
        assert preview["notice"] == (
            "새로 채울 요약문이 없습니다. 처음 상태로 되돌린 적이 있어 골라야 채우는 것 1건."
        )
        line = preview["preview"]["open"][0]
        assert (line["needs_pick"], line["action"]) == (True, D.ACTION_PICK_ON)
        assert (line["was_reset"], line["pick_note"]) == (True, D.PICK_RESET)
        assert line["alio"]["basis"] == "period" and line["alio"]["check_note"] is None
        plain = (await a.post(FILL, json={"apply": True}, headers=AUTH)).json()
        assert counts(plain) == (1, 0, 1, 0, 0, 1) and plain["awaiting_reset_pick"] == 1
        picked = await a.post(FILL, json={"apply": True, "doc_ids": [UNKNOWN]}, headers=AUTH)
        done = picked.json()
        assert counts(done) == (1, 1, 0, 1, 0, 0) and done["awaiting_reset_pick"] == 0
        row = (await a.get(URL, headers=AUTH)).json()["rows"][0]
        assert (row["reset"], row["reset_at"], row["note"]) == (False, None, D.NOTE_ALIO_OPEN)
        # 되돌린 적 없는 줄의 미리보기에는 새 칸이 없다
        again = (await a.post(FILL, json={"apply": False}, headers=AUTH)).json()
        assert "was_reset" not in again["preview"]["open"][0] and again["awaiting_reset_pick"] == 0


async def test_many_and_mixed_ids_with_summary_counts(app):
    many(app)
    async with client_for(app) as a:
        await a.post(FILL, json=PICKED, headers=AUTH)  # 하나·셋 알리오로 켬, 둘 잠김
        both = {"doc_ids": ["alio:own-4", "alio:own-5"], "on": True}
        assert (await a.post(URL, json=both, headers=AUTH)).status_code == 200
        r = await a.post(URL, json={"doc_id": "alio:own-5", "on": False}, headers=AUTH)
        before = (await a.get(URL, headers=AUTH)).json()
        assert counts(before) == (5, 3, 2, 2, 1, 0)
        assert by_title(before)["지어낸 과제 다섯"]["note"] == "관리자가 끔"

        # 잠긴 것·관리자가 끈 것·켜진 것 + 대상이 아닌 번호(원문공개 칸 있음·알리오 요약 문서·
        # 없는 번호)
        ids = ["alio:own-2", "alio:own-5", "alio:own-1", "alio:own-6", "alio:sum-2", "alio:none"]
        r = await a.post(RESET, json={"doc_ids": [*ids, "alio:own-2"]}, headers=AUTH)
        assert r.status_code == 200, r.text  # 일부가 대상이 아니어도 전체를 실패시키지 않는다
        out = r.json()
        assert (out["changed"], out["same"], out["skipped_count"]) == (3, 0, 3)
        assert out["skipped"] == {"not_unknown": 2, "missing": 1}
        assert out["notice"] == (
            "3건을 처음 상태(기본 제외)로 되돌렸습니다. 알리오 자료로 채울 때는 다시 골라야 "
            "채워집니다. 건너뛴 것 — 이 목록의 요약문이 아님 2건, 없는 요약문 1건."
        )
        # count 5 · 켬 2(셋·넷) · 빠짐 3 · 알리오로 켬 1(셋) · 잠김 0 · 되돌린 적 있음 3
        assert counts(out) == (5, 2, 3, 1, 0, 3)
        rows = by_title(out)
        for title in ("지어낸 과제 하나", "지어낸 과제 둘", "지어낸 과제 다섯"):
            row = rows[title]
            assert (row["on"], row["source"], row["locked"]) == (False, None, False)
            assert row["alio"] is None and row["on_since"] is None
            assert (row["reset"], row["reset_at"], row["note"]) == (True, DAY, RESET_NOTE)
        assert rows["지어낸 과제 셋"]["note"] == "알리오에서 공개 확인"  # 고르지 않은 것은 그대로
        assert rows["지어낸 과제 넷"]["note"] == "관리자가 켬"
        assert rows["지어낸 과제 셋"]["reset"] is False
        assert not DOC_ID.search(shown(out))

        again = (await a.post(RESET, json={"doc_ids": ids}, headers=AUTH)).json()  # 멱등
        assert (again["changed"], again["same"], again["skipped_count"]) == (0, 3, 3)
        assert counts(again) == (5, 2, 3, 1, 0, 3)


async def test_locked_row_after_reset(app):
    """잠긴 것을 되돌린 뒤 — ③ 고르지 않은 채우기로는 다시 잠기지 않는다 ④ 골라 보내면 다시 잠긴다
    ② 손으로 켤 수 있다(잠금 422 가 사라진다)."""
    many(app)
    async with client_for(app) as a:
        await a.post(FILL, json=PICKED, headers=AUTH)
        r = await a.post(URL, json={"doc_id": "alio:own-2", "on": True}, headers=AUTH)
        assert r.status_code == 422 and r.json()["detail"] == D.LOCKED
        out = (await a.post(RESET, json={"doc_ids": ["alio:own-2"]}, headers=AUTH)).json()
        assert out["changed"] == 1 and out["notice"] == ONE
        assert counts(out) == (5, 2, 3, 2, 0, 1)  # 잠김 1 → 0, 켜진 것은 그대로 2
        row = by_title(out)["지어낸 과제 둘"]
        assert (row["on"], row["locked"], row["reset"]) == (False, False, True)

        # ③ 고르지 않은 채우기 — 미리보기에 '골라야 채움'으로 보이고, apply 해도 그대로
        preview = (await a.post(FILL, json={"apply": False}, headers=AUTH)).json()
        assert preview["fill"]["locked"] == 0 and preview["awaiting_reset_pick"] == 1
        line = next(x for x in preview["preview"]["closed"] if x["title"] == "지어낸 과제 둘")
        assert (line["needs_pick"], line["action"]) == (True, D.ACTION_PICK_LOCK)
        assert (line["was_reset"], line["pick_note"]) == (True, D.PICK_RESET)
        assert line["ref"] == {"doc_id": "alio:own-2"}
        for body in ({"apply": True}, {"apply": True, "doc_ids": []}, PICKED):
            plain = (await a.post(FILL, json=body, headers=AUTH)).json()
            assert plain["fill"]["locked"] == 0 and plain["alio_closed_count"] == 0
            assert plain["awaiting_reset_pick"] == 1
        assert by_title(await _list(a))["지어낸 과제 둘"]["reset"] is True

        # ④ 골라 보내면 다시 잠긴다 — 되돌린 표시는 사라진다
        picked = await a.post(FILL, json={"apply": True, "doc_ids": ["alio:own-2"]}, headers=AUTH)
        done = picked.json()
        assert done["fill"]["locked"] == 1 and counts(done) == (5, 2, 3, 2, 1, 0)
        row = by_title(await _list(a))["지어낸 과제 둘"]
        assert (row["locked"], row["reset"], row["note"]) == (True, False, D.NOTE_ALIO_CLOSED)
        r = await a.post(URL, json={"doc_id": "alio:own-2", "on": True}, headers=AUTH)
        assert r.status_code == 422

        # ② 다시 되돌린 뒤에는 손으로 켤 수 있다 — 관리자가 켬, 되돌린 표시는 사라진다
        await a.post(RESET, json={"doc_ids": ["alio:own-2"]}, headers=AUTH)
        r = await a.post(URL, json={"doc_id": "alio:own-2", "on": True}, headers=AUTH)
        assert r.status_code == 200, r.text
        row = r.json()["row"]
        assert (row["on"], row["source"], row["locked"]) == (True, "admin", False)
        assert row["reset"] is False and row["reset_at"] is None
        after = (await a.post(FILL, json={"apply": True}, headers=AUTH)).json()
        assert after["fill"]["admin_conflict"] == 1  # 손으로 켠 것은 채우기가 끄지 않는다
        assert counts(after) == (5, 3, 2, 2, 0, 0)


async def _list(a):
    return (await a.get(URL, headers=AUTH)).json()


async def test_reset_row_switched_off_by_hand_stays_off(app):
    many(app)
    async with client_for(app) as a:
        await a.post(FILL, json=PICKED, headers=AUTH)
        await a.post(RESET, json={"doc_ids": ["alio:own-1", "alio:own-2"]}, headers=AUTH)
        off = await a.post(URL, json={"doc_ids": ["alio:own-1"], "on": False}, headers=AUTH)
        assert off.status_code == 200
        row = by_title(off.json())["지어낸 과제 하나"]
        assert (row["on"], row["source"], row["note"], row["reset"]) == (
            False,
            "admin",
            "관리자가 끔",
            False,
        )
        again = (await a.post(FILL, json={"apply": True}, headers=AUTH)).json()
        assert again["fill"]["kept_off"] == 1 and again["fill"]["turned_on"] == 0
        assert counts(again) == (5, 1, 4, 1, 0, 1)  # 둘은 여전히 되돌린 적 있음


async def test_final_stage_list_stays_closed_after_a_locked_summary_is_reset(app):
    """① 잠긴 것을 되돌려도 종료 단계 목록에는 여전히 없다(켜지는 것이 아니다) — 손으로 켜야
    나온다."""
    unknown = next(d for d in FAKE_SUMMARIES if d.doc_id == UNKNOWN)
    desk = desk_of(app)
    # 가짜 모드의 원문공개 칸 없는 요약문에 맞는 알리오 항목을 '비공개'로 바꾼다
    desk.repository = FakeRepo([unknown, alio_summary(9, unknown.title, status="비공개")])
    desk.alio_items = FakeAlioItems([])

    async def sources():
        async with client_for(app) as c:
            hs = await staff(c)
            r = await c.get("/v1/promo/sources", params={"q": "선로 배수"}, headers=hs)
            body = r.json()
            return [s["ref"]["doc_id"] for s in body["sources"]], body["hidden"]

    async def draft():
        async with client_for(app) as c:
            hs = await staff(c)
            body = {"source_ref": {"doc_id": UNKNOWN}, "kinds": ["news"]}
            return (await c.post("/v1/promo/ai/draft", json=body, headers=hs)).status_code

    async with client_for(app) as a:
        done = (await a.post(FILL, json={"apply": True}, headers=AUTH)).json()
        assert counts(done) == (1, 0, 1, 0, 1, 0)  # 잠김
        assert UNKNOWN not in (await sources())[0]
        out = (await a.post(RESET, json={"doc_ids": [UNKNOWN]}, headers=AUTH)).json()
        assert counts(out) == (1, 0, 1, 0, 0, 1)
        listed, hidden = await sources()
        assert UNKNOWN not in listed and hidden == 1  # 잠금이 풀렸을 뿐 — 기본 제외 그대로
        assert await draft() == 422  # 번호를 직접 보내도 거절
        r = await a.post(URL, json={"doc_id": UNKNOWN, "on": True}, headers=AUTH)
        assert r.status_code == 200 and r.json()["row"]["source"] == "admin"
        listed, hidden = await sources()
        assert UNKNOWN in listed and hidden == 0  # 관리자가 켠 뒤에야 나온다
        assert await draft() == 201


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"doc_ids": []},
        {"doc_ids": "alio:x"},
        {"doc_ids": ["alio:x"] * 501},  # 상한 500
        {"doc_ids": ["alio:" + "x" * 300]},  # 번호 하나의 길이
        {"doc_ids": [1]},
        {"doc_id": UNKNOWN},
        {"doc_ids": [UNKNOWN], "on": False},  # 다른 칸
        {"doc_ids": [UNKNOWN], "apply": True},
    ],
)
async def test_bad_bodies_are_422_and_change_nothing(app, body):
    async with client_for(app) as a:
        await a.post(URL, json={"doc_id": UNKNOWN, "on": True}, headers=AUTH)
        assert (await a.post(RESET, json=body, headers=AUTH)).status_code == 422
        assert counts(await _list(a)) == (1, 1, 0, 0, 0, 0)
        ok = await a.post(RESET, json={"doc_ids": ["alio:x"] * 500}, headers=AUTH)  # 500건까지
        assert ok.status_code == 200 and ok.json()["skipped"] == {"not_unknown": 0, "missing": 1}


async def test_broken_reset_store_is_a_409_and_a_notice(app, tmp_path):
    desk = many(app)
    store = FileDisclosureReset(tmp_path / "promo-reset")
    desk.reset_marks = store
    async with client_for(app) as a:
        await a.post(FILL, json=PICKED, headers=AUTH)
        await a.post(RESET, json={"doc_ids": ["alio:own-2"]}, headers=AUTH)
        store.path.write_text("{", "utf-8")
        for url, body in (
            (RESET, {"doc_ids": ["alio:own-1"]}),
            (FILL, {"apply": True}),
            (URL, {"doc_id": "alio:own-5", "on": True}),
        ):
            store.path.write_text("{", "utf-8")
            r = await a.post(url, json=body, headers=AUTH)
            assert r.status_code == 409, r.text
            detail = r.json()["detail"]
            assert detail.startswith("처음 상태로 되돌린 기록 파일이 깨져 옆으로 옮겼습니다.")
            assert "이번 변경은 하지 않았습니다" in detail
            assert "disclosure" not in detail and ".json" not in detail  # 파일 이름 없음
        store.path.write_text("{", "utf-8")
        listing = await _list(a)
        assert listing["broken_notice"].startswith("처음 상태로 되돌린 기록 파일이 깨져")
        assert ".json" not in listing["broken_notice"]
        # 표시만 잃었다 — 켜진 것 둘은 그대로, 잠긴 것은 없다(되돌린 것은 처음 상태 그대로)
        assert counts(listing) == (5, 2, 3, 2, 0, 0)


def test_the_reset_file_rides_in_the_promo_backup_bundle(tmp_path):
    """되돌린 기록은 켬 목록·근거 기록과 같은 폴더의 파일이라 백업 묶음 `promo`(폴더째)에 함께
    든다 — 묶음 표를 고치지 않아도 된다. 잠금 파일은 묶이지 않는다."""
    import tarfile

    from rra.adapters.promo import FileDisclosureOk
    from rra.composition import build_feature_archives
    from rra.settings import Settings

    settings = Settings(_env_file=None, data_dir=tmp_path / "data", runs_dir=tmp_path / "runs")
    bundle = build_feature_archives(settings)["promo"]
    folder = tmp_path / "data" / "promo"
    assert bundle.rel == "promo" and bundle.archive.root == folder
    FileDisclosureOk(folder).set("alio:own-1", True, DAY)
    FileDisclosureReset(folder).put({"alio:own-2": DAY})
    dest = tmp_path / "promo.tar.gz"
    assert bundle.archive.pack(dest)["files"] == 2
    with tarfile.open(dest) as tar:
        names = sorted(m.name.rsplit("/", 1)[-1] for m in tar.getmembers() if m.isfile())
    assert names == ["disclosure_ok.json", "disclosure_reset.json"]
