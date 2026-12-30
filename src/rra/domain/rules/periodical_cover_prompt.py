"""표지 그림의 지시문 채우기 (ADR 0147) — 순수 함수. 지시문의 틀은 `prompts/periodical_cover.md`."""

from __future__ import annotations

import re
from collections.abc import Sequence

from rra.domain.models.periodical_settings import Palette
from rra.domain.rules.trust import escape_untrusted

STORY_CHARS = 1500  # 그림 하나의 주제를 알기에 넉넉하고, 보내는 상한(6,000자) 안이다
SCENE_CHARS = 300
NO_SCENE = "(not given: choose the object yourself)"
# 같은 주제라도 차례마다 다른 그림이 나오게
VIEWS = (
    "Three-quarter view from slightly above, the object turned to the left.",
    "Eye-level view straight from the front, calm and symmetrical.",
    "Low angle close to the ground, the object leading into depth.",
    "Close-up on the one detail that matters most, the rest falling into shadow.",
    "Wide view from above, the object small enough to be seen whole.",
    "Three-quarter view from the right, strong rim light from behind.",
)
# 그림에 넣지 않는 것. "surface"·"unbranded" 처럼 낱말 속에 든 것은 아니다
_BANNED = re.compile(
    r"\b(?:people|persons?|humans?|men|man(?!-made)|wom[ae]n|child(?:ren)?|kids?|lad(?:y|ies)|girls?|boys?|crowds?|workers?|engineers?"
    r"|inspectors?|technicians?|operators?|drivers?|passengers?|commuters?|crews?|staff|faces?"
    r"|hands|portraits?|texts?|letters?|lettering|words?|numbers|numerals|captions?|headlines?|labels?|signs?"
    r"|newspapers?|bar ?codes?|place names?|on[- ]screen"
    r"|QR|(?<!3D[- ])printed(?! circuit)"
    r"|signage|signboards?|billboards?|posters?|banners?|logos?|emblems?|trademarks?|brand(?:s|ed)?(?!-new)"
    r"|liver(?:y|ies)|flags?|accidents?|disasters?|fires?|flames?|flaming|burn(?:s|ing|ed|t)?"
    r"|smoke|explosions?|explod\w+|crash(?!worth|[- ](?:absorb|energy))\w*"
    r"|collaps(?!ib)\w*|collisions?|collid\w+|derail\w*|wreck\w*"
    r"|injur\w+|wounded|blood|victims?|casualt\w+|dead|deaths?)\b"
    r"|사람|인물|얼굴|작업자|승객|기관사|글자|글씨|문구|간판|표지판|로고|상표|깃발"
    r"|사고|화재|불길|불꽃|불타|폭발|충돌|추돌|탈선|부상|붕괴|무너|피해자|소녀|소년|어린이|신문|바코드"
    r"|화면\s?(?:속\s?|위\s?)?글|지도(?:의|에|\s?위)?\s?(?:지명|글)"
    r"|(?<![가-힣])아이(?:들)?(?:이|가|를|을|의|와|과|는|은|도)?(?![가-힣])",
    re.IGNORECASE,
)
_HUES = (
    (0.03, "red"),
    (0.065, "red-orange"),
    (0.095, "orange"),
    (0.15, "golden yellow"),
    (0.19, "yellow"),
    (0.42, "green"),
    (0.52, "teal"),
    (0.55, "cyan"),
    (0.69, "blue"),
    (0.8, "violet"),
    (0.94, "pink"),
    (1.01, "red"),
)


def drawable(scene: str, names: Sequence[str] = ()) -> bool:
    """그려도 되는 장면인가 — 사람·글자·상표·사고와 회사 이름(`names`)이 나오지 않는다."""
    if not scene.strip() or _BANNED.search(scene):
        return False
    return not any(re.search(rf"(?<!\w){re.escape(n)}(?![A-Za-z])", scene, re.I) for n in names)


def color_name(color: str) -> str:
    """'#F2A65A' → 'orange #F2A65A' — 그림 모델은 코드보다 이름을 잘 따른다."""
    r, g, b = (int(color[i : i + 2], 16) / 255 for i in (1, 3, 5))
    high, low = max(r, g, b), min(r, g, b)
    span, light = high - low, (high + low) / 2
    hue = 0.0
    if span:
        side = (
            (g - b) / span if high == r else (b - r) / span + 2 if high == g else (r - g) / span + 4
        )
        hue = side / 6 % 1
    # HLS 의 채도 — 아주 어두운 색도 물든 정도로 본다
    vivid = span / (2 * min(light, 1 - light)) if span else 0.0
    name = "grey" if vivid < 0.1 else next(n for top, n in _HUES if hue < top)
    tone = "very dark " if light < 0.2 else "dark " if light < 0.35 else ""
    return f"{tone}{name} {color}"


def cover_prompt(
    template: str,
    *,
    title: str,
    subtitle: str,
    reason: str,
    summaries: Sequence[str],
    palette: Palette | None,
    variant: int,
    scene: str = "",
) -> str:
    said = [t.strip() for t in (title, subtitle, reason, *summaries) if t.strip()]
    fill = {
        "{ground}": color_name(palette.dark) if palette else "very dark blue",
        "{accent}": color_name(palette.dark_accent) if palette else "warm orange",
        "{view}": VIEWS[(max(1, variant) - 1) % len(VIEWS)],
        "{scene}": escape_untrusted(scene.strip()[:SCENE_CHARS]) or NO_SCENE,
        # 자료의 글은 맨 나중에 — 그 안에 "{view}" 가 있어도 바뀌지 않게
        "{story}": escape_untrusted("\n".join(said)[:STORY_CHARS]),
    }
    for mark, text in fill.items():
        template = template.replace(mark, text)
    return template
