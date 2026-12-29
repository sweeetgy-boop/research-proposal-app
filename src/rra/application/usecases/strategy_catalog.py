"""전략체계 초안 확정 (`rra strategy promote`) — 사람만 실행한다.

초안(korail_strategy.draft.yaml)을 확정 파일(korail_strategy.yaml)로 복사하고, 기존 확정 파일은
`korail_strategy.yaml.bak-<시각>` 으로 남긴 뒤 strategy.yaml 의 source 를 confirmed 로 바꾼다.
초안이 StrategyCatalog 로 검증되지 않으면 아무것도 바꾸지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from rra.application.ports.clock import Clock
from rra.application.ports.strategy_files import StrategyFilesPort
from rra.domain.rules.strategy_draft import backup_name, confirmed_source, promotable


@dataclass(frozen=True)
class PromoteReport:
    target: Path
    backup: Path | None
    directions: int
    tasks: int


@dataclass(frozen=True)
class PromoteStrategy:
    files: StrategyFilesPort
    clock: Clock  # 서버의 벽시계 — 백업 이름과 바꾼 날짜

    def __call__(self, draft: Path, target: Path, strategy_cfg: Path) -> PromoteReport:
        if not self.files.has_file(draft):
            raise FileNotFoundError(f"초안 파일이 없습니다: {draft.name} (rra strategy draft)")
        catalog = promotable(self.files.read(draft))
        backup = None
        if self.files.has_file(target):
            backup = target.with_name(backup_name(target.name, self.clock()))
            self.files.copy(target, backup)
        self.files.copy(draft, target)
        self.files.write(strategy_cfg, confirmed_source(self.clock()))
        return PromoteReport(
            target=target,
            backup=backup,
            directions=len(catalog.directions),
            tasks=sum(len(d.tasks) for d in catalog.directions),
        )
