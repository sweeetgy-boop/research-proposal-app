"""`rra ingest` — 사내 공시 요약문을 덮게 되어 넣지 않은 문서 보고 (ADR 0111). 자료는 지어낸 것."""

import json
import logging

from rra.application.usecases.ingest_sources import IngestRefusal, IngestReport, IngestSources
from rra.domain.models import Document
from rra.entrypoints import cli
from tests.fakes import FakeAckSource, InMemoryRepository

TITLE = "가상 선로 점검 로봇 시범 연구"
SAME_ID = "alio:sum-0123456789abcdef"


class StubSource:
    source = "alio_summary"

    async def aclose(self):
        pass


def _stub(monkeypatch, report):
    async def ingest(query):
        return report

    monkeypatch.setattr("rra.composition.load_settings", lambda: None)
    monkeypatch.setattr("rra.composition.build_sources", lambda names, s: [StubSource()])
    monkeypatch.setattr("rra.composition.build_ingest", lambda settings, *, sources, limit: ingest)


def _refusal(**kw) -> IngestRefusal:
    base = {
        "source": "alio_summary",
        "doc_id": SAME_ID,
        "stage": "stored",
        "ref": "sha256:b1c2d3e4",
        "file": "가상 과제 상세.txt",
    }
    return IngestRefusal(**{**base, **kw})


def test_refused_count_items_and_how_to_fix_are_printed_and_exit_code_stays_ok(monkeypatch, capsys):
    report = IngestReport(
        fetched={"alio_summary": 3},
        normalized={"alio_summary": 3},
        skipped={"alio_summary": 0},
        refused={"alio_summary": 2},
        refusals=[_refusal(), _refusal(stage="batch", file="둘째.txt", ref="sha256:0000aaaa")],
        stored=1,
        chunks=2,
    )
    _stub(monkeypatch, report)
    assert cli.main(["ingest", "--source", "alio_summary"]) == cli.EXIT_OK  # 실패가 아니다
    captured = capsys.readouterr()
    assert "[alio_summary] 수집 3건, 정규화 3건, 건너뜀 0건" in captured.out
    assert "저장 1건 (중복 제거 0건, 사내 요약문 보호로 넣지 않음 2건), 청크 2개" in captured.out
    err = captured.err.splitlines()
    assert err[0] == "사내 공시 요약문을 덮게 되어 넣지 않았습니다: 2건"
    assert err[1] == (
        "  - [alio_summary] 파일 가상 과제 상세.txt (sha256:b1c2d3e4)"
        " — 저장된 사내 공시 요약문과 문서 번호가 같습니다"
    )
    assert err[2] == (
        "  - [alio_summary] 파일 둘째.txt (sha256:0000aaaa)"
        " — 함께 적재한 사내 공시 요약문과 문서 번호가 같습니다"
    )
    assert "inbox 에 그대로" in err[3] and "다음 적재에서도 다시 알립니다" in err[3]
    assert "치우거나 이름을 바꾸기 전까지" in err[3]  # 작은 --limit 에서는 이 파일이 줄을 막는다
    assert (
        "공시 목록(CSV)" in err[4] and "<공시 번호>.txt" in err[4] and "따로 들어갑니다" in err[4]
    )
    assert len(err) == 5


def test_item_without_file_shows_reference_and_control_characters_are_removed(monkeypatch, capsys):
    items = [
        _refusal(file=None, ref=SAME_ID, source="scienceon"),
        _refusal(file="나쁜\x1b[31m이름.txt"),
    ]
    _stub(monkeypatch, IngestReport(refused={"scienceon": 1, "alio_summary": 1}, refusals=items))
    cli.main(["ingest", "--source", "alio_summary"])
    err = capsys.readouterr().err
    assert f"  - [scienceon] 문서 {SAME_ID} — " in err
    assert "\x1b" not in err


def test_inbox_and_rename_lines_appear_only_when_a_refused_item_came_from_a_file(
    monkeypatch, capsys
):
    """파일에서 오지 않은 문서뿐이면 'inbox 에 그대로'·'파일 이름을 바꾸면' 은 맞지 않는 말이다."""
    only = _refusal(file=None, ref=SAME_ID, source="scienceon")
    _stub(monkeypatch, IngestReport(refused={"scienceon": 1}, refusals=[only]))
    assert cli.main(["ingest", "--source", "alio_summary"]) == cli.EXIT_OK
    err = capsys.readouterr().err.splitlines()
    assert err == [
        "사내 공시 요약문을 덮게 되어 넣지 않았습니다: 1건",
        f"  - [scienceon] 문서 {SAME_ID} — 저장된 사내 공시 요약문과 문서 번호가 같습니다",
    ]


def test_no_refusals_prints_nothing_extra(monkeypatch, capsys):
    _stub(monkeypatch, IngestReport(stored=2, chunks=4))
    assert cli.main(["ingest", "--source", "alio_summary"]) == cli.EXIT_OK
    captured = capsys.readouterr()
    assert "저장 2건 (중복 제거 0건), 청크 4개" in captured.out
    assert captured.err == ""


def test_json_output_carries_refused_and_refusals(monkeypatch, capsys):
    _stub(monkeypatch, IngestReport(refused={"alio_summary": 1}, refusals=[_refusal()]))
    assert cli.main(["ingest", "--source", "alio_summary", "--json"]) == cli.EXIT_OK
    data = json.loads(capsys.readouterr().out)
    assert data["refused"] == {"alio_summary": 1}
    assert data["refusals"] == [
        {
            "source": "alio_summary",
            "doc_id": SAME_ID,
            "stage": "stored",
            "ref": "sha256:b1c2d3e4",
            "file": "가상 과제 상세.txt",
        }
    ]


def test_real_usecase_through_cli_shows_file_name_on_terminal_but_not_in_logs(
    monkeypatch, capsys, caplog
):
    """가짜 저장소 + 실제 유스케이스를 CLI 로 — 터미널에는 파일 이름, 로그에는 가리킴만."""

    def doc(body, raw):
        return Document(
            doc_id=SAME_ID,
            source="alio",
            doc_type="internal_report",
            title=TITLE,
            body=body,
            text_basis="summary",
            raw=raw,
        )

    repo = InMemoryRepository()
    repo.seed([doc("사내 공시 요약문", {"origin": "own_docs", "sha256": "0a" * 32})], [])
    alio = doc("알리오 요약 글 " * 30, {"sha256": "b1c2d3e4" + "0" * 56})
    incoming = alio.model_dump(mode="json")

    class Source(FakeAckSource):
        async def search(self, query, limit):
            return [{**incoming, "_file": "/srv/inbox/alio_summary/가상 과제 상세.txt"}]

        def normalize(self, raw):
            return Document.model_validate({k: v for k, v in raw.items() if k != "_file"})

        async def aclose(self):
            pass

    src = Source("alio_summary", [])
    monkeypatch.setattr("rra.composition.load_settings", lambda: None)
    monkeypatch.setattr("rra.composition.build_sources", lambda names, s: [src])
    monkeypatch.setattr(
        "rra.composition.build_ingest",
        lambda settings, *, sources, limit: IngestSources(sources, repo, limit=limit),
    )
    with caplog.at_level(logging.DEBUG):
        assert cli.main(["ingest", "--source", "alio_summary"]) == cli.EXIT_OK

    captured = capsys.readouterr()
    assert "사내 공시 요약문을 덮게 되어 넣지 않았습니다: 1건" in captured.err
    assert "파일 가상 과제 상세.txt (sha256:b1c2d3e4)" in captured.err
    assert "/srv/inbox" not in captured.err + captured.out  # 경로는 내지 않는다
    assert TITLE not in captured.err + captured.out  # 제목은 어디에도 없다
    assert repo.docs[SAME_ID].raw["origin"] == "own_docs" and src.acked == []
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "ingest.refused_own_summary" in logged and "sha256:b1c2d3e4" in logged
    assert "가상" not in logged and "상세" not in logged and "알리오 요약 글" not in logged
