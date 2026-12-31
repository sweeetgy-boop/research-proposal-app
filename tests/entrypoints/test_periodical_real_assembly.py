"""꺼진 채 배포하는 기능을 켜고 **가짜 모드가 아닌** 앱을 조립해 본다 (ADR 0147).

가짜 모드는 AI 부품을 대역으로 바꾸므로, 함께 쓰는 부품의 꼴이 달라져 앱이 뜨지 않는 것을 놓친다.
자료 폴더는 비어 있고 바깥과의 연결은 막는다 — AI 를 부르지 않는다."""

from __future__ import annotations

import re
import socket
from datetime import date

import pytest
from pydantic import SecretStr

from rra import composition
from rra.application.usecases.compare_sentences import CompareSentences
from rra.application.usecases.write_monthly import WriteMonthly
from rra.domain.rules import periodical_compare as rules
from tests.entrypoints.test_api import AUTH
from tests.entrypoints.test_projects_api import client_for, make_settings
from tests.fakes import FakeEmbedding

SWITCHES = ("periodicals", "periodicals.monthly", "periodicals.compare", "editor.ai")


@pytest.fixture
def cut_off(monkeypatch):
    tried = []

    def refuse(self, address):
        tried.append(address)
        raise OSError("시험에서는 바깥에 연결하지 않는다")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    # 임베딩 모델은 선택 꾸러미라 CI 에 없다 — 이 시험이 보는 것은 AI 부품의 이음이다
    monkeypatch.setattr(composition, "build_embedding", lambda settings=None: FakeEmbedding())
    return tried


def real(tmp_path):
    return make_settings(tmp_path, turn_on=SWITCHES).model_copy(
        update={
            "fake_llm": False,
            "db_path": tmp_path / "data" / "rra.sqlite",
            "gemini_api_key": SecretStr("gemini-test-not-a-real-key"),
        }
    )


async def test_the_app_starts_with_the_comparing_ai_switched_on(tmp_path, cut_off, monkeypatch):
    # 임베딩 모델은 CI 에 없다 — 이 시험이 보려는 것이 아니다
    monkeypatch.setattr(composition, "build_embedding", lambda *a, **k: FakeEmbedding())
    settings = real(tmp_path)
    app = composition.build_api(settings)
    services = app.state.api_context.services
    comparer = services["periodicals"]._comparer
    assert isinstance(comparer._compare, CompareSentences) and comparer._rewriter is not None
    assert comparer._compare._read is rules.read  # 주간도 월간도 이 견주기 하나를 지난다
    desk = services["periodicals"]
    assert isinstance(desk._writer, WriteMonthly) and desk.settings.monthly.enabled
    month, _ = desk.open("staff:0000test0000", "monthly", date(2026, 11, 5))
    assert month.kind == "monthly" and len(desk.week_choices(month)) == 6
    assert services["editor"].rewriter is not None
    async with client_for(app) as c:
        features = (await c.get("/healthz")).json()["features"]
    assert features["periodicals"] is True and features["editor"] is True
    assert cut_off == []


async def test_the_schedule_command_gets_the_same_comparing_ai(tmp_path, cut_off, monkeypatch):
    """예약 명령은 앱을 거치지 않고 따로 조립한다 — 부품이 모자라면 새벽에야 드러난다."""
    monkeypatch.setattr(composition, "build_embedding", lambda *a, **k: FakeEmbedding())
    settings = real(tmp_path)
    path = tmp_path / "config" / "periodicals.yaml"
    text, n = re.subn(
        r"(?m)^(  (?:weekly|monthly): \{enabled:) false", r"\1 true", path.read_text("utf-8")
    )
    assert n == 2
    path.write_text(text, encoding="utf-8")
    drafts = composition.build_scheduled_drafts(settings)
    assert isinstance(drafts.desk._writer, WriteMonthly)
    comparer = drafts.desk._comparer
    assert isinstance(comparer._compare, CompareSentences) and comparer._rewriter is not None
    assert drafts.desk.sources and drafts.desk._painter is not None
    async with client_for(composition.build_api(settings)) as c:  # 화면도 켜진 예약을 보인다
        kinds = (await c.get("/v1/periodicals/schedule", headers=AUTH)).json()["kinds"]
    assert [k["enabled"] for k in kinds] == [True, True] and all(k["next_at"] for k in kinds)
    await drafts.desk.aclose()
    assert cut_off == []
