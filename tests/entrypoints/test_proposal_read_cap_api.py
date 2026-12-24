"""타당성 검토서·문서 다듬기의 파일 읽기 동시 실행 상한 REST (ADR 0113) — 가짜 모드 앱(build_api).
실제 포트는 열지 않는다. 자식 실행 함수를 '붙잡아 두는' 가짜로 바꿔 자리가 찬 상태를 만들고, 놓아
주면 실제 격리 자식이 지어낸 제안서 HWPX 를 읽는다."""

from __future__ import annotations

import asyncio

import pytest

from rra.adapters.parsing import proposal_hwpx as adapter
from rra.domain.models.feasibility import FeasibilitySettings
from rra.domain.models.refine import RefineSettings
from rra.domain.models.report_upload import ReportsSettings
from tests.entrypoints.test_projects_api import (
    TODAY,
    client_for,
    guest,
    make_settings,
    staff,
)
from tests.fakes_feasibility import proposal_hwpx
from tests.fakes_refine import refine_hwpx

OCTET = {"content-type": "application/octet-stream"}
BUSY = "지금 올리는 파일이 많습니다. 잠시 뒤 다시 올려 주십시오."
TIGHT = "enabled: true\nmax_parallel: 1\nqueue_wait_sec: 0.05\n"
PATHS = {"feasibility": "/v1/feasibility/files", "refine": "/v1/refine/files"}
FILES = {"feasibility": proposal_hwpx, "refine": refine_hwpx}
# 화면에 나가면 안 되는 내부 낱말
INTERNAL = ("busy", "gate", "semaphore", "queue", "parallel", "slot", "subprocess", "sandbox")
HOLD_LIMIT = 15.0  # 가짜 자식이 붙잡는 시간의 안전선 — 상한이 깨져도 시험이 멈춰 서지 않게


def app_with(tmp_path, **yamls: str):
    """`app_with(tmp_path, feasibility=TIGHT, refine=TIGHT)` — 그 기능의 설정 파일을 바꾼 앱."""
    settings = make_settings(tmp_path)
    for name, text in yamls.items():
        (settings.config_dir / f"{name}.yaml").write_text(text, encoding="utf-8")
    from rra.composition import build_api

    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


class HeldChild:
    """`run_parser` 자리에 끼운다 — 들어온 읽기를 `release` 가 켜질 때까지 붙잡았다가 실제 자식으로
    읽는다. `inside` 는 지금 붙잡혀 있는 수."""

    def __init__(self, real):
        self.real = real
        self.release = asyncio.Event()
        self.inside = self.peak = self.calls = 0

    async def __call__(self, fd, fmt, limits):
        self.calls += 1
        self.inside += 1
        self.peak = max(self.peak, self.inside)
        try:
            await asyncio.wait_for(self.release.wait(), HOLD_LIMIT)
            return await self.real(fd, fmt, limits)
        finally:
            self.inside -= 1

    async def until_inside(self, n: int) -> None:
        for _ in range(400):
            if self.inside >= n:
                return
            await asyncio.sleep(0.005)
        raise AssertionError(f"읽기 {n}개가 자식까지 오지 않았다 (지금 {self.inside})")


@pytest.fixture
def child(monkeypatch):
    held = HeldChild(adapter.run_parser)
    monkeypatch.setattr(adapter, "run_parser", held)
    return held


async def upload(c, h, feature: str, data: bytes | None = None):
    return await c.post(
        PATHS[feature],
        headers={**h, **OCTET},
        content=FILES[feature]() if data is None else data,
    )


async def refused(c, h, feature: str, data: bytes | None = None):
    """자리가 없어 곧 거절될 올리기 — 거절되지 않고 자식까지 가 붙잡히면 멈춰 서지 않고 실패한다."""
    return await asyncio.wait_for(upload(c, h, feature, data), 5.0)


async def doc_count(c, h, feature: str) -> int:
    return len((await c.get(f"/v1/{feature}", headers=h)).json()["docs"])


@pytest.mark.parametrize("feature", ["feasibility", "refine"])
async def test_full_is_503_with_the_plain_notice_then_ok_once_a_slot_is_free(
    tmp_path, child, feature
):
    app = app_with(tmp_path, **{feature: TIGHT})
    async with client_for(app) as c:
        h = await staff(c)
        first = asyncio.create_task(upload(c, h, feature))
        await child.until_inside(1)  # 자리 하나가 찼다
        late = await refused(c, h, feature)
        assert late.status_code == 503, late.text
        body = late.json()
        assert body["detail"] == BUSY and body["status"] == 503
        assert "code" not in body  # 잠김·겹침 같은 갈래가 아니다
        assert not any(word in late.text.lower() for word in INTERNAL)
        assert await doc_count(c, h, feature) == 0  # 거절된 올리기는 문서를 만들지 않았다
        assert child.calls == 1  # 거절된 올리기는 자식을 띄우지 않았다
        child.release.set()
        assert (await first).status_code == 201  # 붙잡혀 있던 것은 끝까지 읽혔다
        again = await upload(c, h, feature)  # 자리가 나면 정상
        assert again.status_code == 201, again.text
        assert await doc_count(c, h, feature) == 2
        assert child.peak == 1


async def test_each_feature_has_its_own_limit(tmp_path, child):
    """한쪽 자리가 차도 다른 쪽은 읽는다 — 상한은 기능마다 따로(읽기 객체가 기능마다 하나)."""
    app = app_with(tmp_path, feasibility=TIGHT, refine=TIGHT)
    async with client_for(app) as c:
        h = await staff(c)
        review = asyncio.create_task(upload(c, h, "feasibility"))
        await child.until_inside(1)
        assert (await refused(c, h, "feasibility")).status_code == 503
        refine = asyncio.create_task(upload(c, h, "refine"))  # 검토서 자리가 차 있어도 들어간다
        await child.until_inside(2)
        assert (await refused(c, h, "refine")).status_code == 503
        assert (await refused(c, h, "feasibility")).status_code == 503
        child.release.set()
        assert [(await t).status_code for t in (review, refine)] == [201, 201]
        assert child.peak == 2 and child.calls == 2


@pytest.mark.parametrize("feature", ["feasibility", "refine"])
async def test_one_reader_per_feature_is_shared_by_every_request(tmp_path, child, feature):
    """설정한 수만큼만 함께 뜬다 — 요청마다 읽기 객체를 새로 만들면 이 상한이 없는 것과 같다."""
    app = app_with(tmp_path, **{feature: "enabled: true\nmax_parallel: 2\nqueue_wait_sec: 0.05\n"})
    async with client_for(app) as c:
        h = await staff(c)
        tasks = [asyncio.create_task(upload(c, h, feature)) for _ in range(5)]
        await child.until_inside(2)
        # 자리를 못 받은 셋이 먼저 끝난다 (어느 둘이 자리를 받았는지는 묻지 않는다)
        for _ in range(400):
            if sum(t.done() for t in tasks) == 3:
                break
            await asyncio.sleep(0.005)
        late = [t.result() for t in tasks if t.done()]
        assert [r.status_code for r in late] == [503, 503, 503] and child.inside == 2
        child.release.set()
        done = await asyncio.gather(*tasks)
        assert sorted(r.status_code for r in done) == [201, 201, 503, 503, 503]
        assert child.peak == 2 and child.calls == 2
        assert await doc_count(c, h, feature) == 2


async def test_files_refused_before_the_child_are_422_even_when_full(tmp_path, child):
    """빈 파일·HWPX 가 아닌 파일은 자리와 무관하게 파일 탓으로 답한다(503 이 아니다)."""
    app = app_with(tmp_path, feasibility=TIGHT, refine=TIGHT)
    async with client_for(app) as c:
        h = await staff(c)
        held = [asyncio.create_task(upload(c, h, f)) for f in ("feasibility", "refine")]
        await child.until_inside(2)
        for feature in ("feasibility", "refine"):
            for data, words in ((b"", "빈 파일"), (b"%PDF-1.7 fake", "HWPX")):
                r = await refused(c, h, feature, data)
                assert r.status_code == 422 and words in r.json()["detail"]
        child.release.set()
        assert [(await t).status_code for t in held] == [201, 201]


async def test_who_may_upload_is_unchanged_when_full(tmp_path, child):
    """자리가 차 있어도 권한이 먼저다 — 공용 계정의 검토서 올리기는 403, 남의 과제는 404."""
    app = app_with(tmp_path, feasibility=TIGHT)
    async with client_for(app) as c:
        h = await staff(c)
        held = asyncio.create_task(upload(c, h, "feasibility"))
        await child.until_inside(1)
        r = await asyncio.wait_for(
            c.post(
                "/v1/feasibility/files?project_id=p-aaaaaaaaaaaa",
                headers={**h, **OCTET},
                content=proposal_hwpx(),
            ),
            5.0,
        )
        assert r.status_code == 404
        async with client_for(app) as other:
            g = await guest(other)
            assert (await refused(other, g, "feasibility")).status_code == 403
        child.release.set()
        assert (await held).status_code == 201


async def test_guest_gets_the_same_503_on_the_refine_upload(tmp_path, child):
    """문서 다듬기는 공용 계정도 쓴다 — 자리가 차면 같은 503·같은 문구, 자리가 나면 201."""
    app = app_with(tmp_path, refine=TIGHT)
    async with client_for(app) as c:
        g = await guest(c)
        held = asyncio.create_task(upload(c, g, "refine"))
        await child.until_inside(1)
        late = await refused(c, g, "refine")
        assert late.status_code == 503 and late.json()["detail"] == BUSY
        assert not any(word in late.text.lower() for word in INTERNAL)
        assert await doc_count(c, g, "refine") == 0
        child.release.set()
        assert (await held).status_code == 201
        assert (await upload(c, g, "refine")).status_code == 201
        assert await doc_count(c, g, "refine") == 2


async def test_default_config_reads_as_before(tmp_path):
    """저장소의 설정 그대로(2개·20초) — 실제 자식으로 세 개를 한꺼번에 올려도 모두 읽힌다."""
    app = app_with(tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        got = await asyncio.gather(*(upload(c, h, "refine") for _ in range(3)))
        assert [r.status_code for r in got] == [201, 201, 201]
        got = await asyncio.gather(*(upload(c, h, "feasibility") for _ in range(3)))
        assert [r.status_code for r in got] == [201, 201, 201]


# ── 설정 ───────────────────────────────────────────────
@pytest.mark.parametrize("model", [FeasibilitySettings, RefineSettings])
def test_settings_defaults_match_the_report_upload(model):
    cfg, reports = model(), ReportsSettings()
    assert (cfg.max_parallel, cfg.queue_wait_sec) == (2, 20.0)
    assert (cfg.max_parallel, cfg.queue_wait_sec) == (reports.max_parallel, reports.queue_wait_sec)


@pytest.mark.parametrize("model", [FeasibilitySettings, RefineSettings, ReportsSettings])
@pytest.mark.parametrize(
    "bad",
    [
        {"max_parallel": 0},
        {"max_parallel": 17},
        {"max_parallel": -1},
        {"max_parallel": 1.5},
        {"queue_wait_sec": 0},
        {"queue_wait_sec": -1},
        {"queue_wait_sec": 120.5},
    ],
)
def test_settings_refuse_values_outside_the_range(model, bad):
    with pytest.raises(ValueError):
        model(**bad)


@pytest.mark.parametrize("model", [FeasibilitySettings, RefineSettings, ReportsSettings])
@pytest.mark.parametrize(
    "ok",
    [
        {"max_parallel": 1},
        {"max_parallel": 16},
        {"queue_wait_sec": 0.05},
        {"queue_wait_sec": 120},
    ],
)
def test_settings_accept_the_edges_of_the_range(model, ok):
    cfg = model(**ok)
    assert all(getattr(cfg, k) == v for k, v in ok.items())


@pytest.mark.parametrize("feature", ["feasibility", "refine"])
def test_shipped_config_carries_the_two_keys(feature):
    """저장소의 설정 파일에 두 칸이 적혀 있고 보고서 올리기와 값이 같다."""
    import yaml

    from tests.entrypoints.test_projects_api import ROOT

    mine = yaml.safe_load((ROOT / "config" / f"{feature}.yaml").read_text(encoding="utf-8"))
    reports = yaml.safe_load((ROOT / "config" / "reports.yaml").read_text(encoding="utf-8"))
    assert (mine["max_parallel"], mine["queue_wait_sec"]) == (2, 20)
    assert (mine["max_parallel"], mine["queue_wait_sec"]) == (
        reports["max_parallel"],
        reports["queue_wait_sec"],
    )


def reader_of(app, feature: str):
    """조립된 그 기능의 읽기 객체(`SandboxProposalReader`)."""
    return app.state.api_context.services[feature].read_hwpx.reader


@pytest.mark.parametrize("feature", ["feasibility", "refine"])
def test_config_values_reach_the_one_reader_of_the_feature(tmp_path, feature):
    app = app_with(tmp_path, **{feature: "enabled: true\nmax_parallel: 5\nqueue_wait_sec: 7\n"})
    mine = reader_of(app, feature)
    assert (mine.max_parallel, mine.queue_wait_sec) == (5, 7.0)
    assert (mine._gate.max_parallel, mine._gate.queue_wait_sec) == (5, 7.0)
    other = reader_of(app, "refine" if feature == "feasibility" else "feasibility")
    assert other is not mine and other._gate is not mine._gate  # 기능끼리 나눠 쓰지 않는다
    assert (other.max_parallel, other.queue_wait_sec) == (2, 20.0)  # 저장소의 설정 그대로
    if feature == "feasibility":  # 검토서 화면이 쥔 입구와 작업 문서(desk)의 입구는 같은 객체다
        svc = app.state.api_context.services["feasibility"]
        assert svc.read_hwpx is svc.desk.read_hwpx


@pytest.mark.parametrize("feature", ["feasibility", "refine"])
@pytest.mark.parametrize("line", ["max_parallel: 0", "max_parallel: 17", "queue_wait_sec: 0"])
def test_a_config_value_outside_the_range_stops_the_build(tmp_path, feature, line):
    """범위 밖 값은 조용히 넘어가지 않는다 — 앱을 만들 때 멈춘다."""
    with pytest.raises(ValueError):
        app_with(tmp_path, **{feature: f"enabled: true\n{line}\n"})
