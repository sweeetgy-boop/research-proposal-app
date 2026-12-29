"""조립 확장 (ADR 0092) — 기능 하나 = 이 패키지의 모듈 하나.

    # src/rra/compose_ext/<기능>.py
    def build(parts: WorkspaceParts) -> object | None:
        cfg = parts.feature_config("<기능>", <기능>Settings)  # config/<기능>.yaml
        if not cfg.enabled:                 # 설정 모델에는 enabled 칸이 꼭 있다
            return None                     # 꺼짐 — 경로 없음, /healthz features false
        return <기능 서비스>(parts.projects, parts.ask("<기능>"), parts.prompts, …)

`composition.build_extensions(parts)` 가 이 패키지의 모듈을 이름순으로 찾아 `build` 를 부른다.
돌려준 서비스는 REST 확장(`rra.entrypoints.api.ext.<기능>.register(app, ctx)`)이
`ctx.services["<기능>"]` 로 받는다. 이 패키지는 `rra.composition` 과 같은 지위다 — 전 계층을
아는 조립이고 `build` 만 둔다
(규칙·계산은 domain, 흐름은 application, 바깥 연결은 adapters). 진입점(`rra.entrypoints`)은
import 하지 않는다(import-linter 계약 "compose_ext builds services and never imports entrypoints").

모듈 이름 = 기능 이름 = 서버 스위치 이름(`/healthz features`) = 웹 `FeatureManifest.id`.
`_` 로 시작하는 모듈은 기능으로 세지 않는다(공용 도우미). `projects` 는 과제 폴더가 쓰는 이름이라
모듈 이름으로 쓸 수 없다(시작할 때 오류).

**과제 폴더가 꺼져 있을 때**(`config/projects.yaml enabled: false`): 기능은 기본으로 과제·작업
문서에 기대는 것으로 본다 — `build` 를 부르지 않고 꺼진 것으로 친다(경로 없음, `/healthz features`
false). 과제에 기대지 않는 기능(알림·오류·건의·사용 실적 같은 것)은 모듈에
`NEEDS_PROJECTS = False` 를 적는다 — 그러면 과제 폴더가 꺼져도 조립된다(그때
`parts.projects` 는 None).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rra.settings import Settings

__all__ = ["WorkspaceParts"]


@dataclass
class WorkspaceParts:
    """확장 모듈(`rra.compose_ext.<기능>.build(parts)`)이 받는 부품 묶음 (가짜 모드도 같은 모양).

    기능은 여기 있는 것만으로 자기 서비스를 조립한다(공용 조립 함수를 고치지 않는다).
    """

    settings: Settings
    fake: bool
    runs: Any  # RunManager
    projects: Any  # ProjectManager — 과제 폴더가 꺼져 있으면 None
    store: Any  # RunStorePort (RunManager·ProjectManager 와 같은 저장소)
    forms: dict[str, Any]  # {서식 id: FormSpec}
    form_renderer: Any  # FormRendererPort
    # 알림 포트(NotifierPort, ADR 0093) — `await notifier.notify(Notification(…))`. 예외 없음
    notifier: Any
    prompts: Any  # PromptLibraryPort — `prompts.named("<이름>")`
    live_search: Any  # LiveSearch (REST·제안서와 같은 인스턴스)
    repo: Any  # DocumentRepository (전체)
    version: dict[str, Any]
    tasks: Any  # TaskRunner
    clock: Callable[[], str]  # 지금 시각 (UTC ISO 문자열)
    today: Callable[[], Any]  # 오늘 날짜 (date)
    new_token: Callable[[int], str]  # 임의 번호 — 소문자 16진수 2×n 자 (ports/clock.NewToken)
    llm: Any = None  # 가짜 모드·시험에서 주입한 LLM (운영은 None)
    local_slot: Any = None  # 로컬 모델 슬롯 (생성과 같은 것)
    include_internal: bool = True  # False 면 공용 계정에는 internal 자료를 뺀다
    daily_jobs: Any = None  # 하루 한 번 할 일(DailyJobs, 알림용) — REST 는 `ctx.add_daily_job`
    _asks: dict[str, Any] = field(default_factory=dict)
    _live_sources: Any = None

    def ask(self, stage: str, *, fake_llm: Any = None):
        """그 단계의 ArgonFirst (`await ask.ask(prompt, system=…, check=…)`). `config/llm.yaml
        stages.<stage>` 가 없으면 `workspace` 단계 설정을 쓴다. 가짜 모드에서 기능이 자기 가짜
        답을 쓰려면 fake_llm 을 준다(없으면 공용 가짜 LLM)."""
        if self.fake and fake_llm is not None:
            from rra.application.usecases.argon_first import ArgonFirst

            return ArgonFirst(None, fake_llm)
        if stage not in self._asks:
            from rra.composition import build_ask

            self._asks[stage] = build_ask(
                self.settings, stage, llm=self.llm, local_slot=self.local_slot
            )
        return self._asks[stage]

    def repository(self, principal: Any):
        """그 사람이 볼 수 있는 자료 저장소 — 공용 계정은 internal 을 뺀다(설정이 그럴 때).
        principal 은 꼭 준다(빼먹으면 공용 계정에 internal 자료가 나갈 수 있다 — None 은 오류).
        사람과 무관하게 전체 저장소가 필요하면 `parts.repo` 를 쓴다."""
        if principal is None:
            raise ValueError("repository(principal) 에는 보는 사람을 꼭 준다 — 전체는 parts.repo")
        if getattr(principal, "kind", None) == "guest":
            if not self.include_internal:
                from rra.composition import public_repository

                return public_repository(self.repo)
        return self.repo

    def live_sources(self) -> dict[str, Any]:
        """실시간 검색 자료원 {이름: LiveSourcePort} — 처음 부를 때 만든다(가짜 모드는 가짜)."""
        if self._live_sources is None:
            if self.fake:
                from rra.adapters.fake import fake_live_sources

                self._live_sources = fake_live_sources()
            else:
                from rra.composition import build_live_sources

                self._live_sources = build_live_sources(self.settings)
        return self._live_sources

    def data_dir(self, key: str) -> Path:
        """기능의 데이터 폴더 — 위치 표에 있는 키면 그 위치, 아니면 `<데이터 폴더>/<key>`.
        가짜 모드에서는 데이터 폴더에 쓰지 않는다(메모리 구현을 쓴다)."""
        from rra.config_loader import feature_data_dir

        return feature_data_dir(self.settings, key)

    def feature_config(self, name: str, model: type):
        """`config/<name>.yaml` → model (config_loader.feature_config)."""
        from rra.config_loader import feature_config

        return feature_config(self.settings, name, model)
