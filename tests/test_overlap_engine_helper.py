"""유사과제 엔진 조립 공용 도우미 (ADR 0094·0095) — 공용 계정은 internal 을 뺀 저장소로 만든 엔진을,
사번·관리자는 전체 저장소 엔진을 쓴다(엔진은 둘만 만들어 다시 쓴다). 연구계획서는 공용 계정도 쓰므로
이 분리 하나가 공용 계정에게 internal 자료를 가린다."""

from __future__ import annotations

from types import SimpleNamespace

import rra.composition as composition
from rra.compose_ext._overlap import overlap_engine


class Parts:
    def __init__(self):
        self.settings = SimpleNamespace()
        self.llm = None
        self.local_slot = None
        self.live_search = SimpleNamespace(keywords=None)
        self.full, self.public = object(), object()

    def repository(self, principal):
        return self.public if principal.kind == "guest" else self.full


async def test_guest_and_staff_use_different_repositories(monkeypatch):
    built: list[object] = []

    class Engine:
        def __init__(self, repo):
            self.repo = repo

        async def run(self, req, *, ai):
            return SimpleNamespace(alerts=[self.repo])

    def fake_build(settings, *, repo, **kw):
        built.append(repo)
        return Engine(repo)

    monkeypatch.setattr(composition, "build_precheck", fake_build)
    monkeypatch.setattr(composition, "apply_overlap_switches", lambda found, *a, **k: found)
    parts = Parts()
    overlap = overlap_engine(parts)
    guest = SimpleNamespace(kind="guest")
    staff = SimpleNamespace(kind="staff")
    admin = SimpleNamespace(kind="admin")
    assert await overlap("req", guest) == [parts.public]
    assert await overlap("req", staff) == [parts.full]
    assert await overlap("req", admin) == [parts.full]
    assert await overlap("req", guest) == [parts.public]
    assert built == [parts.public, parts.full]  # 엔진은 둘만 만든다
