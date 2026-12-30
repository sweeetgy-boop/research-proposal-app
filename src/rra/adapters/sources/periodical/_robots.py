"""robots.txt 판정 (순수) — RFC 9309: 가장 길게 맞는 줄이 이기고, 같으면 허용. `*`·`$` 를 안다.

표준 라이브러리의 `robotparser` 는 먼저 나온 줄이 이겨서, `Allow: /` 를 맨 위에 둔 파일
(국토교통부)의 막은 자리를 모두 허용으로 읽는다. 그래서 따로 둔다.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit


class Robots:
    def __init__(self, text: str, *, user_agent: str):
        self.rules: list[tuple[str, bool]] = []
        self.delay: float | None = None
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

    def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        hits = [(len(p), ok) for p, ok in self.rules if _matches(p, target)]
        return max(hits)[1] if hits else True


def _matches(pattern: str, target: str) -> bool:
    end = pattern.endswith("$")
    body = ".*".join(re.escape(p) for p in pattern.removesuffix("$").split("*"))
    return re.match(body + ("$" if end else ""), target) is not None
