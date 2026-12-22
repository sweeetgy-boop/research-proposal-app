"""원문공개 확인 채우기 REST (ADR 0107) — 가짜 모드 앱(build_api), 외부 호출 없음.

관리자만(사번·공용 403), 미리보기 → 채움(세 값 + 자동 채움 건수) → 종료 단계 목록에 나옴,
여러 건 켜기·끄기(일부 건너뜀), 알리오 비공개는 켜기 422, 화면에 나가는 값에 문서 번호 없음.
가짜 모드에는 원문공개 칸 없는 요약문 하나와 그것에 맞는 지어낸 알리오 요약 항목 하나가 있다.
여러 줄이 필요한 시험은 관리자 목록의 저장소·공시 목록을 대역으로 바꾼다. 자료는 모두 지어낸 것이다.
"""

from __future__ import annotations

import json

import pytest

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
from tests.fakes_promo_disclosure import FakeAlioItems, FakeRepo, alio_summary, catalog_row, own

URL = "/v1/promo/admin/disclosure"
FILL = f"{URL}/fill"
UNKNOWN = "alio:promo-fake-5"  # 가짜 모드의 원문공개 칸 없는 요약문
SUMMARY_KEYS = {
    "count",
    "on_count",
    "hidden_count",
    "auto_on_count",
    "alio_closed_count",
    "alio_items",
    "alio_seen",
    "alio_notice",
    "broken_notice",
}


@pytest.fixture
async def app(tmp_path):
    from rra.composition import build_api

    return build_api(make_settings(tmp_path), sse_poll_sec=0.01, today=lambda: TODAY)


def many(app):
    """관리자 목록의 자료를 여러 줄로 바꾼다 — 요약문 다섯(공개 둘·비공개·모호·없음 하나씩)."""
    desk = app.state.api_context.services["promo"].disclosure
    desk.repository = FakeRepo(
        [
            own(1, "지어낸 과제 하나"),
            own(2, "지어낸 과제 둘"),
            own(3, "지어낸 과제 셋"),
            own(4, "지어낸 과제 넷"),
            own(5, "지어낸 과제 다섯"),
            own(6, "지어낸 과제 여섯", status="공개"),
            alio_summary(1, "지어낸 과제 하나", number="F-2024-001"),
            alio_summary(2, "지어낸 과제 둘", status="비공개"),
            alio_summary(4, "지어낸 과제 넷"),
            alio_summary(44, "지어낸 과제 넷"),
        ]
    )
    desk.alio_items = FakeAlioItems([catalog_row("F-2024-003", "지어낸 과제 셋")])
    return desk


# 공시 목록 줄(공시 연도 기준)로 맞는 요약문은 골라야 채워진다
PICKED = {"apply": True, "doc_ids": ["alio:own-3"]}


def shown(body) -> str:
    """화면에 그려지는 값 — 다시 보낼 때만 쓰는 `ref` 를 뺀 것."""

    def strip(value):
        if isinstance(value, dict):
            return {k: strip(v) for k, v in value.items() if k != "ref"}
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value

    return json.dumps(strip(body), ensure_ascii=False)


async def test_admin_only(app):
    async with client_for(app) as c:
        hs = await staff(c)
        assert (await c.get(URL, headers=hs)).status_code == 403
        assert (await c.post(FILL, json={"apply": True}, headers=hs)).status_code == 403
        r = await c.post(URL, json={"doc_ids": [UNKNOWN], "on": True}, headers=hs)
        assert r.status_code == 403
    async with client_for(app) as g:
        hg = await guest(g)
        assert (await g.get(URL, headers=hg)).status_code == 403
        assert (await g.post(FILL, json={"apply": False}, headers=hg)).status_code == 403
        r = await g.post(URL, json={"doc_ids": [UNKNOWN], "on": True}, headers=hg)
        assert r.status_code == 403
    async with client_for(app) as a:
        assert (await a.get(URL)).status_code == 401
        body = (await a.get(URL, headers=AUTH)).json()
        assert body["on_count"] == 0  # 막힌 요청은 아무것도 바꾸지 않았다


async def test_preview_then_fill_then_the_summary_is_selectable(app):
    async with client_for(app) as a:
        body = (await a.get(URL, headers=AUTH)).json()
        assert SUMMARY_KEYS <= set(body)
        assert (body["count"], body["on_count"], body["hidden_count"]) == (1, 0, 1)
        assert (body["auto_on_count"], body["alio_closed_count"]) == (0, 0)
        assert (body["alio_items"], body["alio_seen"], body["alio_notice"]) == (1, 1, None)
        row = body["rows"][0]
        assert (row["on"], row["source"], row["locked"], row["note"], row["alio"]) == (
            False,
            None,
            False,
            None,
            None,
        )
        preview = (await a.post(FILL, json={"apply": False}, headers=AUTH)).json()
        assert preview["applied"] is False
        assert preview["fill"] == {
            "matched_open": 1,
            "matched_closed": 0,
            "ambiguous": 0,
            "unmatched": 0,
            "turned_on": 1,
            "locked": 0,
            "turned_off": 0,
            "admin_conflict": 0,
            "kept_off": 0,
            "awaiting_pick": 0,
        }
        assert preview["preview"]["open"] == [
            {
                "title": "선로 배수 원문공개 칸 없는 요약 (가짜)",
                "year": 2024,
                "department": "기술연구처",
                "ref": {"doc_id": UNKNOWN},
                "action": D.ACTION_TURN_ON,
                "needs_pick": False,  # 연구기간 끝 연도로 맞았다 — 고를 필요 없음
                "alio": {
                    "kind": "summary",
                    "kind_label": "알리오 요약 자료",
                    "number": "FAKE-2024-001",
                    "year": 2024,
                    "basis": "period",
                    "year_label": "연구 종료 2024",
                    "years_line": "요약문 연구 종료 2024 · 알리오 연구 종료 2024",
                    "check_note": None,
                    "status": "open",
                    "status_label": "공개",
                    "title": "선로배수 원문공개 칸 없는 요약(가짜)",
                },
            }
        ]
        assert (preview["on_count"], preview["hidden_count"]) == (0, 1)  # 저장하지 않았다
        assert (await a.get(URL, headers=AUTH)).json()["on_count"] == 0

        done = (await a.post(FILL, json={"apply": True}, headers=AUTH)).json()
        assert done["applied"] is True and done["fill"]["turned_on"] == 1
        assert (done["count"], done["on_count"], done["hidden_count"]) == (1, 1, 0)
        assert (done["auto_on_count"], done["alio_closed_count"]) == (1, 0)
        assert done["notice"] == "공개 확인 1건을 켜고 0건을 비공개로 잠갔습니다."
        assert not DOC_ID.search(shown(done)) and not DOC_ID.search(shown(preview))

        body = (await a.get(URL, headers=AUTH)).json()
        row = body["rows"][0]
        assert (row["on"], row["on_since"], row["source"]) == (True, TODAY.isoformat(), "alio")
        assert row["note"] == "알리오에서 공개 확인" and row["locked"] is False
        assert row["alio"] == {
            "kind": "summary",
            "kind_label": "알리오 요약 자료",
            "number": "FAKE-2024-001",
            "year": 2024,
            "basis": "period",
            "year_label": "연구 종료 2024",
            "years_line": "요약문 연구 종료 2024 · 알리오 연구 종료 2024",
            "check_note": None,
            "status": "open",
            "status_label": "공개",
        }
        assert not DOC_ID.search(shown(body))

        again = (await a.post(FILL, json={"apply": True}, headers=AUTH)).json()  # 멱등
        assert again["fill"]["turned_on"] == 0 and again["fill"]["matched_open"] == 1
        assert again["notice"] == "새로 채울 요약문이 없습니다."
        assert (again["on_count"], again["auto_on_count"]) == (1, 1)
    async with client_for(app) as c:
        hs = await staff(c)
        rows = (await c.get("/v1/promo/sources", params={"q": "선로 배수"}, headers=hs)).json()
        assert UNKNOWN in [s["ref"]["doc_id"] for s in rows["sources"]]  # 종료 단계 목록에 나온다
        assert rows["hidden"] == 0
        made = await c.post(
            "/v1/promo/ai/draft",
            json={"source_ref": {"doc_id": UNKNOWN}, "kinds": ["news"]},
            headers=hs,
        )
        assert made.status_code == 201, made.text
    async with client_for(app) as a:
        off = (await a.post(URL, json={"doc_ids": [UNKNOWN], "on": False}, headers=AUTH)).json()
        assert (off["changed"], off["on_count"], off["hidden_count"]) == (1, 0, 1)
        assert off["rows"][0]["note"] == "관리자가 끔(알리오에서는 공개)"
        again = (await a.post(FILL, json={"apply": True}, headers=AUTH)).json()
        assert again["fill"]["kept_off"] == 1 and again["on_count"] == 0  # 다시 켜지 않는다
    async with client_for(app) as c:
        hs = await staff(c)
        rows = (await c.get("/v1/promo/sources", params={"q": "선로 배수"}, headers=hs)).json()
        assert UNKNOWN not in [s["ref"]["doc_id"] for s in rows["sources"]]


async def test_bulk_switch_skips_only_what_cannot_be_switched(app):
    many(app)
    async with client_for(app) as a:
        body = (await a.get(URL, headers=AUTH)).json()
        assert (body["count"], body["alio_items"], body["alio_seen"]) == (5, 5, 5)
        preview = (await a.post(FILL, json={"apply": False}, headers=AUTH)).json()
        assert preview["fill"]["ambiguous"] == 1
        assert preview["preview"]["ambiguous"] == [
            {
                "title": "지어낸 과제 넷",
                "year": 2024,
                "department": "가상연구처",
                "reason": "제목과 연도가 같은 알리오 항목이 둘 이상입니다",
                "candidates": 2,
            }
        ]
        assert [r["action"] for r in preview["preview"]["closed"]] == [D.ACTION_LOCK]
        done = (await a.post(FILL, json=PICKED, headers=AUTH)).json()
        assert (done["count"], done["on_count"], done["hidden_count"]) == (5, 2, 3)
        assert (done["auto_on_count"], done["alio_closed_count"]) == (2, 1)
        assert "후보가 여럿이라 맞추지 않은 것 1건" in done["notice"]

        ids = [f"alio:own-{n}" for n in range(1, 7)] + ["alio:none", "alio:own-5"]
        on = await a.post(URL, json={"doc_ids": ids, "on": True}, headers=AUTH)
        assert on.status_code == 200, on.text  # 일부가 켤 수 없어도 전체를 실패시키지 않는다
        out = on.json()
        assert (out["changed"], out["same"], out["skipped_count"]) == (2, 2, 3)
        assert out["skipped"] == {"locked": 1, "not_unknown": 1, "missing": 1}
        assert out["notice"] == (
            "공개 확인 2건을 켰습니다. 이미 그 상태인 것 2건. 건너뛴 것 — "
            "알리오에서 비공개로 확인됨 1건, 이 목록의 요약문이 아님 1건, 없는 요약문 1건."
        )
        assert (out["count"], out["on_count"], out["hidden_count"]) == (5, 4, 1)
        assert out["auto_on_count"] == 2 and len(out["rows"]) == 5
        notes = {r["title"]: r["note"] for r in out["rows"]}
        assert notes == {
            "지어낸 과제 하나": "알리오에서 공개 확인",
            "지어낸 과제 둘": "알리오에서 비공개 확인(켤 수 없음)",
            "지어낸 과제 셋": "알리오에서 공개 확인",
            "지어낸 과제 넷": "관리자가 켬",
            "지어낸 과제 다섯": "관리자가 켬",
        }
        locked = next(r for r in out["rows"] if r["locked"])
        assert locked["on"] is False and locked["alio"]["status_label"] == "비공개"
        assert not DOC_ID.search(shown(out))

        off = (await a.post(URL, json={"doc_ids": ids, "on": False}, headers=AUTH)).json()
        assert (off["changed"], off["same"]) == (4, 1)
        assert off["skipped"] == {"locked": 0, "not_unknown": 1, "missing": 1}
        assert (off["on_count"], off["hidden_count"], off["alio_closed_count"]) == (0, 5, 1)


async def test_alio_closed_summary_cannot_be_switched_on(app):
    many(app)
    async with client_for(app) as a:
        await a.post(FILL, json=PICKED, headers=AUTH)
        r = await a.post(URL, json={"doc_id": "alio:own-2", "on": True}, headers=AUTH)
        assert r.status_code == 422
        assert r.json()["detail"].startswith("알리오에서 원문 비공개로 확인된 요약문입니다")
        assert (await a.get(URL, headers=AUTH)).json()["on_count"] == 2
        # 끄는 것은 된다(이미 꺼져 있다) · 다른 요약문은 한 건씩 그대로 켜고 끈다
        r = await a.post(URL, json={"doc_id": "alio:own-2", "on": False}, headers=AUTH)
        assert r.status_code == 200 and r.json()["row"]["locked"] is True
        r = await a.post(URL, json={"doc_id": "alio:own-5", "on": True}, headers=AUTH)
        assert r.status_code == 200
        assert (r.json()["row"]["on"], r.json()["row"]["source"]) == (True, "admin")


async def test_publication_year_matches_are_filled_only_when_picked(app):
    """공시 목록 줄(공시 연도 기준)로 맞춘 줄은 연도의 기준과 확인 안내가 보이고, 골라야
    채워진다."""
    desk = many(app)
    desk.alio_items = FakeAlioItems(
        [
            catalog_row("F-2024-003", "지어낸 과제 셋", year=2025),  # 12월 종료 → 다음 해 공시
            catalog_row("F-2024-005", "지어낸 과제 다섯", year=2024, status="비공개"),
        ]
    )
    async with client_for(app) as a:
        preview = (await a.post(FILL, json={"apply": False}, headers=AUTH)).json()
        assert preview["fill"]["turned_on"] == 1 and preview["fill"]["awaiting_pick"] == 2
        assert preview["fill"]["locked"] == 1  # 연구기간 끝 연도로 맞은 비공개(own-2)
        assert "공시 연도 기준이라 골라야 채우는 것 2건" in preview["notice"]
        lines = {line["title"]: line for line in preview["preview"]["open"]}
        by_period, by_published = lines["지어낸 과제 하나"], lines["지어낸 과제 셋"]
        assert (by_period["needs_pick"], by_period["action"]) == (False, D.ACTION_TURN_ON)
        assert by_period["alio"]["year_label"] == "연구 종료 2024"
        assert by_period["alio"]["check_note"] is None
        assert (by_published["needs_pick"], by_published["action"]) == (True, D.ACTION_PICK_ON)
        assert by_published["ref"] == {"doc_id": "alio:own-3"}
        assert by_published["alio"]["basis"] == "published"
        assert by_published["alio"]["year_label"] == "공시 2025"
        assert by_published["alio"]["years_line"] == "요약문 연구 종료 2024 · 알리오 공시 2025"
        assert by_published["alio"]["check_note"] == D.PUBLISHED_NOTE
        locks = {line["title"]: line for line in preview["preview"]["closed"]}
        assert locks["지어낸 과제 다섯"]["needs_pick"] is True
        assert locks["지어낸 과제 다섯"]["action"] == D.ACTION_PICK_LOCK
        assert locks["지어낸 과제 둘"]["needs_pick"] is False
        assert not DOC_ID.search(shown(preview))

        # doc_ids 없이 채우면 연구기간 끝 연도로 맞춘 것만
        plain = (await a.post(FILL, json={"apply": True}, headers=AUTH)).json()
        assert plain["fill"]["turned_on"] == 1 and plain["fill"]["awaiting_pick"] == 2
        assert (plain["on_count"], plain["auto_on_count"], plain["alio_closed_count"]) == (1, 1, 1)
        rows = {r["title"]: r for r in (await a.get(URL, headers=AUTH)).json()["rows"]}
        assert rows["지어낸 과제 셋"]["on"] is False and rows["지어낸 과제 셋"]["alio"] is None
        assert rows["지어낸 과제 다섯"]["locked"] is False
        # 빈 목록도 같다 · 고른 것만 채운다
        empty = (await a.post(FILL, json={"apply": True, "doc_ids": []}, headers=AUTH)).json()
        assert empty["fill"]["turned_on"] == 0 and empty["fill"]["awaiting_pick"] == 2
        body = {"apply": True, "doc_ids": ["alio:own-3", "alio:none"]}
        picked = (await a.post(FILL, json=body, headers=AUTH)).json()
        assert picked["fill"]["turned_on"] == 1 and picked["fill"]["awaiting_pick"] == 1
        assert (picked["on_count"], picked["auto_on_count"]) == (2, 2)
        rows = {r["title"]: r for r in (await a.get(URL, headers=AUTH)).json()["rows"]}
        row = rows["지어낸 과제 셋"]
        assert row["on"] is True and row["note"] == "알리오에서 공개 확인"
        assert row["alio"]["year_label"] == "공시 2025"  # 관리자 목록에도 연도의 기준이 보인다
        assert row["alio"]["years_line"] == "요약문 연구 종료 2024 · 알리오 공시 2025"
        assert row["alio"]["check_note"] == D.PUBLISHED_NOTE
        assert rows["지어낸 과제 하나"]["alio"]["check_note"] is None
        assert rows["지어낸 과제 다섯"]["locked"] is False  # 고르지 않은 것은 잠기지 않았다
        assert not DOC_ID.search(shown(rows))


@pytest.mark.parametrize("apply", ["yes", "true", 1, "네?", None])
async def test_fill_apply_must_be_a_real_boolean(app, apply):
    async with client_for(app) as a:
        r = await a.post(FILL, json={"apply": apply}, headers=AUTH)
        assert r.status_code == 422
        r = await a.post(FILL, json={"apply": False, "doc_ids": "alio:x"}, headers=AUTH)
        assert r.status_code == 422
        r = await a.post(FILL, json={"apply": True, "doc_ids": ["x"] * 501}, headers=AUTH)
        assert r.status_code == 422
        assert (await a.get(URL, headers=AUTH)).json()["on_count"] == 0  # 아무것도 채우지 않았다


@pytest.mark.parametrize(
    "body",
    [
        {"on": True},  # 둘 다 없음
        {"doc_id": UNKNOWN, "doc_ids": [UNKNOWN], "on": True},  # 둘 다 있음
        {"doc_ids": [], "on": True},
        {"doc_ids": ["alio:x"] * 501, "on": True},  # 상한 500
        {"doc_ids": ["alio:" + "x" * 300], "on": True},  # 번호 하나의 길이
        {"doc_ids": [UNKNOWN]},
        {"doc_ids": [UNKNOWN], "on": "yes"},  # 여러 건의 on 은 불리언만
        {"doc_ids": [UNKNOWN], "on": 1},
        {"doc_ids": [UNKNOWN], "on": "false"},
        {"doc_ids": [UNKNOWN], "on": True, "extra": 1},
    ],
)
async def test_bad_bodies_are_422(app, body):
    async with client_for(app) as a:
        assert (await a.post(URL, json=body, headers=AUTH)).status_code == 422
        assert (await a.post(FILL, json={"apply": "네?"}, headers=AUTH)).status_code == 422


async def test_hand_switched_off_is_remembered_and_a_stale_lock_is_cleaned(app):
    desk = many(app)
    async with client_for(app) as a:
        # 손으로 켰다가 손으로 끈 것(알리오에서는 공개) — 채우기가 켜지 않는다
        for on in (True, False):
            r = await a.post(URL, json={"doc_id": "alio:own-1", "on": on}, headers=AUTH)
            assert r.status_code == 200
        assert r.json()["row"]["note"] == "관리자가 끔" and r.json()["row"]["source"] == "admin"
        done = (await a.post(FILL, json=PICKED, headers=AUTH)).json()
        assert done["fill"]["kept_off"] == 1 and done["fill"]["turned_on"] == 1  # own-3 만 켠다
        assert "관리자가 꺼서 그대로 둔 것 1건" in done["notice"]
        rows = {r["title"]: r for r in (await a.get(URL, headers=AUTH)).json()["rows"]}
        assert rows["지어낸 과제 하나"]["on"] is False
        # 되돌린 옛 코드에서 잠긴 요약문을 손으로 켠 경우 — 목록은 잠금으로 보이고, 채우기가 끈다
        desk.ok.set("alio:own-2", True, TODAY.isoformat())
        rows = {r["title"]: r for r in (await a.get(URL, headers=AUTH)).json()["rows"]}
        assert (rows["지어낸 과제 둘"]["on"], rows["지어낸 과제 둘"]["locked"]) == (False, True)
        again = (await a.post(FILL, json=PICKED, headers=AUTH)).json()
        assert again["fill"]["turned_off"] == 1 and "alio:own-2" not in desk.ok.load()
        assert (await a.post(FILL, json=PICKED, headers=AUTH)).json()["fill"]["turned_off"] == 0


async def test_no_alio_data_says_so_and_fills_nothing(app):
    desk = many(app)
    desk.repository = FakeRepo([own(n, f"지어낸 과제 {n}") for n in range(1, 4)])
    desk.alio_items = FakeAlioItems([])
    async with client_for(app) as a:
        body = (await a.get(URL, headers=AUTH)).json()
        assert (body["alio_items"], body["alio_seen"]) == (0, 0)
        assert body["alio_notice"].startswith("앱에 들어온 알리오 자료가 없습니다")
        assert "공시 목록(CSV)" in body["alio_notice"] and "요약 자료" not in body["alio_notice"]
        done = (await a.post(FILL, json={"apply": True}, headers=AUTH)).json()
        assert done["fill"]["turned_on"] == 0 and done["fill"]["unmatched"] == 3
        assert (done["count"], done["on_count"], done["hidden_count"]) == (3, 0, 3)
        assert done["auto_on_count"] == 0 and done["notice"] == "새로 채울 요약문이 없습니다."
    desk.alio_items = FakeAlioItems([catalog_row("F-1", "지어낸 과제 1", status="")])
    async with client_for(app) as a:
        body = (await a.get(URL, headers=AUTH)).json()
        assert (body["alio_items"], body["alio_seen"]) == (0, 1)
        assert "1건에 공개 여부가 적혀 있지 않습니다" in body["alio_notice"]
    desk.alio_items = FakeAlioItems([], failed=True)
    async with client_for(app) as a:
        body = (await a.get(URL, headers=AUTH)).json()
        assert body["alio_notice"] == D.ALIO_UNREADABLE
