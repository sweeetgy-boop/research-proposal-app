"""PromptLibraryPort 구현 — 프롬프트를 .md 파일로 보관한다.

- 파일 이름은 allowlist 정규식으로만 받는다 (경로 탈출 차단).
- 패키지 자원으로 읽으므로 설치본에서도 동작한다. 개발 중에는 디렉터리를 덮어쓸 수 있다.
"""

from __future__ import annotations

import re
from importlib import resources
from pathlib import Path

PROMPT_PACKAGE = "rra.adapters.llm.prompts"
REVIEW_NAME = "review"
DIFFERENTIATE_NAME = "differentiate"
RECOMMEND_NAME = "recommend"
RECOMMEND_NOVEL_NAME = "recommend_novel"
OUTLINE_NAME = "outline"
CLARIFY_NAME = "clarify"
VISION_NAME = "vision"
STRUCTURE_NAME = "structure"
BRIEF_NAME = "brief"
DIAGNOSE_NAME = "diagnose"
FIGURES_NAME = "figures"
FIGURE_EDIT_NAME = "figure_edit"
FIGURE_TECHNIQUES_NAME = "figure_techniques"
SYSTEM_NAME = "system"
JSON_FALLBACK_NAME = "json_fallback"
SECTION_PREFIX = "section_"
_NAME = re.compile(r"^[a-z0-9_]+$")


class PromptNotFound(KeyError):
    """선언되지 않은 프롬프트 요청."""


class FilePromptLibrary:
    def __init__(self, directory: Path | str | None = None):
        self._dir = Path(directory) if directory else None
        self._cache: dict[str, str] = {}

    def _read(self, name: str) -> str:
        if not _NAME.fullmatch(name):
            raise PromptNotFound(f"허용되지 않는 프롬프트 이름입니다: {name!r}")
        if name in self._cache:
            return self._cache[name]
        filename = f"{name}.md"
        try:
            if self._dir is not None:
                text = (self._dir / filename).read_text(encoding="utf-8")
            else:
                text = (
                    resources.files(PROMPT_PACKAGE).joinpath(filename).read_text(encoding="utf-8")
                )
        except (FileNotFoundError, OSError) as exc:
            raise PromptNotFound(f"프롬프트 파일이 없습니다: {filename}") from exc
        text = text.strip()
        self._cache[name] = text
        return text

    # ── PromptLibraryPort ──────────────────────────────────
    def system(self) -> str:
        return self._read(SYSTEM_NAME)

    def section(self, key: str) -> str:
        return self._read(f"{SECTION_PREFIX}{key}")

    def review(self) -> str:
        return self._read(REVIEW_NAME)

    def differentiate(self) -> str:
        return self._read(DIFFERENTIATE_NAME)

    def recommend(self) -> str:
        return self._read(RECOMMEND_NAME)

    def recommend_novel(self) -> str:
        return self._read(RECOMMEND_NOVEL_NAME)

    def outline(self) -> str:
        return self._read(OUTLINE_NAME)

    def clarify(self) -> str:
        return self._read(CLARIFY_NAME)

    def vision(self) -> str:
        """이미지 판독(P3) 지시 — 보이는 것만 옮겨 적기, JSON 객체 하나."""
        return self._read(VISION_NAME)

    def structure(self) -> str:
        return self._read(STRUCTURE_NAME)

    def figures(self) -> str:
        return self._read(FIGURES_NAME)

    def figure_edit(self) -> str:
        return self._read(FIGURE_EDIT_NAME)

    def figure_techniques(self) -> str:
        return self._read(FIGURE_TECHNIQUES_NAME)

    def brief(self) -> str:
        return self._read(BRIEF_NAME)

    def diagnose(self) -> str:
        return self._read(DIAGNOSE_NAME)

    def named(self, name: str) -> str:
        """이름으로 읽는다 (소문자·숫자·밑줄만 — 경로 조각이 될 수 없다). 없으면 PromptNotFound."""
        return self._read(name)

    # ── 부가 ───────────────────────────────────────────────
    def json_fallback(self) -> str:
        return self._read(JSON_FALLBACK_NAME)

    def available_sections(self) -> list[str]:
        if self._dir is not None:
            names = [p.name for p in self._dir.iterdir()]
        else:
            names = [p.name for p in resources.files(PROMPT_PACKAGE).iterdir()]
        return sorted(
            n[len(SECTION_PREFIX) : -len(".md")]
            for n in names
            if n.startswith(SECTION_PREFIX) and n.endswith(".md")
        )
