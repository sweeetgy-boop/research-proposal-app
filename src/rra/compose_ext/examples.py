"""예시 과제 조립 (ADR 0130) — `config/examples.yaml` 과 `config/examples/<id>/`. 스위치는 `enabled`
(파일이 없으면 꺼짐).

읽기 전용이다. 제안서·과제·문서 저장소, 자료 DB, 검색, AI 를 넘기지 않는다. 가짜 모드도 같은 파일을
읽는다(바깥 연결이 없다).
"""

from __future__ import annotations

from pathlib import Path

NEEDS_PROJECTS = False  # 과제 폴더가 꺼져도 볼 수 있다
FOLDER = "examples"


def build(parts):
    from rra.adapters.examples import FileExampleLibrary
    from rra.application.usecases.examples import ExampleShelf
    from rra.domain.models.example import ExamplesSettings

    cfg = parts.feature_config("examples", ExamplesSettings)
    if not cfg.enabled:
        return None
    library = FileExampleLibrary(Path(parts.settings.config_dir) / FOLDER)
    return ExampleShelf(library, cfg, parts.forms)
