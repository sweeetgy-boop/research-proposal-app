"""곁기록(비용·AI 가 쓴 글) — 파일과 메모리가 같은 약속을 지킨다 (ADR 0153)."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from rra.adapters.periodicals.file_store import FilePeriodicalStore
from rra.adapters.periodicals.records import FilePeriodicalRecords, MemoryPeriodicalRecords
from rra.application.ports.periodical_records import PeriodicalRecordsPort
from rra.application.ports.periodical_store import PeriodicalUnreadable
from rra.domain.models.periodical_records import AiText, Payment, StepRun, Trail

W = "weekly-20270104"


def paid(n: int = 1, **update) -> Payment:
    row = {"at": f"2027-01-0{n}T00:00:00+00:00", "issue": W, "kind": "write", "usd": n / 10}
    return Payment(**{**row, **update})


@pytest.fixture(params=["file", "memory"])
def book(request, tmp_path):
    if request.param == "file":
        return FilePeriodicalRecords(tmp_path / "periodicals")
    return MemoryPeriodicalRecords()


def test_payments_are_only_added_and_come_back_in_order(book):
    assert isinstance(book, PeriodicalRecordsPort)
    assert book.payments() == ([], 0)
    for n in (1, 2, 3):
        book.pay(paid(n))
    assert book.payments() == ([paid(1), paid(2), paid(3)], 0)


def test_a_trail_is_empty_until_kept(book):
    assert book.trail(W) == Trail()
    kept = Trail(
        texts={"lead.title": AiText(lines=["지어낸 제목"], step="write", at="1")},
        steps=[StepRun(kind="write", status="done", seconds=3)],
    )
    book.save_trail(W, kept)
    assert book.trail(W) == kept


def test_a_payment_file_holds_no_words_and_nobody(tmp_path):
    book = FilePeriodicalRecords(tmp_path)
    book.pay(paid())
    path = tmp_path / "payments.jsonl"
    assert set(json.loads(path.read_text())) == {"at", "issue", "kind", "usd", "unpriced"}
    assert path.stat().st_mode & 0o777 == 0o600


def test_a_line_torn_by_a_crash_is_counted_and_does_not_spoil_the_next(tmp_path):
    book = FilePeriodicalRecords(tmp_path)
    book.pay(paid(1))
    with (tmp_path / "payments.jsonl").open("a") as f:
        f.write('{"at": "2027')
    book.pay(paid(2))
    assert book.payments() == ([paid(1), paid(2)], 1)


def test_two_programs_writing_at_once_lose_nothing(tmp_path):
    books = [FilePeriodicalRecords(tmp_path) for _ in range(4)]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda n: books[n % 4].pay(paid(1 + n % 9)), range(80)))
    rows, broken = books[0].payments()
    assert (len(rows), broken) == (80, 0)


def test_a_broken_trail_says_so_and_the_issue_store_does_not_mind(tmp_path):
    book = FilePeriodicalRecords(tmp_path)
    book.save_trail(W, Trail())
    (tmp_path / W / "trail.json").write_text("{")
    with pytest.raises(PeriodicalUnreadable):
        book.trail(W)
    assert FilePeriodicalStore(tmp_path).ids() == []  # 호가 아닌 폴더로 보지 않는다
