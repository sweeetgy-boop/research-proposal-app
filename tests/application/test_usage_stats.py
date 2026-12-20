"""사용 실적 집계 유스케이스 (ADR 0101) — 임시 폴더의 실제 파일 저장소(FileRunStore)·선택 기록
JSONL·로그인 저장소(FileAuthStore)에 지어낸 제안서·문서·과제·줄을 넣고, 손으로 센 값과 견준다.
사번·제목은 모두 지어낸 것이다."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from rra.adapters.auth import FileAuthStore
from rra.adapters.logging.feedback_reader import JsonlFeedbackReader
from rra.adapters.runs.file_run_store import FileRunStore
from rra.adapters.usage import AuthTrialAccounts
from rra.application.ports.feedback_reader import FeedbackReaderPort
from rra.application.ports.usage_sources import FeedbackCountPort, TrialAccountsPort
from rra.application.usecases.usage_stats import UsageStats
from rra.domain.models import ProposalRequest
from rra.domain.models.project import Project, WorkDoc
from rra.domain.models.usage_stats import UsageSettings
from rra.domain.rules.auth_policy import run_user, staff_principal
from rra.domain.rules.usage_stats import PeriodRejected

TODAY = date(2026, 12, 19)
TITLE = "지어낸 과제 제목 — 집계에 나오면 안 된다"
STAFF_NO = "TEST-0001"  # 지어낸 사번
TRIAL_NO = "TEST-9999"  # 시험 계정으로 표시할 지어낸 사번
GUEST = "guest-pilot"


def _req() -> ProposalRequest:
    return ProposalRequest(
        current_state="선로 배수 불량으로 노반 침하가 반복됨",
        root_cause="배수로 막힘",
        limitation="점검 주기가 길다",
        goal="배수 개선",
        title_hint=TITLE,
    )


class Ticker:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeFeedback:
    def __init__(self, fail: bool = False):
        self.calls: list[tuple[date | None, date | None]] = []
        self.fail = fail

    async def count(self, since=None, until=None):
        self.calls.append((since, until))
        if self.fail:
            raise OSError("읽지 못함")
        return {"bug": 2, "idea": 1}


def _run(store: FileRunStore, user: str, created: str, *, updated=None, finalized=None):
    state = store.create(user, _req(), ["brief"], created)
    store.save_state(
        state.model_copy(update={"updated_at": updated or created, "finalized_at": finalized})
    )


def _doc(store: FileRunStore, user: str, n: int, kind: str, created: str, updated=None):
    store.save_doc(
        WorkDoc(
            id=f"d-{n:012d}",
            user=user,
            kind=kind,
            title=TITLE,
            content={"text": "지어낸 본문"},
            created_at=created,
            updated_at=updated or created,
        )
    )


def _project(store: FileRunStore, user: str, n: int, *, dates: bool, updated: str):
    store.save_project(
        Project(
            id=f"p-{n:012d}",
            user=user,
            title=TITLE,
            due_on=date(2027, 6, 30) if dates else None,
            created_at=updated,
            updated_at=updated,
        )
    )


@pytest.fixture
def world(tmp_path: Path):
    """지어낸 자료 — 기간 2026-12-14 ~ 2026-12-19 (한국 날짜)."""
    auth = FileAuthStore(tmp_path / "auth")
    auth.add_staff(STAFF_NO)
    auth.add_staff(TRIAL_NO, test=True)
    staff = run_user(staff_principal(auth.verify_staff(STAFF_NO)))
    trial = run_user(staff_principal(auth.verify_staff(TRIAL_NO)))

    store = FileRunStore(tmp_path / "runs")
    # 직원: 제안서 2건(하나 마무리), 연구계획서 1, 타당성 검토서 1(기간 전 작성, 기간 안 수정)
    _run(store, staff, "2026-12-14T01:00:00+00:00", finalized="2026-12-15T01:00:00+00:00")
    _run(store, staff, "2026-12-13T15:30:00+00:00")  # 한국 12-14 00:30 — 기간 안
    _doc(store, staff, 1, "research_plan", "2026-12-16T01:00:00+00:00")
    _doc(store, staff, 2, "feasibility_review", "2026-11-01T01:00:00+00:00",
         "2026-12-18T01:00:00+00:00")  # fmt: skip
    _project(store, staff, 1, dates=True, updated="2026-12-16T01:00:00+00:00")
    # 공용 계정: 제안서 1, 연구동향보고서 1, 기간 밖 제안서 1
    _run(store, GUEST, "2026-12-17T01:00:00+00:00")
    _doc(store, GUEST, 3, "trend_report", "2026-12-17T02:00:00+00:00")
    _run(store, GUEST, "2026-12-19T15:00:00+00:00")  # 한국 12-20 00:00 — 기간 밖
    _project(store, GUEST, 2, dates=False, updated="2026-12-17T01:00:00+00:00")
    # 관리자: 제안서 1
    _run(store, "local", "2026-12-18T01:00:00+00:00")
    # 시험 계정: 제안서 1, 발표자료 1
    _run(store, trial, "2026-12-18T02:00:00+00:00")
    _doc(store, trial, 4, "slides", "2026-12-18T03:00:00+00:00")

    choices = tmp_path / "feedback" / "similar_choices.jsonl"
    choices.parent.mkdir(parents=True)
    rows = [
        {"at": "2026-12-15T01:00:00+00:00", "event": "apply", "idea": "h1", "doc_id": "a"},
        {"at": "2026-12-15T01:00:00+00:00", "event": "apply", "idea": "h1", "doc_id": "b"},
        {"at": "2026-12-15T02:00:00+00:00", "event": "generate", "idea": "h1", "doc_id": "a"},
        {"at": "2026-12-16T02:00:00+00:00", "event": "card_edit", "idea": "h1"},
        {"at": "2026-12-17T02:00:00+00:00", "event": "apply", "idea": "h2", "test": True},
        {"at": "2026-11-01T02:00:00+00:00", "event": "apply", "idea": "h3"},  # 기간 밖
    ]
    choices.write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n이건 JSON 이 아니다\n", encoding="utf-8"
    )
    reader = JsonlFeedbackReader(choices, tmp_path / "cache" / "recommend_metrics.jsonl")
    return {
        "store": store,
        "reader": reader,
        "trial": AuthTrialAccounts(auth),
        "auth": auth,
        "staff": staff,
        "trial_key": trial,
        "tmp": tmp_path,
    }


def _stats(world, **kw) -> UsageStats:
    return UsageStats(
        world["store"],
        settings=kw.pop("settings", UsageSettings()),
        choices=kw.pop("choices", world["reader"]),
        trial=kw.pop("trial", world["trial"]),
        **kw,
    )


SINCE, UNTIL = date(2026, 12, 14), date(2026, 12, 19)


def test_ports_are_satisfied(world):
    assert isinstance(world["trial"], TrialAccountsPort)
    assert isinstance(world["reader"], FeedbackReaderPort)
    assert isinstance(FakeFeedback(), FeedbackCountPort)


def test_auth_store_answers_only_for_marked_staff(world):
    auth = world["auth"]
    assert auth.is_test_owner(world["trial_key"]) is True
    assert auth.is_test_owner(world["staff"]) is False
    assert auth.is_test_owner(GUEST) is False and auth.is_test_owner("local") is False
    assert auth.is_test_owner("") is False
    assert AuthTrialAccounts(object()).is_test_owner(world["trial_key"]) is False


async def test_counts_match_hand_count_and_test_account_is_excluded(world):
    feedback = FakeFeedback()
    s = await _stats(world)(SINCE, UNTIL, "day", today=TODAY, feedback=feedback)
    # 사람: 직원 1·공용 1·관리자 1 (시험 계정 제외)
    assert s.users.model_dump() == {"total": 3, "staff": 1, "guest": 1, "admin": 1}
    assert s.proposals.model_dump() == {"created": 4, "finalized": 1}
    docs = {d.kind: d.count for d in s.documents}
    assert docs["proposal"] == 4
    assert docs["research_plan"] == 1 and docs["trend_report"] == 1
    assert docs["feasibility_review"] == 0  # 기간 전에 만들었다(고친 것은 사람 수에만)
    assert docs["slides"] == 0  # 시험 계정
    feats = {f.feature: f.count for f in s.features}
    assert feats["proposal"] == 4 and feats["finalize"] == 1
    assert feats["similar"] == 2  # 적용 한 번(두 줄) + 생성 요청 한 번
    assert feats["deadlines"] == 1 and feats["plans"] == 1 and feats["trends"] == 1
    assert feats["slides"] == 0
    assert s.feedback == {"bug": 2, "idea": 1} and feedback.calls == [(SINCE, UNTIL)]
    assert [(r.start, r.users, r.proposals, r.documents) for r in s.series] == [
        (date(2026, 12, 14), 1, 2, 0),
        (date(2026, 12, 15), 1, 0, 0),
        (date(2026, 12, 16), 1, 0, 1),
        (date(2026, 12, 17), 1, 1, 1),
        (date(2026, 12, 18), 2, 1, 0),  # 관리자 제안서 + 직원 문서 수정
        (date(2026, 12, 19), 0, 0, 0),
    ]


async def test_include_test_adds_the_test_account(world):
    s = await _stats(world)(SINCE, UNTIL, "week", today=TODAY, include_test=True)
    assert s.include_test is True
    assert s.users.model_dump() == {"total": 4, "staff": 2, "guest": 1, "admin": 1}
    feats = {f.feature: f.count for f in s.features}
    assert feats["proposal"] == 5 and feats["slides"] == 1 and feats["similar"] == 3
    assert s.feedback is None  # 오류·건의 기능을 주지 않았다
    assert [(r.start, r.end) for r in s.series] == [
        (date(2026, 12, 14), date(2026, 12, 19)),
    ]


async def test_no_project_folder_leaves_work_doc_cells_blank(world):
    s = await _stats(world, work_docs=False)(SINCE, UNTIL, today=TODAY)
    docs = {d.kind: d.count for d in s.documents}
    assert docs["proposal"] == 4
    assert all(v is None for k, v in docs.items() if k != "proposal")
    feats = {f.feature: f.count for f in s.features}
    assert feats["deadlines"] is None and feats["plans"] is None and feats["similar"] == 2
    assert all(r.documents is None for r in s.series)
    # 사람 수는 제안서만으로 — 직원(제안서)·공용·관리자
    assert s.users.total == 3


async def test_missing_choice_file_and_feedback_failure_are_blank(world, tmp_path):
    reader = JsonlFeedbackReader(tmp_path / "none.jsonl", tmp_path / "none2.jsonl")
    s = await _stats(world, choices=reader)(
        SINCE, UNTIL, today=TODAY, feedback=FakeFeedback(fail=True)
    )
    feats = {f.feature: f.count for f in s.features}
    assert feats["similar"] is None and s.feedback is None
    s = await _stats(world, choices=None)(SINCE, UNTIL, today=TODAY)
    assert {f.feature: f.count for f in s.features}["similar"] is None


async def test_default_period_and_validation(world):
    stats = _stats(world, settings=UsageSettings(default_days=6, max_days=10))
    s = await stats(today=TODAY)
    assert (s.since, s.until, s.group) == (SINCE, UNTIL, "day")
    with pytest.raises(PeriodRejected):
        await stats(UNTIL, SINCE, today=TODAY)
    with pytest.raises(PeriodRejected, match="10일까지"):
        await stats(date(2026, 12, 1), UNTIL, today=TODAY)
    with pytest.raises(PeriodRejected):
        await stats(SINCE, UNTIL, "year", today=TODAY)


async def test_memo_reuses_the_read_for_memo_seconds(world):
    ticker = Ticker()
    stats = _stats(world, monotonic=ticker)
    reads: list[bool] = []
    real = stats._read

    def counting(include_test):
        reads.append(include_test)
        return real(include_test)

    stats._read = counting  # type: ignore[method-assign]
    first = await stats(SINCE, UNTIL, today=TODAY)
    _run(world["store"], world["staff"], "2026-12-19T01:00:00+00:00")
    again = await stats(SINCE, UNTIL, "week", today=TODAY)  # 기간·묶음이 달라도 같은 읽기
    assert reads == [False] and again.proposals.created == first.proposals.created
    await stats(SINCE, UNTIL, today=TODAY, include_test=True)
    assert reads == [False, True]  # 시험 계정 포함 여부는 따로 읽는다
    ticker.now += 61
    fresh = await stats(SINCE, UNTIL, today=TODAY)
    assert reads == [False, True, False] and fresh.proposals.created == first.proposals.created + 1


async def test_result_has_no_owner_key_title_or_body(world):
    s = await _stats(world)(SINCE, UNTIL, today=TODAY, include_test=True)
    text = s.model_dump_json()
    for secret in (world["staff"], world["trial_key"], GUEST, TITLE, "지어낸 본문", STAFF_NO):
        assert secret not in text
    assert world["staff"][len("staff-") :] not in text


# ── 지운 시험 계정 (배포 확인 절차: add --test → 확인 → remove) ─────────────
def _retired_file(world) -> Path:
    return world["tmp"] / "auth" / "retired_test_owners.json"


async def test_removed_test_account_stays_excluded(world):
    auth = world["auth"]
    assert auth.remove_staff(TRIAL_NO) is True
    assert auth.verify_staff(TRIAL_NO) is None  # 로그인은 더 이상 안 된다
    assert auth.is_test_owner(world["trial_key"]) is True
    s = await _stats(world)(SINCE, UNTIL, today=TODAY)
    assert s.users.staff == 1 and s.proposals.created == 4  # 시험 계정의 제안서는 여전히 빠진다
    body = json.loads(_retired_file(world).read_text("utf-8"))
    assert body == {"owners": [world["trial_key"]]}  # 가명만 — 사번·다이제스트 없음
    assert oct(_retired_file(world).stat().st_mode & 0o777) == "0o600"
    assert TRIAL_NO not in _retired_file(world).read_text("utf-8")


async def test_removing_a_regular_staff_is_not_listed(world):
    auth = world["auth"]
    assert auth.remove_staff(STAFF_NO) is True
    assert auth.is_test_owner(world["staff"]) is False
    assert not _retired_file(world).exists()
    s = await _stats(world)(SINCE, UNTIL, today=TODAY)
    assert s.users.staff == 1  # 지운 직원의 지난 사용은 그대로 센다


async def test_re_registering_as_regular_takes_it_off_the_list(world):
    auth = world["auth"]
    auth.remove_staff(TRIAL_NO)
    assert auth.add_staff(TRIAL_NO) is True  # 같은 사번을 일반 계정으로
    assert auth.is_test_owner(world["trial_key"]) is False
    s = await _stats(world)(SINCE, UNTIL, today=TODAY)
    assert s.users.staff == 2 and s.proposals.created == 5  # 같은 가명이라 그 전 기록도 센다


def test_import_replace_retires_the_dropped_test_account(world):
    auth = world["auth"]
    auth.import_staff([STAFF_NO], replace=True)
    assert auth.verify_staff(TRIAL_NO) is None
    assert auth.is_test_owner(world["trial_key"]) is True
    auth.import_staff([TRIAL_NO])  # 명부로 일반 계정 등록
    assert auth.is_test_owner(world["trial_key"]) is False


# ── 이미 지운 시험 계정을 손으로 표시 ─────────────────────────────
def test_mark_test_owner_by_proposal_number(world):
    from rra.application.ports.usage_sources import TrialMarkPort
    from rra.application.usecases.usage_stats import MARK_MESSAGES, MarkTestOwner

    store, auth = world["store"], world["auth"]
    assert isinstance(auth, TrialMarkPort)
    gone = "staff-0123456789ab"  # 표시 기능이 생기기 전에 지운 시험 계정(지어낸 가명)
    _run(store, gone, "2026-12-18T05:00:00+00:00")
    [run] = store.list_runs(gone)
    mark = MarkTestOwner(store, auth)
    assert mark(run.run_id) == "marked" and auth.is_test_owner(gone)
    assert mark(run.run_id) == "already"
    [trial_run, *_] = store.list_runs(world["trial_key"])
    assert mark(trial_run.run_id) == "already"  # 지금 시험 계정
    [guest_run, *_] = store.list_runs(GUEST)
    assert mark(guest_run.run_id) == "not_staff" and not auth.is_test_owner(GUEST)
    assert mark("20261218000000-deadbeef") == "missing"
    assert mark("../../etc") == "missing"
    for text in MARK_MESSAGES.values():  # 낱말만 — 가명·번호 없음
        assert "staff-" not in text and "20261218" not in text
    with pytest.raises(ValueError):
        auth.mark_test_owner("guest-pilot")


async def test_marked_owner_is_excluded_from_counts(world):
    from rra.application.usecases.usage_stats import MarkTestOwner

    store = world["store"]
    gone = "staff-0123456789ab"
    _run(store, gone, "2026-12-18T05:00:00+00:00")
    before = await _stats(world)(SINCE, UNTIL, today=TODAY)
    assert before.users.staff == 2
    [run] = store.list_runs(gone)
    MarkTestOwner(store, world["auth"])(run.run_id)
    after = await _stats(world)(SINCE, UNTIL, today=TODAY)
    assert after.users.staff == 1 and after.proposals.created == before.proposals.created - 1


# ── 마지막 저장 시각은 사람 수에 쓰지 않는다 ──────────────────────
async def test_app_rewritten_updated_at_does_not_make_a_user(world):
    """멈춘 생성을 앱이 '중단'으로 바꾸며 updated_at 을 지금으로 쓰는 경우(관리자 홈을 열기만
    해도)."""
    store = world["store"]
    old = "staff-fedcba987654"
    _run(store, old, "2026-10-01T01:00:00+00:00", updated="2026-12-17T03:00:00+00:00")
    s = await _stats(world)(SINCE, UNTIL, today=TODAY)
    assert s.users.staff == 1


async def test_doc_version_saves_count_as_use(world):
    store = world["store"]
    editor = "staff-aaaabbbbcccc"
    doc = WorkDoc(
        id="d-000000000099", user=editor, kind="report", created_at="2026-11-01T01:00:00+00:00"
    )
    store.save_doc(doc.model_copy(update={"updated_at": "2026-11-01T01:00:00+00:00"}))
    store.save_doc(doc.model_copy(update={"version": 2, "updated_at": "2026-12-16T01:00:00+00:00"}))
    s = await _stats(world)(SINCE, UNTIL, today=TODAY)
    assert s.users.staff == 2  # 버전을 저장한 날(12-16)에 사용
    assert {d.kind: d.count for d in s.documents}["report"] == 0  # 만든 날은 기간 밖


# ── 운영 모드 조립 (compose_ext/usage.build) ─────────────────────
def test_operating_mode_build_wires_choice_log_and_auth_store(tmp_path):
    from types import SimpleNamespace

    from rra.adapters.auth import FileAuthStore
    from rra.compose_ext import usage as compose_usage
    from rra.config_loader import auth_config, data_location, feature_config, feature_data_dir
    from rra.settings import Settings

    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        runs_dir=tmp_path / "runs",
        config_dir=Path(__file__).parents[2] / "config",
    )
    store = FileRunStore(tmp_path / "runs")
    parts = SimpleNamespace(
        settings=settings,
        fake=False,
        store=store,
        projects=object(),
        feature_config=lambda name, model: feature_config(settings, name, model),
        data_dir=lambda name: feature_data_dir(settings, name),
    )
    svc = compose_usage.build(parts)
    assert isinstance(svc, UsageStats) and svc.store is store and svc.work_docs is True
    assert isinstance(svc.choices, JsonlFeedbackReader)
    assert svc.choices.choice_path == data_location(settings, "similar_choices")
    assert isinstance(svc.trial, AuthTrialAccounts)
    assert isinstance(svc.trial.store, FileAuthStore)
    assert svc.trial.store.root == Path(auth_config(settings)["store_dir"])
    off = compose_usage.build(SimpleNamespace(**{**vars(parts), "projects": None}))
    assert off.work_docs is False
