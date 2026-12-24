"""유사과제 연구비 참고 규칙 (ADR 0118) — 순수 함수. 유사과제 판정·차단에는 쓰지 않는다.

1. `pick_rows`: ② 유사과제 표의 행 가운데 볼 것 — [유사함]으로 본 행과, 나머지 행(접힌 행과
   제안자가 직접 [관련 없음]으로 고른 행은 뺀다).
2. `build_reference`: 사내 자료(own 티어의 사내 과제 목록·공시 요약문)의 `raw.budget_krw`(원)만.
   - 쓰는 값 = 정수이고 하한 이상 상한 이하. 0·음수·범위 밖·글자는 통계에서 빼고 "연구비 값 확인
     필요"로 보인다. 값이 아예 없는 과제는 건수만 알린다.
   - 같은 과제는 한 번: 제목이 같거나 연도·차수만 다른 것(`series.group_key`)을 한 과제로 묶고,
     대표 값은 **가장 최근 연도**의 값, 같은 판이 두 자료에 있으면 **사내 과제 목록** 값이 먼저다
     (공시 요약문은 글에서 읽어 더한 값이라 덜 믿는다). 다른 값은 함께 보인다.
   - [유사함] 과제의 쓰는 값이 3건 미만이면 표에 나온 나머지 사내 과제까지 넓힌다(구분해 표시).
   - 통계(최소·최대·중간값)는 쓰는 값이 3건 이상일 때만. 평균은 내지 않는다.
3. `view`: 화면 문구. 문서 번호는 내보내지 않는다. 금액 칸을 채우는 값이 아니라 참고다.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from pydantic import ValidationError

from rra.domain.models import Document, OverlapAlert
from rra.domain.models.budget_reference import (
    BudgetReference,
    ReferenceItem,
    ReferenceStats,
    ReferenceValue,
)
from rra.domain.rules.overlap import STATUS_LABELS
from rra.domain.rules.precheck_levels import folded
from rra.domain.rules.series import display_title, group_key, title_year
from rra.domain.rules.similar_choice import title_key

CONTENT_KEY = "reference"
MIN_FOR_RANGE = 3  # 이보다 적으면 범위·중간값을 내지 않는다 (소유자 요구)
MAX_ITEMS = 30
MAX_OTHERS = 10
MAX_TITLE = 200
MAX_TEXT = 60
KIND_LABELS: dict[str, str] = {"own": "사내 과제 목록", "alio": "공시 요약문"}
_KIND_ORDER = {"own": 0, "alio": 1}

SIMILAR_LABEL = "유사함"
TABLE_LABEL = "표에 나온 사내 과제"
CHECK_LABEL = "연구비 값 확인 필요"
TOO_FEW = "참고할 과제가 3건보다 적어 범위를 내지 않습니다."
NONE_FOUND = "연구비 값이 있는 유사 과제가 없습니다."
NO_ROWS = "유사과제 확인에서 비슷한 과제를 찾지 못했습니다."
CAUTIONS = (
    "참고 자료입니다 — 금액을 정해 주는 것이 아니며, 아래 금액 칸은 채우지 않습니다.",
    "과제마다 연구기간과 연도가 달라 그대로 견줄 수 없습니다.",
)
FAILED = "유사과제를 확인하지 못했습니다. 잠시 뒤 다시 찾아 주십시오."
NO_REQUEST = "제안서 입력을 읽지 못해 유사과제를 찾지 못했습니다."


@dataclass(frozen=True)
class PickedRow:
    """유사과제 표의 행 하나 — 볼 문서 번호(대표 먼저, 연작·같은 제목으로 묶인 것 다음)."""

    doc_ids: tuple[str, ...]
    similar: bool


@dataclass(frozen=True)
class SourceRow:
    """행 하나에서 읽은 문서들."""

    docs: tuple[Document, ...]
    similar: bool


# ── 어느 행을 보는가 ────────────────────────────────────────
def _user_rejected(
    alert: OverlapAlert, choices: Mapping[str, str], sources: Mapping[str, str]
) -> bool:
    """제안자가 직접 [관련 없음]으로 골랐는가 — 화면이 미리 고른 값(ai_prefill)은 아니다."""
    for i in (alert.doc_id, *alert.merged_ids):
        if i in choices:
            return choices[i] == "unrelated" and sources.get(i, "user") == "user"
    return False


def pick_rows(
    alerts: Sequence[OverlapAlert],
    similar_ids: Collection[str],
    choices: Mapping[str, str],
    sources: Mapping[str, str],
) -> list[PickedRow]:
    """표의 순서 그대로. similar_ids = [유사함]으로 본 행의 대표 번호(`similar_rows`)."""
    out: list[PickedRow] = []
    for a in alerts:
        similar = a.doc_id in similar_ids
        if not similar and (folded(a) or _user_rejected(a, choices, sources)):
            continue
        out.append(PickedRow(tuple(dict.fromkeys([a.doc_id, *a.merged_ids])), similar))
    return out


# ── 값 ──────────────────────────────────────────────────────
def thousand(won: int) -> int:
    """원 → 천원 (천원 미만 버림)."""
    return won // 1000


def usable(value: Any, *, min_krw: int, max_krw: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and min_krw <= value <= max_krw


def _raw_year(value: Any) -> int | None:
    try:
        return date.fromisoformat(value).year if isinstance(value, str) else None
    except ValueError:
        return None


def year_of(doc: Document) -> int | None:
    """연구기간 끝 연도 → 시작 → 발행 연도 → 모름."""
    if doc.project_period:
        return doc.project_period[1].year
    found = _raw_year(doc.raw.get("end")) or _raw_year(doc.raw.get("start"))
    return found or (doc.pub_date.year if doc.pub_date else None)


def _short(text: Any, limit: int) -> str:
    line = " ".join(text.split()) if isinstance(text, str) else ""
    return line if len(line) <= limit else line[: limit - 1] + "…"


@dataclass(frozen=True)
class _Value:
    doc: Document
    won: int | None  # 쓰는 값(원) — None 이면 확인 필요
    year: int | None
    recent: int  # 견주는 연도 (모르면 제목의 연도, 그것도 없으면 0)

    def dump(self) -> ReferenceValue:
        d = self.doc
        status = d.raw.get("status")
        return ReferenceValue(
            doc_id=d.doc_id,
            title=_short(display_title(d.title), MAX_TITLE),
            year=self.year,
            kind=KIND_LABELS[d.source],
            amount=thousand(self.won) if self.won is not None else None,
            budget_text=_short(d.raw.get("budget_text"), MAX_TEXT),
            status=STATUS_LABELS.get(status, "") if isinstance(status, str) else "",
            state="ok" if self.won is not None else "check",
        )


@dataclass
class _Project:
    """같은 과제 하나 (제목이 같거나 연도·차수만 다른 것)."""

    similar: bool = False
    docs: dict[str, Document] = field(default_factory=dict)

    def values(self, min_krw: int, max_krw: int) -> list[_Value]:
        """좋은 것 먼저 — 쓸 수 있는 값, 최근 연도, 사내 과제 목록. 값이 없는 문서는 뺀다.

        같은 판(제목이 같다)의 연도는 사내 과제 목록의 것으로 맞춘다 — 공시 요약문의 연도가 달라도
        같은 판의 요약문 값이 목록 값을 앞서지 않는다."""
        docs = sorted(self.docs.values(), key=lambda d: _KIND_ORDER[d.source])
        edition_year: dict[str, int] = {}
        for d in docs:
            year = year_of(d) or title_year(d.title)
            if year is not None:
                edition_year.setdefault(_edition(d), year)
        out: list[_Value] = []
        for d in docs:
            raw = d.raw.get("budget_krw")
            if raw is None or raw == "":
                continue
            won = raw if usable(raw, min_krw=min_krw, max_krw=max_krw) else None
            out.append(_Value(d, won, year_of(d), edition_year.get(_edition(d), 0)))
        return sorted(out, key=lambda v: (v.won is None, -v.recent, _KIND_ORDER[v.doc.source]))


def _edition(doc: Document) -> str:
    return title_key(display_title(doc.title)) or doc.doc_id


def _projects(rows: Sequence[SourceRow], is_own: Callable[[Document], bool]) -> list[_Project]:
    """행 → 과제. 사내 자료가 아닌 문서는 뺀다. 같은 과제는 처음 나온 자리에 한 번만."""
    order: dict[str, _Project] = {}
    for row in rows:
        for doc in row.docs:
            if doc.source not in KIND_LABELS or not is_own(doc):
                continue
            project = order.setdefault(group_key(doc.title) or f"d:{doc.doc_id}", _Project())
            project.docs.setdefault(doc.doc_id, doc)
            project.similar = project.similar or row.similar
    return list(order.values())


def median_krw(values: Sequence[int]) -> int:
    """중간값(원) — 짝수면 가운데 둘의 평균(원 미만 버림)."""
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) // 2


def stats_of(values: Sequence[int]) -> ReferenceStats | None:
    """쓰는 값(원)들의 통계(천원) — 3건 미만이면 None."""
    if len(values) < MIN_FOR_RANGE:
        return None
    return ReferenceStats(
        count=len(values),
        min=thousand(min(values)),
        max=thousand(max(values)),
        median=thousand(median_krw(values)),
    )


def build_reference(
    rows: Sequence[SourceRow],
    *,
    is_own: Callable[[Document], bool],
    min_krw: int,
    max_krw: int,
    found_at: str,
    any_rows: bool = True,
) -> BudgetReference:
    """읽은 행 → 참고 결과. any_rows=False 면 유사과제 표가 비어 있었다."""
    found = [(p, p.values(min_krw, max_krw)) for p in _projects(rows, is_own)]
    similar_ok = sum(1 for p, v in found if p.similar and v and v[0].won is not None)
    has_others = any(not p.similar for p, _ in found)
    widened = similar_ok < MIN_FOR_RANGE and has_others
    shown = [(p, v) for p, v in found if p.similar or widened]
    items: list[ReferenceItem] = []
    used: list[int] = []
    similar_used = table_used = excluded = 0
    for project, values in shown:
        if not values:
            continue
        best = values[0]
        if best.won is None:
            excluded += 1
        else:
            used.append(best.won)
            similar_used += project.similar
            table_used += not project.similar
        others = [v for v in values[1:] if not _same_value(v, best)]
        items.append(
            ReferenceItem(
                **best.dump().model_dump(),
                similar=project.similar,
                others=[v.dump() for v in others[:MAX_OTHERS]],
            )
        )
    return BudgetReference(
        found_at=found_at,
        status="found" if any_rows else "no_rows",
        items=items[:MAX_ITEMS],
        stats=stats_of(used),
        similar_used=similar_used,
        table_used=table_used,
        widened=widened,
        excluded=excluded,
        without_value=sum(1 for _, v in shown if not v),
        min_krw=min_krw,
        max_krw=max_krw,
    )


def _same_value(value: _Value, best: _Value) -> bool:
    """같은 판의 두 자료에 같은 금액이 적혀 있다 — 한 번만 보인다."""
    return value.won == best.won and _edition(value.doc) == _edition(best.doc)


# ── 화면 ────────────────────────────────────────────────────
def read_reference(content: Mapping[str, Any] | None) -> BudgetReference | None:
    """저장된 `content.reference` — 없거나 꼴이 맞지 않으면 None."""
    raw = content.get(CONTENT_KEY) if isinstance(content, Mapping) else None
    if not isinstance(raw, Mapping):
        return None
    try:
        return BudgetReference.model_validate(raw)
    except ValidationError:
        return None


def _value_view(value: ReferenceValue) -> dict[str, Any]:
    ok = value.state == "ok" and value.amount is not None
    return {
        "title": value.title,
        "year": value.year,
        "kind": value.kind,
        "amount": value.amount if ok else None,
        "amount_text": f"{value.amount:,}천원" if ok else CHECK_LABEL,
        "budget_text": value.budget_text,
        "status": value.status,
        "check": not ok,
    }


def view(ref: BudgetReference | None) -> dict[str, Any] | None:
    """화면 응답 — 문구는 여기서 만들고 문서 번호는 싣지 않는다."""
    if ref is None:
        return None
    used = ref.similar_used + ref.table_used
    if ref.stats is not None:
        s = ref.stats
        headline = (
            f"유사 과제 {s.count}건의 연구비: 최소 {s.min:,} ~ 최대 {s.max:,}천원, "
            f"중간값 {s.median:,}천원"
        )
    elif ref.status == "no_rows":
        headline = NO_ROWS
    else:
        headline = TOO_FEW if used else NONE_FOUND
    notes: list[str] = []
    if used and ref.widened:
        notes.append(
            f"유사하다고 고른 과제 {ref.similar_used}건 + 표에 나온 사내 과제 {ref.table_used}건 "
            "— 유사하다고 고른 과제가 3건보다 적어 유사과제 표의 나머지 사내 과제까지 넓혔습니다."
        )
    elif used:
        notes.append(f"유사하다고 고른 과제 {ref.similar_used}건입니다.")
    if ref.excluded:
        notes.append(
            f"값이 지나치게 작거나 커서 뺀 과제 {ref.excluded}건 — "
            f"{thousand(ref.min_krw):,}천원보다 작거나 {thousand(ref.max_krw):,}천원보다 큰 값은 "
            "단위를 잘못 읽었을 수 있어 쓰지 않습니다."
        )
    if ref.without_value:
        notes.append(f"연구비가 적혀 있지 않아 뺀 과제 {ref.without_value}건")
    return {
        "found_at": ref.found_at,
        "headline": headline,
        "stats": ref.stats.model_dump() if ref.stats is not None else None,
        "notes": notes,
        "cautions": list(CAUTIONS),
        "items": [
            {
                **_value_view(i),
                "similar": i.similar,
                "similar_label": SIMILAR_LABEL if i.similar else TABLE_LABEL,
                "others": [_value_view(o) for o in i.others],
            }
            for i in ref.items
        ],
    }
