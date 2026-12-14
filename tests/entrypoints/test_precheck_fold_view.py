"""② 표시 범위 (ADR 0081) — 응답의 행마다 fold·why·match·widened. 차단 표시는 그대로."""

from __future__ import annotations

from rra.domain.models import OverlapAlert
from rra.entrypoints.views import alerts_payload


def alert(doc_id: str, **kw) -> OverlapAlert:
    base = {"doc_id": doc_id, "title": "과제", "tier": "national_rnd", "similarity": 0.86}
    return OverlapAlert(**{**base, "blocking": False, **kw})


def test_rows_carry_fold_reason_and_match_and_blocking_is_untouched():
    rows = [
        alert("ntis:1", blocking=True, rule_blocking=True, weak=True, keywords=["비둘기"]),
        alert("ntis:2", weak=True, rerank_score=0.03, match="겹친 문장.", widened=True),
        alert("ntis:3", weak=True, judgment="partial"),
        alert("own:4", weak=False, thin=True, keywords=["에너지"]),
    ]
    out = alerts_payload(rows, clean=lambda s: s.replace("문장", "글"))
    assert out["blocking"] is True
    got = {r["doc_id"]: r for r in out["alerts"]}
    assert [got[i]["fold"] for i in ("ntis:1", "ntis:2", "ntis:3", "own:4")] == [
        False,  # 차단 행은 접지 않는다
        True,
        False,  # AI 가 일부 겹침으로 본 행
        False,
    ]
    assert [got[i]["blocking"] for i in ("ntis:1", "ntis:2")] == [True, False]
    assert got["ntis:1"]["why"] == "겹친 핵심어: 비둘기"
    assert got["ntis:2"]["why"].startswith("겹친 핵심어 없음")
    assert got["ntis:2"]["match"] == "겹친 글."  # 문서 글은 정리 함수를 거쳐 나간다
    assert (got["ntis:2"]["widened"], got["ntis:1"]["widened"]) == (True, False)
    assert "제목과 몇 줄뿐인 기록" in got["own:4"]["why"]


def test_old_alerts_without_the_new_fields_are_shown_as_before():
    out = alerts_payload([alert("ntis:1", keywords=["궤도"])])
    (row,) = out["alerts"]
    assert (row["fold"], row["match"], row["widened"]) == (False, "", False)
