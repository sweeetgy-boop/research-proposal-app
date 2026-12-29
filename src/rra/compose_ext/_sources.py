"""보고서 파일 읽기 (ADR 0135) — 조립 도우미. 기능이 아니라 다른 기능이 가져다 쓰는 것이다.

    from rra.compose_ext._sources import source_reader
    read = source_reader(parts)       # None = 꺼짐 (config/source_reader.yaml enabled)
    results = await read([SourceFile(name, data), …])

읽기 객체는 기능에 하나만 만든다(`build` 에서 한 번) — 요청마다 만들면 동시 실행 상한이 없다.
"""

from __future__ import annotations

from rra.domain.models.source_settings import SourceReaderSettings


def source_reader(parts):
    cfg = parts.feature_config("source_reader", SourceReaderSettings)
    if not cfg.enabled:
        return None
    from rra.adapters.parsing.source_reader import SandboxSourceReader
    from rra.application.usecases.read_sources import ReadSources

    return ReadSources(SandboxSourceReader(cfg))
