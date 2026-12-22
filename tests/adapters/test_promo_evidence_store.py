"""공개 확인의 근거 기록 파일과 켬 목록의 옛 꼴 (ADR 0107).

- 근거 기록(`disclosure_evidence.json`): 700/600·원자적 쓰기·깨진 파일은 옮기고 그 쓰기 거절,
  알리오 항목의 제목은 없다.
- 켬 목록(`disclosure_ok.json`)의 꼴은 바뀌지 않았다 — 새 코드가 여러 건을 쓴 파일을 직전 운영 버전
  (15cac56)의 파서가 그대로 읽는다. 그 파서를 아래에 옮겨 두었다(함수 하나 — 새 코드가 꼴을 바꾸면
  이 시험이 깨진다).
자료는 모두 지어낸 것이다.
"""

from __future__ import annotations

import json
import re
import stat

import pytest

from rra.adapters.fake.promo import MemoryDisclosureEvidence, MemoryDisclosureOk
from rra.adapters.promo import FileDisclosureEvidence, FileDisclosureOk
from rra.application.ports.promo_disclosure import (
    DisclosureEvidencePort,
    DisclosureOkPort,
    DisclosureStoreBroken,
)
from rra.domain.models.promo_disclosure import AlioRef, DisclosureEvidence

REF = AlioRef(kind="catalog", id="A-2024-7", number="A-2024-7", year=2024, basis="published")
OPEN = DisclosureEvidence(source="alio", status="open", alio=REF, at="2026-12-22")
CLOSED = DisclosureEvidence(source="alio", status="closed", alio=REF, at="2026-12-22")
ADMIN = DisclosureEvidence(source="admin", status="open", at="2026-12-22")


def mode(path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


# ── 직전 운영 버전(15cac56)의 켬 목록 파서 — 옮겨 온 그대로 ─────────────
_OLD_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_OLD_DOC_ID = re.compile(r"[A-Za-z0-9_\-]{1,40}:[^\s/\\]{1,160}")


class _OldBroken(ValueError):
    pass


def old_parse(text: str) -> dict[str, str]:
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
        raise _OldBroken("모양")
    out: dict[str, str] = {}
    for key, day in data["items"].items():
        if not (isinstance(key, str) and _OLD_DOC_ID.fullmatch(key)):
            raise _OldBroken("번호")
        if not (isinstance(day, str) and _OLD_DAY.fullmatch(day)):
            raise _OldBroken("날짜")
        out[key] = day
    return out


def test_the_ok_file_written_by_new_code_is_read_by_the_previous_parser(tmp_path):
    folder = tmp_path / "promo"
    ok, evidence = FileDisclosureOk(folder), FileDisclosureEvidence(folder)
    ok.set("alio:own-1", True, "2026-12-21")  # 한 건(처음 방식)
    ok.set_many({"alio:own-2": True, "alio:own-3": True, "alio:own-1": True}, "2026-12-22")
    ok.set_many({"alio:own-3": False, "alio:own-9": False}, "2026-12-23")
    evidence.put({"alio:own-2": OPEN, "alio:own-4": CLOSED})  # 근거 기록은 다른 파일이다
    text = ok.path.read_text("utf-8")
    assert old_parse(text) == {"alio:own-1": "2026-12-21", "alio:own-2": "2026-12-22"}
    assert json.loads(text) == {  # 꼴: version + items{번호: 날짜} 뿐
        "version": 1,
        "items": {"alio:own-1": "2026-12-21", "alio:own-2": "2026-12-22"},
    }
    # 잠긴(알리오 비공개) 요약문은 켬 목록에 없다 — 옛 코드에서도 기본 제외 그대로
    assert "alio:own-4" not in old_parse(text)
    assert sorted(p.name for p in folder.iterdir() if not p.name.startswith(".")) == [
        "disclosure_evidence.json",
        "disclosure_ok.json",
    ]


def test_set_many_is_one_write_and_keeps_the_first_day(tmp_path):
    ok = FileDisclosureOk(tmp_path / "promo")
    assert isinstance(ok, DisclosureOkPort) and isinstance(MemoryDisclosureOk(), DisclosureOkPort)
    assert ok.set_many({"alio:a": True, "alio:b": True}, "2026-12-21") == {
        "alio:a": "2026-12-21",
        "alio:b": "2026-12-21",
    }
    assert ok.set_many({"alio:a": True, "alio:b": False}, "2026-12-22") == {"alio:a": "2026-12-21"}
    with pytest.raises(ValueError, match="모양"):
        ok.set_many({"x y": True}, "2026-12-22")
    with pytest.raises(ValueError, match="모양"):
        ok.set_many({"alio:a": True}, "어제")
    ok.path.write_text("{", "utf-8")
    with pytest.raises(DisclosureStoreBroken):
        ok.set_many({"alio:a": True}, "2026-12-22")
    assert ok.broken and not ok.path.exists()


# ── 근거 기록 파일 ─────────────────────────────────────────
def test_evidence_put_load_and_permissions(tmp_path):
    folder = tmp_path / "promo"
    store = FileDisclosureEvidence(folder)
    assert isinstance(store, DisclosureEvidencePort)
    assert isinstance(MemoryDisclosureEvidence(), DisclosureEvidencePort)
    assert store.load() == {}
    store.check()  # 없는 파일은 깨진 것이 아니다
    assert store.put({"alio:own-1": OPEN, "alio:own-2": CLOSED, "alio:own-3": ADMIN}) == {
        "alio:own-1": OPEN,
        "alio:own-2": CLOSED,
        "alio:own-3": ADMIN,
    }
    store.put({"alio:own-3": None, "alio:own-9": None})  # 지움(없는 것은 그냥 지나간다)
    again = FileDisclosureEvidence(folder)
    assert again.load() == {"alio:own-1": OPEN, "alio:own-2": CLOSED}
    assert mode(folder) == 0o700 and mode(store.path) == 0o600
    data = json.loads(store.path.read_text("utf-8"))
    assert data["items"]["alio:own-1"] == {
        "source": "alio",
        "status": "open",
        "alio": {
            "kind": "catalog",
            "id": "A-2024-7",
            "number": "A-2024-7",
            "year": 2024,
            "basis": "published",
        },
        "at": "2026-12-22",
    }
    assert "title" not in store.path.read_text("utf-8")  # 알리오 항목의 제목은 저장하지 않는다
    assert not [p for p in folder.iterdir() if p.name.endswith(".tmp")]
    with pytest.raises(ValueError, match="모양"):
        store.put({"x y": OPEN})


@pytest.mark.parametrize(
    "text",
    [
        "{not json",
        "[]",
        '{"items": []}',
        '{"items": {"alio:x": 3}}',
        '{"items": {"alio:x": {"source": "someone", "status": "open"}}}',
        '{"items": {"alio:x": {"source": "alio", "status": "maybe"}}}',
        '{"items": {"x y": {"source": "admin", "status": "open"}}}',
    ],
)
def test_broken_evidence_is_moved_aside_and_the_write_is_refused(tmp_path, text):
    folder = tmp_path / "promo"
    folder.mkdir()
    (folder / "disclosure_evidence.json").write_text(text, "utf-8")
    store = FileDisclosureEvidence(folder)
    with pytest.raises(DisclosureStoreBroken, match="evidence"):
        store.put({"alio:own-1": OPEN})
    assert store.broken and not store.path.exists()
    moved = [p for p in folder.iterdir() if p.name.startswith("disclosure_evidence.json.broken-")]
    assert len(moved) == 1 and moved[0].read_text("utf-8") == text
    assert mode(moved[0]) == 0o600
    # 옮긴 뒤에는 빈 기록에서 다시 쓸 수 있고, 다시 써지면 안내를 거둔다
    assert store.put({"alio:own-1": OPEN}) == {"alio:own-1": OPEN}
    assert store.broken is False


def test_broken_evidence_reads_as_empty_and_check_refuses(tmp_path):
    folder = tmp_path / "promo"
    folder.mkdir()
    (folder / "disclosure_evidence.json").write_text("{", "utf-8")
    store = FileDisclosureEvidence(folder)
    assert store.load() == {} and store.broken  # 잠금이 풀려도 기본 제외는 그대로다
    (folder / "disclosure_evidence.json").write_text("{", "utf-8")
    with pytest.raises(DisclosureStoreBroken):
        store.check()
    assert not store.path.exists()
    # 켬 목록은 건드리지 않았다
    assert not (folder / "disclosure_ok.json").exists()
