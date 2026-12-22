"""원문공개 확인 채우기 — 알리오 자료로 맞추기 (ADR 0107). 순수 함수만(I/O 없음).

원문공개 칸이 없는 공시 요약문을 앱에 이미 들어온 알리오 자료(알리오 요약 inbox 로 적재된 문서·공시
목록 CSV 행)의 공개 여부와 맞춘다. **확실히 맞는 것만** 채운다:

1. 과제명 — 공백·문장부호·전각/반각·대소문자만 정규화한 **완전 일치**(`title_key`). 괄호 속 부제·
   "연구" 같은 꼬리말은 지우지 않는다(지우면 다른 과제가 같아진다).
2. 연도 — 요약문의 연구기간 끝 연도 = 알리오 항목의 연구기간 끝 연도(알리오 항목에 연구기간이
   없으면 공시·발행 연도). 요약문에 연구기간이 없거나 알리오 항목에 연도가 없으면 맞추지 않는다.
3. 양쪽에서 유일 — 제목·연도가 같은 요약문이 둘 이상이거나 알리오 항목이 둘 이상이면 맞추지 않는다.
   같은 공시를 가리키는 자료(요약 문서와 목록 행의 공시 번호가 같음)는 하나로 묶고, 묶인 자료의
   공개 여부가 엇갈리면 맞추지 않는다.
4. 기관 — 양쪽에 기관 표시가 있는데 겹치지 않으면 다른 기관의 보고서로 보고 후보에서 뺀다.

채우기(`plan_fill`)는 지금 확실히 맞는 것만 반영한다 — 맞는 자료가 없어졌다고 전에 채운 것을
되돌리지 않는다(공시 목록 파일을 바꿔 넣어도 전에 확인한 것이 꺼지지 않게). 지금 자료가 반대라고
확실히 말할 때만 바꾼다. 관리자가 손으로 켜거나 끈 것은 건드리지 않는다. 다시 돌려도 결과가 같다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from rra.domain.models import Document
from rra.domain.models.catalog import CatalogEntry
from rra.domain.models.promo_disclosure import (
    AlioItem,
    AlioRef,
    DisclosureEvidence,
    Match,
    OpenState,
)

OWN_DOCS_ORIGIN = "own_docs"
_MADE_ID = re.compile(r"h[0-9a-f]{15}")  # 번호 열이 없는 목록 행에 앱이 붙인 id
SUMMARY_SOURCE = "alio"
CLOSED_WORD = "비공개"
OPEN_WORDS: frozenset[str] = frozenset({"공개", "전체공개", "원문공개"})
MAX_BULK = 500  # 한 번에 켜고 끌 수 있는 요약문 수
PREVIEW_ROWS = 200  # 미리보기 목록에 싣는 줄 수(건수는 전부 센다)

LOCKED = "알리오에서 원문 비공개로 확인된 요약문입니다. 공개 확인을 켤 수 없습니다."
NOTE_ALIO_OPEN = "알리오에서 공개 확인"
NOTE_ALIO_CLOSED = "알리오에서 비공개 확인(켤 수 없음)"
NOTE_ADMIN_ON = "관리자가 켬"
NOTE_ADMIN_OFF = "관리자가 끔(알리오에서는 공개)"
KIND_LABELS: dict[str, str] = {"summary": "알리오 요약 자료", "catalog": "알리오 공시 목록"}
STATUS_LABELS: dict[str, str] = {"open": "공개", "closed": "비공개"}
REASON_LABELS: dict[str, str] = {
    "many_summaries": "제목과 연도가 같은 요약문이 둘 이상입니다",
    "many_items": "제목과 연도가 같은 알리오 항목이 둘 이상입니다",
    "conflict": "알리오 자료끼리 공개 여부가 다릅니다",
}
NO_ALIO = (
    "앱에 들어온 알리오 자료가 없습니다 — 알리오 공시 목록(CSV)이나 알리오 요약 자료를 넣은 뒤 "
    "다시 눌러 주십시오."
)
NO_ALIO_STATUS = (
    "앱에 들어온 알리오 자료 {seen}건에 공개 여부가 적혀 있지 않습니다 — 공개 여부가 적힌 자료를 "
    "넣은 뒤 다시 눌러 주십시오."
)
ALIO_UNREADABLE = "알리오 공시 목록 파일을 읽지 못했습니다. 파일을 확인한 뒤 다시 눌러 주십시오."


# ── 정규화 ────────────────────────────────────────────────
def title_key(title: object) -> str:
    """과제명 비교 키 — 전각/반각·호환 문자를 맞추고(NFKC) 대소문자를 없앤 뒤 글자·숫자만 남긴다
    (공백·문장부호 차이만 무시). 낱말은 하나도 지우지 않는다."""
    text = unicodedata.normalize("NFKC", str(title or "")).casefold()
    return "".join(ch for ch in text if ch.isalnum())


def read_status(text: object) -> OpenState | None:
    """공개 여부 글 → open/closed. "비공개"가 들어 있으면 closed, 글 전체가 "공개"(·"전체공개"·
    "원문공개")일 때만 open. 그 밖(빈칸·"부분공개"·모르는 표기)은 None — 추측하지 않는다."""
    if not isinstance(text, str):
        return None
    flat = "".join(unicodedata.normalize("NFKC", text).split())
    if not flat:
        return None
    if CLOSED_WORD in flat:
        return "closed"
    return "open" if flat in OPEN_WORDS else None


def summary_year(doc: Document) -> int | None:
    """요약문의 연도 — 연구기간 끝 연도만(없으면 맞추지 않는다)."""
    return doc.project_period[1].year if doc.project_period is not None else None


def is_own_summary(doc: Document) -> bool:
    return doc.source == SUMMARY_SOURCE and (doc.raw or {}).get("origin") == OWN_DOCS_ORIGIN


# ── 알리오 항목 ────────────────────────────────────────────
def summary_item(doc: Document) -> AlioItem | None:
    """알리오 요약 inbox 로 적재된 문서 → 맞출 상대. 사내 공시완료 폴더의 요약문(own_docs)과
    공개 여부 칸 자체가 없는 문서(원문 파일 적재 등)는 상대가 아니다."""
    raw = doc.raw or {}
    if doc.source != SUMMARY_SOURCE or raw.get("origin") == OWN_DOCS_ORIGIN:
        return None
    disclosure = raw.get("disclosure")
    if not isinstance(disclosure, Mapping):
        return None
    if doc.project_period is not None:
        year, basis = doc.project_period[1].year, "period"
    elif doc.pub_date is not None:
        year, basis = doc.pub_date.year, "published"
    else:
        year, basis = None, None
    number = raw.get("catalog_id")
    return AlioItem(
        kind="summary",
        id=doc.doc_id,
        number=number.strip()[:80] if isinstance(number, str) else "",
        title=doc.title or "",
        year=year,
        year_basis=basis,  # type: ignore[arg-type]
        status=read_status(disclosure.get("status")),
        orgs=tuple(o for o in doc.orgs if isinstance(o, str) and o),
    )


def catalog_item(entry: CatalogEntry, status_text: object) -> AlioItem:
    """공시 목록(카탈로그 CSV) 한 행 → 맞출 상대. 연도는 공시·발행 연도."""
    return AlioItem(
        kind="catalog",
        id=entry.catalog_id,
        number=entry.catalog_id[:80],
        title=entry.title,
        year=entry.published.year if entry.published else None,
        year_basis="published" if entry.published else None,
        status=read_status(status_text),
        orgs=(entry.institution_tag,) if entry.institution_tag else (),
    )


def merge_items(items: Iterable[AlioItem]) -> list[AlioItem]:
    """같은 공시를 가리키는 자료(공시 번호가 같음)를 하나로 묶는다 — 요약 문서를 앞세우고, 연도는
    연구기간 끝 연도가 있는 쪽, 공개 여부는 읽힌 값이 하나일 때만(엇갈리면 `conflict`)."""
    groups: dict[str, list[AlioItem]] = {}
    for item in items:
        groups.setdefault(item.key, []).append(item)
    out: list[AlioItem] = []
    for group in groups.values():
        base = next((i for i in group if i.kind == "summary"), group[0])
        dated = next((i for i in group if i.year_basis == "period"), None) or next(
            (i for i in group if i.year is not None), None
        )
        statuses = {i.status for i in group if i.status is not None}
        orgs = tuple(dict.fromkeys(o for i in group for o in i.orgs))
        out.append(
            base.model_copy(
                update={
                    "year": dated.year if dated else None,
                    "year_basis": dated.year_basis if dated else None,
                    "status": next(iter(statuses)) if len(statuses) == 1 else None,
                    "conflict": len(statuses) > 1 or any(i.conflict for i in group),
                    "orgs": orgs,
                }
            )
        )
    return out


def usable_count(items: Sequence[AlioItem]) -> int:
    """공개 여부를 읽은(맞출 수 있는) 알리오 항목 수."""
    return sum(1 for i in items if i.status is not None and not i.conflict)


# ── 맞추기 ────────────────────────────────────────────────
def _same_org(doc: Document, item: AlioItem) -> bool:
    mine = {o for o in doc.orgs if o}
    return not mine or not item.orgs or bool(mine & set(item.orgs))


def match_all(summaries: Sequence[Document], items: Sequence[AlioItem]) -> dict[str, Match]:
    """요약문마다 맞춘 결과. `summaries` 는 사내 공시 요약문 전부(유일한지 보려면 전부가 필요하다),
    `items` 는 알리오 항목(묶기 전이어도 된다)."""
    merged = merge_items(items)
    by_key: dict[tuple[str, int], list[AlioItem]] = {}
    for item in merged:
        key = title_key(item.title)
        if key and item.year is not None:
            by_key.setdefault((key, item.year), []).append(item)
    twins: dict[tuple[str, int], int] = {}
    keys: dict[str, tuple[str, int | None]] = {}
    for doc in summaries:
        key, year = title_key(doc.title), summary_year(doc)
        keys[doc.doc_id] = (key, year)
        if key and year is not None:
            twins[(key, year)] = twins.get((key, year), 0) + 1
    out: dict[str, Match] = {}
    for doc in summaries:
        key, year = keys[doc.doc_id]
        if not key:
            out[doc.doc_id] = Match(result="none", reason="no_title")
            continue
        if year is None:
            out[doc.doc_id] = Match(result="none", reason="no_year")
            continue
        found = [i for i in by_key.get((key, year), ()) if _same_org(doc, i)]
        if not found:
            out[doc.doc_id] = Match(result="none", reason="no_item")
        elif twins[(key, year)] > 1:
            out[doc.doc_id] = Match(
                result="ambiguous", reason="many_summaries", candidates=len(found)
            )
        elif len(found) > 1:
            out[doc.doc_id] = Match(result="ambiguous", reason="many_items", candidates=len(found))
        elif found[0].conflict:
            out[doc.doc_id] = Match(
                result="ambiguous", reason="conflict", item=found[0], candidates=1
            )
        elif found[0].status is None:
            out[doc.doc_id] = Match(result="none", reason="no_status", item=found[0], candidates=1)
        else:
            result = "matched_open" if found[0].status == "open" else "matched_closed"
            out[doc.doc_id] = Match(result=result, reason="matched", item=found[0], candidates=1)
    return out


def ref_of(item: AlioItem) -> AlioRef:
    return AlioRef(
        kind=item.kind, id=item.id[:200], number=item.number, year=item.year, basis=item.year_basis
    )


# ── 지금 상태 ─────────────────────────────────────────────
def is_locked(evidence: DisclosureEvidence | None) -> bool:
    """알리오에서 비공개로 확인된 요약문 — 관리자도 켤 수 없다."""
    return evidence is not None and evidence.source == "alio" and evidence.status == "closed"


def locked_ids(evidence: Mapping[str, DisclosureEvidence]) -> frozenset[str]:
    return frozenset(doc_id for doc_id, ev in evidence.items() if is_locked(ev))


def held_off(since: str | None, evidence: DisclosureEvidence | None) -> bool:
    """손으로 끈 것 — 꺼져 있는데 '관리자가 끔' 기록이 있거나, 알리오로 켠 기록만 남아 있다(직전
    버전 코드에서 끈 경우 — 그 코드는 근거 기록을 모른다). 자동 채우기가 다시 켜지 않는다."""
    if since is not None or evidence is None or is_locked(evidence):
        return False
    return (evidence.source, evidence.status) in (("admin", "closed"), ("alio", "open"))


@dataclass(frozen=True)
class RowState:
    on: bool
    source: str | None  # alio | admin | None
    locked: bool
    note: str | None


def row_state(since: str | None, evidence: DisclosureEvidence | None) -> RowState:
    """목록 한 줄의 상태 — 켬 목록(`disclosure_ok.json`)과 근거 기록을 함께 본다. 잠금이 이긴다.
    근거 없이 켜져 있는 것(이 기능 전에 켠 것·직전 버전에서 켠 것)은 관리자가 켠 것이다."""
    if is_locked(evidence):
        return RowState(False, "alio", True, NOTE_ALIO_CLOSED)
    if since is not None:
        if evidence is not None and evidence.source == "alio" and evidence.status == "open":
            return RowState(True, "alio", False, NOTE_ALIO_OPEN)
        return RowState(True, "admin", False, NOTE_ADMIN_ON)
    if held_off(since, evidence):
        return RowState(False, "admin", False, NOTE_ADMIN_OFF)
    return RowState(False, None, False, None)


def manual_evidence(
    on: bool, since: str | None, evidence: DisclosureEvidence | None, day: str
) -> DisclosureEvidence | None:
    """관리자가 손으로 켜거나 끈 뒤의 근거 기록(None = 기록 없음). 잠긴 것을 켜려는지는 부르는
    쪽이 먼저 본다(`is_locked`) — 잠금 기록은 여기서 바뀌지 않는다."""
    if evidence is None:
        return DisclosureEvidence(source="admin", status="open", at=day) if on else None
    if is_locked(evidence):
        return evidence
    alio_open = evidence.source == "alio" and evidence.status == "open"
    if on:
        if alio_open and since is not None:
            return evidence  # 알리오로 이미 켜져 있다 — 그대로
        return DisclosureEvidence(source="admin", status="open", at=day)
    if evidence.source == "admin" and evidence.status == "closed":
        return evidence  # 이미 '관리자가 끔'
    if alio_open:
        # 알리오로 켜진 것을 손으로 껐다 — 자동 채우기가 다시 켜지 않게 남긴다
        return DisclosureEvidence(source="admin", status="closed", alio=evidence.alio, at=day)
    return None


# ── 채우기 계획 ────────────────────────────────────────────
@dataclass(frozen=True)
class FillPlan:
    """자동 채우기가 할 일. `turn_on`·`turn_off` 는 켬 목록의 변경, `evidence` 는 고쳐 쓸 근거 기록.
    나머지는 보고용 묶음(요약문 doc_id)."""

    turn_on: tuple[str, ...] = ()
    turn_off: tuple[str, ...] = ()
    evidence: dict[str, DisclosureEvidence] = field(default_factory=dict)
    matched_open: tuple[str, ...] = ()
    matched_closed: tuple[str, ...] = ()
    ambiguous: tuple[str, ...] = ()
    unmatched: tuple[str, ...] = ()
    new_locks: tuple[str, ...] = ()  # 새로 비공개로 잠그는 것
    admin_conflict: tuple[str, ...] = ()  # 관리자가 켰는데 알리오에서는 비공개 — 건드리지 않는다
    kept_off: tuple[str, ...] = ()  # 손으로 끈 것인데 알리오에서는 공개 — 건드리지 않는다

    @property
    def changes(self) -> bool:
        return bool(self.turn_on or self.turn_off or self.evidence)


def plan_fill(
    targets: Sequence[str],
    matches: Mapping[str, Match],
    on: Collection[str],
    evidence: Mapping[str, DisclosureEvidence],
    day: str,
) -> FillPlan:
    """원문공개 칸이 없는 요약문(`targets`)에 지금 맞춘 결과를 반영하는 계획. 멱등 — 계획을 반영한
    상태로 다시 부르면 바꿀 것이 없다. 손으로 켜거나 끈 것은 건드리지 않는다."""
    turn_on: list[str] = []
    turn_off: list[str] = []
    changed: dict[str, DisclosureEvidence] = {}
    groups: dict[str, list[str]] = {
        k: []
        for k in (
            "matched_open",
            "matched_closed",
            "ambiguous",
            "unmatched",
            "new_locks",
            "admin_conflict",
            "kept_off",
        )
    }
    for doc_id in targets:
        match = matches.get(doc_id)
        if match is not None and match.result == "ambiguous":
            groups["ambiguous"].append(doc_id)
            continue
        if match is None or match.item is None or match.result == "none":
            groups["unmatched"].append(doc_id)
            continue
        ref = ref_of(match.item)
        now = evidence.get(doc_id)
        by_alio = now is not None and now.source == "alio"
        is_on = doc_id in on
        if match.result == "matched_open":
            groups["matched_open"].append(doc_id)
            wanted = DisclosureEvidence(source="alio", status="open", alio=ref, at=day)
            if is_locked(now):  # 비공개였던 것이 알리오에서 공개로 바뀌었다
                changed[doc_id] = wanted
                if not is_on:
                    turn_on.append(doc_id)
            elif is_on:
                if by_alio and now is not None and now.alio != ref:
                    changed[doc_id] = wanted.model_copy(update={"at": now.at or day})
                # 관리자가 켠 것은 그대로(출처를 바꾸지 않는다)
            elif held_off(None, now):
                groups["kept_off"].append(doc_id)  # 손으로 끈 것
            else:
                changed[doc_id] = wanted
                turn_on.append(doc_id)
        else:
            groups["matched_closed"].append(doc_id)
            wanted = DisclosureEvidence(source="alio", status="closed", alio=ref, at=day)
            if is_locked(now):
                if now is not None and now.alio != ref:
                    changed[doc_id] = wanted.model_copy(update={"at": now.at or day})
            elif is_on and not by_alio:
                groups["admin_conflict"].append(doc_id)  # 관리자가 켠 것은 끄지 않는다
            else:
                changed[doc_id] = wanted
                groups["new_locks"].append(doc_id)
                if is_on:
                    turn_off.append(doc_id)  # 알리오로 켰던 것이 비공개로 바뀌었다
    return FillPlan(
        turn_on=tuple(turn_on),
        turn_off=tuple(turn_off),
        evidence=changed,
        **{k: tuple(v) for k, v in groups.items()},
    )


def alio_notice(seen: int, usable: int, *, failed: bool = False) -> str | None:
    """알리오 자료가 없거나 쓸 수 없을 때의 안내 — 채울 수 있으면 None."""
    if failed and usable == 0:
        return ALIO_UNREADABLE
    if seen == 0:
        return NO_ALIO
    if usable == 0:
        return NO_ALIO_STATUS.format(seen=seen)
    return None


def shown_number(number: str) -> str:
    """화면에 보일 공시 번호 — 공시 목록에 번호 열이 없어 앱이 만든 값(`h` + 16진수 15자,
    `catalog_id_for`)은 공시 번호가 아니므로 보이지 않는다."""
    return "" if _MADE_ID.fullmatch(number or "") else number


def alio_view(ref: AlioRef | None, status: str | None, *, title: str | None = None) -> Any:
    """화면에 보일 알리오 항목 — 종류 이름·공시 번호·연도·공개 여부(문서 번호는 내보내지 않는다)."""
    if ref is None:
        return None
    view: dict[str, Any] = {
        "kind": ref.kind,
        "kind_label": KIND_LABELS.get(ref.kind, ""),
        "number": shown_number(ref.number),
        "year": ref.year,
        "status": status,
        "status_label": STATUS_LABELS.get(status or "", ""),
    }
    if title is not None:
        view["title"] = title
    return view


# ── 응답 문구 ─────────────────────────────────────────────
ACTION_TURN_ON = "새로 켬"
ACTION_ALREADY_ON = "이미 켜짐"
ACTION_KEPT_OFF = "관리자가 끔 — 그대로 둠"
ACTION_LOCK = "새로 잠금(비공개)"
ACTION_ALREADY_LOCKED = "이미 잠김(비공개)"
ACTION_ADMIN_CONFLICT = "관리자가 켬 — 그대로 둠(직접 확인해 주십시오)"
SKIP_LABELS: dict[str, str] = {
    "locked": "알리오에서 비공개로 확인됨",
    "not_unknown": "이 목록의 요약문이 아님",
    "missing": "없는 요약문",
}


def open_action(doc_id: str, plan: FillPlan) -> str:
    if doc_id in plan.turn_on:
        return ACTION_TURN_ON
    return ACTION_KEPT_OFF if doc_id in plan.kept_off else ACTION_ALREADY_ON


def closed_action(doc_id: str, plan: FillPlan) -> str:
    if doc_id in plan.new_locks:
        return ACTION_LOCK
    return ACTION_ADMIN_CONFLICT if doc_id in plan.admin_conflict else ACTION_ALREADY_LOCKED


def fill_counts(plan: FillPlan) -> dict[str, int]:
    return {
        "matched_open": len(plan.matched_open),
        "matched_closed": len(plan.matched_closed),
        "ambiguous": len(plan.ambiguous),
        "unmatched": len(plan.unmatched),
        "turned_on": len(plan.turn_on),
        "locked": len(plan.new_locks),
        "turned_off": len(plan.turn_off),
        "admin_conflict": len(plan.admin_conflict),
        "kept_off": len(plan.kept_off),
    }


def fill_notice(plan: FillPlan, *, applied: bool) -> str:
    """채우기 결과(또는 미리보기) 한 줄 — 건수만."""
    on, locks = len(plan.turn_on), len(plan.new_locks)
    if applied:
        head = (
            f"공개 확인 {on}건을 켜고 {locks}건을 비공개로 잠갔습니다."
            if on or locks
            else "새로 채울 요약문이 없습니다."
        )
    else:
        head = (
            f"알리오 자료와 확실히 맞는 요약문 가운데 {on}건을 켜고 {locks}건을 비공개로 잠급니다."
            if on or locks
            else "새로 채울 요약문이 없습니다."
        )
    tail = []
    if plan.ambiguous:
        tail.append(f"후보가 여럿이라 맞추지 않은 것 {len(plan.ambiguous)}건")
    if plan.admin_conflict:
        tail.append(
            f"관리자가 켰는데 알리오에서는 비공개인 것 {len(plan.admin_conflict)}건(그대로 둠)"
        )
    if plan.kept_off:
        tail.append(f"관리자가 꺼서 그대로 둔 것 {len(plan.kept_off)}건")
    return head + (" " + ", ".join(tail) + "." if tail else "")


def bulk_notice(on: bool, changed: int, same: int, skipped: Mapping[str, int]) -> str:
    """여러 건 켜기·끄기 결과 한 줄 — 건너뛴 것은 사유별 건수."""
    verb = "켰습니다" if on else "껐습니다"
    parts = [f"공개 확인 {changed}건을 {verb}."]
    if same:
        parts.append(f"이미 그 상태인 것 {same}건.")
    skips = [f"{SKIP_LABELS[k]} {n}건" for k, n in skipped.items() if n and k in SKIP_LABELS]
    if skips:
        parts.append("건너뛴 것 — " + ", ".join(skips) + ".")
    return " ".join(parts)


def evidence_alio_status(evidence: DisclosureEvidence | None) -> OpenState | None:
    """근거 기록에 남은 알리오 항목이 말한 공개 여부 — '관리자가 끔'은 알리오에서는 공개였다."""
    if evidence is None or evidence.alio is None:
        return None
    if evidence.source == "admin":
        return "open" if evidence.status == "closed" else None
    return evidence.status
