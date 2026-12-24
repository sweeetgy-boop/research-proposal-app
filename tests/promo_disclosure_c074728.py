"""직전 운영 버전(c074728)이 원문공개 확인의 두 저장 파일을 읽는 파서 — 옮겨 온 그대로 (ADR 0112).

- `old_ok_parse`: 켬 목록 `disclosure_ok.json` (`adapters/promo/disclosure_store._parse`)
- `old_evidence_parse`: 근거 기록 `disclosure_evidence.json` (`adapters/promo/evidence_store._parse`
  + 그때의 값 객체 `AlioRef`·`DisclosureEvidence`)

새 코드가 두 파일의 꼴을 바꾸면 이 파서로 읽는 시험이 깨진다 — 코드를 그 버전으로 되돌렸을 때 옛
코드가 지금 파일을 그대로 읽는지를 고정한다. 운영 모듈을 import 하지 않는다(그 모듈이 바뀌어도 이
파서는 그때의 것 그대로여야 한다).
"""

from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

_OLD_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_OLD_DOC_ID = re.compile(r"[A-Za-z0-9_\-]{1,40}:[^\s/\\]{1,160}")


class OldBroken(ValueError):
    """옛 코드가 깨진 파일로 보는 것 — 옆으로 옮기고 빈 목록으로 읽는다."""


def old_ok_parse(text: str) -> dict[str, str]:
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
        raise OldBroken("모양")
    out: dict[str, str] = {}
    for key, day in data["items"].items():
        if not (isinstance(key, str) and _OLD_DOC_ID.fullmatch(key)):
            raise OldBroken("번호")
        if not (isinstance(day, str) and _OLD_DAY.fullmatch(day)):
            raise OldBroken("날짜")
        out[key] = day
    return out


class OldAlioRef(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    kind: Literal["summary", "catalog"]
    id: str = Field(min_length=1, max_length=200)
    number: str = Field(default="", max_length=80)
    year: int | None = Field(default=None, ge=1900, le=2200)
    basis: Literal["period", "published"] | None = None


class OldEvidence(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    source: Literal["alio", "admin"]
    status: Literal["open", "closed"]
    alio: OldAlioRef | None = None
    at: str = Field(default="", max_length=40)


def old_evidence_parse(text: str) -> dict[str, OldEvidence]:
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
        raise OldBroken("모양")
    out: dict[str, OldEvidence] = {}
    for key, value in data["items"].items():
        if not (isinstance(key, str) and _OLD_DOC_ID.fullmatch(key)):
            raise OldBroken("번호")
        try:
            out[key] = OldEvidence.model_validate(value)
        except ValidationError:
            raise OldBroken("기록") from None
    return out


def old_locked(evidence: dict[str, OldEvidence]) -> frozenset[str]:
    """옛 코드의 잠금 목록(`domain/rules/promo_disclosure.locked_ids`) — 알리오 비공개만."""
    return frozenset(k for k, v in evidence.items() if v.source == "alio" and v.status == "closed")
