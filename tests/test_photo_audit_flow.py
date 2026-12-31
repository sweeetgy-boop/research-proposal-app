"""주간 사진 점검 전체 흐름 (ADR 0144) — 실제 사진 저장소·백업·조립·알림함. 자료는 지어낸 것이다."""

import asyncio
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from rra.adapters.notify import FileAdminInbox
from rra.adapters.runs.file_run_store import FileRunStore
from rra.application.ports.photo_audit import PhotosInUse, WorkInProgress
from rra.application.ports.photos import StoredPhoto
from rra.application.usecases.generating import SomethingGenerating
from rra.application.usecases.photos_in_use import PhotosUsedByProposals
from rra.compose_ext._photo_audit import build_photo_audit, build_photo_check_line
from rra.composition import build_api, build_db_maintenance, build_notifier, build_photo_store
from rra.domain.models import ProposalRequest
from rra.domain.models.figure_job import FigureJob
from rra.domain.models.photo import Photo, PhotoGroup
from rra.domain.models.review import DraftVersion
from rra.domain.rules.backup_schedule import BackupSettings, clock
from rra.domain.rules.photo_audit import PhotoAuditSettings
from rra.settings import Settings
from tests.entrypoints.test_cli_db_restore import Repo
from tests.entrypoints.test_projects_api import make_settings

ROOT = Path(__file__).parents[1]
USER, RUN = "staff-a", "20261230010203-0a1b2c3d"
SUNDAY = datetime(2027, 1, 3, 4, 30)


def test_shipped_settings_are_on_and_clear_of_the_backup():
    def load(name, kind):
        return kind(**yaml.safe_load((ROOT / f"config/{name}.yaml").read_text("utf-8")))

    cfg = load("photo_audit", PhotoAuditSettings)
    backup_at = clock(load("backup", BackupSettings).run_at)
    assert cfg.enabled and clock(cfg.quiet_from) <= backup_at < clock(cfg.quiet_to)


@pytest.fixture
def settings(tmp_path):
    config = tmp_path / "config"
    shutil.copytree(ROOT / "config", config, ignore=shutil.ignore_patterns("*.hwpx"))
    auto_backup(config, on=True)
    return Settings(
        _env_file=None, config_dir=config, data_dir=tmp_path / "data", runs_dir=tmp_path / "runs"
    )


def auto_backup(config, *, on):
    path = config / "backup.yaml"
    other, value = ("false", "true") if on else ("true", "false")
    text = path.read_text("utf-8")
    assert f"\nenabled: {other}\n" in text
    path.write_text(text.replace(f"\nenabled: {other}\n", f"\nenabled: {value}\n"))


@pytest.fixture
def photos(settings):
    """제안서 하나의 사진 다섯 장 — 백업 창고까지."""
    store = build_photo_store(settings)
    ids = [store.stage(USER, b"photo-%d" % n, StoredPhoto()).id for n in range(5)]
    assert len(store.adopt(USER, RUN, ids)) == 5
    return ids


async def back_up(settings, tmp_path):
    _, backup = build_db_maintenance(settings, repo=Repo())
    backup.before = None  # 보관함 정리는 여기서 볼 것이 아니다
    return await backup(tmp_path / "data/backups")


def audit(settings, tmp_path, now=SUNDAY):
    async def no_sleep(_seconds):
        await asyncio.sleep(0)

    watch = build_photo_audit(
        settings, notifier=build_notifier(settings), store=FileRunStore(tmp_path / "runs")
    )
    watch.now, watch._sleep = lambda: now, no_sleep
    return watch


def titles(tmp_path):
    return [n.title for n in FileAdminInbox(tmp_path / "data/notifications").items("admin")]


async def test_damage_is_found_told_and_left_alone(settings, photos, tmp_path):
    await back_up(settings, tmp_path)
    assert build_photo_check_line(settings)() == "아직 점검하지 않았습니다."
    assert await audit(settings, tmp_path).check() == "done" and titles(tmp_path) == []
    assert "사진 5장 · 이상 없음" in build_photo_check_line(settings)()

    live = tmp_path / f"data/photos/{USER}/runs/{RUN}"
    kept = tmp_path / f"data/backups/photos/{USER}/runs/{RUN}"
    (live / f"{photos[0]}.jpg").write_bytes(b"photo-X")  # 크기가 같다 — 매일 백업은 모른다
    (kept / f"{photos[1]}.jpg").write_bytes(b"photo-X")
    (kept / f"{photos[2]}.jpg").unlink()
    before = {p: p.read_bytes() for d in (live, kept) for p in d.iterdir()}
    report = await audit(settings, tmp_path, SUNDAY + timedelta(days=7)).check()
    assert report == "done" and len(titles(tmp_path)) == 1
    for text in (
        "원본의 사진이나 기록이 상한 것 1장",
        "백업의 사진이나 기록이 상한 것 1장",
        "백업에서 없어진 것 1장",
    ):
        assert text in titles(tmp_path)[0]
    assert before == {p: p.read_bytes() for d in (live, kept) for p in d.iterdir()}
    said = titles(tmp_path)[0] + (tmp_path / "data/photo_audit/state.json").read_text()
    assert not any(secret in said for secret in (USER, RUN, *photos))


async def test_daily_backup_count_reaches_the_admin(settings, photos, tmp_path):
    await back_up(settings, tmp_path)
    assert not (tmp_path / "data/backups/.photo-check.json").exists()
    live = tmp_path / f"data/photos/{USER}/runs/{RUN}/{photos[0]}"
    live.with_suffix(".jpg").write_bytes(b"longer than it was")
    kept = tmp_path / f"data/backups/photos/{USER}/runs/{RUN}/{photos[0]}.jpg"
    kept.write_bytes(b"ph")
    live.with_suffix(".json").write_bytes(b"{" * 400)
    await asyncio.sleep(1.1)  # 사본 이름이 초 단위다
    report = await back_up(settings, tmp_path)
    assert report.photos["doubtful"] == 1  # 사진과 기록이 함께 상해도 한 장
    assert report.doubtful == [f"제안서 {RUN} · 사진 {photos[0]}"]
    noon = datetime(2027, 1, 4, 12)
    for _ in range(2):
        assert await audit(settings, tmp_path, noon).check() == "fine"
    assert len(titles(tmp_path)) == 1 and "사진 1장" in titles(tmp_path)[0]


def test_something_generating(tmp_path):
    store, reports = FileRunStore(tmp_path), [0]
    busy = SomethingGenerating(store, reports=lambda: reports[0])
    assert isinstance(busy, WorkInProgress) and not busy()
    request = ProposalRequest(current_state="a", root_cause="b", limitation="c", goal="d")
    state = store.create(USER, request, [], "2026-12-30T01:02:03+00:00")
    state.status, run = "running", state.run_id
    store.save_state(state)
    saved = {p: p.read_bytes() for p in tmp_path.rglob("*.json")}
    assert not busy()  # 끊긴 실행 — 돌고 있지 않다
    claim = store.claim(USER, run)
    assert busy()
    claim.release()
    store.save_figure_job(USER, run, FigureJob(status="drawing"))
    assert not busy()
    claim = store.claim_figures(USER, run)
    assert busy()
    claim.release()
    (tmp_path / USER / run / "figures_job.json").write_text("{")
    assert not busy()
    reports[0] = 1
    assert busy()
    assert all(p.read_bytes() == body for p, body in saved.items())  # 상태를 고쳐 쓰지 않는다


async def test_app_starts_and_stops_it_and_fake_mode_has_none(tmp_path, monkeypatch):
    settings = make_settings(tmp_path, core_only=True)
    assert build_photo_audit(settings, notifier=None, store=None) is None
    assert build_photo_check_line(settings) is None
    calls = []

    class Watch:
        def start(self):
            calls.append("start")

        async def stop(self):
            calls.append("stop")

    monkeypatch.setattr("rra.compose_ext._photo_audit.build_photo_audit", lambda *a, **kw: Watch())
    app = build_api(settings)
    async with app.router.lifespan_context(app):
        assert calls == ["start"]
    assert calls == ["start", "stop"]


def test_switch_off(settings, tmp_path):
    path = tmp_path / "config/photo_audit.yaml"
    path.write_text(path.read_text("utf-8").replace("enabled: true", "enabled: false"))
    assert build_photo_audit(settings, notifier=None, store=None) is None
    path.unlink()
    assert build_photo_check_line(settings) is None


async def test_admin_screen_shows_the_last_check(tmp_path, monkeypatch):
    from tests.entrypoints.test_admin_api import AUTH, client_for, make_app

    monkeypatch.setattr(
        "rra.compose_ext._photo_audit.build_photo_check_line", lambda _s: lambda: "사진 3장"
    )
    async with client_for(make_app(tmp_path, core_only=True)) as c:
        body = (await c.get("/v1/admin/overview", headers=AUTH)).json()
    assert json.dumps(body["photo_check"], ensure_ascii=False) == '"사진 3장"'


@pytest.fixture
def proposal(settings, tmp_path):
    """요청에 사진 두 장이 있는 제안서 — (제안서 번호, 사진 번호들)."""
    photos, runs = build_photo_store(settings), FileRunStore(tmp_path / "runs")
    ids = [photos.stage(USER, b"photo-%d" % n, StoredPhoto()).id for n in range(2)]
    group = PhotoGroup(id="pg0001", photos=[Photo(id=i) for i in ids])
    request = ProposalRequest(
        current_state="a", root_cause="b", limitation="c", goal="d", photos=[group]
    )
    run = runs.create(USER, request, [], "2026-12-30T01:02:03+00:00").run_id
    assert len(photos.adopt(USER, run, ids)) == 2
    return run, ids


async def test_whole_folders_gone(settings, proposal, tmp_path):
    await back_up(settings, tmp_path)
    source, store = tmp_path / "data/photos", tmp_path / "data/backups/photos"
    weeks = iter(range(1, 9))

    async def said():
        now = SUNDAY + timedelta(days=7 * next(weeks))
        before = len(titles(tmp_path))
        assert await audit(settings, tmp_path, now).check() == "done"
        new = len(titles(tmp_path)) - before
        return max(titles(tmp_path), key=len) if new else ""

    def state():
        return json.loads((tmp_path / "data/photo_audit/state.json").read_text())["found"]

    assert await said() == ""
    source.rename(tmp_path / "away")
    assert await said() and state() == {"lost": 2, "no_source": 1}
    (tmp_path / "away").rename(source)
    store.rename(tmp_path / "away")
    assert await said() and state() == {"missing": 2, "no_store": 1}
    listing = next((tmp_path / "data/backups").glob("*.photos.json"))
    whole = listing.read_bytes()
    listing.write_bytes(whole[:20])
    assert await said() and state() == {"lists": 1, "no_store": 1}
    (tmp_path / "away").rename(store)
    assert await said() and state() == {"lists": 1}
    listing.write_bytes(whole)
    assert await said() == "" and state() == {}


async def test_without_automatic_backup_only_the_source_is_checked(settings, proposal, tmp_path):
    """자동 백업을 끈 뒤 (ADR 0154) — 백업 쪽은 상해도 비어도 보지 않고, 원본이 상하거나
    없어지면 알린다. 스위치를 켜면 백업 쪽도 다시 본다."""
    run, ids = proposal
    await back_up(settings, tmp_path)
    assert await audit(settings, tmp_path).check() == "done"
    auto_backup(tmp_path / "config", on=False)
    week = iter(range(1, 9))

    async def found():
        now = SUNDAY + timedelta(days=7 * next(week))
        assert await audit(settings, tmp_path, now).check() == "done"
        return json.loads((tmp_path / "data/photo_audit/state.json").read_text())["found"]

    backups = tmp_path / "data/backups"
    store = backups / "photos"
    (store / f"{USER}/runs/{run}/{ids[0]}.jpg").write_bytes(b"photo-X")
    next(backups.glob("*.photos.json")).write_text("{")
    (backups / ".photo-check.json").write_text('{"doubtful": 3}')
    assert await found() == {}
    store.rename(tmp_path / "away")
    assert await found() == {} and titles(tmp_path) == []
    assert "이상 없음" in build_photo_check_line(settings)()
    live = tmp_path / f"data/photos/{USER}/runs/{run}"
    (live / f"{ids[0]}.jpg").write_bytes(b"photo-X")
    assert await found() == {"source": 1}
    shutil.rmtree(tmp_path / "data/photos")
    assert await found() == {"lost": 2, "no_source": 1}
    assert len(titles(tmp_path)) == 2 and not any("백업" in t for t in titles(tmp_path))
    (tmp_path / "away").rename(store)
    auto_backup(tmp_path / "config", on=True)
    assert await found() == {"both": 1, "lost": 1, "no_source": 1, "lists": 1}


@pytest.mark.parametrize("backed_up", [True, False])
async def test_deleted_proposals_and_swept_staging_are_quiet(
    settings, proposal, tmp_path, backed_up
):
    run, _ids = proposal
    photos, runs = build_photo_store(settings), FileRunStore(tmp_path / "runs")
    photos.stage(USER, b"never used", StoredPhoto(uploaded_at=datetime(2026, 1, 1, tzinfo=UTC)))
    if backed_up:
        await back_up(settings, tmp_path)
    runs.delete_run(USER, run)
    photos.delete_run(USER, run)
    assert photos.sweep(datetime(2027, 1, 1, tzinfo=UTC), alive=lambda *_: True).staged_removed
    assert await audit(settings, tmp_path).check() == "done" and titles(tmp_path) == []


def test_photos_in_use(tmp_path, settings, proposal):
    run, (a, b) = proposal
    runs = FileRunStore(tmp_path / "runs")
    used = PhotosUsedByProposals(runs)
    assert isinstance(used, PhotosInUse)
    at = f"{USER}/runs/{run}/"
    assert used() == {at + a, at + b}
    for number, ids in ((1, [a]), (2, [])):  # 뒤 버전에서 뺀 사진도 앞 버전에 있다
        groups = [PhotoGroup(id="pg0001", photos=[Photo(id=i) for i in ids])] if ids else []
        version = DraftVersion(version=number, created_at="", sections=[], photos=groups)
        runs.save_version(USER, run, version)
    assert used() == {at + a}
    (tmp_path / "runs" / USER / run / "versions/draft_v2.json").write_text("{")
    assert used() == {at + a}  # 깨진 버전 하나 때문에 멈추지 않는다


@pytest.mark.parametrize("name", ["is_alive", "load_figure_job", "figures_alive"])
def test_proposal_deleted_after_the_list_was_read_is_not_generating(
    tmp_path, proposal, monkeypatch, name
):
    run, _ids = proposal
    store = FileRunStore(tmp_path / "runs")
    state = store.load_state(USER, run)
    state.status = "running"
    store.save_state(state)
    store.save_figure_job(USER, run, FigureJob(status="drawing"))
    real = getattr(store, name)

    def deleted_first(user, run_id):
        store.delete_run(user, run_id)
        return real(user, run_id)

    monkeypatch.setattr(store, name, deleted_first)
    assert SomethingGenerating(store, reports=lambda: 0)() is False
    assert PhotosUsedByProposals(store)() == frozenset()


@pytest.mark.parametrize("name", ["list_versions", "load_request"])
def test_proposal_deleted_while_its_photos_are_collected(tmp_path, proposal, monkeypatch, name):
    store = FileRunStore(tmp_path / "runs")
    real = getattr(store, name)

    def deleted_first(user, run_id):
        store.delete_run(user, run_id)
        return real(user, run_id)

    monkeypatch.setattr(store, name, deleted_first)
    assert PhotosUsedByProposals(store)() == frozenset()
