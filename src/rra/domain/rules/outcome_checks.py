"""고른 예상 성과(안) → 실용화 계획(가~자) 체크 제안과 본문에 넣기 (ADR 0123) — 순수 함수.

- 어느 성과가 어느 항목인지는 `config/outcomes.yaml kinds[].checks` 에만 있다. "차. 실용화계획 있음"
  은 설정 모델이 받지 않는다(성과 종류가 아니다).
- 제안일 뿐이다. 저장은 사용자가 고른 key 만(`picked_keys`), 이미 체크된 것은 지우지 않고
  합친다(`merged`). 고른 성과를 나중에 빼도 체크는 그대로 두고 알리기만 한다(`left_over`).
- 본문에 넣기는 고른 성과만 규칙 문장으로(`chosen_lines`). 같은 줄이 문서 어느 칸에 있어도 다시
  넣지 않는다(`missing_lines`) — 제안서에서 이어 쓴 연구계획서에도 그 줄이 옮겨져 있다. 전에 넣은
  성과의 줄을 사용자가 고쳤으면 저절로 다시 넣지 않고 알린다(`to_insert`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from rra.domain.models.outcomes import OutcomesContent, OutcomesSettings
from rra.domain.models.selection import UTILIZATION
from rra.domain.rules import outcomes as base
from rra.domain.rules.outcome_kinds import kind_lines
from rra.domain.rules.review_flow import EDITABLE, REVIEWING, normalize_status

NOT_SUGGESTED = "제안된 항목이 아닙니다. 새로 불러온 뒤 다시 골라 주십시오."
PICK_ONE = "체크할 항목을 먼저 골라 주십시오."

# 제안서에 체크·본문을 저장할 수 없는 까닭 — 화면에 그대로 보인다
FINALIZED = "마무리한 제안서입니다. 최종 마무리 화면에서 [다시 열기]를 누른 뒤 할 수 있습니다."
UNDER_REVIEW = "검토하는 중입니다. 검토가 끝난 뒤 할 수 있습니다."
NOT_WRITTEN = "제안서 초안이 아직 없습니다. 초안을 만든 뒤 할 수 있습니다."
OLD_FORM = "이전 양식의 제안서라 고칠 수 없습니다."
UNSAVED = "제안서에 저장하지 않은 임시 편집이 있습니다. 먼저 저장하거나 버려 주십시오."
EMPTY_SECTION = "제안서의 '{title}' 항목이 비어 있습니다. 그 항목을 먼저 써 주십시오."


@dataclass(frozen=True)
class Picked:
    """고른 성과 하나."""

    id: str
    kind: str
    label: str
    title: str

    @property
    def shown(self) -> str:
        return f"{self.label} 「{self.title}」"


@dataclass(frozen=True)
class CheckRow:
    key: str
    label: str
    because: tuple[str, ...]  # 이 항목을 제안하는 고른 성과
    checked: bool  # 문서에 이미 체크돼 있다


def picked(settings: OutcomesSettings, content: OutcomesContent) -> list[Picked]:
    """고른 성과 — 문서에 적힌 순서(특허·논문 먼저)."""
    first, more = set(content.chosen), set(content.more_chosen)
    out = [
        Picked(c.id, c.branch, base.BRANCH_LABELS[c.branch], c.title)
        for c in content.candidates
        if c.id in first
    ]
    for c in content.more:
        if c.id in more:
            kind = settings.kind(c.kind)
            out.append(Picked(c.id, c.kind, kind.label if kind else c.kind_label, c.title))
    return out


# ── 체크 제안 ─────────────────────────────────────────────
def check_rows(
    settings: OutcomesSettings, content: OutcomesContent, checked: Iterable[str]
) -> list[CheckRow]:
    """제안할 항목 — 양식 순서(가~자). 고른 성과가 없으면 빈 목록."""
    why: dict[str, list[str]] = {}
    for p in picked(settings, content):
        kind = settings.kind(p.kind)
        for key in kind.checks if kind is not None else ():
            why.setdefault(key, []).append(p.shown)
    have = set(checked)
    return [
        CheckRow(key, label, tuple(why[key]), key in have)
        for key, label in UTILIZATION.items()
        if key in why
    ]


def picked_keys(rows: Sequence[CheckRow], keys: Sequence[str]) -> list[str]:
    """사용자가 고른 key — 지금 제안된 것만. 아니면 OutcomesInputError."""
    if not keys:
        raise base.OutcomesInputError(PICK_ONE)
    known = {r.key for r in rows}
    if any(k not in known for k in keys):
        raise base.OutcomesInputError(NOT_SUGGESTED)
    return [r.key for r in rows if r.key in set(keys)]


def merged(checked: Iterable[str], keys: Iterable[str]) -> list[str]:
    """이미 체크된 것 + 새로 고른 것 — 양식 순서. 있던 것은 하나도 빼지 않는다."""
    have = list(checked)
    want = {*have, *keys}
    return [k for k in UTILIZATION if k in want] + [k for k in have if k not in UTILIZATION]


def left_over(
    settings: OutcomesSettings,
    content: OutcomesContent,
    target: str,
    target_id: str,
    checked: Iterable[str],
) -> list[str]:
    """이 문서에서 전에 체크했는데 지금 고른 성과와는 이어지지 않는 항목 — 아직 체크돼 있는 것만.
    체크는 그대로 두고 화면이 알린다."""
    added = {k for r in content.checked if (r.target, r.id) == (target, target_id) for k in r.keys}
    now = {r.key for r in check_rows(settings, content, ())}
    return [k for k in UTILIZATION if k in added - now and k in set(checked)]


def with_record(rows: Sequence[BaseModel], record: BaseModel) -> list[dict]:
    """기록 끝에 하나를 더한 저장 값 — 최근 40건."""
    return [r.model_dump(mode="json") for r in [*rows, record][-40:]]


# ── 본문에 넣기 ───────────────────────────────────────────
def chosen_lines(
    settings: OutcomesSettings, content: OutcomesContent
) -> tuple[list[str], list[str]]:
    """고른 성과마다 (기대효과 줄들, 활용방안 줄들). 규칙 문장이다(AI 글 아님)."""
    pairs = [
        kind_lines(settings, p.kind, p.title, label=p.label) for p in picked(settings, content)
    ]
    return [e for e, _ in pairs], [u for _, u in pairs]


def missing_lines(texts: Iterable[str], lines: Sequence[str]) -> list[str]:
    """문서 글(모든 칸)에 아직 없는 줄 — 겹친 줄은 한 번."""
    have = {" ".join(t.split()) for t in texts}
    return [ln for ln in dict.fromkeys(lines) if " ".join(ln.split()) not in have]


@dataclass(frozen=True)
class Insert:
    """문서에 넣을 것 — 아직 없는 줄만."""

    effect: tuple[str, ...]
    use: tuple[str, ...]
    ids: tuple[str, ...]  # 그 줄의 성과
    held: tuple[str, ...]  # 전에 이 문서에 넣은 성과인데 넣은 줄이 지금 글에 없다 — 넣지 않는다

    @property
    def count(self) -> int:
        return len(self.effect) + len(self.use)


def to_insert(
    settings: OutcomesSettings,
    content: OutcomesContent,
    texts: Iterable[str],
    before: Iterable[str],
    *,
    again: bool = False,
) -> Insert:
    """고른 성과의 줄 가운데 문서 글에 없는 것. 전에 이 문서에 넣은 성과(`before`)의 줄이 없으면
    사용자가 고쳤거나 지웠거나 전 버전으로 되돌린 것이다 — 글만으로는 가를 수 없으므로 넣지 않고
    `held` 로 알린다. 사용자가 다시 넣겠다고 하면(`again`) 넣는다."""
    have, known = list(texts), set(before)
    effect, use = chosen_lines(settings, content)
    out_effect: list[str] = []
    out_use: list[str] = []
    ids: list[str] = []
    held: list[str] = []
    for p, e, u in zip(picked(settings, content), effect, use, strict=True):
        new_e = missing_lines([*have, *out_effect], [e])
        new_u = missing_lines([*have, *out_use], [u])
        if not new_e and not new_u:
            continue
        if p.id in known and not again:
            held.append(p.shown)
            continue
        out_effect += new_e
        out_use += new_u
        ids.append(p.id)
    return Insert(tuple(out_effect), tuple(out_use), tuple(ids), tuple(held))


def inserted_in_plan(
    content: OutcomesContent, plan_doc_id: str, plan_content: Mapping[str, Any] | None
) -> set[str]:
    """그 연구계획서에 이미 들어간 성과 — 직접 넣은 것과, 이어받은 제안서에 넣어 함께 옮겨 온 것."""
    mine = {i for r in content.applied if r.plan_doc_id == plan_doc_id for i in r.ids}
    return mine | _inherited(content, plan_content)


def _inherited(content: OutcomesContent, plan_content: Mapping[str, Any] | None) -> set[str]:
    """계획서가 이어받은 제안서(`source` — run_id·version)에 그때까지 넣은 성과. 이어받은 뒤에
    제안서에 넣은 것은 계획서에 온 적이 없으므로 세지 않는다. 버전을 알 수 없으면 모두 센다(겹치는
    것보다 한 번 더 묻는 쪽)."""
    source = (plan_content or {}).get("source")
    if not isinstance(source, Mapping) or source.get("origin") != "run":
        return set()
    upto = source.get("version")
    known = isinstance(upto, int) and not isinstance(upto, bool)
    return {
        i
        for r in content.applied_proposals
        if r.run_id == source.get("run_id") and (not known or r.version <= upto)
        for i in r.ids
    }


def inserted_in_proposal(content: OutcomesContent, run_id: str) -> set[str]:
    return {i for r in content.applied_proposals if r.run_id == run_id for i in r.ids}


# ── 제안서의 상태 ─────────────────────────────────────────
def proposal_block(status: str, *, legacy: bool = False) -> str | None:
    """지금 제안서에 체크·본문을 저장할 수 없는 까닭. 저장할 수 있으면 None.
    마무리한 제안서는 확정된 문서라 건드리지 않는다 — 다시 연 뒤에만."""
    now = normalize_status(status)
    if legacy:
        return OLD_FORM
    if now == "finalized":
        return FINALIZED
    if now in REVIEWING:
        return UNDER_REVIEW
    return None if now in EDITABLE else NOT_WRITTEN


def body_block(sections: Mapping[str, Sequence[str]], titles: Mapping[str, str]) -> str | None:
    """넣을 항목이 비어 있으면 넣지 않는다 — 생성하지 못한 항목이 이 줄만으로 채워진 것처럼
    보이지 않게."""
    for key in PROPOSAL_KEYS:
        if not sections.get(key):
            return EMPTY_SECTION.format(title=titles.get(key, key))
    return None


PROPOSAL_EFFECT_KEY = "expected_technology"
PROPOSAL_USE_KEY = "utilization"
PROPOSAL_KEYS = (PROPOSAL_EFFECT_KEY, PROPOSAL_USE_KEY)
