"""예상 성과의 종류 규칙 (ADR 0122) — 순수 함수. 특허·논문의 규칙은 `rules/outcomes.py`.

특허·논문 밖의 종류의 후보마다(`check_kind`):
- 근거 항목 key 와 **그 항목 글에 그대로 있는 구절**을 대야 한다(`quoted`). 없으면 버림
  (`basis`·`quote`) — "과제의 어느 내용에서 나오는가"를 화면에 그 구절로 보인다.
- 이름에 과제 글의 낱말이 하나도 없으면 버림(`basis`) — 어느 과제에나 붙는 이름을 막는다.
- 규정·지침류 낱말이 든 이름은 **어느 종류든** 그 앞말이 과제 글(든 항목이 아니라 전체)에 있어야
  한다(`rule_name_ok`) — 아니면 실제 있는 규정 이름을 지어낸 것으로 보고 버린다(`invented`).
- 지어낸 수치·기관·이름·출처·실적형 표현은 공용 `invented_claims.invented` 로 버림(`invented`) — 든
  항목의 글과 견준다(과제 글에 있는 "용접부" 같은 부위 낱말은 기관으로 보지 않는다 —
  `part_words`). 그 규칙은 근거 글에 없는 "…규정·…지침"을 모두 버리므로, 그런 이름을 짓는
  종류(`name_words`)는 위 검사를 지난 뒤 그 낱말만 빼고 나머지를 견준다.
- 비슷한 기존 건·차이점은 없다.

종류를 나눠 동시에 물으므로 검증(`vet_kinds`, 호출마다)과 추리기(`settle`, 답을 모두 모은 뒤
한 번)를 나눈다. `settle` 은 같은 성과를 앞 종류에만 남기고(기타는 늘 맨 뒤) 종류마다 개수를
자른다 — 설정의 종류 순서로만 정해지므로 어느 호출이 먼저 끝나도 결과가 같다. 특허·논문은
견주지 않는다. 권리 종류(설정 `pre_filing`, 실용신안·디자인)와 일반 종류는 서로 빼지 않는다.

쓸 부서·적용 대상은 확인되지 않으면 **그 칸만 비운다**(`rules/outcome_facts` — 특허·논문도 같다).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from itertools import takewhile
from typing import Any

from rra.domain.models.outcome_kinds import TITLE_SLOT, KindCandidate, OutcomeKind
from rra.domain.models.outcomes import MAX_TITLE_CHARS, BasisItem, OutcomesSettings
from rra.domain.models.research_field import ResearchField
from rra.domain.rules import outcomes as base
from rra.domain.rules.doc_refs import has_internal_id
from rra.domain.rules.invented_claims import invented
from rra.domain.rules.outcome_facts import (
    SourceText,
    base_of,
    department_of,
    norm,
    part_words,
    quoted,
    target_of,
    word_in_text,
    words_of,
)
from rra.domain.rules.outcome_overlap import same_outcome
from rra.domain.rules.outcome_text import TITLE_STOPWORDS, clean_text
from rra.domain.rules.planned_lines import APPLIED_PREFIX

OTHER_KIND = "other"  # 기타 — 다른 종류와 겹치면 늘 여기서 뺀다

# ── 이름 ─────────────────────────────────────────────────
# 규정·지침류를 가리키는 낱말 — 어절 어디에 있어도(뒤에 집·서·표가 붙어도) 이름으로 본다.
# 설정의 `rule_words` 와 종류의 `name_words` 를 여기에 더한다
RULE_WORDS: frozenset[str] = frozenset(
    "규정 규칙 세칙 내규 예규 고시 훈령 조례 규약 규준 수칙 준칙 강령 지침 요령 편람 교범 시방 "
    "시방서 매뉴얼 메뉴얼 핸드북 가이드라인 가이드북 가이드 지도서 지시서 안내서 절차서 표준서 "
    "기준 규격 표준".split()
)
# 낱말 사이를 잇거나 새로 만들거나 고친다는 뜻뿐인 말 — 이름을 이루지 않는다
_LINK_WORDS: frozenset[str] = TITLE_STOPWORDS | frozenset(
    "위한 위해 통한 따른 관한 대한 의한 및 등 또는 제 제정 개정 신설 보완 마련 작성 "
    "수립 초안 안".split()
)
# 어느 과제에나 붙는 말 — 이것만 겹친 이름은 이 과제에서 나온 것이 아니다
_COMMON_WORDS: frozenset[str] = frozenset(
    "연구 개발 기술 방법 방안 개선 자료 시스템 작성 분석 활용 적용 관리 운영 과제 결과 안 개정 "
    "제정 매뉴얼 지침 규정 기준 프로그램 장치 시제품 보고서 표준".split()
)


def _made_of(word: str, parts: frozenset[str]) -> bool:
    """그 어절이 `parts` 의 낱말만 이어 붙인 것인가("안전관리" = 안전 + 관리)."""
    ends = {0}
    for at in range(1, len(word) + 1):
        if any(word[k:at] in parts for k in tuple(ends)):
            ends.add(at)
    return len(word) in ends


def _rule_front(token: str, words: frozenset[str]) -> str | None:
    """어절에 규정류 낱말이 있으면 그 앞말("선로점검예규" → "선로점검", "지침" → ""), 없으면
    None."""
    found = [at for at in (token.find(w) for w in words) if at >= 0]
    return token[: min(found)] if found else None


def rule_name_ok(
    title: str, source: SourceText, *, words: frozenset[str], generic: frozenset[str]
) -> bool:
    """제목에 든 규정·지침류 이름이 **이 과제에서 새로 지은 이름**인가. 그런 이름이 없으면 True.

    규정류 낱말이 든 어절마다 그 앞의 말 전부(어절 안의 앞말과 띄어 쓴 앞 어절)를 본다:
    - 모두 과제 글에 있거나, 이어 주는 말이거나, 설정의 짧은 일반어(`generic`)와 똑같은 말이고
    - 그 가운데 **일반어가 아닌 과제 글의 낱말이 하나 이상** 있어야 한다("안전관리 규정"은 버린다).
    앞에 아무 말도 없는 어절("표준 배수로 점검표")은 가리키는 이름이 없어 보지 않는다."""
    plain = generic | words | _LINK_WORDS
    before: list[str] = []

    def has(word: str) -> bool:
        return word_in_text(word, source)

    for token in words_of(title):
        front = _rule_front(token, words)
        if front is None:
            before.append(token)
            continue
        names = [*before, *([front] if front else [])]
        if not names:
            continue
        for name in names:
            shorter = name[:-1] if len(name) > 2 and name[-1] in "별용형" else name
            if not any(w in plain or base_of(w) in plain or has(w) for w in (name, shorter)):
                return False
        if not any(has(n) and not _made_of(base_of(n), plain) for n in names):
            return False
    return True


def _without(title: str, words: Sequence[str]) -> str:
    """앱이 정한 낱말을 뺀 제목 — 나머지는 공용 `invented` 검사를 그대로 받는다."""
    if not words:
        return title
    alts = "|".join(re.escape(norm(w)) for w in sorted(words, key=len, reverse=True))
    return " ".join(re.sub(alts, " ", title).split())


def _about_project(title: str, source: SourceText) -> bool:
    words = [w for w in words_of(title) if len(w) >= 2 and base_of(w) not in _COMMON_WORDS]
    return any(word_in_text(w, source) for w in words)


# ── 검증 ─────────────────────────────────────────────────
def check_kind(
    item: Any,
    kind: OutcomeKind,
    *,
    basis: Mapping[str, BasisItem],
    settings: OutcomesSettings,
    users: str = "",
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
    everything = [b.text for b in basis.values()]
    source = SourceText([*everything, users])
    if not _about_project(title, source):
        return None, "basis"
    words = RULE_WORDS | frozenset(settings.rule_words) | frozenset(kind.name_words)
    if not rule_name_ok(title, source, words=words, generic=frozenset(settings.generic_words)):
        return None, "invented"
    rest = _without(norm(title), kind.name_words)
    if invented(rest, [*texts, users], terms=part_words(rest, source)) is not None:
        return None, "invented"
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


def vet_kinds(
    data: Mapping[str, Any] | None,
    kinds: Sequence[OutcomeKind],
    basis: Sequence[BasisItem],
    settings: OutcomesSettings,
    *,
    users: str = "",
) -> tuple[list[KindCandidate], dict[str, int]]:
    """AI 응답 하나 → 물은 종류마다 검증을 지난 후보와 버린 이유별 수. 묻지 않은 종류는 보지
    않는다. 같은 내용·개수·번호는 `settle` 이 정한다."""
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
        for item in items:
            cand, reason = check_kind(item, kind, basis=by_key, settings=settings, users=users)
            if cand is None:
                drop(reason or "bad_shape")
            else:
                kept.append(cand)
    return kept, drops


def asking_order(settings: OutcomesSettings) -> list[OutcomeKind]:
    """특허·논문 밖의 종류를 묻고 추리는 순서 — 설정에 적은 순서, 기타는 어디에 적어도 맨 뒤."""
    return sorted(settings.other_kinds(), key=lambda k: k.key == OTHER_KIND)


def settle(
    vetted: Iterable[KindCandidate], settings: OutcomesSettings
) -> tuple[list[KindCandidate], dict[str, int]]:
    """모든 호출의 후보 → 남길 것(설정의 종류 순서, 번호를 붙여)과 버린 이유별 수.

    종류를 순서대로(기타는 맨 뒤) 보며, **앞 종류에 남은 것**과 같은 성과면 빼고 남은 것에서 개수를
    자른다. 권리 종류(`pre_filing`)는 특허처럼 다른 종류 때문에 빠지지 않고 다른 종류를 빼지도
    않는다(같은 결과물이 시제품이면서 실용신안일 수 있다) — 기타만 양쪽 모두와 견준다.
    같은 종류 안의 같은 내용(`same_content`)은 그 종류에 **남은 것**과만 견준다 — 앞 종류와 겹쳐
    빠진 후보 때문에 비슷한 다른 후보까지 사라지지 않게."""
    rows: dict[str, list[KindCandidate]] = {}
    for cand in vetted:
        rows.setdefault(cand.kind, []).append(cand)
    rights = {k.key for k in settings.other_kinds() if k.pre_filing}
    doc_words = RULE_WORDS | frozenset(settings.rule_words)
    drops: dict[str, int] = {}
    kept: dict[str, list[KindCandidate]] = {}

    for key in (k.key for k in asking_order(settings)):
        against = [k for k in kept if key == OTHER_KIND or (key not in rights and k not in rights)]
        earlier = [c.title for k in against for c in kept[k]]
        mine: list[KindCandidate] = []
        for cand in rows.get(key, []):
            if any(
                same_outcome(cand.title, t, settings.across_kinds, doc_words=doc_words)
                for t in earlier
            ) or any(base.same_content(cand.title, k.title, settings.same_content) for k in mine):
                drops["duplicate"] = drops.get("duplicate", 0) + 1
            elif len(mine) >= settings.limit(key):
                drops["over_limit"] = drops.get("over_limit", 0) + 1
            else:
                mine.append(cand.model_copy(update={"id": f"{key}-{len(mine) + 1}"}))
        kept[key] = mine
    return [c for k in settings.other_kinds() for c in kept[k.key]], drops


def answered(data: Mapping[str, Any], keys: Iterable[str]) -> set[str]:
    """AI 가 답한 종류 — 빈 목록과 `null` 은 "추천 없음"이라는 답이고, key 가 없거나 다른 꼴이면
    답하지 않은 것이다("확인하지 못함")."""
    return {k for k in keys if k in data and (data[k] is None or isinstance(data[k], list))}


# ── 프롬프트 ─────────────────────────────────────────────
def batches(kinds: Sequence[OutcomeKind], size: int) -> list[list[OutcomeKind]]:
    return [list(kinds[i : i + size]) for i in range(0, len(kinds), size)]


def build_kinds_prompt(
    basis: Sequence[BasisItem],
    kinds: Sequence[OutcomeKind],
    *,
    users: str = "",
    every: Sequence[OutcomeKind] = (),
) -> str:
    """`every` 는 특허·논문 밖의 모든 종류(`asking_order`) — 이 호출보다 **앞선** 종류의 이름을
    알려, 거기에 들 성과를 여기에(특히 기타에) 넣지 않게 한다. 뒤의 종류는 알리지 않는다 — 두
    호출이 서로 미루면 양쪽에서 빠진다. 권리 종류는 다른 종류와 함께 나올 수 있어 `right` 로
    표시하고, 따로 묻는 종류의 이름에는 넣지 않는다."""
    asked = {k.key for k in kinds}
    earlier = takewhile(lambda k: k.key not in asked, every)
    elsewhere = [k.label for k in earlier if not k.pre_filing]
    listed = "\n".join(
        f'<kind key="{k.key}" label="{k.label}" max="{k.max}"'
        f"{' right="yes"' if k.pre_filing else ''}>{k.guide}</kind>"
        for k in kinds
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
            *(
                [
                    "[다른 곳에서 따로 묻는 종류 — 여기에 드는 성과는 내지 않는다]\n"
                    + ", ".join(elsewhere)
                ]
                if elsewhere
                else []
            ),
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
