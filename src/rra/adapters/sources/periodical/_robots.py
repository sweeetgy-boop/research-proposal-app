"""robots.txt 판정 (순수) — RFC 9309: 가장 길게 맞는 줄이 이기고, 같으면 허용. `*`·`$` 를 안다.

표준 라이브러리의 `robotparser` 는 먼저 나온 줄이 이겨서, `Allow: /` 를 맨 위에 둔 파일
(국토교통부)의 막은 자리를 모두 허용으로 읽는다. 그래서 따로 둔다.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

# 이보다 크면 다 읽지 못한 것이다 — 막은 자리를 놓칠 수 있으므로 모두 막은 것으로 본다
MAX_CHARS = 512 * 1024
MAX_RULES = 5000
MAX_PATTERN = 2000


class Robots:
    def __init__(self, text: str, *, user_agent: str):
        self.rules: list[tuple[str, bool]] = []
        self.delay: float | None = None
        self.too_big = len(text) > MAX_CHARS
        if self.too_big:
            return
        self._read(text, user_agent.split("/")[0].strip().lower())

    def _read(self, text: str, agent: str) -> None:
        groups: list[tuple[set[str], list[tuple[str, str]]]] = []
        names: set[str] = set()
        lines: list[tuple[str, str]] = []
        for raw in text.splitlines():
            key, colon, value = raw.split("#", 1)[0].partition(":")
            key, value = key.strip().lower(), value.strip()
            if not colon:
                continue
            if key == "user-agent":
                if lines:
                    groups.append((names, lines))
                    names, lines = set(), []
                names.add(value.lower())
            elif names and key in ("allow", "disallow", "crawl-delay"):
                lines.append((key, value))
        groups.append((names, lines))
        mine = [g for g in groups if agent in g[0]] or [g for g in groups if "*" in g[0]]
        for key, value in (row for _, rows in mine for row in rows):
            if key == "crawl-delay":
                if re.fullmatch(r"\d+(\.\d+)?", value):
                    self.delay = float(value)
            elif value:
                self.rules.append((value, key == "allow"))

        self.too_big = len(self.rules) > MAX_RULES or any(
            len(p) > MAX_PATTERN for p, _ in self.rules
        )

    def allowed(self, url: str) -> bool:
        if self.too_big:
            return False
        parts = urlsplit(url)
        target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        hits = [(len(p), ok) for p, ok in self.rules if _matches(p, target)]
        return max(hits)[1] if hits else True


def _matches(pattern: str, target: str) -> bool:
    """조각을 앞에서부터 차례로 찾는다. 남이 쓴 `*` 를 정규식으로 옮기면 몇 개만 이어져도 멈춘다."""
    end = pattern.endswith("$")
    first, *rest = pattern.removesuffix("$").split("*")
    if not target.startswith(first):
        return False
    at = len(first)
    if not rest:
        return not end or at == len(target)
    last = rest.pop() if end else ""
    for piece in rest:
        found = target.find(piece, at)
        if found < 0:
            return False
        at = found + len(piece)
    return target.endswith(last) and len(target) - len(last) >= at
