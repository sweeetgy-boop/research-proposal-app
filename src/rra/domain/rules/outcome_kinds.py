"""예상 성과의 종류 규칙 (ADR 0122) — 순수 함수. 특허·논문의 규칙은 `rules/outcomes.py`.

특허·논문 밖의 종류의 후보마다(`check_kind`):
- 근거 항목 key 와 **그 항목 글에 그대로 있는 구절**을 대야 한다(`quoted`). 없으면 버림
  (`basis`·`quote`) — "과제의 어느 내용에서 나오는가"를 화면에 그 구절로 보인다.
- 이름에 과제 글의 낱말이 하나도 없으면 버림(`basis`) — 어느 과제에나 붙는 이름을 막는다.
- 지어낸 수치·이름·출처·실적형 표현은 공용 `invented_claims.invented` 로 버림(`invented`). 그 규칙은
  느슨하게 하지 않는다. 다만 규정·지침처럼 이름 끝에 앱이 정한 낱말(`name_words`)이 붙는 종류는,
  그 앞말이 **모두** 과제 글에 있을 때만 새로 만들 이름(안)으로 보고 그 이름 하나를 허용한다
  (`proposed_name`). 앞말이 하나라도 과제 글에 없으면 실제 있는 규정 이름을 지어낸 것으로 보고
  버린다. 이름 뒤에는 "제정·개정·(안)" 같은 말만 올 수 있다.
- 같은 내용은 **같은 종류 안에서만** 견준다. 비슷한 기존 건·차이점은 없다.
- 개수는 검증을 지난 것에서 자른다.

쓸 부서·적용 대상은 확인되지 않으면 **그 칸만 비운다**(`rules/outcome_facts` — 특허·논문도 같다).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from rra.domain.models.outcome_kinds import TITLE_SLOT, KindCandidate, OutcomeKind
from rra.domain.models.outcomes import MAX_TITLE_CHARS, BasisItem, OutcomesSettings
from rra.domain.models.research_field import ResearchField
from rra.domain.rules import outcomes as base
from rra.domain.rules.doc_refs import has_internal_id
from rra.domain.rules.invented_claims import invented, stem
from rra.domain.rules.outcome_facts import (
    department_of,
    in_text,
    norm,
    quoted,
    squash,
    target_of,
)
from rra.domain.rules.outcome_text import TITLE_STOPWORDS, clean_text, title_words
from rra.domain.rules.planned_lines import APPLIED_PREFIX

# ── 이름 ─────────────────────────────────────────────────
# 이름 뒤에 올 수 있는 말 — 새로 만들거나 고친다는 뜻뿐
_NAME_TAIL = (
    r"(?:\s*(?:제정|개정|제\s*·\s*개정|신설|보완|정비|마련|작성|수립))?"
    r"\s*(?:[(（]\s*(?:제정|개정|제\s*·\s*개정)?\s*안\s*[)）]|초안|안)?\s*$"
)


def proposed_name(title: str, name_words: Sequence[str], texts: Sequence[str]) -> str | None:
    """이름 끝이 앱이 정한 낱말인 제목("배수 점검 지침 개정(안)")을 본다.

    - 그런 꼴이 아니면 "" (이 규칙과 무관 — 공용 검사만).
    - 앞말이 모두 과제 글에 있으면 허용할 이름("배수 점검 지침").
    - 앞말이 없거나 과제 글에 없는 말이 있으면 None(버린다)."""
    if not name_words:
        return ""
    flat = squash(" ".join(texts)).lower()
    # 제목 가운데에 든 이름("○○업무기준에 따른 …")도 앞말이 과제 글에 있어야 한다
    tokens = [stem(w) for w in re.findall(r"[0-9A-Za-z가-힣]+", norm(title))]
    for i, token in enumerate(tokens):
        word = next((w for w in name_words if token.endswith(squash(w))), None)
        if word is None:
            continue
        front = token[: -len(squash(word))] or (tokens[i - 1] if i else "")
        if front and not in_text(front, flat):
            return None
    alts = "|".join(re.escape(norm(w)) for w in sorted(name_words, key=len, reverse=True))
    found = re.match(rf"(?P<front>.*?)(?P<word>{alts}){_NAME_TAIL}", norm(title))
    if found is None:
        return ""
    front = found.group("front").strip()
    words = [stem(w) for w in re.findall(r"[0-9A-Za-z가-힣]+", front)]
    words = [w for w in words if w and w not in TITLE_STOPWORDS]
    if not words or not all(in_text(w, flat) for w in words):
        return None
    return found.group("front") + found.group("word")


# 어느 과제에나 붙는 말 — 이것만 겹친 이름은 이 과제에서 나온 것이 아니다
_COMMON_WORDS: frozenset[str] = frozenset(
    "연구 개발 기술 방법 방안 개선 자료 시스템 작성 분석 활용 적용 관리 운영 과제 결과 안 개정 "
    "제정 매뉴얼 지침 규정 기준 프로그램 장치 시제품 보고서 표준".split()
)


def _about_project(title: str, texts: Sequence[str]) -> bool:
    flat = squash(" ".join(texts)).lower()
    words = [w for w in title_words(title) if len(w) >= 2 and w not in _COMMON_WORDS]
    return any(in_text(w, flat) for w in words)


# ── 검증 ─────────────────────────────────────────────────
def check_kind(
    item: Any, kind: OutcomeKind, *, basis: Mapping[str, BasisItem], users: str = ""
) -> tuple[KindCandidate | None, str | None]:
    """후보 하나 → (후보, None) 또는 (None, 버린 이유). 같은 내용·상한은 부르는 쪽이 본다."""
    if not isinstance(item, Mapping):
        return None, "bad_shape"
    title = clean_text(item.get("title"), MAX_TITLE_CHARS)
    keys = base.item_keys(item.get("basis"))
    if not title or keys is None or has_internal_id(str(item.get("title") or "")):
        return None, "bad_shape"
    used = [k for k in keys if k in basis]
    if not used:
        return None, "basis"
    from_key, quote = quoted(item.get("quote"), used, basis)
    if not quote:
        return None, "quote"
    used = [from_key, *[k for k in used if k != from_key]]
    texts = [basis[k].text for k in used]
    if not _about_project(title, texts):
        return None, "basis"
    name = proposed_name(title, kind.name_words, texts)
    if name is None:
        return None, "invented"
    if invented(norm(title), [*texts, users], terms=[name] if name else []) is not None:
        return None, "invented"
    everything = [b.text for b in basis.values()]
    return (
        KindCandidate(
            id="",
            kind=kind.key,
            kind_label=kind.label,
            title=title,
            basis=used,
            basis_titles=[basis[k].title for k in used],
            quote=quote,
            department=department_of(item.get("department"), users=users, texts=everything),
            target=target_of(item.get("target"), texts=[*everything, users]),
            pre_filing=kind.pre_filing,
        ),
        None,
    )


def check_kinds(
    data: Mapping[str, Any] | None,
    kinds: Sequence[OutcomeKind],
    basis: Sequence[BasisItem],
    settings: OutcomesSettings,
    *,
    users: str = "",
) -> tuple[list[KindCandidate], dict[str, int]]:
    """AI 응답 → 물은 종류마다 검증을 지난 후보(≤ 상한)와 버린 이유별 수. 묻지 않은 종류는 보지
    않는다."""
    by_key = {b.key: b for b in basis if b.text}
    drops: dict[str, int] = {}
    kept: list[KindCandidate] = []

    def drop(reason: str, n: int = 1) -> None:
        drops[reason] = drops.get(reason, 0) + n

    for kind in kinds:
        items = data.get(kind.key) if isinstance(data, Mapping) else None
        items = list(items) if isinstance(items, list) else []
        if len(items) > settings.inspect_per_branch:
            drop("over_limit", len(items) - settings.inspect_per_branch)
            items = items[: settings.inspect_per_branch]
        mine: list[KindCandidate] = []
        for item in items:
            cand, reason = check_kind(item, kind, basis=by_key, users=users)
            if cand is None:
                drop(reason or "bad_shape")
            elif any(base.same_content(cand.title, k.title, settings.same_content) for k in mine):
                drop("duplicate")
            elif len(mine) >= settings.limit(kind.key):
                drop("over_limit")
            else:
                mine.append(cand.model_copy(update={"id": f"{kind.key}-{len(mine) + 1}"}))
        kept.extend(mine)
    return kept, drops


# ── 프롬프트 ─────────────────────────────────────────────
def batches(kinds: Sequence[OutcomeKind], size: int) -> list[list[OutcomeKind]]:
    return [list(kinds[i : i + size]) for i in range(0, len(kinds), size)]


def build_kinds_prompt(
    basis: Sequence[BasisItem], kinds: Sequence[OutcomeKind], *, users: str = ""
) -> str:
    listed = "\n".join(
        f'<kind key="{k.key}" label="{k.label}" max="{k.max}">{k.guide}</kind>' for k in kinds
    )
    shape = (
        '{"title": "이름(안)", "basis": ["항목 key"], "quote": "그 항목에서 그대로 옮긴 구절", '
        '"department": "", "target": ""}'
    )
    return "\n\n".join(
        [
            "[과제 글 — 아래 항목은 제안자가 쓴 과제 내용이다. key 로 근거를 단다]\n"
            + "\n\n".join(base.basis_block(b) for b in basis),
            base.users_block(users),
            "[성과 종류 — 이 가운데 이 과제에 맞는 종류만]\n" + listed,
            f'[출력] JSON 객체 하나: {{"{kinds[0].key}": [{shape}], …}}. '
            f"key 는 {', '.join(k.key for k in kinds)} 만. 종류마다 0개부터 max 개까지, 맞지 않는 "
            "종류는 빈 목록. quote 는 basis 항목의 글에서 60자 안으로 그대로 옮긴다.",
        ]
    )


# ── 순서·문장 ──────────────────────────────────────
def ordered_kinds(kinds: Sequence[OutcomeKind], field: ResearchField | None) -> list[OutcomeKind]:
    """보여 주는 순서 — 확인한 분야가 없으면 설정에 적은 순서. 순서만 바꾸고 빼지 않는다."""
    if field is None:
        return list(kinds)
    return sorted(kinds, key=lambda k: getattr(k.order, field))  # 같은 수는 적은 순서


def kind_lines(
    settings: OutcomesSettings, key: str, title: str, *, label: str = ""
) -> tuple[str, str]:
    """고른 성과 하나 → (기대효과 줄, 활용방안 줄). 규칙 문장이다(AI 글 아님). 설정에서 빠진 종류는
    받을 때의 이름(`label`)으로."""
    kind = settings.kind(key)
    shown = f"{label or '기타'} 「{TITLE_SLOT}」"
    effect = kind.effect_line if kind is not None else shown
    use = kind.use_line if kind is not None else f"{shown} 활용 검토"
    prefix = f"{APPLIED_PREFIX} "
    return prefix + effect.replace(TITLE_SLOT, title), prefix + use.replace(TITLE_SLOT, title)
