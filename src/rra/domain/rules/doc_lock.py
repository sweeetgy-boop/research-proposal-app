"""모르는 문서는 잠근다 (ADR 0108) — 되돌리기 안전의 판정. 순수 함수.

코드를 직전 버전으로 되돌리면 더 새 버전이 만든 문서가 남는다. 옛 코드는 그 문서에 걸린 확인
절차·저장 규칙을 모른다 — 모르는 채로 열면 확인 없이 내려받아지고 아무 내용으로나 고쳐진다.
그래서 **모르면 잠근다**: 잠긴 문서는 제목·종류 이름·"잠김" 표시로 보이고 지울 수 있을 뿐,
읽기·고치기·내려받기·다른 문서의 자료로 쓰이기가 모두 막힌다.

- 표식 `meta.needs`(문자열 목록): 그 문서를 다루려면 코드가 알아야 하는 규칙 이름. `WorkDoc.meta`
  안에 둔다 — 옛 코드의 `WorkDoc` 은 모르는 최상위 칸을 버리지만 `meta` 는 그대로 간직한다.
  이름 꼴은 `<기능>.<규칙>`(소문자·숫자·`_`·`.`), 문서당 `MAX_NEEDS` 개까지.
- 아는 규칙: 기능 경로 모듈이 `CAPS = ("<기능>.<규칙>", …)` 로 적고, 틀이 **켜진** 기능의 것만
  모은다(`ApiContext.learn_caps` → `ProjectManager.know`). 꺼진 기능의 규칙은 모르는 것이다.
- 잠기는 경우(`lock_reason`): 문서 종류가 이 코드의 목록에 없음(`unknown_kind`), `meta.needs` 의
  꼴이 깨짐(`bad_needs` — 목록이 아님·이름 꼴 밖·너무 많음), 모르는 표식이 하나라도 있음
  (`unknown_need`), 모르는 표식이 모두 **꺼진 기능**의 것(`feature_off` — 그 기능 모듈은 이 코드에
  있는데 스위치가 꺼져 있다. 다시 켜면 열린다). 표식이 없는 문서(지금까지의 모든 문서)는 잠기지
  않는다. 화면 문구는 사유에 따라 둘 — `lock_message(reason)`: 꺼진 기능이면 "기능이 꺼져 있어",
  그 밖은 "더 새 버전에서 만든 문서".
- 표식은 줄지 않는다(`needs_kept`): 저장한 뒤의 표식이 저장 전 표식을 모두 담아야 한다 —
  기능의 저장 규칙·다시 만들기가 표식을 지워 잠금을 풀 수 없다.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping
from enum import StrEnum
from typing import Any

from rra.domain.models.project import WorkDoc, is_known_kind, kind_label

NEEDS_KEY = "needs"
MAX_NEEDS = 16
MAX_CAP_LENGTH = 80
# `<기능>.<규칙>` — 기능 이름(소문자로 시작하는 소문자·숫자·밑줄) + 점 + 규칙 이름
_CAP = re.compile(r"[a-z][a-z0-9_]{0,39}(\.[a-z0-9_]{1,39}){1,3}")

LOCKED_MESSAGE = (
    "이 문서는 지금 버전에서 열 수 없습니다 — 더 새 버전에서 만든 문서입니다."
    " 관리자에게 알려 주십시오."
)
FEATURE_OFF_MESSAGE = (
    "이 문서를 다루는 기능이 꺼져 있어 지금은 열 수 없습니다. 관리자에게 알려 주십시오."
)
LOCKED_CODE = "doc_locked"  # problem+json 의 갈래 값 (화면이 이 값으로 안내를 고른다)
LOCKED_LABEL = "잠김"
UNKNOWN_DOC_LABEL = "알 수 없는 문서"  # 잠긴 문서 가운데 종류를 모르는 것의 화면 이름
NEEDS_DROPPED = "이 문서는 이렇게 저장할 수 없습니다. 관리자에게 알려 주십시오."


class LockReason(StrEnum):
    """문서가 잠긴 까닭 — 로그·시험용 열거값. 화면 문구는 `lock_message` 가 둘 중 하나로 고른다."""

    UNKNOWN_KIND = "unknown_kind"  # 이 코드가 모르는 문서 종류
    BAD_NEEDS = "bad_needs"  # 표식의 꼴이 깨졌다 — 무엇이 걸렸는지 알 수 없으니 잠근다
    UNKNOWN_NEED = "unknown_need"  # 이 코드가 모르는 규칙이 걸린 문서
    FEATURE_OFF = "feature_off"  # 규칙은 이 코드에 있는데 그 기능이 꺼져 있다 (켜면 열린다)


def lock_message(reason: object) -> str:
    """잠긴 까닭 → 화면 문구. 꺼진 기능 때문이면 그 안내, 그 밖은 "더 새 버전에서 만든 문서"."""
    return FEATURE_OFF_MESSAGE if reason == LockReason.FEATURE_OFF else LOCKED_MESSAGE


def is_cap(name: object) -> bool:
    """표식 이름 꼴인가 — `<기능>.<규칙>`."""
    return isinstance(name, str) and len(name) <= MAX_CAP_LENGTH and bool(_CAP.fullmatch(name))


def cap_feature(name: str) -> str:
    """표식 이름의 기능 부분 — "promo.confirm" → "promo"."""
    return name.split(".", 1)[0]


def clean_caps(feature: str, caps: object) -> tuple[str, ...]:
    """기능이 적은 `CAPS` — 꼴이 맞고 자기 기능 이름으로 시작해야 한다. 아니면 ValueError
    (앱이 뜰 때 — 남의 기능 표식을 "안다"고 적거나 꼴 밖 이름을 적는 일을 막는다)."""
    if caps is None:
        return ()
    if isinstance(caps, str) or not isinstance(caps, Iterable):
        raise ValueError(f"{feature}: CAPS 는 표식 이름의 목록입니다.")
    out: list[str] = []
    for cap in caps:
        if not is_cap(cap) or cap_feature(cap) != feature:
            raise ValueError(f"{feature}: 표식 이름은 '{feature}.<규칙>' 꼴입니다: {cap!r}")
        if cap not in out:
            out.append(cap)
    return tuple(out)


def needs_of(meta: object) -> tuple[str, ...] | None:
    """문서 meta 의 표식 — 없으면 빈 튜플, 꼴이 깨졌으면 None(잠금 쪽).

    `needs` 칸이 아예 없는 것만 "표식 없음"이다. 칸이 있는데 목록이 아니거나(null·글자·숫자·dict),
    이름 꼴 밖의 값이 섞였거나, 같은 이름이 두 번 나오거나, 너무 많으면 깨진 것으로 본다."""
    if not isinstance(meta, Mapping):
        return None if meta is not None else ()
    if NEEDS_KEY not in meta:
        return ()
    value = meta[NEEDS_KEY]
    if not isinstance(value, list | tuple) or len(value) > MAX_NEEDS:
        return None
    if not all(is_cap(item) for item in value) or len(set(value)) != len(value):
        return None
    return tuple(value)


def lock_reason(
    kind: object, meta: object, known: Collection[str], off: Collection[str] = ()
) -> LockReason | None:
    """이 코드가 그 문서를 다뤄도 되는가 — 잠기면 까닭, 아니면 None.

    known: 이 앱이 아는 규칙 이름(켜진 기능이 적은 `CAPS`). off: **꺼진** 기능이 적은 `CAPS` —
    아는 것으로 치지 않는다(잠금은 그대로). 모르는 표식이 모두 여기 있으면 까닭만 `feature_off`,
    하나라도 어디에도 없는 표식이면 `unknown_need`(더 새 버전의 규칙)."""
    if not is_known_kind(kind):
        return LockReason.UNKNOWN_KIND
    needs = needs_of(meta)
    if needs is None:
        return LockReason.BAD_NEEDS
    unknown = [cap for cap in needs if cap not in known]
    if not unknown:
        return None
    if all(cap in off for cap in unknown):
        return LockReason.FEATURE_OFF
    return LockReason.UNKNOWN_NEED


def doc_lock(doc: WorkDoc, known: Collection[str], off: Collection[str] = ()) -> LockReason | None:
    return lock_reason(doc.kind, doc.meta, known, off)


def with_needs(meta: Mapping[str, Any] | None, *caps: str) -> dict[str, Any]:
    """표식을 더한 meta — 기능이 새 문서를 만들 때 쓴다(이미 있는 표식은 그대로, 순서 유지).
    꼴 밖 이름·깨진 기존 표식·상한 초과는 ValueError."""
    out = dict(meta or {})
    have = needs_of(out)
    if have is None:
        raise ValueError("문서의 표식 꼴이 올바르지 않습니다.")
    merged = list(have)
    for cap in caps:
        if not is_cap(cap):
            raise ValueError(f"표식 이름 꼴이 올바르지 않습니다: {cap!r}")
        if cap not in merged:
            merged.append(cap)
    if len(merged) > MAX_NEEDS:
        raise ValueError(f"표식은 문서당 {MAX_NEEDS}개까지입니다.")
    if merged:
        out[NEEDS_KEY] = merged
    return out


def needs_kept(before: object, after: object) -> bool:
    """저장 뒤에도 표식이 줄지 않았는가 — 저장 전 표식이 모두 남아 있어야 한다.
    저장 전 표식이 깨져 있으면(잠긴 문서) 무엇이 걸렸는지 모르니 줄었다고 본다."""
    old = needs_of(before)
    new = needs_of(after)
    if old is None or new is None:
        return False
    return set(old) <= set(new)


def stub(doc: WorkDoc) -> WorkDoc:
    """잠긴 문서의 겉만 — 제목·종류·상태·시각. 내용·meta·서식은 싣지 않는다(읽은 쪽이 실수로
    내보내도 본문이 나가지 않게)."""
    return doc.model_copy(update={"content": {}, "meta": {}, "form_id": None})


def locked_kind_label(kind: str) -> str:
    """잠긴 문서의 종류 이름 — 아는 종류는 그 이름, 모르는 종류는 "알 수 없는 문서"."""
    return kind_label(kind) if is_known_kind(kind) else UNKNOWN_DOC_LABEL
