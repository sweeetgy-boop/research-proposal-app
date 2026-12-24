"""알리오 요약 글 적재가 같은 제목의 사내 공시 요약문을 덮지 않는다 (ADR 0111).

F단계 독립 검토가 함수 단위로 재현한 것을 시험으로 고정한다 — 실제 정규화 함수
(`alio.summary.normalize_summary`·`own.docs.normalize_own_summary`)와 실제 SQLite 저장소(임시 DB),
실제 inbox 폴더. 자료는 지어낸 것이다(과제명·기관 내용 모두 가상).
"""

import hashlib
import logging

import pytest

from rra.adapters.persistence import SQLiteDocumentRepository
from rra.adapters.sources.alio._inbox import inbox_status
from rra.adapters.sources.alio.summary import AlioSummarySource, normalize_summary
from rra.adapters.sources.own.docs import OwnDocsSource, normalize_own_summary, project_dirs
from rra.application.usecases.ingest_sources import IngestSources
from rra.domain.models import CatalogEntry
from rra.domain.rules.dedup import identity_key, is_own_summary, should_replace
from tests.fakes import DeterministicEmbedding, FakeCatalog

INSTITUTIONS = [{"code": "C0000", "name": "한국철도공사", "tag": "korail", "aliases": ["코레일"]}]
TITLE = "가상 선로 점검 로봇 시범 운영 연구"
HWP_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest"

# 공시완료 폴더의 공시용 요약문 (지어낸 글) — 원문공개 칸이 없는 서식
OWN_TEXT = f"""{TITLE}
1. 과제개요
◦ 과제유형 / 연구책임자 : 수시연구과제 / 기술연구처
◦ 연구기간 / 소요예산 : 2031. 3. 2. ~ 2031. 11. 28.(9개월) / 50백만원
2. 연구목적
◦ 가상 선로 구간의 점검 로봇 시범 운영 방안 마련
3. 연구내용
◦ 시범 구간 선정 기준 검토
4. 기대효과
◦ 점검 주기 단축
5. 활용계획
◦ 시범 운영 계획 수립"""

# 같은 과제의 알리오 상세 페이지 복사본 (지어낸 글) — 본문이 더 길다
ALIO_TEXT = f"""제목\t{TITLE}
기관명\t한국철도공사
발간일\t2032.01.15
연구기간·소요예산\t2031.03 ~ 2031.11 / 50,000천원
연구목적
가상 선로 구간에서 점검 로봇을 시범 운영하는 방안을 마련한다. 알리오 상세 페이지에는 사내 공시용
요약문보다 긴 설명이 실린다고 가정한 지어낸 글이다.
연구내용
1. 시범 구간 선정 기준 검토
2. 운영 절차 초안 작성
3. 점검 기록 양식 정리
기대효과\t점검 주기 단축과 기록 표준화
활용계획\t시범 운영 계획 수립에 활용
원문공개 여부\t공개
"""


def own_runner(text=OWN_TEXT):
    async def run(fd, fmt, lim):
        return {"text": text, "toc": [], "pages": None}

    return run


@pytest.fixture
def repo(tmp_path):
    r = SQLiteDocumentRepository(tmp_path / "db" / "rra.sqlite", DeterministicEmbedding())
    yield r
    r.close()


@pytest.fixture
def own_inbox(tmp_path):
    folder = tmp_path / "own_docs" / "2031" / "310302_가상 선로 점검 로봇"
    folder.mkdir(parents=True)
    (folder / "붙임2. 요약문(공시용).hwp").write_bytes(HWP_MAGIC)
    return tmp_path / "own_docs"


@pytest.fixture
def alio_inbox(tmp_path):
    d = tmp_path / "alio_summary"
    d.mkdir()
    return d


def own_source(inbox, limits, text=OWN_TEXT):
    return OwnDocsSource(inbox, limits=limits, institutions=INSTITUTIONS, runner=own_runner(text))


def alio_source(inbox, limits, catalog=None):
    return AlioSummarySource(inbox, limits=limits, institutions=INSTITUTIONS, catalog=catalog)


# ── 전제: 같은 기관·같은 제목이면 번호가 같아진다 ─────────
def test_premise_same_title_gives_the_same_number_and_the_old_rule_would_overwrite():
    own = normalize_own_summary(
        {"sha256": "0a" * 32, "fmt": "hwp", "lines": OWN_TEXT.splitlines(), "disclosed": True},
        institutions=INSTITUTIONS,
    )
    alio = normalize_summary(
        {"sha256": "b1" * 32, "lines": ALIO_TEXT.splitlines(), "catalog": None},
        institutions=INSTITUTIONS,
    )
    assert own.title == alio.title == TITLE and own.orgs == alio.orgs == ["korail"]
    assert own.doc_id == alio.doc_id and own.doc_id.startswith("alio:sum-")  # 전제
    assert identity_key(own) == identity_key(alio)
    assert own.text_basis == alio.text_basis == "summary" and len(alio.body) > len(own.body)
    assert is_own_summary(own) and not is_own_summary(alio)
    assert "origin" not in alio.raw  # 덮이면 사내 공시 요약문 표시가 사라진다
    # 근거 수준만 보는 종전 규칙이면 덮였다 — 지금은 막는다. 반대 방향은 그대로 된다
    assert not should_replace(own, alio)
    assert should_replace(alio, own)


# ── 적재: 사내 요약문이 저장된 뒤 같은 제목의 알리오 요약 글 ──
async def test_alio_summary_ingest_leaves_stored_own_summary_and_keeps_file_in_inbox(
    repo, own_inbox, alio_inbox, limits, caplog
):
    first = await IngestSources([own_source(own_inbox, limits)], repo)()
    assert first.stored == 1 and first.refused == {}
    assert project_dirs(own_inbox) == []  # 사내 폴더는 처리 완료로 옮겨졌다
    before = await repo.get_document(_own_id())
    assert before.raw["origin"] == "own_docs"

    name = "가상 선로 점검 로봇 상세.txt"
    (alio_inbox / name).write_text(ALIO_TEXT, encoding="utf-8")
    sha = hashlib.sha256(ALIO_TEXT.encode("utf-8")).hexdigest()
    with caplog.at_level(logging.WARNING):
        report = await IngestSources([alio_source(alio_inbox, limits)], repo)()

    after = await repo.get_document(before.doc_id)
    assert after == before  # 저장된 사내 요약문 그대로 (raw.origin·본문·공개 범위)
    assert report.normalized == {"alio_summary": 1} and report.stored == 0
    assert report.refused == {"alio_summary": 1} and report.failed == {}
    [refusal] = report.refusals
    assert refusal.stage == "stored" and refusal.doc_id == before.doc_id
    assert refusal.file == name and refusal.ref == f"sha256:{sha[:8]}"
    # 파일은 처리 완료·격리 어디로도 가지 않고 inbox 에 그대로
    assert (alio_inbox / name).read_text(encoding="utf-8") == ALIO_TEXT
    assert inbox_status(alio_inbox) == {"pending": 1, "done": 0, "quarantine": 0}
    # 본문 검색도 사내 요약문의 것 그대로 — 알리오 글에만 있는 말은 없다
    hits = await repo.hybrid_search(["점검 로봇 기록 표준화"], k=5)
    assert hits and all("표준화" not in c.text for c in hits)
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "ingest.refused_own_summary" in logged and f"sha256:{sha[:8]}" in logged
    assert "가상" not in logged and "로봇" not in logged  # 제목·파일 이름은 로그에 없다

    # 다시 적재해도 같은 결과
    again = await IngestSources([alio_source(alio_inbox, limits)], repo)()
    assert again == report
    assert await repo.get_document(before.doc_id) == before
    assert inbox_status(alio_inbox) == {"pending": 1, "done": 0, "quarantine": 0}


def _own_id() -> str:
    return normalize_own_summary(
        {"sha256": "0a" * 32, "fmt": "hwp", "lines": OWN_TEXT.splitlines()},
        institutions=INSTITUTIONS,
    ).doc_id


async def test_both_inboxes_in_one_run_keep_the_own_summary(repo, own_inbox, alio_inbox, limits):
    (alio_inbox / "a.txt").write_text(ALIO_TEXT, encoding="utf-8")
    sources = [alio_source(alio_inbox, limits), own_source(own_inbox, limits)]
    report = await IngestSources(sources, repo)()

    stored = await repo.get_document(_own_id())
    assert stored.raw["origin"] == "own_docs" and "기록 표준화" not in (stored.body or "")
    assert report.stored == 1 and report.refused == {"alio_summary": 1}
    assert report.refusals[0].stage == "batch"
    assert project_dirs(own_inbox) == []  # 사내 폴더만 처리 완료
    assert inbox_status(alio_inbox) == {"pending": 1, "done": 0, "quarantine": 0}


async def test_file_named_after_the_catalog_number_goes_in_beside_the_own_summary(
    repo, own_inbox, alio_inbox, limits
):
    """안내한 방법 — 공시 목록과 짝을 맞춰 파일 이름을 공시 번호로 바꾸면 따로 들어간다."""
    await IngestSources([own_source(own_inbox, limits)], repo)()
    (alio_inbox / "가상 상세.txt").write_text(ALIO_TEXT, encoding="utf-8")
    catalog = FakeCatalog(
        [CatalogEntry(catalog_id="2032-0007", institution_tag="korail", title=TITLE)]
    )
    refused = await IngestSources([alio_source(alio_inbox, limits, catalog)], repo)()
    assert refused.refused == {"alio_summary": 1}

    (alio_inbox / "가상 상세.txt").rename(alio_inbox / "2032-0007.txt")
    report = await IngestSources([alio_source(alio_inbox, limits, catalog)], repo)()
    assert report.stored == 1 and report.refused == {} and report.refusals == []
    assert inbox_status(alio_inbox) == {"pending": 0, "done": 1, "quarantine": 0}
    own, alio = await repo.get_document(_own_id()), await repo.get_document("alio:2032-0007")
    assert own.raw["origin"] == "own_docs" and alio.raw["catalog_matched"] is True
    assert "origin" not in alio.raw


async def test_own_summary_arriving_later_replaces_stored_alio_summary(
    repo, own_inbox, alio_inbox, limits
):
    """반대 순서는 종전 그대로 — 저장된 알리오 요약을 사내 요약문이 덮는다."""
    (alio_inbox / "a.txt").write_text(ALIO_TEXT, encoding="utf-8")
    first = await IngestSources([alio_source(alio_inbox, limits)], repo)()
    assert first.stored == 1 and "origin" not in (await repo.get_document(_own_id())).raw

    report = await IngestSources([own_source(own_inbox, limits)], repo)()
    assert report.stored == 1 and report.refused == {}
    assert (await repo.get_document(_own_id())).raw["origin"] == "own_docs"


# ── 번호는 같고 동일성 키(제목)가 다른 경우 — 적재 전체가 죽던 문제 ──
HEAD = "요 약 문 1. 연구 제목 "
HEADED_OWN_TEXT = OWN_TEXT.replace(TITLE, HEAD + TITLE, 1)
HEADED_ALIO_TEXT = ALIO_TEXT.replace(f"제목\t{TITLE}", f"제목\t{HEAD}{TITLE}", 1)


def test_premise_headed_title_gives_the_same_number_but_another_identity_key():
    """요약문 머리가 제목 칸에 그대로 있는 글 — 번호는 머리를 떼기 전 제목에서 나오고, 사내 문서만
    제목의 머리를 뗀다. 그래서 번호는 같고 동일성 키는 다르다(제목 dedup 으로는 만나지 않는다)."""
    own = normalize_own_summary(
        {"sha256": "0a" * 32, "fmt": "hwp", "lines": HEADED_OWN_TEXT.splitlines()},
        institutions=INSTITUTIONS,
    )
    alio = normalize_summary(
        {"sha256": "b1" * 32, "lines": HEADED_ALIO_TEXT.splitlines(), "catalog": None},
        institutions=INSTITUTIONS,
    )
    assert own.title == TITLE and alio.title == HEAD + TITLE
    assert own.doc_id == alio.doc_id
    assert identity_key(own) != identity_key(alio)


async def test_same_number_other_key_in_one_run_is_refused_and_the_store_does_not_fail(
    repo, own_inbox, alio_inbox, limits
):
    """전: 둘 다 dedup 을 지나 같은 번호로 저장하려다 청크 번호가 부딪혀 적재가 예외로 끝났다."""
    (alio_inbox / "a.txt").write_text(HEADED_ALIO_TEXT, encoding="utf-8")
    for sources in (
        [alio_source(alio_inbox, limits), own_source(own_inbox, limits, HEADED_OWN_TEXT)],
        [own_source(own_inbox, limits, HEADED_OWN_TEXT), alio_source(alio_inbox, limits)],
    ):
        report = await IngestSources(sources, repo)()  # 예외 없이 끝난다
        assert report.failed == {} and report.refused == {"alio_summary": 1}
        assert report.refusals[0].stage in ("batch", "stored")
        stored = await repo.get_document(report.refusals[0].doc_id)
        assert stored.raw["origin"] == "own_docs" and stored.title == TITLE
        assert inbox_status(alio_inbox) == {"pending": 1, "done": 0, "quarantine": 0}


# ── 번호가 다른 문서: 함께 적재 = 따로 적재 ───────────────
async def _snapshot(repo, *ids):
    docs = [await repo.get_document(i) for i in ids]
    return [(d.doc_id, d.title, d.body, d.raw.get("origin")) for d in docs]


async def test_matched_alio_summary_and_own_summary_together_equal_separately(tmp_path, limits):
    """공시 번호로 짝이 맞은 알리오 요약(번호가 다르다) — 사내 요약문과 함께 넣어도 둘 다 남는다."""
    catalog = FakeCatalog(
        [CatalogEntry(catalog_id="2032-0007", institution_tag="korail", title=TITLE)]
    )
    ids = (_own_id(), "alio:2032-0007")
    plans = (("own", "alio"), ("alio", "own"), ("both",), ("both_reversed",))
    results = []
    for n, plan in enumerate(plans):
        own_inbox, alio_inbox = tmp_path / f"own{n}", tmp_path / f"alio{n}"
        folder = own_inbox / "2031" / "310302_가상 선로 점검 로봇"
        folder.mkdir(parents=True)
        (folder / "붙임2. 요약문(공시용).hwp").write_bytes(HWP_MAGIC)
        alio_inbox.mkdir()
        (alio_inbox / "2032-0007.txt").write_text(ALIO_TEXT, encoding="utf-8")
        own, alio = own_source(own_inbox, limits), alio_source(alio_inbox, limits, catalog)
        runs = {"own": [own], "alio": [alio], "both": [own, alio], "both_reversed": [alio, own]}
        repo = SQLiteDocumentRepository(tmp_path / f"db{n}.sqlite", DeterministicEmbedding())
        try:
            for step in plan:
                report = await IngestSources(runs[step], repo)()
                assert report.refused == {} and report.deduped == 0 and report.failed == {}
            assert project_dirs(own_inbox) == []
            assert inbox_status(alio_inbox) == {"pending": 0, "done": 1, "quarantine": 0}
            results.append(await _snapshot(repo, *ids))
        finally:
            repo.close()
    assert results[0][0][3] == "own_docs" and results[0][1][3] is None
    assert results[1] == results[2] == results[3] == results[0]
