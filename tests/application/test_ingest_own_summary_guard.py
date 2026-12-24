"""적재가 사내 공시 요약문을 덮지 않는다 (ADR 0111) — 가짜 저장소·가짜 소스. 자료는 지어낸 것."""

import json
import logging
from dataclasses import asdict

from rra.application.usecases.ingest_sources import IngestRefusal, IngestSources
from rra.domain.models import Document
from tests.fakes import FakeAckSource, FakeSource, InMemoryRepository

TITLE = "가상 선로 점검 로봇 시범 연구"
SAME_ID = "alio:sum-0123456789abcdef"
OWN_SHA, ALIO_SHA = "0a" * 32, "b1c2d3e4" + "0" * 56


class RecordingRepository(InMemoryRepository):
    def __init__(self):
        super().__init__()
        self.upserts = []

    async def upsert(self, docs, chunks):
        self.upserts.append([d.doc_id for d in docs])
        await super().upsert(docs, chunks)


def own_doc(body="사내 공시 요약문 본문", *, doc_id=SAME_ID, title=TITLE, sha=OWN_SHA) -> Document:
    return Document(
        doc_id=doc_id,
        source="alio",
        doc_type="internal_report",
        title=title,
        body=body,
        orgs=["korail"],
        text_basis="summary",
        raw={"origin": "own_docs", "sha256": sha, "disclosed": True},
    )


def alio_doc(
    body="알리오 상세 페이지 복사본 " * 30,
    *,
    doc_id=SAME_ID,
    title=TITLE,
    sha=ALIO_SHA,
    basis="summary",
) -> Document:
    return Document(
        doc_id=doc_id,
        source="alio",
        doc_type="internal_report",
        title=title,
        body=body,
        orgs=["korail"],
        text_basis=basis,
        raw={"sha256": sha, "catalog_matched": False},
    )


def raw(doc: Document, file: str | None = None) -> dict:
    """가짜 소스의 raw — 문서 칸 그대로. `_file` 은 파일 소스가 싣는 inbox 경로."""
    out = doc.model_dump(mode="json")
    if file:
        out["_file"] = f"/srv/inbox/alio_summary/{file}"
    return out


class FileFakeSource(FakeAckSource):
    """파일 소스 흉내 — raw 의 `_file` 은 정규화에 쓰지 않는다."""

    def normalize(self, raw):
        return Document.model_validate({k: v for k, v in raw.items() if not k.startswith("_")})


async def seeded(*docs: Document) -> RecordingRepository:
    repo = RecordingRepository()
    await repo.upsert(list(docs), [])
    repo.upserts.clear()
    return repo


# ① 사내 요약문이 저장된 뒤 같은 제목의 알리오 요약 글
async def test_alio_summary_does_not_overwrite_stored_own_summary(caplog):
    stored = own_doc()
    repo = await seeded(stored)
    incoming = raw(alio_doc(), "가상 선로 점검 로봇.txt")
    src = FileFakeSource("alio_summary", [incoming])
    with caplog.at_level(logging.WARNING, logger="rra.ingest"):
        report = await IngestSources([src], repo)()

    kept = await repo.get_document(SAME_ID)
    assert kept == stored  # 저장된 문서 그대로 — raw.origin 유지·본문 불변
    assert kept.raw["origin"] == "own_docs" and kept.body == "사내 공시 요약문 본문"
    assert repo.upserts == []  # 아무것도 쓰지 않았다
    assert report.stored == 0 and report.kept_existing == 0 and report.deduped == 0
    assert report.refused == {"alio_summary": 1}
    assert report.refusals == [
        IngestRefusal(
            source="alio_summary",
            doc_id=SAME_ID,
            stage="stored",
            ref="sha256:b1c2d3e4",
            file="가상 선로 점검 로봇.txt",
        )
    ]
    assert src.acked == []  # 처리 완료로 넘기지 않는다 — inbox 에 남는다
    assert report.failed == {}

    # 로그에는 가리킴만 — 제목·파일 이름·본문 없음 (보안 D)
    [record] = caplog.records
    message = record.getMessage()
    assert message == (
        f"ingest.refused_own_summary source=alio_summary ref=sha256:b1c2d3e4 doc={SAME_ID}"
        " stage=stored"
    )
    assert "가상" not in message and "로봇" not in message and "복사본" not in message


# ② 같은 묶음
async def test_own_summary_wins_inside_one_batch_in_any_source_order():
    for order in ("own_first", "alio_first"):
        own_src = FakeAckSource("own_docs", [raw(own_doc("짧은 사내 요약"))])
        alio_src = FileFakeSource("alio_summary", [raw(alio_doc(), "a.txt")])
        sources = [own_src, alio_src] if order == "own_first" else [alio_src, own_src]
        repo = RecordingRepository()
        report = await IngestSources(sources, repo)()

        stored = await repo.get_document(SAME_ID)
        assert stored.raw["origin"] == "own_docs" and stored.body == "짧은 사내 요약"
        assert report.stored == 1 and report.deduped == 0 and report.kept_existing == 0
        assert report.refused == {"alio_summary": 1}
        [refusal] = report.refusals
        assert refusal.stage == "batch" and refusal.doc_id == SAME_ID
        assert refusal.file == "a.txt"
        assert len(own_src.acked) == 1 and alio_src.acked == []


# ③ 다시 적재해도 같은 결과
async def test_refusal_repeats_on_every_run_and_store_stays_the_same():
    stored = own_doc()
    repo = await seeded(stored)
    src = FileFakeSource("alio_summary", [raw(alio_doc(), "a.txt")])
    ingest = IngestSources([src], repo)
    first = await ingest()
    second = await ingest()
    assert first == second and first.refused == {"alio_summary": 1}
    assert await repo.get_document(SAME_ID) == stored
    assert repo.upserts == [] and src.acked == []


# ④ 사내 요약문 재적재는 덮는다
async def test_own_summary_reingest_replaces_stored_own_summary():
    repo = await seeded(own_doc("옛 사내 요약"))
    src = FakeAckSource("own_docs", [raw(own_doc("고친 사내 요약"))])
    report = await IngestSources([src], repo)()
    assert report.stored == 1 and report.refused == {} and report.refusals == []
    assert (await repo.get_document(SAME_ID)).body == "고친 사내 요약"
    assert len(src.acked) == 1


# ⑤ 알리오 요약이 먼저 있고 사내가 뒤에 오면 사내가 덮는다 (종전)
async def test_own_summary_replaces_stored_alio_summary():
    repo = await seeded(alio_doc())
    src = FakeAckSource("own_docs", [raw(own_doc())])
    report = await IngestSources([src], repo)()
    assert report.stored == 1 and report.refused == {}
    assert (await repo.get_document(SAME_ID)).raw["origin"] == "own_docs"
    assert len(src.acked) == 1


# ⑥ 거절과 정상 문서가 섞인 묶음
async def test_refused_and_normal_documents_in_one_batch():
    repo = await seeded(own_doc())
    refused = raw(alio_doc(), "refused.txt")
    normal = raw(
        alio_doc(
            "다른 과제의 알리오 요약",
            doc_id="alio:sum-9999999999999999",
            title="가상 전차선 마모 예측 연구",
            sha="e5" * 32,
        ),
        "normal.txt",
    )
    paper = Document(
        doc_id="openalex:W9",
        source="openalex",
        doc_type="paper",
        title="Made-up paper",
        doi="10.9/z",
    )
    src = FileFakeSource("alio_summary", [refused, normal])
    other = FakeSource("openalex", [paper.model_dump(mode="json")])
    report = await IngestSources([src, other], repo)()

    assert report.normalized == {"alio_summary": 2, "openalex": 1}
    assert report.stored == 2 and report.refused == {"alio_summary": 1}
    assert repo.upserts == [["alio:sum-9999999999999999", "openalex:W9"]]
    assert (await repo.get_document(SAME_ID)).raw["origin"] == "own_docs"
    assert src.acked == [normal]  # 거절된 raw 만 빠진다
    assert report.failed == {}
    # 세는 칸이 겹치지 않는다: 정규화 = 저장 + 중복 제거 + 원문 보존 + 거절
    assert sum(report.normalized.values()) == (
        report.stored + report.deduped + report.kept_existing + sum(report.refused.values())
    )


async def test_shorter_duplicate_of_a_refused_file_is_refused_too_not_acknowledged():
    """같은 제목의 알리오 요약 글 둘 — 긴 쪽만 거절되고 짧은 쪽이 '중복'으로 처리 완료되면
    조용히 사라진다. 둘 다 거절로 남긴다."""
    repo = await seeded(own_doc())
    long_raw = raw(alio_doc("긴 알리오 요약 " * 40), "long.txt")
    short_raw = raw(alio_doc("짧은 알리오 요약", sha="f6" * 32), "short.txt")
    src = FileFakeSource("alio_summary", [long_raw, short_raw])
    report = await IngestSources([src], repo)()
    assert report.refused == {"alio_summary": 2} and report.deduped == 0
    assert [r.file for r in report.refusals] == ["long.txt", "short.txt"]
    assert src.acked == [] and repo.upserts == []


async def test_refused_document_does_not_displace_another_document_in_the_batch():
    """저장된 사내 요약문을 덮게 될 문서는 dedup 에 들지 않는다 — 같은 제목의 다른 번호 문서
    (공시 목록과 짝이 맞은 알리오 요약)를 밀어낸 뒤 자신도 거절되면 아무것도 남지 않는다."""
    repo = await seeded(own_doc())
    unmatched = raw(alio_doc("긴 알리오 요약 " * 40), "unmatched.txt")
    matched = raw(
        alio_doc("짧은 알리오 요약", doc_id="alio:2026-0001", sha="a7" * 32), "2026-0001.txt"
    )
    src = FileFakeSource("alio_summary", [unmatched, matched])
    report = await IngestSources([src], repo)()
    assert report.stored == 1 and repo.upserts == [["alio:2026-0001"]]
    assert report.refused == {"alio_summary": 1} and report.refusals[0].file == "unmatched.txt"
    assert src.acked == [matched]
    assert (await repo.get_document(SAME_ID)).raw["origin"] == "own_docs"


async def _stored_after(*runs) -> dict[str, tuple[str, str]]:
    """runs = 적재 한 번에 넣을 [(소스 이름, 문서)] 묶음들 → 끝난 뒤 저장된 {번호: (근거, 본문)}."""
    repo = RecordingRepository()
    for batch in runs:
        sources = [FakeAckSource(name, [raw(d)]) for name, d in batch]
        report = await IngestSources(sources, repo)()
        assert report.refused == {} and report.deduped == 0 and report.kept_existing == 0
        assert all(len(src.acked) == 1 for src in sources)  # 모두 저장됐으니 처리 완료
    return {k: (d.text_basis, d.body) for k, d in repo.docs.items()}


async def test_other_number_documents_ingested_together_equal_ingested_separately():
    """같은 제목·다른 번호(공시 번호로 짝이 맞은 알리오 요약, 알리오 원문) — 따로 적재하면 사내
    요약문과 나란히 저장된다. 함께 적재해도, 어느 순서로 넣어도 저장 결과가 같아야 한다."""
    own = ("own_docs", own_doc("짧은 사내 요약"))
    for other in (
        ("alio_summary", alio_doc(doc_id="alio:2026-0001")),  # 긴 요약
        ("alio", alio_doc("원문 본문", doc_id="alio:2026-0001", basis="full_text")),
        ("alio", alio_doc("아주 짧다", doc_id="alio:2026-0001", basis="abstract")),
    ):
        separately = await _stored_after([own], [other])
        assert set(separately) == {SAME_ID, "alio:2026-0001"}
        assert separately[SAME_ID] == ("summary", "짧은 사내 요약")
        assert await _stored_after([other], [own]) == separately
        assert await _stored_after([own, other]) == separately  # 함께 = 따로
        assert await _stored_after([other, own]) == separately


async def test_own_summary_is_stored_and_reported_nothing_when_full_text_shares_the_batch():
    """전: 원문이 남고 사내 요약문은 보고 없이 빠진 채 폴더만 처리 완료로 갔다."""
    own_src = FakeAckSource("own_docs", [raw(own_doc())])
    full = alio_doc("원문 본문", doc_id="alio:2026-0001", basis="full_text")
    full_src = FakeAckSource("alio", [raw(full)])
    repo = RecordingRepository()
    report = await IngestSources([full_src, own_src], repo)()
    assert repo.upserts == [["alio:2026-0001", SAME_ID]]
    assert report.stored == 2 and report.deduped == 0
    assert report.refused == {} and report.refusals == []
    assert len(own_src.acked) == 1 and len(full_src.acked) == 1
    assert (await repo.get_document(SAME_ID)).raw["origin"] == "own_docs"


async def test_full_text_with_another_number_is_stored_beside_stored_own_summary():
    repo = await seeded(own_doc())
    full = alio_doc("원문 본문", doc_id="alio:2026-0001", basis="full_text")
    report = await IngestSources([FakeAckSource("alio", [raw(full)])], repo)()
    assert report.stored == 1 and report.refused == {}
    assert (await repo.get_document(SAME_ID)).raw["origin"] == "own_docs"


# 번호가 같으면 어느 소스에서 왔든, 근거 수준이 무엇이든 거절
async def test_same_number_document_from_any_source_is_refused_at_both_stages():
    for name, basis in (
        ("alio", "full_text"),
        ("korail_web", "summary"),
        ("scienceon", "abstract"),
    ):
        incoming = alio_doc("다른 소스가 낸 같은 번호 문서 " * 20, basis=basis)

        repo = await seeded(own_doc())  # 저장된 사내 요약문
        src = FileFakeSource(name, [raw(incoming, "x.bin")])
        report = await IngestSources([src], repo)()
        assert report.refused == {name: 1} and report.stored == 0 and report.kept_existing == 0
        assert report.refusals[0].stage == "stored" and report.refusals[0].source == name
        assert src.acked == [] and repo.upserts == []
        assert (await repo.get_document(SAME_ID)).raw["origin"] == "own_docs"

        repo = RecordingRepository()  # 같은 묶음의 사내 요약문
        src = FileFakeSource(name, [raw(incoming, "x.bin")])
        own_src = FakeAckSource("own_docs", [raw(own_doc())])
        report = await IngestSources([src, own_src], repo)()
        assert report.refused == {name: 1} and report.refusals[0].stage == "batch"
        assert repo.upserts == [[SAME_ID]] and src.acked == [] and len(own_src.acked) == 1
        assert (await repo.get_document(SAME_ID)).raw["origin"] == "own_docs"


# 번호는 같고 제목(동일성 키)이 다른 문서 — 저장소에서 번호가 부딪혀 적재 전체가 죽던 경우
class StrictRepository(RecordingRepository):
    """실제 저장소처럼 한 번의 upsert 에 같은 번호가 둘이면 실패한다(청크 번호가 겹친다)."""

    async def upsert(self, docs, chunks):
        ids = [d.doc_id for d in docs]
        if len(ids) != len(set(ids)):
            raise RuntimeError("UNIQUE constraint failed")
        await super().upsert(docs, chunks)


async def test_same_number_with_another_title_in_one_batch_is_refused_not_a_crash():
    headed = alio_doc(title=f"요 약 문 1. 연구 제목 {TITLE}")  # 사내 문서만 머리를 뗀다 → 키가 다름
    for order in (0, 1):
        alio_src = FileFakeSource("alio_summary", [raw(headed, "a.txt")])
        own_src = FakeAckSource("own_docs", [raw(own_doc())])
        repo = StrictRepository()
        sources = [alio_src, own_src] if order else [own_src, alio_src]
        report = await IngestSources(sources, repo)()
        assert repo.upserts == [[SAME_ID]] and report.stored == 1
        assert report.refused == {"alio_summary": 1} and report.refusals[0].stage == "batch"
        assert alio_src.acked == [] and len(own_src.acked) == 1
        assert (await repo.get_document(SAME_ID)).raw["origin"] == "own_docs"


async def test_same_number_with_different_titles_keeps_one_when_no_own_summary_is_involved():
    """사내 요약문이 끼지 않은 같은 번호·다른 제목(지어낸 경우) — 예외로 죽지 않고 하나만 남긴다
    (근거 수준이 높은 쪽). 다른 쪽은 중복 제거로 센다. 거절이 아니다."""
    summary = alio_doc(doc_id="alio:2026-0001", title="가상 차륜 마모 연구")
    full = alio_doc(
        "원문", doc_id="alio:2026-0001", title="가상 차륜 마모 연구 보고서", basis="full_text"
    )
    s_src = FakeAckSource("alio_summary", [raw(summary)])
    f_src = FakeAckSource("alio", [raw(full)])
    repo = StrictRepository()
    report = await IngestSources([s_src, f_src], repo)()
    assert repo.upserts == [["alio:2026-0001"]] and report.stored == 1 and report.deduped == 1
    assert report.refused == {} and len(s_src.acked) == 1 and len(f_src.acked) == 1
    assert (await repo.get_document("alio:2026-0001")).text_basis == "full_text"


async def test_refusal_without_file_or_hash_points_at_the_document_number():
    repo = await seeded(own_doc())
    plain = alio_doc().model_copy(update={"raw": {}})
    report = await IngestSources([FakeSource("alio_summary", [raw(plain)])], repo)()
    [refusal] = report.refusals
    assert refusal.ref == SAME_ID and refusal.file is None


async def test_long_file_name_is_shortened_but_keeps_its_extension():
    repo = await seeded(own_doc())
    incoming = raw(alio_doc())
    incoming["_file"] = "/srv/inbox/alio_summary/" + "가" * 300 + ".txt"
    report = await IngestSources([FileFakeSource("alio_summary", [incoming])], repo)()
    name = report.refusals[0].file
    assert len(name) == 120 and name.endswith("….txt") and name.startswith("가" * 100)


async def test_file_name_drops_the_folder_and_control_characters():
    repo = await seeded(own_doc())
    incoming = raw(alio_doc())
    incoming["_file"] = "/srv/data/inbox/alio_summary/가상\x1b[31m 과제.txt"
    report = await IngestSources([FileFakeSource("alio_summary", [incoming])], repo)()
    [refusal] = report.refusals
    assert refusal.file == "가상 [31m 과제.txt"
    assert "/srv" not in json.dumps(asdict(report), ensure_ascii=False)


async def test_report_with_refusals_serializes_to_json():
    repo = await seeded(own_doc())
    src = FileFakeSource("alio_summary", [raw(alio_doc(), "a.txt")])
    report = await IngestSources([src], repo)()
    data = json.loads(json.dumps(asdict(report), ensure_ascii=False))
    assert data["refused"] == {"alio_summary": 1}
    assert data["refusals"] == [
        {
            "source": "alio_summary",
            "doc_id": SAME_ID,
            "stage": "stored",
            "ref": "sha256:b1c2d3e4",
            "file": "a.txt",
        }
    ]
    assert TITLE not in json.dumps(data, ensure_ascii=False)  # 제목은 싣지 않는다
