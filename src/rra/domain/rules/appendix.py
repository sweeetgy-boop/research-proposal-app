"""별첨 규칙 — 글 정리·병합 검증·열 폭 나누기 (ADR 0116). 순수 함수.

별첨(`domain/models/appendix.Appendix`)은 기능이 만든 표와 글이 제안서 한글 파일 끝에 붙는 중립
꼴이다. 이 모듈은 모델이 쓰는 규칙을 둔다(모델이 이 모듈을 부른다 — 이 모듈은 모델을 import 하지
않고 값만 받는다):

- `clean_text`: 별첨에 들어가는 **모든 글**이 지나는 정리. XML 에 넣을 수 없는 제어 문자, 영폭·
  방향 문자, 사용자 영역 문자(HWPX 굵은 글씨·그림 표식에 쓴다), 강조 기호 `**` 를 지운다. 글을
  자르지 않는다 — 상한을 넘으면 `ValueError`(잘린 금액·잘린 문장이 문서에 들어가지 않게).
- `check_merges`: 병합 범위 검증(범위 안·두 칸 이상·서로 겹치지 않음·머리 행과 본문 행을 가로
  지르지 않음·덮이는 칸은 빈칸·빈 행이나 빈 열이 생기지 않음).
- `column_widths`: 표 폭을 열에 나눈다(고정 폭 mm + 비율). 합은 늘 표 폭과 같다.
- `body_heading_key`: 이 줄이 다시 올린 제안서 읽기(`proposal_values.read_lines`)에서 본문 항목
  제목으로 읽히는가 — 별첨의 머리글·표 머리·표 설명에는 그런 글을 쓸 수 없다(모델이 막는다).
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Sequence

from rra.domain.rules import proposal_values

HWPUNIT_PER_MM = 7200 / 25.4
# 한/글이 그리는 가장 좁은 열 — 칸 좌우 여백(510×2) + 283
MIN_COLUMN_WIDTH = 510 * 2 + 283

# XML 1.0 금지 문자(탭·개행은 따로 다룬다) + DEL·C1 제어 문자 + 영폭·방향 문자 + 줄·문단 구분자 +
# BOM + 사용자 영역(굵은 글씨 표식 U+E000·U+E001 포함) + 짝 없는 대리 문자 + 비문자
_DROP = re.compile(
    "[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u2064\ufeff"
    "\ue000-\uf8ff\ud800-\udfff\ufffe\uffff]"
)
_EMPHASIS = re.compile(r"\*\*+")
_SPACES = re.compile(r"[ \t\u00a0\u3000]+")

Merge = tuple[int, int, int, int]  # (r0, c0, r1, c1) — 끝 포함, 격자 좌표(머리 행이 0)


def clean_text(value: object, *, limit: int, multiline: bool = False, max_lines: int = 1) -> str:
    """별첨에 넣을 글 정리. 한 줄 글은 줄바꿈을 공백으로, 여러 줄 글은 줄마다 정리한다(빈 줄은
    뺀다). 상한(글자 수·줄 수)을 넘으면 `ValueError` — 자르지 않는다."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("별첨의 글은 문자열이어야 합니다.")
    text = _EMPHASIS.sub("", _DROP.sub("", value.replace("\r\n", "\n").replace("\r", "\n")))
    lines = [_SPACES.sub(" ", ln).strip() for ln in text.split("\n")]
    if multiline:
        lines = [ln for ln in lines if ln]
        if len(lines) > max_lines:
            raise ValueError(f"한 칸의 글은 {max_lines}줄까지입니다.")
        out = "\n".join(lines)
    else:
        out = " ".join(ln for ln in lines if ln)
    if len(out) > limit:
        raise ValueError(f"글이 너무 깁니다 ({len(out)}자 > {limit}자).")
    return out


def body_heading_key(line: str) -> str | None:
    """이 줄이 올린 제안서 읽기에서 본문 항목 제목으로 읽히면 그 항목 key, 아니면 None.
    (항목이 아닌 머리글 — "성명"·"직급"·"기대효과" 같은 줄 — 은 읽기를 멈추게 할 뿐이라 괜찮다.)"""
    text = " ".join(str(line).split())
    if not text or text.startswith("※"):
        return None
    found = proposal_values._heading(text)  # noqa: SLF001 — 같은 규칙으로 판정해야 한다
    if found is None or found[0] == "stop":
        return None
    return found[0]


def check_merges(
    n_rows: int,
    n_cols: int,
    header_rows: int,
    merges: Iterable[Sequence[int]],
    is_blank: Callable[[int, int], bool],
) -> list[Merge]:
    """병합 범위 검증 → (r0, c0, r1, c1) 목록(위·왼쪽부터). 어긋나면 `ValueError`.

    `is_blank(r, c)`: 그 칸의 글이 비었는가 — 병합에 덮이는 칸(왼쪽 위 칸 말고)은 비어 있어야 한다.
    """
    out: list[Merge] = []
    owner: dict[tuple[int, int], int] = {}
    for n, raw in enumerate(merges):
        if len(raw) != 4 or any(isinstance(v, bool) or not isinstance(v, int) for v in raw):
            raise ValueError("병합은 (r0, c0, r1, c1) 정수 네 개입니다.")
        r0, c0, r1, c1 = (int(v) for v in raw)
        if not (0 <= r0 <= r1 < n_rows and 0 <= c0 <= c1 < n_cols):
            raise ValueError(f"병합 범위가 표 밖입니다: {(r0, c0, r1, c1)}")
        if r0 == r1 and c0 == c1:
            raise ValueError(f"병합은 두 칸 이상이어야 합니다: {(r0, c0, r1, c1)}")
        if r0 < header_rows <= r1:
            raise ValueError(f"머리 행과 본문 행을 함께 병합할 수 없습니다: {(r0, c0, r1, c1)}")
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if (r, c) in owner:
                    raise ValueError(f"병합 범위가 겹칩니다: {(r0, c0, r1, c1)}")
                owner[(r, c)] = n
                if (r, c) != (r0, c0) and not is_blank(r, c):
                    raise ValueError(f"병합에 덮이는 칸에 글이 있습니다: 행 {r}, 열 {c}")
        out.append((r0, c0, r1, c1))
    anchors = {(m[0], m[1]) for m in out}
    starts = {(r, c) for r in range(n_rows) for c in range(n_cols) if (r, c) not in owner}
    starts |= anchors
    if any(all((r, c) not in starts for c in range(n_cols)) for r in range(n_rows)):
        raise ValueError("병합으로 칸이 하나도 시작하지 않는 행이 생깁니다.")
    if any(all((r, c) not in starts for r in range(n_rows)) for c in range(n_cols)):
        raise ValueError("병합으로 칸이 하나도 시작하지 않는 열이 생깁니다.")
    return sorted(out)


def spans(merges: Iterable[Merge]) -> tuple[dict[tuple[int, int], tuple[int, int]], set]:
    """({병합의 왼쪽 위 칸: (줄 수, 칸 수)}, 덮여서 그리지 않는 칸들)."""
    anchor: dict[tuple[int, int], tuple[int, int]] = {}
    covered: set[tuple[int, int]] = set()
    for r0, c0, r1, c1 in merges:
        anchor[(r0, c0)] = (r1 - r0 + 1, c1 - c0 + 1)
        covered |= {
            (r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1) if (r, c) != (r0, c0)
        }
    return anchor, covered


def column_widths(
    total: int,
    columns: Sequence[tuple[float | None, float]],
    *,
    min_width: int = MIN_COLUMN_WIDTH,
) -> list[int]:
    """표 폭 `total`(HWPUNIT)을 열에 나눈다. columns = (고정 폭 mm 또는 None, 비율).

    고정 폭 열이 먼저 자리를 잡고 남은 폭을 비율 열이 나눈다. 고정 폭의 합이 표 폭을 넘거나 비율
    열에 가장 좁은 폭도 남지 않으면 모든 열을 (고정 폭은 그 폭, 비율 열은 가장 좁은 폭을 바탕으로)
    같은 배율로 줄인다. 어느 열도 `min_width` 보다 좁지 않고 합은 정확히 `total` 이다. 열이 너무
    많아 그렇게 나눌 수 없으면 `ValueError`."""
    n = len(columns)
    if n == 0:
        raise ValueError("열이 없습니다.")
    if total < n * min_width:
        raise ValueError("표 폭에 비해 열이 너무 많습니다.")
    fixed = [
        None if mm is None else max(min_width, round(mm * HWPUNIT_PER_MM)) for mm, _w in columns
    ]
    weights = [max(float(w), 0.0) if mm is None else 0.0 for mm, w in columns]
    flexible = [i for i, f in enumerate(fixed) if f is None]
    used = sum(f for f in fixed if f is not None)
    if not flexible or total - used < len(flexible) * min_width:
        # 고정 폭만 있거나 비율 열 자리가 없다 — 바라는 폭의 비율대로 전체를 맞춘다
        wanted = [f if f is not None else min_width for f in fixed]
        widths = _share(total, [float(w) for w in wanted], min_width)
    else:
        rest = _share(total - used, [weights[i] for i in flexible], min_width)
        widths = [f if f is not None else 0 for f in fixed]
        for i, w in zip(flexible, rest, strict=True):
            widths[i] = w
    return widths


def _share(total: int, weights: Sequence[float], min_width: int) -> list[int]:
    """`total` 을 비율대로 — 가장 좁은 폭을 먼저 주고 나머지를 비율로, 반올림 차이는 끝 열에."""
    n = len(weights)
    spare = total - n * min_width
    weight_sum = sum(weights)
    if weight_sum <= 0:
        weights, weight_sum = [1.0] * n, float(n)
    out = [min_width + math.floor(spare * w / weight_sum) for w in weights]
    out[-1] += total - sum(out)
    return out


def text_units(text: str) -> int:
    """글의 폭 어림 — 한글·전각은 2, 나머지는 1 (줄 수를 어림할 때 쓴다)."""
    return sum(2 if ord(ch) > 0x2E7F else 1 for ch in text)
